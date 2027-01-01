"""Regression coverage for the Dec 31 / Jan 1 live CBB pipeline."""
import csv
from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/utils"))
from game_time import parse_game_time, row_game_time
from repair_rollover_snapshots import repair, is_bad_snapshot

UTC = timezone.utc
BEFORE = datetime(2027, 1, 1, 3, 31, tzinfo=UTC)  # Dec 31, 10:31 PM Eastern
AFTER = datetime(2027, 1, 1, 5, 31, tzinfo=UTC)   # Jan 1, 12:31 AM Eastern
JAN = datetime(2027, 1, 1, 19, tzinfo=UTC)
DEC = datetime(2027, 1, 1, 1, tzinfo=UTC)


class GameTimeTests(unittest.TestCase):
    def test_legacy_rollover_in_both_directions(self):
        for now in (BEFORE, AFTER):
            self.assertEqual(parse_game_time("Jan 01 02:00PM ET", now=now), JAN)
            self.assertEqual(parse_game_time("Dec 31 08:00PM ET", now=now), DEC)
            self.assertGreater(JAN, now)
            self.assertLess(DEC, now - timedelta(minutes=15))

    def test_canonical_timestamp_takes_precedence(self):
        self.assertEqual(row_game_time({"Game Time": "Jan 01 02:00PM ET", "Game Time UTC": "2027-01-02T00:00:30Z"}, now=BEFORE),
                         datetime(2027, 1, 2, 0, 0, 30, tzinfo=UTC))
        self.assertIsNone(parse_game_time("not a time", now=BEFORE))
        self.assertEqual(parse_game_time("Mar 15 06:00PM ET", now=datetime(2027, 3, 14, tzinfo=UTC)),
                         datetime(2027, 3, 15, 22, tzinfo=UTC))

    def test_repair_only_premature_rollover_rows(self):
        bad = dict(game="A vs. B", team="A", game_time="Jan 01 02:00PM ET", game_date="2026-01-01",
                   snapshot_time="2026-12-31 21:34:03", data_source="game_snapshot")
        valid = {**bad, "game_date": "2027-01-01", "snapshot_time": "2027-01-01 14:20:00"}
        old = {**bad, "snapshot_time": "2026-01-01 14:20:00"}
        self.assertTrue(is_bad_snapshot(bad))
        self.assertFalse(is_bad_snapshot(valid))
        self.assertFalse(is_bad_snapshot(old))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "snapshots.csv"
            with path.open("w", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(bad))
                writer.writeheader()
                writer.writerows([old, bad, valid])
            self.assertEqual(repair(path), 1)
            with path.open(newline="") as handle:
                self.assertEqual(list(csv.DictReader(handle)), [old, valid])
            self.assertEqual(repair(path), 0)

    def test_real_filter_scripts_keep_january_and_remove_december(self):
        fixture = {"Team": "A", "Spread Cover Probability": .56, "Edge For Covering Spread": .03,
                   "spread_kenpom": -3, "spread_evanmiya": -3, "spread_barttorvik": -3,
                   "Current Moneyline": -110, "win_prob_kenpom": .6, "win_prob_evanmiya": .6,
                   "win_prob_barttorvik": .6, "projected_total_kenpom": 150,
                   "projected_total_evanmiya": 150, "projected_total_barttorvik": 150,
                   "market_spread": -3, "total_category": 2, "spread_category": 1}
        rows = [
            {**fixture, "Game": "A vs. Old", "Game Time": "Dec 31 08:00PM ET", "Game Time UTC": "2027-01-01T01:00:00Z"},
            {**fixture, "Game": "A vs. New", "Game Time": "Jan 01 02:00PM ET", "Game Time UTC": "2027-01-01T19:00:00Z"},
        ]
        for now in (BEFORE, AFTER):
            with self.subTest(now=now), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                scripts = root / "src/utils"
                scripts.mkdir(parents=True)
                for name in ("game_time.py", "filter_started_games.py", "generate_combo_edges.py"):
                    shutil.copy(ROOT / "src/utils" / name, scripts)
                for filename in ("CBB_Output.csv", "MM_Output_Final.csv", "MM_Output_Final_Close.csv"):
                    pd.DataFrame(rows).to_csv(root / filename, index=False)
                # Run the production scripts with a fixed wall clock, without invoking any API.
                def run(name):
                    code = f"""
import pandas, pytz, datetime, runpy, sys
from unittest.mock import patch
original = datetime.datetime
fixed = original.fromisoformat({now.isoformat()!r})
class Clock(original):
    @classmethod
    def now(cls, tz=None):
        return fixed.astimezone(tz) if tz else fixed.replace(tzinfo=None)
sys.path.insert(0, {str(scripts)!r})
with patch('datetime.datetime', Clock):
    runpy.run_path({str(scripts / name)!r}, run_name='__main__')
"""
                    result = subprocess.run([sys.executable, "-c", code], text=True, capture_output=True)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

                run("filter_started_games.py")
                for filename in ("CBB_Output.csv", "MM_Output_Final.csv", "MM_Output_Final_Close.csv"):
                    frame = pd.read_csv(root / filename)
                    self.assertEqual(frame["Game"].tolist(), ["A vs. New"])
                    self.assertEqual(frame["Game Time UTC"].tolist(), ["2027-01-01T19:00:00Z"])
                self.assertEqual(pd.read_csv(root / "game_snapshots.csv")["game_date"].tolist(), ["2026-12-31"])
                # Run the combo generator on the original unfiltered inputs to
                # verify its independent started-game filter as well.
                pd.DataFrame(rows).to_csv(root / "CBB_Output.csv", index=False)
                run("generate_combo_edges.py")
                self.assertEqual(pd.read_csv(root / "Combo_Output.csv")["Game"].tolist(), ["A vs. New"])
                self.assertEqual(pd.read_csv(root / "Combo_Output.csv")["Game Time UTC"].tolist(), ["2027-01-01T19:00:00Z"])

    def test_odds_ingestion_preserves_utc_and_order(self):
        spec = importlib.util.spec_from_file_location("odds", ROOT / "src/scrapers/oddsAPI.py")
        odds = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(odds)
        def game(utc, home):
            return {"commence_time": utc, "home_team": home, "away_team": "B", "id": home,
                    "bookmakers": [{"title": "DraftKings", "key": "draftkings", "markets": [
                        {"key": "h2h", "outcomes": [{"name": home, "price": -120}, {"name": "B", "price": 110}]},
                        {"key": "spreads", "outcomes": [{"name": home, "price": -110, "point": -2}, {"name": "B", "price": -110, "point": 2}]},
                        {"key": "totals", "outcomes": [{"name": "Over", "price": -110, "point": 150}, {"name": "Under", "price": -110, "point": 150}]}]}]}
        with patch.object(odds, "get_odds_data", return_value=[game("2027-01-01T19:00:00Z", "New"), game("2027-01-01T01:00:00Z", "Old")]), patch.object(odds, "save_sportsbook_quotes"):
            frame = odds.get_combined_odds()
        self.assertEqual(frame["Game Time UTC"].tolist(), ["2027-01-01T01:00:00Z"] * 2 + ["2027-01-01T19:00:00Z"] * 2)
        self.assertEqual(frame["Game Time"].tolist(), ["Dec 31 08:00PM ET"] * 2 + ["Jan 01 02:00PM ET"] * 2)

    def test_snapshot_grading_matches_eastern_date_not_prior_year(self):
        spec = importlib.util.spec_from_file_location("grade", ROOT / "src/scrapers/grade_bets.py")
        grade = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(grade)
        rows = pd.DataFrame([{"Home Team": "A", "Away Team": "B", "game_date": "2026-01-01"},
                             {"Home Team": "A", "Away Team": "B", "game_date": "2026-12-31"}])
        score = {"home_team": "A", "away_team": "B", "commence_time": "2027-01-01T01:00:00Z"}
        matches, _, _ = grade.match_games([score], rows)
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["prediction_data"]["game_date"], "2026-12-31")


if __name__ == "__main__":
    unittest.main()
