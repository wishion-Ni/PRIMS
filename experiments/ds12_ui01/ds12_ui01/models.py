"""Qt model layer: service bridge (worker thread -> UI thread) and a sparse paged table model."""

from __future__ import annotations

import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QObject, Qt, Signal

from .service import COLUMNS, Page, Query, ReviewService

ID_ROLE = Qt.UserRole + 1


class ServiceBridge(QObject):
    """One service worker thread; results are delivered on the UI thread via a queued signal."""

    _done = Signal(object)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._ex = ThreadPoolExecutor(max_workers=1, thread_name_prefix="svc")
        self._done.connect(self._deliver, Qt.QueuedConnection)
        self.errors: list[str] = []
        self.pending = 0
        self._closed = False

    def submit(self, fn, on_ok, on_err=None) -> None:
        if self._closed:
            return
        self.pending += 1

        def job():
            try:
                payload = (on_ok, fn(), None, on_err)
            except Exception as exc:
                payload = (on_ok, None, exc, on_err)
            if not self._closed:
                self._done.emit(payload)

        self._ex.submit(job)

    def _deliver(self, payload) -> None:
        on_ok, result, exc, on_err = payload
        self.pending -= 1
        if exc is not None:
            self.errors.append(type(exc).__name__)  # sanitized: no message/content
            if on_err:
                on_err(type(exc).__name__)
            return
        on_ok(result)

    def close(self) -> None:
        self._closed = True
        self._ex.shutdown(wait=True, cancel_futures=True)


class PagedRowsModel(QAbstractTableModel):
    """Sparse, bounded-page model. rowCount is the service total; rows are fetched lazily by page."""

    PAGE_SIZE = 200
    MAX_CACHED_PAGES = 12

    totalChanged = Signal(int)
    pageApplied = Signal(int, float)  # page index, submit->applied latency ms

    def __init__(self, service: ReviewService, bridge: ServiceBridge, parent=None) -> None:
        super().__init__(parent)
        self._svc = service
        self._bridge = bridge
        self._query = Query()
        self._pages: OrderedDict[int, tuple] = OrderedDict()
        self._pending: set[int] = set()
        self._total = 0
        self._gen = 0
        self._reset_t0 = 0.0
        self.latencies_ms: list[float] = []      # every applied page (submit -> applied)
        self.reset_latencies_ms: list[float] = []  # query change -> first page applied
        self.service_ms: list[float] = []

    # --- Qt model API -------------------------------------------------
    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else self._total

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole:
            return COLUMNS[section] if orientation == Qt.Horizontal else str(section + 1)
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        row = self._row(index.row())
        if role == Qt.DisplayRole:
            return "…" if row is None else row.cell(index.column())
        if role == Qt.TextAlignmentRole and index.column() == 4:
            return int(Qt.AlignRight | Qt.AlignVCenter)
        if role == Qt.ToolTipRole and row is not None:
            return row.title
        if role == ID_ROLE:
            return None if row is None else row.id
        return None

    def sort(self, column: int, order=Qt.AscendingOrder) -> None:
        self.set_query(replace(self._query, sort_col=column, descending=(order == Qt.DescendingOrder)))

    # --- paging -------------------------------------------------------
    @property
    def query(self) -> Query:
        return self._query

    def set_filter(self, text: str) -> None:
        if text != self._query.text:
            self.set_query(replace(self._query, text=text))

    def set_query(self, query: Query) -> None:
        self._gen += 1
        self.beginResetModel()
        self._query = query
        self._pages.clear()
        self._pending.clear()
        self._total = 0
        self.endResetModel()
        self._reset_t0 = time.perf_counter()
        self._request(0, first=True)

    def _row(self, r: int):
        p, o = divmod(r, self.PAGE_SIZE)
        page = self._pages.get(p)
        if page is None:
            self._request(p)
            return None
        self._pages.move_to_end(p)
        return page[o] if o < len(page) else None

    def _request(self, p: int, first: bool = False) -> None:
        if p in self._pending:
            return
        self._pending.add(p)
        gen, q, t0 = self._gen, self._query, time.perf_counter()
        self._bridge.submit(lambda: self._svc.page(q, p * self.PAGE_SIZE, self.PAGE_SIZE),
                            lambda page: self._apply(gen, p, page, t0, first),
                            lambda _e: self._pending.discard(p))

    def _apply(self, gen: int, p: int, page: Page, t0: float, first: bool) -> None:
        if gen != self._gen:
            return  # stale result from a superseded query is discarded
        self._pending.discard(p)
        now = time.perf_counter()
        if page.total != self._total:
            if page.total > self._total:
                self.beginInsertRows(QModelIndex(), self._total, page.total - 1)
                self._total = page.total
                self.endInsertRows()
            else:
                self.beginRemoveRows(QModelIndex(), page.total, self._total - 1)
                self._total = page.total
                self.endRemoveRows()
            self.totalChanged.emit(self._total)
        self._pages[p] = page.rows
        while len(self._pages) > self.MAX_CACHED_PAGES:
            self._pages.popitem(last=False)
        if page.rows:
            self.dataChanged.emit(self.index(page.offset, 0), self.index(page.offset + len(page.rows) - 1, len(COLUMNS) - 1))
        lat = (now - t0) * 1000.0
        self.latencies_ms.append(lat)
        self.service_ms.append(page.service_ms)
        if first:
            self.reset_latencies_ms.append((now - self._reset_t0) * 1000.0)
        self.pageApplied.emit(p, lat)

    def row_id(self, r: int) -> str | None:
        page = self._pages.get(r // self.PAGE_SIZE)
        if page is None:
            return None
        o = r % self.PAGE_SIZE
        return page[o].id if o < len(page) else None
