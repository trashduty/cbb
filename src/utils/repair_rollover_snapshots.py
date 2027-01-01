"""Remove provably premature closing snapshots caused by the old year parser.

The old parser assigned the current year to January games observed in late
December. These records are not true closing snapshots and must not be
relabeled as such. The previous versions remain recoverable in Git history.
"""
import csv
from datetime import datetime, timedelta
from pathlib import Path
import os
import tempfile

from game_time import ET, parse_game_time


def is_bad_snapshot(row):
    if row.get("data_source") != "game_snapshot":
        return False
    try:
        recorded = datetime.fromisoformat(row["snapshot_time"]).replace(tzinfo=ET)
        stored = datetime.strptime(row["game_date"], "%Y-%m-%d").date()
    except (ValueError, TypeError, KeyError):
        return False
    # Restrict cleanup to the unambiguous Dec-to-Jan rollover pattern.
    if recorded.month != 12 or stored.month != 1 or stored.year != recorded.year:
        return False
    actual = parse_game_time(row.get("game_time"), now=recorded)
    if actual is None:
        return False
    actual = actual.astimezone(ET)
    return (
        actual.date() == stored.replace(year=stored.year + 1)
        and timedelta(0) < actual - recorded <= timedelta(days=14)
    )


def repair(path):
    path = Path(path)
    if not path.exists():
        return 0
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames
        rows = list(reader)
    bad = [row for row in rows if is_bad_snapshot(row)]
    if not bad:
        print("Rollover snapshot audit: no invalid closing snapshots found.")
        return 0
    for row in bad:
        print(f"Removing premature closing snapshot: {row['game']} / {row['team']} "
              f"({row['game_date']}, captured {row['snapshot_time']})")
    with tempfile.NamedTemporaryFile(mode="w", newline="", encoding="utf-8", dir=path.parent,
                                     delete=False) as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(row for row in rows if not is_bad_snapshot(row))
        temporary = handle.name
    os.replace(temporary, path)
    print(f"Rollover snapshot audit: removed {len(bad)} invalid closing snapshots.")
    return len(bad)


if __name__ == "__main__":
    repair(Path(__file__).resolve().parents[2] / "game_snapshots.csv")
