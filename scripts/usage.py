#!/usr/bin/env python3
"""Claude plan usage: how much is left, how fast it is burning, and what to do about it.

  usage.py            one-screen report
  usage.py --json     the same as JSON
  usage.py watch      print a line only when the advice changes or a threshold is crossed (for Claude Code's Monitor tool)

Data: ~/.claude/usage/state.json and history.jsonl, written by capture.py from Claude Code's status line.
"""
import json
import os
import sys
import time

DIR = os.path.expanduser(os.environ.get("CLAUDE_USAGE_DIR", "~/.claude/usage"))
DEFAULTS = {
    "stop_pct": 95,      # use the window up to here; the rest is for commits and handoffs
    "steady_hours": 3,   # first hours of a window: steady work
    "steady_pct": 45,    # where the plan expects to be when the push starts
}


def settings():
    """DEFAULTS, overridden by config.json in the data folder if there is one."""
    try:
        with open(os.path.join(DIR, "config.json")) as f:
            mine = json.load(f)
    except OSError:
        mine = {}
    return {k: float(mine.get(k, v)) for k, v in DEFAULTS.items()}


def load():
    with open(os.path.join(DIR, "state.json")) as f:
        s = json.load(f)
    rows = []
    try:
        with open(os.path.join(DIR, "history.jsonl")) as f:
            rows = [json.loads(x) for x in f.readlines()[-3000:]]
    except OSError:
        pass
    return s, rows


def planned(elapsed_h, c):
    """Where usage should be: steady at first, then a push that reaches stop_pct at the reset."""
    if elapsed_h <= c["steady_hours"]:
        return c["steady_pct"] * elapsed_h / c["steady_hours"]
    push = min(1, (elapsed_h - c["steady_hours"]) / (5 - c["steady_hours"]))
    return c["steady_pct"] + (c["stop_pct"] - c["steady_pct"]) * push


def report(now=None):
    now = now or time.time()
    s, rows = load()
    c = settings()
    stop = c["stop_pct"]
    five, week = s.get("five_hour", {}), s.get("seven_day", {})
    fresh = five.get("resets_at", 0) > now
    pct = five.get("pct", 0.0) if fresh else 0.0
    left_min = max(0, (five.get("resets_at", now) - now) / 60) if fresh else 300.0
    age_min = (now - five.get("seen_at", now)) / 60

    same = [r for r in rows if fresh and abs(r.get("r", 0) - five["resets_at"]) <= 120 and "five_hour" in r]
    # Burn over the last 6 minutes: long enough to smooth 1 % steps, short enough to forget a launch spike
    old = [r for r in same if now - r["t"] >= 360]
    base = old[-1] if old else (same[0] if same and now - same[0]["t"] >= 120 else None)
    burn = None
    if base:
        burn = max(0.0, (pct - base["five_hour"]) / (min(now - base["t"], 360 if old else 1e9) / 60))
    projected = None if burn is None else pct + burn * left_min

    # What one full 5-hour window costs of the week, learned from history
    d5 = d7 = 0.0
    for a, b in zip(rows, rows[1:]):
        if abs(a.get("r", 0) - b.get("r", 0)) <= 120 and all(k in x for x in (a, b) for k in ("five_hour", "seven_day")):
            x, y = b["five_hour"] - a["five_hour"], b["seven_day"] - a["seven_day"]
            if x >= 0 and y >= 0:
                d5, d7 = d5 + x, d7 + y
    week_per_window = 100 * d7 / d5 if d5 >= 20 and d7 > 0 else None
    week_pct = week.get("pct", 0.0) if week.get("resets_at", 0) > now else 0.0
    week_left_h = max(0, (week.get("resets_at", now) - now) / 3600)
    windows_left = None if not week_per_window else (100 - week_pct) / week_per_window

    plan = planned(5 - left_min / 60, c)
    need = (stop - pct) / left_min if left_min > 0 else 0
    gap = plan - pct
    if week_pct >= 95:
        mode, why = "STOP", "the weekly limit is nearly gone"
    elif pct >= stop:
        mode, why = "STOP", "window is full: commit, write handoffs, start nothing new until the reset"
    elif pct >= stop - 2:
        mode, why = "LAND", "finish and commit what is running; no new agents"
    elif projected is None:
        mode, why = "STEADY", "burn rate not known yet (needs 2 min of data): change nothing"
    elif projected > 105:
        mode, why = "EASE", "at this speed the limit arrives before the reset: let agents finish, start none"
    elif left_min <= 120 and projected < 85:
        mode, why = "PUSH", "time is nearly up and capacity is left: start more independent agents"
    elif gap > 10:
        mode, why = "PUSH", "behind plan: add independent work"
    elif gap < -15:
        mode, why = "EASE", "ahead of plan: go on with fewer agents"
    else:
        mode, why = "STEADY", "on plan"
    if mode == "PUSH" and windows_left is not None and week_left_h > 24 and windows_left < 1.5 * week_left_h / 24:
        mode, why = "STEADY", "capacity is left in this window, but the week would run out early"
    return {"mode": mode, "why": why, "session_pct": round(pct, 1), "minutes_to_reset": round(left_min),
            "resets_at_local": time.strftime("%I:%M %p", time.localtime(five.get("resets_at", now))).lstrip("0") if fresh else "new window",
            "burn_pct_per_min": None if burn is None else round(burn, 2), "needed_pct_per_min": round(need, 2),
            "projected_at_reset": None if projected is None else round(projected), "plan_pct_now": round(plan),
            "week_pct": round(week_pct, 1), "week_resets_in_h": round(week_left_h),
            "week_cost_of_full_window": None if week_per_window is None else round(week_per_window, 1),
            "full_windows_left_this_week": None if windows_left is None else round(windows_left, 1),
            "data_age_min": round(age_min, 1)}


