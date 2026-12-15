"""One transaction owner per open Store. Only kernel code receives a Session."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from weakref import WeakKeyDictionary, WeakValueDictionary

from prims.core.errors import PrimsError
from prims.store import kernel_guard as kg

_sessions = WeakValueDictionary()
_handles = WeakKeyDictionary()


def _session(store):
    """An opaque handle cannot be copied or rebuilt with a different mode or identity."""
    try:
        return _handles[store]
    except KeyError:
        raise PrimsError("STORE_CLOSED", "the store is closed") from None


def _check_open(path):
    # The OS lock still arbitrates all opens. Also latch a same-process nested refusal.
    session = _sessions.get(path)
    if session is not None and session.guard.busy:
        session.guard.require_idle()


class _Session:
    def __init__(self, store, path, conn, lock, clock):
        self.path, self.conn, self.lock, self.clock = path, conn, lock, clock
        self.guard = kg.KernelGuard(conn)
        self.closed = self.isolated = False
        _sessions[path] = self
        _handles[store] = self

    def close(self):
        if self.closed:
            return
        self.guard.require_idle()
        self.isolated = True
        self.conn.close()
        self.closed = True
        _sessions.pop(self.path, None)
        self.lock.release()


class KernelRows:
    """Detached values only. Neither fetch nor iteration can step a prepared statement."""
    __slots__ = ("_values", "rowcount", "lastrowid", "description")

    def __init__(self, cursor):
        self._values = iter(cursor.fetchall())
        self.rowcount, self.lastrowid, self.description = cursor.rowcount, cursor.lastrowid, cursor.description

    def __iter__(self):
        return self._values

    def fetchone(self):
        return next(self._values, None)

    def fetchmany(self, size=1):
        from itertools import islice
        return list(islice(self._values, size))

    def fetchall(self):
        return list(self._values)


class KernelConnection:
    """Statement capability for this invocation only. No transaction or lifecycle methods."""
    __slots__ = ("__run",)

    def __init__(self, run):
        self.__run = run

    def execute(self, sql, params=()):
        return self.__run(False, sql, params)

    def executemany(self, sql, seq_of_params):
        return self.__run(True, sql, seq_of_params)


def _failure(capture, unknown):
    code = "OP_UNKNOWN_OUTCOME" if unknown else ("CAP_NOT_DURABLE" if capture else "OP_FAILED_NO_EFFECT")
    return PrimsError(code, "the store could not confirm the write", durability="pending",
                      reconciliation_required=unknown)


def _constraint_error(exc):
    text = str(exc)
    rule = text[6:] if text.startswith("PRIMS:") else ("FOREIGN_KEY" if "FOREIGN KEY" in text else
                                                       "UNIQUE" if "UNIQUE" in text else
                                                       "CHECK" if "CHECK" in text else "CONSTRAINT")
    return PrimsError("STORE_CONSTRAINT", "the store refused the write", rule=rule[:60])


def _rollback(conn):
    if conn.in_transaction:
        conn.execute("ROLLBACK")
    if conn.in_transaction:
        raise sqlite3.OperationalError("transaction did not end")


_LOG = ("SELECT lineage_id, txn_kind, operation_pk, actor_id, policy_revision, committed_utc, "
        "EXISTS (SELECT 1 FROM commit_seal WHERE seq=c.seq) FROM commit_log c WHERE seq=?")
_OPERATION = ("SELECT o.*,r.* FROM operation o JOIN receipt r USING(operation_pk) WHERE o.operation_pk=?")
_SYSTEM = ("SELECT request_id,attempt_id,attempt_state,store_instance_id,lineage_id,dispatch_authority_digest,"
           "raw_sha256 FROM request_attempt WHERE state_seq=? ORDER BY attempt_id",
           "SELECT held_id,claimed_request_id,current_instance,raw_sha256 FROM held_response "
           "WHERE created_seq=? ORDER BY held_id",
           "SELECT request_id,requested_by,domain_id,context_digest,authority_binding_digest "
           "FROM proposal_request WHERE created_seq=? ORDER BY request_id")


class _Transaction:
    """Kernel-only transaction. Replay/read paths never set a commit intent."""
    def __init__(self, session):
        self.session = session
        self.conn = session.conn
        self.seq = self.log = self.proof = None
        self.commit = False

    def start(self, lineage, kind, pk, authority, instant):
        self.log = (lineage, kind, pk, authority.actor_id, authority.policy_revision, instant)
        self.seq = self.conn.execute(
            "INSERT INTO commit_log(lineage_id, txn_kind, operation_pk, actor_id, policy_revision, "
            "committed_utc) VALUES (?,?,?,?,?,?)", self.log).lastrowid
        return self.seq

    def effects(self, call):
        guard = self.session.guard
        active = True

        def run(many, sql, params):
            if not active:
                if guard.busy:
                    guard._deny("EFFECT_EXPIRED")
                raise kg.refusal("EFFECT_EXPIRED")
            if guard.denied:
                raise kg.refusal(guard.denied)
            execute = self.conn.executemany if many else self.conn.execute
            try:
                return KernelRows(execute(sql, params))
            except (sqlite3.Error, OverflowError):
                if guard.denied:
                    raise kg.refusal(guard.denied) from None
                guard._deny("EFFECT_FAILED")
                raise

        with guard.body(self.log[1]):
            try:
                result = call(KernelConnection(run))
            except sqlite3.DatabaseError:
                if guard.denied and guard.denied != "EFFECT_FAILED":
                    raise kg.refusal(guard.denied) from None
                raise
            finally:
                active = False
        if guard.denied:
            raise kg.refusal(guard.denied)
        if not self.conn.in_transaction or self.conn.execute(_LOG, (self.seq,)).fetchone() != self.log + (0,):
            raise kg.refusal("TRANSACTION_CONTROL")
        return result

    def _evidence(self):
        pk = self.log[2]
        if pk is not None:
            return self.conn.execute(_OPERATION, (pk,)).fetchone()
        return tuple(tuple(self.conn.execute(sql, (self.seq,))) for sql in _SYSTEM)

    def seal(self):
        if self.session.guard.denied:
            raise kg.refusal(self.session.guard.denied)
        self.proof = self._evidence()
        if self.proof is None:
            raise kg.refusal("RECEIPT_BINDING")
        self.conn.execute("INSERT INTO commit_seal VALUES (?)", (self.seq,))
        self.commit = True

    def settle(self):
        """Compare the entire evidence tuple on a clean connection under the same writer lock."""
        if self.seq is None:  # projection has no authoritative commit row
            return "unknown"
        row = self.conn.execute(_LOG, (self.seq,)).fetchone()
        if row is None:
            if self.log[2] is None:
                if any(self._evidence()):
                    return "unknown"
            elif self.conn.execute("SELECT 1 FROM operation WHERE operation_pk=?", (self.log[2],)).fetchone():
                return "unknown"
            return "verified_no_effect"
        if row == self.log + (1,) and self._evidence() == self.proof:
            return "committed"
        return "unknown"


@contextmanager
def _transaction(store, *, write=False, capture=False):
    session = _session(store)
    guard = session.guard
    guard.require_idle()
    if write:
        store.require_writable()
    else:
        store.require_open()
    conn = session.conn
    if conn.in_transaction:
        raise kg.refusal("NESTED_TRANSACTION")
    tx = _Transaction(session)
    with guard.section():
        try:
            try:
                conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            except sqlite3.OperationalError:
                raise PrimsError("STORE_LOCKED", "the store database is busy") from None
            if write:
                meta = conn.execute("SELECT s.store_instance_id,s.current_lineage_id,s.store_role,d.designation_state "
                                    "FROM store_meta s JOIN writer_designation d ON d.lineage_id=s.current_lineage_id"
                                    ).fetchone()
                if not meta or meta[:2] != (store.identity.store_instance_id, store.identity.lineage_id):
                    raise PrimsError("STORE_WRITER_IDENTITY_CHANGED", "the store identity changed while open")
                if meta[2:] != ("primary", "active"):
                    raise PrimsError("STORE_NOT_WRITABLE", "writer designation refuses writes", state=meta[3])
            yield tx
            if guard.denied:
                raise kg.refusal(guard.denied)
            if tx.commit:
                try:
                    conn.execute("COMMIT")
                    if conn.in_transaction:
                        raise sqlite3.OperationalError("commit incomplete")
                except BaseException:
                    try:
                        _rollback(conn)
                        outcome = tx.settle()
                    except Exception:
                        outcome = "unknown"
                    if outcome == "unknown":
                        session.isolated = True
                    if outcome != "committed":
                        raise _failure(capture, session.isolated) from None
        except sqlite3.IntegrityError as exc:
            raise _constraint_error(exc) from None
        except (sqlite3.ProgrammingError, sqlite3.InterfaceError, OverflowError):
            raise PrimsError("VAL_INVALID", "a request value has an unsupported type or range") from None
        except sqlite3.Error:
            raise _failure(capture, False) from None
        finally:
            if not session.isolated:
                try:
                    _rollback(conn)
                except Exception:
                    session.isolated = True
                    raise _failure(capture, True) from None


@contextmanager
def _read(store):
    with _transaction(store) as tx:
        yield tx.conn
