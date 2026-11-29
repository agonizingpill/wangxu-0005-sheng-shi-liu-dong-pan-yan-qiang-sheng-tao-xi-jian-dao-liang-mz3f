"""Damped level-trend forecast over signed days.

Stopped-intake days (洗间停收) only certify a lower bound: the fit never
lowers its belief below the observed count, but keeps its own prediction
when higher. Normal days contribute exact counts.

The reserve backfills one forecast for each of the three most recent
normal wash days, using only past daily accounts signed before that
day's midnight (UTC). If any of the three errors cannot be computed the
estimate is still reported, but no reserve is produced and no quota plan
may open for it.
"""
from datetime import date, datetime, time, timezone
from itertools import product
from math import ceil
from statistics import mean

BACKTEST_DAYS = 3
MIN_BACKTEST_HISTORY = 7
GRID = tuple(product((0.25, 0.55, 0.8), (0.15, 0.35), (0.75, 0.9, 0.97)))


def _received(observed, forecast):
    if observed["censored"]:
        return max(observed["sleeves"], forecast)
    return observed["sleeves"]


def _one_step(series, alpha, beta, damping):
    level = series[1]["sleeves"]
    trend = series[1]["sleeves"] - series[0]["sleeves"]
    for observed in series[2:]:
        forecast = level + damping * trend
        received = _received(observed, forecast)
        previous_level = level
        level = alpha * received + (1 - alpha) * (level + damping * trend)
        trend = beta * (level - previous_level) + (1 - beta) * damping * trend
    return max(0.0, level + damping * trend)


def _tune(series):
    positions = range(6, len(series))

    def tuning_error(params):
        errors = []
        for i in positions:
            prediction = _one_step(series[:i], *params)
            errors.append(abs(_received(series[i], prediction) - prediction))
        return mean(errors)

    selected = min(GRID, key=tuning_error)
    return selected, tuning_error(selected)


def _midnight(day):
    return datetime.combine(date.fromisoformat(day), time.min, tzinfo=timezone.utc)


def _backfill(target, signed_days):
    cutoff = _midnight(target["date"])
    subset = [
        row for row in signed_days
        if row["date"] < target["date"] and datetime.fromisoformat(row["signed_at"]) < cutoff
    ]
    if len(subset) < MIN_BACKTEST_HISTORY:
        return {
            "date": target["date"], "status": "insufficient_signed_history",
            "signed_accounts": len(subset), "required_accounts": MIN_BACKTEST_HISTORY,
            "source_dates": [row["date"] for row in subset],
        }
    (alpha, beta, damping), _ = _tune(subset)
    forecast = _one_step(subset, alpha, beta, damping)
    return {
        "date": target["date"], "status": "computed",
        "actual": target["sleeves"], "forecast": round(forecast, 2),
        "residual": round(target["sleeves"] - forecast, 2),
        "alpha": alpha, "beta": beta, "damping": damping,
        "source_dates": [row["date"] for row in subset],
    }


def workload(history):
    signed_days = [
        {"date": row["date"], "sleeves": row["sleeves"], "censored": bool(row["intake_stopped"]),
         "signed_at": row["signed_at"]}
        for row in history if row["open"] and row["signed"]
    ]
    series = [{key: row[key] for key in ("date", "sleeves", "censored")} for row in signed_days]
    (alpha, beta, damping), tuning_mae = _tune(series)
    prediction = _one_step(series, alpha, beta, damping)

    normal_days = [row for row in signed_days if not row["censored"]]
    backtests = [_backfill(target, signed_days) for target in normal_days[-BACKTEST_DAYS:]]
    computed = [row for row in backtests if row["status"] == "computed"]
    reserve_ready = len(computed) == BACKTEST_DAYS
    reserve = ceil(max(0.0, *(row["residual"] for row in computed))) if reserve_ready else None
    return {
        "algorithm": "Holt damped trend with stopped-intake lower bounds",
        "alpha": alpha, "beta": beta, "damping": damping,
        "fit_open_days": len(series),
        "fit_stopped_days": sum(row["censored"] for row in series),
        "excluded_unsigned_days": [row["date"] for row in history if row["open"] and not row["signed"]],
        "history_closed_days": sum(not row["open"] for row in history),
        "rolling_tuning_mae": round(tuning_mae, 2),
        "backtests": backtests,
        "backtest_mae": round(mean(abs(row["residual"]) for row in computed), 2) if computed else None,
        "reserve_ready": reserve_ready,
        "predicted_sleeves": round(prediction, 2),
        "reserve_sleeves": reserve,
        "recommended_sleeves": ceil(prediction) + reserve if reserve_ready else None,
    }
