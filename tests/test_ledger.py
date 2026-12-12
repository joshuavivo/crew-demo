import sqlite3

import pytest

from crew.ledger import Ledger


def test_update_and_delete_are_refused(tmp_path):
    led = Ledger(tmp_path / "l.db")
    led.append("r1", "note", payload={"a": 1})
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        led.db.execute("UPDATE events SET kind='x'")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        led.db.execute("DELETE FROM events")
    assert [e["kind"] for e in led.events()] == ["note"]


def test_a_second_connection_cannot_edit_rows_either(tmp_path):
    Ledger(tmp_path / "l.db").append("r1", "note")
    other = sqlite3.connect(str(tmp_path / "l.db"))
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        other.execute("UPDATE events SET run_id='forged'")


def test_spent_sums_by_run_and_by_day(tmp_path):
    led = Ledger(tmp_path / "l.db")
    led.now = "2031-03-10T08:00"
    led.append("r1", "model_call", tokens_in=10, tokens_out=5, cost_usd=0.01)
    led.now = "2031-03-11T08:00"
    led.append("r2", "model_call", tokens_in=1, tokens_out=1, cost_usd=0.02)
    assert led.spent(run_id="r1") == (0.01, 15)
    assert led.spent(day="2031-03-11") == (0.02, 2)
