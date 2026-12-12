"""Append-only activity log in SQLite.

Rows are never updated or deleted: two triggers abort UPDATE and DELETE. Everything that
happens in a run (model calls, tool calls, approvals, retries, costs) is one row here, so a
run can be read back later with `python -m crew log`.
"""
import json
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    run_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    agent TEXT NOT NULL DEFAULT '',
    payload TEXT NOT NULL DEFAULT '{}',
    tokens_in INTEGER NOT NULL DEFAULT 0,
    tokens_out INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0
);
CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events
BEGIN SELECT RAISE(ABORT, 'ledger is append-only: UPDATE refused'); END;
CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events
BEGIN SELECT RAISE(ABORT, 'ledger is append-only: DELETE refused'); END;
"""


class Ledger:
    def __init__(self, path, listener=None):
        self.db = sqlite3.connect(str(path))
        self.db.executescript(SCHEMA)
        self.now = "1970-01-01T00:00"   # the demo clock, set by whoever drives time
        self.listener = listener        # called with each row as it is appended (the transcript)

    def append(self, run_id, kind, agent="", payload=None, tokens_in=0, tokens_out=0, cost_usd=0.0):
        payload = payload or {}
        cur = self.db.execute(
            "INSERT INTO events (ts, run_id, kind, agent, payload, tokens_in, tokens_out, cost_usd) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (self.now, run_id, kind, agent, json.dumps(payload, sort_keys=True), tokens_in, tokens_out, cost_usd))
        self.db.commit()
        row = self.row(cur.lastrowid)
        if self.listener:
            self.listener(row)
        return row

    def row(self, event_id):
        r = self.db.execute("SELECT id, ts, run_id, kind, agent, payload, tokens_in, tokens_out, cost_usd "
                            "FROM events WHERE id=?", (event_id,)).fetchone()
        return self._dict(r)

    @staticmethod
    def _dict(r):
        return {"id": r[0], "ts": r[1], "run_id": r[2], "kind": r[3], "agent": r[4],
                "payload": json.loads(r[5]), "tokens_in": r[6], "tokens_out": r[7], "cost_usd": r[8]}

    def events(self, run_id=None, kind=None):
        q, args = "SELECT id FROM events WHERE 1=1", []
        if run_id:
            q += " AND run_id=?"; args.append(run_id)
        if kind:
            q += " AND kind=?"; args.append(kind)
        return [self.row(i) for (i,) in self.db.execute(q + " ORDER BY id", args).fetchall()]

    def spent(self, run_id=None, day=None):
        """Estimated dollars and tokens so far, for one run or for one calendar day (YYYY-MM-DD)."""
        q, args = "SELECT COALESCE(SUM(cost_usd),0), COALESCE(SUM(tokens_in+tokens_out),0) FROM events WHERE 1=1", []
        if run_id:
            q += " AND run_id=?"; args.append(run_id)
        if day:
            q += " AND substr(ts,1,10)=?"; args.append(day)
        usd, tokens = self.db.execute(q, args).fetchone()
        return usd, tokens

    def close(self):
        self.db.close()


def format_row(e):
    """One readable line per event, used by `crew log`."""
    p = ", ".join(f"{k}={v}" for k, v in e["payload"].items())
    cost = f" ${e['cost_usd']:.4f}" if e["cost_usd"] else ""
    return f"#{e['id']:<4} {e['ts']}  {e['run_id']:<28} {e['kind']:<18} {e['agent']:<13} {p}{cost}"
