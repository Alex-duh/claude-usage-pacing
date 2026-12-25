"""Run: python3 -m unittest discover tests"""
import json
import os
import random
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import agents  # noqa: E402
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


class Resume(Base):
    def test_timer_is_two_to_three_minutes_after_the_reset(self):
        r = self.given(95, 30, burn=0.1)
        t = time.localtime(NOW + 30 * 60 + 179)
        self.assertEqual(r["resume_cron"], f"{t.tm_min} {t.tm_hour} {t.tm_mday} {t.tm_mon} *")
        self.assertIn("Resume at", usage.text(r))
        self.assertNotIn("Resume at", usage.text(self.given(30, 180, burn=0.3)))

    def test_windows(self):
        rows = [{"t": 1, "r": 1000, "five_hour": 40}, {"t": 2, "r": 1001, "five_hour": 60}, {"t": 3, "r": 20000, "five_hour": 20},
                {"t": 4, "r": time.time() + 999, "five_hour": 5}]
        self.assertEqual(usage.windows(rows), [[1000, 60], [20000, 20]])
        self.assertIn("Average: 40%", usage.windows_text(rows))


class Hook(Base):
    def say(self, pct, left, burn, week=20, **event):
        self.given(pct, left, burn=burn, week=week)
        with mock.patch.object(usage.time, "time", lambda: NOW):
            out = usage.hook({"session_id": "s", **event})
        return out and out["hookSpecificOutput"]["additionalContext"]

    def test_speaks_before_an_agent_starts_only_when_usage_is_high(self):
        self.assertIsNone(self.say(30, 180, 0.3, hook_event_name="PreToolUse", tool_input={}))
        said = self.say(40, 200, 1.0, hook_event_name="PreToolUse", tool_input={})
        self.assertIn("EASE", said)
        self.assertIn("sets no model", said)
        self.assertNotIn("sets no model", self.say(40, 200, 1.0, hook_event_name="PreToolUse", tool_input={"model": "haiku"}))

    def test_repeats_nothing(self):
        turn = {"hook_event_name": "PostToolBatch"}
        self.assertIsNone(self.say(30, 180, 0.3, **turn))
        self.assertIn("EASE", self.say(40, 200, 1.0, **turn))
        self.assertIsNone(self.say(41, 199, 1.0, **turn))
        self.assertIn("STOP", self.say(95, 60, 1.0, **turn))

    def test_agents_only_hear_that_they_should_wrap_up(self):
        agent = {"hook_event_name": "PostToolBatch", "agent_id": "a"}
        self.assertIsNone(self.say(40, 200, 1.0, **agent))
        self.assertIn("LAND", self.say(93, 60, 0.1, **agent))


