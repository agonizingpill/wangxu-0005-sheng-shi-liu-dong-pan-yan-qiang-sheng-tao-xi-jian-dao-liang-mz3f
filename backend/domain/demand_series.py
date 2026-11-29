"""Build a continuous calendar record and extract only fully signed operating days.

A daily account enters the sample once both the arrival count and the
stopped-intake status are signed (签齐). The snapshot freezes each day's
sign-off state at order time so late supplementary signatures cannot
rewrite an accepted estimate.
"""
from datetime import timedelta

from core.errors import DomainError

MIN_OPEN_DAYS = 12


def snapshot(conn, stop, target_on):
    if not stop["starts_on"] <= target_on <= stop["ends_on"]:
        raise DomainError(409, "Forecast target falls outside the tour stop")
    rows = conn.execute(
        "SELECT * FROM wash_days WHERE stop_id=%s AND work_on<=%s ORDER BY work_on",
        (stop["id"], target_on),
    ).fetchall()
    indexed = {row["work_on"]: row for row in rows}
    target = indexed.get(target_on)
    if target is None or not target["is_open"]:
        raise DomainError(409, "Forecast target must be a registered open laundry day")
    if target["received_sleeves"] is not None:
        raise DomainError(409, "Forecast target already has an observed intake count")
    data = []
    for offset in range((target_on - stop["starts_on"]).days):
        date = stop["starts_on"] + timedelta(days=offset)
        observed = indexed.get(date)
        if observed is None:
            raise DomainError(409, f"Wash calendar is missing {date.isoformat()}")
        if not observed["is_open"]:
            data.append({"date": date.isoformat(), "open": False, "sleeves": None,
                         "intake_stopped": None, "signed": False, "signed_at": None})
            continue
        count = observed["received_sleeves"]
        if count is None:
            raise DomainError(409, f"Open day {date.isoformat()} still needs its arrival count")
        signed = observed["intake_stopped"] is not None
        signed_at = None
        if signed:
            signed_at = max(observed["received_signed_at"], observed["status_signed_at"])
        data.append({
            "date": date.isoformat(),
            "open": True,
            "sleeves": count,
            "intake_stopped": observed["intake_stopped"],
            "signed": signed,
            "signed_at": signed_at.isoformat() if signed_at is not None else None,
        })
    if sum(row["open"] and row["signed"] for row in data) < MIN_OPEN_DAYS:
        raise DomainError(409, f"At least {MIN_OPEN_DAYS} signed open days are needed")
    return data
