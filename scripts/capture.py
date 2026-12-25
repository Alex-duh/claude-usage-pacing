#!/usr/bin/env python3
"""Reads Claude Code's status-line JSON on stdin and records the plan limits it reports.

Usage:
  capture.py          record and print nothing (put it in front of your own status line)
  capture.py --line   record and print a short status line

No credentials and no network: Claude Code already hands `rate_limits` to every status line.
Only percentages and reset times are stored. Many sessions write here, some with old numbers, so within one
window the highest percentage wins (usage never goes down inside a window) and a later reset time replaces
an earlier one.
"""
import datetime
import json
import os
import random
import sys
import time

DIR = os.path.expanduser(os.environ.get("CLAUDE_USAGE_DIR", "~/.claude/usage"))
STATE, LOG = os.path.join(DIR, "state.json"), os.path.join(DIR, "history.jsonl")


def epoch(v):
    if isinstance(v, (int, float)):
        return int(v / 1000) if v > 1e12 else int(v)
    if isinstance(v, str) and v:
        return int(datetime.datetime.fromisoformat(v.replace("Z", "+00:00")).timestamp())
    return 0


def swap(tmp, path):
    """Put a finished file in place. Windows refuses while another process has the old one open, so try again for a moment."""
    for wait in (0, .05, .05, .1, .2):
        time.sleep(wait)
        try:
            return os.replace(tmp, path)
        except PermissionError:
            pass
    os.unlink(tmp)


def lock(path, seconds=1.5):
    """One writer at a time. A folder works as a lock on every system. False if it stays busy: the next redraw tries again."""
    end = time.time() + seconds
    while time.time() < end:
        try:
            os.mkdir(path)
            return True
        except OSError:
            try:
                if time.time() - os.path.getmtime(path) > 10:  # left behind by a process that was stopped
                    os.rmdir(path)
                    continue
            except OSError:
                pass
            time.sleep(random.uniform(.005, .03))
    return False


def main():
    record((json.load(sys.stdin.buffer) or {}).get("rate_limits") or {})


def record(limits):
    seen = {}
    for name, w in limits.items():
        if isinstance(w, dict) and w.get("used_percentage") is not None:
            seen[name] = {"pct": float(w["used_percentage"]), "resets_at": epoch(w.get("resets_at"))}
    if not seen:
        return
    os.makedirs(DIR, exist_ok=True)
    if lock(STATE + ".lock"):
        try:
            save(seen)
        finally:
            os.rmdir(STATE + ".lock")


def save(seen):
    try:
        with open(STATE) as f:
            state = json.load(f)
    except PermissionError:  # Windows, another session is writing right now: the next redraw records it
        return
    except Exception:
        state = {}
    now, changed = int(time.time()), False
    for name, new in seen.items():
        old = state.get(name) or {}
        drift = new["resets_at"] - old.get("resets_at", 0)
        if old and drift < -120:  # an idle session still showing the previous window
            continue
        if old and abs(drift) <= 120 and new["pct"] < old.get("pct", -1):  # same window, older number
            continue
        if not old or abs(drift) > 120 or new["pct"] != old.get("pct"):
            changed = True
        state[name] = {**new, "seen_at": now}
    tmp = f"{STATE}.{os.getpid()}"
    with open(tmp, "w") as f:
        json.dump(state, f)
    swap(tmp, STATE)
    if changed:
        row = {"t": now, "r": state.get("five_hour", {}).get("resets_at", 0)}
        row.update({k: v["pct"] for k, v in state.items()})
        with open(LOG, "a") as f:
            f.write(json.dumps(row) + "\n")


def line():
    """A minimal status line for people who do not have one yet."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import usage
    r = usage.report()
    return (f"5h {r['session_pct']:g}% (resets {r['resets_at_local']})  week {r['week_pct']:g}%  {r['mode']}")


if __name__ == "__main__":
    try:
        main()
        if "--line" in sys.argv:
            print(line())
    except Exception:
        pass  # a status line must never break because of this