def text(r):
    burn = "measuring" if r["burn_pct_per_min"] is None else f"{r['burn_pct_per_min']}%/min, heading for {r['projected_at_reset']}%"
    out = [f"{r['mode']}: {r['why']}",
           f"5-hour window: {r['session_pct']}% used, {r['minutes_to_reset']} min to reset ({r['resets_at_local']}), plan says {r['plan_pct_now']}%",
           f"Burn: {burn}; {r['needed_pct_per_min']}%/min would fill it",
           f"Week: {r['week_pct']}% used, resets in {r['week_resets_in_h']} h"
           + (f"; a full window costs about {r['week_cost_of_full_window']}%, so {r['full_windows_left_this_week']} full windows left"
              if r["week_cost_of_full_window"] else "")]
    if r["data_age_min"] > 5:
        out.append(f"WARNING: numbers are {r['data_age_min']} min old; they update when a Claude Code status line redraws")
    return "\n".join(out)


def watch():
    last_mode, last_step, last_pct = None, None, 0
    while True:
        try:
            r = report()
            step = int(r["session_pct"] // 10)
            if last_pct - r["session_pct"] > 20:  # usage only falls at a reset
                print(f"RESET: new 5-hour window. Week {r['week_pct']}%.", flush=True)
                last_mode = None
            if r["mode"] != last_mode or step != last_step:
                ahead = "" if r["projected_at_reset"] is None else f"projected {r['projected_at_reset']}%, "
                print(f"{r['mode']} {r['session_pct']}% used, {r['minutes_to_reset']} min left, "
                      f"{ahead}week {r['week_pct']}%: {r['why']}", flush=True)
            last_mode, last_step, last_pct = r["mode"], step, r["session_pct"]
        except Exception as e:
            print(f"usage watch error: {e}", flush=True)
            return
        time.sleep(60)


if __name__ == "__main__":
    if "watch" in sys.argv:
        watch()
    else:
        try:
            r = report()
        except FileNotFoundError:
            sys.exit("No usage data yet. Set up the status line first: see Install in the README")
        print(json.dumps(r) if "--json" in sys.argv else text(r))
