"""Date handling for live CBB game rows; canonical timestamps are UTC."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
UTC = timezone.utc
TIMESTAMP_COLUMN = "Game Time UTC"


def parse_game_time(display_time, utc_time=None, *, now=None):
    """Return an aware UTC datetime, preferring the full Odds API timestamp.

    For older CSVs without a timestamp, infer the closest calendar occurrence
    in Eastern Time (including the adjacent years). Live odds are for nearby
    games, not historical archives. Unknown/invalid times return None.
    """
    if utc_time is not None:
        try:
            parsed = datetime.fromisoformat(str(utc_time).strip().replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                return parsed.astimezone(UTC)
        except (TypeError, ValueError):
            pass

    if not isinstance(display_time, str) or not display_time.strip():
        return None
    now = now or datetime.now(UTC)
    local_now = now.astimezone(ET)
    display = display_time.strip().removesuffix(" ET").strip()
    candidates = []
    for year in (local_now.year - 1, local_now.year, local_now.year + 1):
        try:
            wall = datetime.strptime(f"{year} {display}", "%Y %b %d %I:%M%p")
            candidates.append(wall.replace(tzinfo=ET).astimezone(UTC))
        except ValueError:
            continue
    return min(candidates, key=lambda date: abs(date - now), default=None)


def row_game_time(row, *, now=None):
    return parse_game_time(row.get("Game Time"), row.get(TIMESTAMP_COLUMN), now=now)
