"""Snapshot rules: only fully signed daily accounts enter the sample."""
from datetime import date, datetime, timedelta, timezone

import pytest

from core.errors import DomainError
from domain.demand_series import snapshot
from tests.fakes import FakeConn

STOP = {"id": 1, "starts_on": date(2026, 11, 1), "ends_on": date(2026, 11, 20)}
SIGN = timezone(timedelta(hours=8))


def wash_row(day, *, open_=True, count=None, stopped=None, signed_at=None):
    moment = datetime(2026, 11, day, 20, 0, tzinfo=SIGN) if signed_at is None else signed_at
    return {
        "stop_id": 1,
        "work_on": date(2026, 11, day),
        "is_open": open_,
        "closure_note": None if open_ else "转场",
        "received_sleeves": count,
        "intake_stopped": stopped,
        "received_signed_at": moment if count is not None else None,
        "status_signed_at": moment if stopped is not None else None,
    }


def calendar_rows(signed_days=range(1, 18), missing_count=()):
    rows = []
    for day in range(1, 19):
        if day == 4:
            rows.append(wash_row(day, open_=False))
        elif day == 18 or day in missing_count:
            rows.append(wash_row(day))
        elif day in signed_days:
            rows.append(wash_row(day, count=30, stopped=False))
        else:
            rows.append(wash_row(day, count=30))
    return rows


def conn_for(rows, target=date(2026, 11, 18)):
    return FakeConn().when("FROM wash_days", [dict(row) for row in rows])


def test_signed_days_carry_their_signoff_moment():
    conn = conn_for(calendar_rows())
    data = snapshot(conn, STOP, date(2026, 11, 18))
    first = next(row for row in data if row["date"] == "2026-11-01")
    assert first["signed"] is True
    assert first["signed_at"] == "2026-11-01T20:00:00+08:00"
    assert first["intake_stopped"] is False


def test_signoff_time_is_the_later_of_the_two_signatures():
    rows = calendar_rows()
    for row in rows:
        if row["work_on"] == date(2026, 11, 2):
            row["status_signed_at"] = datetime(2026, 11, 3, 9, 30, tzinfo=SIGN)
    data = snapshot(conn_for(rows), STOP, date(2026, 11, 18))
    second = next(row for row in data if row["date"] == "2026-11-02")
    assert second["signed_at"] == "2026-11-03T09:30:00+08:00"


def test_open_day_without_signed_intake_status_stays_out_of_the_sample():
    rows = calendar_rows(signed_days=range(1, 15))
    data = snapshot(conn_for(rows), STOP, date(2026, 11, 18))
    day15 = next(row for row in data if row["date"] == "2026-11-15")
    assert day15["signed"] is False
    assert day15["signed_at"] is None
    assert sum(row["open"] and row["signed"] for row in data) == 13


def test_open_day_missing_its_count_rejects_the_snapshot():
    rows = calendar_rows(missing_count=(15,))
    conn = conn_for(rows)
    with pytest.raises(DomainError, match="still needs its arrival count"):
        snapshot(conn, STOP, date(2026, 11, 18))


def test_too_few_signed_open_days_rejects_the_snapshot():
    rows = calendar_rows(signed_days=range(1, 12))
    conn = conn_for(rows)
    with pytest.raises(DomainError, match="signed open days"):
        snapshot(conn, STOP, date(2026, 11, 18))


def test_target_with_an_observed_count_is_rejected():
    rows = calendar_rows()
    for row in rows:
        if row["work_on"] == date(2026, 11, 18):
            row.update(received_sleeves=41, intake_stopped=False,
                       received_signed_at=datetime(2026, 11, 18, 20, tzinfo=SIGN),
                       status_signed_at=datetime(2026, 11, 18, 20, tzinfo=SIGN))
    conn = FakeConn().when("FROM wash_days", rows)
    with pytest.raises(DomainError, match="already has an observed intake count"):
        snapshot(conn, STOP, date(2026, 11, 18))


def test_closed_days_are_recorded_but_never_signed():
    data = snapshot(conn_for(calendar_rows()), STOP, date(2026, 11, 18))
    closed = next(row for row in data if row["date"] == "2026-11-04")
    assert closed["open"] is False
    assert closed["signed"] is False
