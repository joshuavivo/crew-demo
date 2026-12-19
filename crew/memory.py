"""Per-agent notes that persist between runs (SQLite). Rows are only ever added; the latest row for a key wins.
Like the ledger, the table has two triggers that abort UPDATE and DELETE, so the rule is enforced by the database
and not only by this class. They are created if missing, so an older memory file gains them when it is opened.

One rule is enforced in code: a note may not contain customer email text. The caller passes the
bodies it knows about, and a note that shares a run of 25 characters with any of them is refused.
"""
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY AUTOINCREMENT, agent TEXT, day TEXT, key TEXT, value TEXT);
CREATE TRIGGER IF NOT EXISTS notes_no_update BEFORE UPDATE ON notes
BEGIN SELECT RAISE(ABORT, 'memory is append-only: UPDATE refused, add a newer note with the same key instead'); END;
CREATE TRIGGER IF NOT EXISTS notes_no_delete BEFORE DELETE ON notes
BEGIN SELECT RAISE(ABORT, 'memory is append-only: DELETE refused, add a newer note with the same key instead'); END;
"""

WINDOW = 25
MAX_NOTE = 240


class MemoryRefused(Exception):
    pass


def _norm(s):
    return " ".join(s.lower().split())


class Memory:
    def __init__(self, path):
        self.db = sqlite3.connect(str(path))
        self.db.executescript(SCHEMA)

    def remember(self, agent, key, value, day, email_bodies=()):
        if len(value) > MAX_NOTE:
            raise MemoryRefused(f"note too long ({len(value)} > {MAX_NOTE}); notes are short facts, not copied text")
        v = _norm(value)
        for body in email_bodies:
            b = _norm(body)
            if any(b[i:i + WINDOW] in v for i in range(max(1, len(b) - WINDOW + 1))):
                raise MemoryRefused("note repeats customer email text; store the lesson, not the message")
        self.db.execute("INSERT INTO notes (agent, day, key, value) VALUES (?,?,?,?)", (agent, day, key, value))
        self.db.commit()

    def recall(self, agent):
        rows = self.db.execute("SELECT key, value FROM notes WHERE agent=? ORDER BY id", (agent,)).fetchall()
        return dict(rows)   # later rows overwrite earlier ones with the same key