class Agents(Base):
    def setUp(self):
        super().setUp()
        self.old, agents.ROOT = agents.ROOT, self.tmp.name

    def tearDown(self):
        agents.ROOT = self.old
        super().tearDown()

    def transcript(self, path, model, calls, meta=None):
        path = os.path.join(self.tmp.name, "projects", "p", path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write("not json with \"usage\"\n")
            for i, (ago, out) in enumerate(calls):
                stamp = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(NOW - ago))
                for part in (1, out):  # one reply is written more than once; only the last line counts
                    f.write(json.dumps({"timestamp": stamp, "cwd": "/x/shop", "message": {
                        "id": f"{path}{i}", "model": model, "usage": {"output_tokens": part}}}) + "\n")
        os.utime(path, (NOW, NOW))
        if meta is not None:
            with open(path.replace(".jsonl", ".meta.json"), "w") as f:
                json.dump(meta, f)

    def test_shares_pause_and_finished_agents(self):
        self.transcript("s.jsonl", "claude-opus-5-6", [(60, 100)])                                             # 2000
        self.transcript("s/subagents/agent-1.jsonl", "claude-opus-5-6", [(60, 100), (30, 100), (3600, 9999)],  # 4000
                        {"description": "Big job"})
        self.transcript("s/subagents/agent-2.jsonl", "claude-sonnet-5-6", [(60, 200)],                         # 2000
                        {"description": "Done job", "finished": True})
        a = agents.advise({"burn_pct_per_min": 1.0, "minutes_to_reset": 100, "session_pct": 20}, 95, NOW)
        self.assertEqual([(u["name"], round(u["share"], 2)) for u in a["users"]][0], ("Big job", 0.5))
        self.assertIn("chat in shop", [u["name"] for u in a["users"]])
        self.assertEqual((a["pause"], a["projected_after_pause"]), (["Big job"], 70))
        self.assertIn("pause: Big job", agents.text(a))

    def test_room_for_more(self):
        self.transcript("s/subagents/agent-1.jsonl", "claude-sonnet-5-6", [(60, 100)], {"description": "Job"})
        a = agents.advise({"burn_pct_per_min": 0.1, "minutes_to_reset": 100, "session_pct": 45}, 95, NOW)
        self.assertEqual((a["room"], a["pause"]), ({"sonnet": 4}, []))

    def test_nothing_running(self):
        a = agents.advise({"burn_pct_per_min": 0.0, "minutes_to_reset": 100, "session_pct": 45}, 95, NOW)
        self.assertIn("No token use", agents.text(a))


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

    def test_skill_loads_without_data(self):
        with open(os.path.join(ROOT, "SKILL.md")) as f:  # an injected command that fails would stop the skill from loading
            injected = [line for line in f if line.startswith("!`")]
        self.assertTrue(injected and all(line.rstrip().endswith("|| true`") for line in injected))

    def test_folder_names_outside_the_windows_character_set(self):
        folder = os.path.join(self.tmp.name, "projects", "p")
        os.makedirs(folder)
        with open(os.path.join(folder, "s.jsonl"), "w", encoding="utf-8") as f:
            stamp = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - 60))
            f.write(json.dumps({"timestamp": stamp, "cwd": "/x/\u5e97", "message": {"id": "1", "model": "opus", "usage": {"output_tokens": 9}}}))
        env = {**os.environ, "CLAUDE_USAGE_DIR": self.tmp.name, "CLAUDE_CONFIG_DIR": self.tmp.name, "PYTHONIOENCODING": "cp1252"}
        now = time.time()
        status = {"cwd": "/x/\u5e97", "rate_limits": {"five_hour": {"used_percentage": 40, "resets_at": now + 9000},
                                                      "seven_day": {"used_percentage": 20, "resets_at": now + 400000}}}
        for script, given in (("capture.py", json.dumps(status, ensure_ascii=False)), ("usage.py", "")):
            p = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", script), "agents"], input=given.encode(), capture_output=True, env=env)
            self.assertEqual((p.returncode, p.stderr), (0, b""))
        self.assertIn("5-hour window: 40.0%", p.stdout.decode())
        self.assertIn("chat in \u5e97", p.stdout.decode())

    def test_swap_waits_for_windows_and_leaves_nothing_behind(self):
        a, b = os.path.join(self.tmp.name, "a"), os.path.join(self.tmp.name, "b")
        real, busy = os.replace, [PermissionError, PermissionError]
        for held, left in ((lambda *x: (_ for _ in ()).throw(busy.pop()) if busy else real(*x), "new"),
                           (mock.Mock(side_effect=PermissionError), "old")):
            for path, text in ((a, "new"), (b, "old")):
                with open(path, "w") as f:
                    f.write(text)
            with mock.patch.object(capture.os, "replace", held), mock.patch.object(capture.time, "sleep"):
                capture.swap(a, b)
            with open(b) as f:
                self.assertEqual((f.read(), os.path.exists(a)), (left, False))

    def test_many_sessions_at_once(self):
        env, now = {**os.environ, "CLAUDE_USAGE_DIR": self.tmp.name}, int(time.time())
        running = []
        for pct in random.sample(range(1, 41), 40):
            p = subprocess.Popen([sys.executable, os.path.join(ROOT, "scripts", "capture.py")], stdin=subprocess.PIPE, env=env)
            p.stdin.write(json.dumps({"rate_limits": {"five_hour": {"used_percentage": pct, "resets_at": now + 9000},
                                                     "seven_day": {"used_percentage": 20, "resets_at": now + 400000}}}).encode())
            running.append(p)
        for p in running:
            p.stdin.close()
        for p in running:
            p.wait()
        with open(os.path.join(self.tmp.name, "state.json")) as f:
            self.assertEqual(json.load(f)["five_hour"]["pct"], 40)
        with open(os.path.join(self.tmp.name, "history.jsonl")) as f:
            seen = [json.loads(line)["five_hour"] for line in f]
        self.assertEqual(seen, sorted(seen))
        self.assertEqual(sorted(os.listdir(self.tmp.name)), ["history.jsonl", "state.json"])

    def test_broken_history_line_and_abandoned_lock(self):
        now = time.time()
        with open(os.path.join(self.tmp.name, "history.jsonl"), "w") as f:
            f.write('\n{"t": 1, "r"\n')
        abandoned = os.path.join(self.tmp.name, "state.json.lock")
        os.mkdir(abandoned)
        os.utime(abandoned, (now - 60, now - 60))
        env = {**os.environ, "CLAUDE_USAGE_DIR": self.tmp.name}
        given = json.dumps({"rate_limits": {"five_hour": {"used_percentage": 40, "resets_at": now + 9000},
                                            "seven_day": {"used_percentage": 20, "resets_at": now + 400000}}})
        for script in ("capture.py", "usage.py"):
            p = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", script)], input=given, capture_output=True, text=True, env=env)
            self.assertEqual((p.returncode, p.stderr), (0, ""))
        self.assertIn("40.0% used", p.stdout)

    def test_missing_script_blocks_nothing(self):
        with open(os.path.join(ROOT, "SKILL.md")) as f:  # Python exits with 2 for a missing file, which Claude Code reads as "block"
            hooks = [line for line in f if "command: '" in line]
        self.assertTrue(len(hooks) == 2 and all(line.rstrip().endswith("|| true'") for line in hooks))

    def test_hook_never_fails(self):
        env = {**os.environ, "CLAUDE_USAGE_DIR": self.tmp.name}
        p = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "usage.py"), "hook"], input="{", capture_output=True, text=True, env=env)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))

    def test_bad_input_never_breaks_the_status_line(self):
        p = self.run_capture("not json", "--line")
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))


if __name__ == "__main__":
    unittest.main()
