"""Stopped-intake lower bounds and as-of reserve backtests."""
from domain.holt import _one_step, workload


def obs(sleeves, censored=False):
    return {"date": "2026-11-01", "sleeves": sleeves, "censored": censored}


def signed_day(day, sleeves, stopped=False, signed_at=None):
    return {
        "date": f"2026-11-{day:02d}",
        "open": True,
        "sleeves": sleeves,
        "intake_stopped": stopped,
        "signed": True,
        "signed_at": signed_at or f"2026-11-{day:02d}T20:00:00+08:00",
    }


def closed_day(day):
    return {"date": f"2026-11-{day:02d}", "open": False, "sleeves": None,
            "intake_stopped": None, "signed": False, "signed_at": None}


def test_censored_day_raises_the_fit_to_its_lower_bound():
    series = [obs(10), obs(12), obs(100, censored=True)]
    prediction = _one_step(series, 1.0, 0.5, 0.75)
    assert prediction > 100


def test_censored_day_keeps_the_higher_model_forecast():
    series = [obs(10), obs(12), obs(5, censored=True)]
    prediction = _one_step(series, 1.0, 0.5, 0.75)
    assert 14 < prediction < 20


def test_exact_day_uses_the_precise_count():
    series = [obs(10), obs(12), obs(5)]
    prediction = _one_step(series, 1.0, 0.5, 0.75)
    assert prediction < 14


def cixi_history():
    counts = {1: 0, 2: 24, 3: 29, 5: 28, 6: 35, 7: 32, 9: 39, 10: 34, 12: 38,
              13: 43, 14: 38, 16: 40, 17: 45}
    stopped = {8, 10, 17}
    history = []
    for day in range(1, 18):
        if day in (4, 15):
            history.append(closed_day(day))
        elif day in (8, 11):
            sleeves = 37 if day == 8 else 35
            history.append(signed_day(day, sleeves, stopped=day in stopped,
                                      signed_at="2026-11-17T15:30:00+08:00"))
        else:
            history.append(signed_day(day, counts[day], stopped=day in stopped))
    return history


def test_reserve_backtests_use_only_accounts_signed_before_midnight():
    result = workload(cixi_history())
    assert result["reserve_ready"] is True
    assert [row["date"] for row in result["backtests"]] == [
        "2026-11-13", "2026-11-14", "2026-11-16",
    ]
    for row in result["backtests"]:
        assert "2026-11-08" not in row["source_dates"]
        assert "2026-11-11" not in row["source_dates"]
    assert result["backtests"][0]["source_dates"] == [
        "2026-11-01", "2026-11-02", "2026-11-03", "2026-11-05", "2026-11-06",
        "2026-11-07", "2026-11-09", "2026-11-10", "2026-11-12",
    ]
    assert result["reserve_sleeves"] == 4
    assert result["recommended_sleeves"] == 48
    assert result["predicted_sleeves"] == 43.55


def test_stopped_days_enter_the_fit_as_lower_bounds():
    result = workload(cixi_history())
    assert result["fit_open_days"] == 15
    assert result["fit_stopped_days"] == 3


def test_incomplete_backtests_still_report_the_estimate_without_reserve():
    history = cixi_history()
    for row in history:
        if row["date"] in {"2026-11-01", "2026-11-02", "2026-11-03", "2026-11-05",
                           "2026-11-06", "2026-11-07", "2026-11-09"}:
            row["signed_at"] = "2026-11-13T08:00:00+08:00"
    result = workload(history)
    nov13 = next(row for row in result["backtests"] if row["date"] == "2026-11-13")
    assert nov13["status"] == "insufficient_signed_history"
    assert result["reserve_ready"] is False
    assert result["reserve_sleeves"] is None
    assert result["recommended_sleeves"] is None
    assert result["predicted_sleeves"] > 0


def test_fewer_than_three_normal_days_blocks_the_reserve():
    history = cixi_history()
    normal_seen = 0
    for row in history:
        if row["open"] and not row["intake_stopped"]:
            normal_seen += 1
            if normal_seen > 2:
                row["intake_stopped"] = True
    result = workload(history)
    assert len(result["backtests"]) == 2
    assert result["reserve_ready"] is False
    assert result["reserve_sleeves"] is None
