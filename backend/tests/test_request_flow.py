"""Re-ordering a target day and the quota gate on incomplete reserves."""
from datetime import date, datetime, timedelta, timezone

import pytest

from core.errors import DomainError
from domain import bookings, forecasts
from tests.fakes import FakeConn
from tests.test_snapshot import STOP, calendar_rows

SIGN = timezone(timedelta(hours=8))
TARGET = date(2026, 11, 18)


def estimate_row(result, status="succeeded", estimate_id=7):
    return {
        "id": estimate_id, "stop_id": 1, "target_on": TARGET, "job_id": 50,
        "history": [], "result": result, "job_status": status, "error": None,
    }


def conn_for(existing, planned=False):
    conn = FakeConn()
    conn.when("FROM tour_stops", [STOP])
    conn.when("WHERE e.stop_id=%s AND e.target_on=%s", [existing] if existing else [])
    conn.when("FROM quota_plans", [{"?column?": 1}] if planned else [])
    conn.when("FROM wash_days", calendar_rows())
    conn.when("INSERT INTO jobs", [{"id": 51, "kind": "forecast_wash_arrivals", "status": "queued"}])
    conn.when("INSERT INTO wash_estimates", [])
    conn.when("WHERE e.job_id=%s", [dict(estimate_row(None, status="queued", estimate_id=8), job_id=51)])
    return conn


def test_first_request_enqueues_a_job():
    conn = conn_for(None)
    result = forecasts.request_forecast(conn, 1, TARGET)
    assert conn.ran("INSERT INTO wash_estimates")
    assert result["job_status"] == "queued"


def test_complete_estimate_is_returned_without_reordering():
    existing = estimate_row({"reserve_ready": True, "recommended_sleeves": 48})
    conn = conn_for(existing)
    result = forecasts.request_forecast(conn, 1, TARGET)
    assert result["id"] == existing["id"]
    assert not conn.ran("INSERT INTO wash_estimates")


def test_queued_estimate_is_not_duplicated():
    existing = estimate_row(None, status="queued")
    conn = conn_for(existing)
    result = forecasts.request_forecast(conn, 1, TARGET)
    assert result["id"] == existing["id"]
    assert not conn.ran("INSERT INTO wash_estimates")


def test_incomplete_reserve_lets_the_target_day_take_a_new_order():
    existing = estimate_row({"reserve_ready": False, "reserve_sleeves": None})
    conn = conn_for(existing)
    result = forecasts.request_forecast(conn, 1, TARGET)
    assert conn.ran("INSERT INTO wash_estimates")
    assert conn.ran("result=NULL")
    assert result["job_id"] == 51


def test_failed_estimate_is_retried():
    existing = estimate_row(None, status="failed")
    conn = conn_for(existing)
    forecasts.request_forecast(conn, 1, TARGET)
    assert conn.ran("INSERT INTO wash_estimates")


def test_legacy_result_without_reserve_flag_may_be_reordered():
    existing = estimate_row({"recommended_sleeves": 50})
    conn = conn_for(existing)
    forecasts.request_forecast(conn, 1, TARGET)
    assert conn.ran("INSERT INTO wash_estimates")


def test_estimate_with_a_quota_plan_is_never_rewritten():
    existing = estimate_row({"recommended_sleeves": 50})
    conn = conn_for(existing, planned=True)
    result = forecasts.request_forecast(conn, 1, TARGET)
    assert result["id"] == existing["id"]
    assert not conn.ran("INSERT INTO wash_estimates")


def plan_conn(result, status="succeeded"):
    conn = FakeConn()
    conn.when("WHERE e.id=%s", [estimate_row(result, status=status)])
    conn.when("FROM tour_stops", [STOP])
    conn.when("FROM wash_days WHERE stop_id=%s AND work_on=%s",
              [{"received_sleeves": None}])
    return conn


def test_quota_plan_refuses_an_incomplete_reserve():
    conn = plan_conn({"reserve_ready": False, "reserve_sleeves": None})
    with pytest.raises(DomainError, match="Reserve backtests are incomplete"):
        bookings.open_plan(conn, 7, user_id=1)


def test_quota_plan_waits_for_a_pending_estimate():
    conn = plan_conn(None, status="queued")
    with pytest.raises(DomainError, match="Wait for the workload estimate"):
        bookings.open_plan(conn, 7, user_id=1)


def test_sources_report_estimate_and_reserve_days():
    history = [
        {"date": "2026-11-01", "open": True, "sleeves": 30, "intake_stopped": False,
         "signed": True, "signed_at": "2026-11-01T20:00:00+08:00"},
        {"date": "2026-11-02", "open": True, "sleeves": 31, "intake_stopped": None,
         "signed": False, "signed_at": None},
        {"date": "2026-11-03", "open": False, "sleeves": None, "intake_stopped": None,
         "signed": False, "signed_at": None},
    ]
    result = {
        "reserve_ready": True,
        "backtests": [
            {"date": "2026-11-01", "status": "computed", "source_dates": ["2026-11-01"]},
        ],
    }
    row = estimate_row(result)
    row["history"] = history
    conn = FakeConn().when("WHERE e.id=%s", [row])
    report = forecasts.sources(conn, 7)
    assert [day["date"] for day in report["estimate_days"]] == ["2026-11-01"]
    assert report["excluded_unsigned_days"] == ["2026-11-02"]
    assert report["reserve_backtests"] == [
        {"date": "2026-11-01", "status": "computed", "source_dates": ["2026-11-01"]},
    ]
    assert report["reserve_ready"] is True
