"""Run: python3 -m unittest discover tests"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import capture  # noqa: E402
import usage  # noqa: E402

NOW = 1_800_000_000


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        usage.DIR = capture.DIR = d
        capture.STATE, capture.LOG = os.path.join(d, "state.json"), os.path.join(d, "history.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def given(self, pct, left_min, burn=None, week=20, minutes=10, config=None):
        """A window at pct with left_min to go, after burning `burn` %/min for the last `minutes`."""
        reset = NOW + left_min * 60
        state = {"five_hour": {"pct": pct, "resets_at": reset, "seen_at": NOW},
                 "seven_day": {"pct": week, "resets_at": NOW + 4 * 86400, "seen_at": NOW}}
        with open(capture.STATE, "w") as f:
            json.dump(state, f)
        with open(capture.LOG, "w") as f:
            if burn is not None:
                for m in range(minutes, -1, -1):
                    f.write(json.dumps({"t": NOW - m * 60, "r": reset, "five_hour": pct - burn * m, "seven_day": week}) + "\n")
        if config:
            with open(os.path.join(usage.DIR, "config.json"), "w") as f:
                json.dump(config, f)
        return usage.report(NOW)


class Advice(Base):
    def test_too_fast_means_ease(self):
        r = self.given(40, 200, burn=1.0)
        self.assertEqual(r["mode"], "EASE")
        self.assertEqual(r["burn_pct_per_min"], 1.0)
        self.assertEqual(r["projected_at_reset"], 240)

    def test_idle_late_in_the_window_means_push(self):
        self.assertEqual(self.given(40, 60, burn=0.1)["mode"], "PUSH")

    def test_on_plan_is_steady(self):
        self.assertEqual(self.given(30, 180, burn=0.3)["mode"], "STEADY")

    def test_land_then_stop(self):
        self.assertEqual(self.given(93, 30, burn=0.1)["mode"], "LAND")
        self.assertEqual(self.given(95, 30, burn=0.1)["mode"], "STOP")

    def test_weekly_limit_wins(self):
        self.assertEqual(self.given(10, 200, burn=0.1, week=96)["mode"], "STOP")

    def test_unknown_burn_changes_nothing(self):
        r = self.given(5, 280)
        self.assertEqual((r["mode"], r["burn_pct_per_min"]), ("STEADY", None))

    def test_a_spike_is_forgotten_after_six_minutes(self):
        self.given(30, 200)
        reset = NOW + 200 * 60
        with open(capture.LOG, "w") as f:
            for ago, pct in ((900, 5), (480, 30), (360, 30), (0, 30)):
                f.write(json.dumps({"t": NOW - ago, "r": reset, "five_hour": pct, "seven_day": 20}) + "\n")
        self.assertEqual(usage.report(NOW)["burn_pct_per_min"], 0)

    def test_expired_window_counts_as_empty(self):
        self.assertEqual(self.given(80, -5)["session_pct"], 0)

    def test_config_moves_the_stop_line(self):
        self.assertEqual(self.given(81, 30, burn=0.1, config={"stop_pct": 80})["mode"], "STOP")


class Capture(Base):
    def limits(self, pct, reset=NOW + 3600):
        capture.record({"five_hour": {"used_percentage": pct, "resets_at": reset}})
        with open(capture.STATE) as f:
            return json.load(f)["five_hour"]

    def test_older_number_from_another_session_is_ignored(self):
        self.limits(50)
        self.assertEqual(self.limits(45)["pct"], 50)

    def test_new_window_replaces_the_old_one(self):
        self.limits(90)
        self.assertEqual(self.limits(2, NOW + 3600 + 5 * 3600)["pct"], 2)
        self.assertEqual(self.limits(90)["pct"], 2)  # an idle session still showing the old window

    def test_no_limits_writes_nothing(self):
        capture.record({})
        self.assertFalse(os.path.exists(capture.STATE))


class Script(Base):
    def run_capture(self, text, *args):
        env = {**os.environ, "CLAUDE_USAGE_DIR": self.tmp.name}
        return subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "capture.py"), *args],
                              input=text, capture_output=True, text=True, env=env)

    def test_status_line(self):
        now = int(time.time())
        p = self.run_capture(json.dumps({"rate_limits": {
            "five_hour": {"used_percentage": 23.5, "resets_at": now + 7200},
            "seven_day": {"used_percentage": 41.2, "resets_at": now + 90000}}}), "--line")
        self.assertIn("5h 23.5%", p.stdout)
        self.assertIn("week 41.2%", p.stdout)

    def test_bad_input_never_breaks_the_status_line(self):
        p = self.run_capture("not json", "--line")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))


if __name__ == "__main__":
    unittest.main()
