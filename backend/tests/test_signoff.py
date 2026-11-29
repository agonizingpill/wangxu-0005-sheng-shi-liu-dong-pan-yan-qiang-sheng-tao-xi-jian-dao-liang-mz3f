"""Daily account sign-offs: arrival counts and stopped-intake status."""
from datetime import date

import pytest

from core.errors import DomainError
from domain import calendars
from domain.contracts import ArrivalCount, IntakeStatus
from tests.fakes import FakeConn

WORK_ON = date(2026, 11, 8)
STOP = {"id": 1, "starts_on": date(2026, 11, 1), "ends_on": date(2026, 11, 20)}


def day_row(**overrides):
    row = {
        "stop_id": 1, "work_on": WORK_ON, "is_open": True, "closure_note": None,
        "received_sleeves": None, "intake_stopped": None,
        "received_signed_at": None, "status_signed_at": None,
    }
    row.update(overrides)
    return row


def conn_for(row):
    conn = FakeConn()
    conn.when("FROM tour_stops", [STOP])
    conn.when("FROM wash_days WHERE stop_id=%s AND work_on=%s", [row] if row else [])
    conn.when("UPDATE wash_days", [row])
    return conn


def test_arrival_count_is_stamped_when_signed():
    conn = conn_for(day_row())
    calendars.count_arrivals(conn, 1, WORK_ON, ArrivalCount(received_sleeves=37))
    assert conn.ran("received_signed_at=now()")


def test_arrival_count_conflict_when_already_signed():
    conn = conn_for(day_row(received_sleeves=37))
    with pytest.raises(DomainError, match="already been recorded"):
        calendars.count_arrivals(conn, 1, WORK_ON, ArrivalCount(received_sleeves=38))


def test_intake_status_is_stamped_when_signed():
    conn = conn_for(day_row())
    calendars.sign_intake_status(conn, 1, WORK_ON, IntakeStatus(intake_stopped=True))
    assert conn.ran("status_signed_at=now()")


def test_intake_status_same_value_is_idempotent():
    conn = conn_for(day_row(intake_stopped=True))
    row = calendars.sign_intake_status(conn, 1, WORK_ON, IntakeStatus(intake_stopped=True))
    assert row["intake_stopped"] is True
    assert not conn.ran("UPDATE wash_days")


def test_intake_status_conflict_when_already_signed():
    conn = conn_for(day_row(intake_stopped=True))
    with pytest.raises(DomainError, match="already been signed"):
        calendars.sign_intake_status(conn, 1, WORK_ON, IntakeStatus(intake_stopped=False))


def test_closed_day_has_no_intake_status_to_sign():
    conn = conn_for(day_row(is_open=False, closure_note="转场"))
    with pytest.raises(DomainError, match="no intake status"):
        calendars.sign_intake_status(conn, 1, WORK_ON, IntakeStatus(intake_stopped=False))
