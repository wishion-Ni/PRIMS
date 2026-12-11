# DS-12-UI01 — bounded PySide6 Qt Widgets feasibility spike (S-UI1)

Throwaway technology experiment. **Not WP06 product code**, not an ADR-0007 decision. Synthetic data only:
no production schema, no AI provider, no real records, no SQLite. Allowed path of this task:
`experiments/ds12_ui01/**`.

Base: accepted main `9acb4c3fe824d5546b9ad707990be79fe8267352`. Planning input (read-only):
`402cc5b933bae3e9b18356e88a51f3c4ee0f94e8` (`architecture/DS12_TECHNOLOGY_DECISION.md` §5, S-UI1a–e).
Results: [EVIDENCE.md](EVIDENCE.md) and `evidence/*.json`.

## Layout

| Path | Purpose |
|---|---|
| `ds12_ui01/service.py` | `ReviewService` protocol + `MockReviewService` (10,000 deterministic synthetic rows, bounded pages, sort, filter, detail, evidence, note store). No Qt. |
| `ds12_ui01/models.py` | `ServiceBridge` (one service worker thread, queued delivery to the UI thread) and `PagedRowsModel` (`QAbstractTableModel`, sparse bounded pages, stale-result discard). |
| `ds12_ui01/io_worker.py` | Simulated file/IO job on a bounded 2-worker pool: synthetic bytes → temp file → SHA-256 → read back → verify; cooperative cancel. |
| `ds12_ui01/ui.py` | `MainWindow`: filter, `QTableView`, detail, evidence, multiline note editor, IO controls, UI-stall readout. Imports only the service protocol. |
| `ds12_ui01/metrics.py` | UI-thread stall heartbeat, process memory/CPU (ctypes, stdlib only). |
| `tests/` | 27 `unittest` tests (Unicode/paste/synthetic key and IME events, model, window, IO, static no-storage-import boundary). |
| `tools/` | Measurement, DPI, inventory and offline-install drivers. |
| `requirements-spike.txt` | Pinned, hash-locked wheel set. Wheels are **not** in the repository. |

## Run (from `experiments/ds12_ui01`, inside an isolated environment that has the pinned wheels)

```
python -X utf8 -m ds12_ui01                                   # open the synthetic window
python -X utf8 -m unittest discover -s tests -t .             # offscreen by default
set DS12_UI01_QPA=windows && python -X utf8 -m unittest discover -s tests -t .   # real platform
python -X utf8 tools/measure.py interactive --io-mb 256 --tmp <dir> --out out.json
```

Create the environment from a local wheel directory only:
`python -m venv <env>` then `<env>\Scripts\python -m pip install --no-index --find-links <wheels> --require-hashes -r requirements-spike.txt`.

## Owner test for S-UI1a (real Windows IME, about 2 minutes)

1. Start the window. Switch to a Chinese IME (Win+Space), click the **Note editor**.
2. Type `zhongwen`: expect underlined composition inside the editor and a candidate list at the caret. Pick a candidate with a number key or Space. Then type `ceshi` and press Esc: the composition must vanish without leaving text.
3. Click **Insert mixed sample**; also paste from another app some text with `中文 µ λ Å ± ⁻³ Fe₃O₄`.
4. Click **Save note**. The status line must say `equals editor text: True`; the code-point count must match what you see.
5. Report any lost, duplicated, reordered or substituted character, and the IME name.
