#!/usr/bin/env python3
"""How good is the per-agent estimate on your account?

Compares the token cost in your local transcripts with how much the real 5-hour percentage rose, in 8-minute blocks. A correlation
near 1 means the split shown by `usage.py agents` can be trusted. Work on other computers or claude.ai makes it worse, because it
raises the percentage without leaving a transcript here.
"""
import glob
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import agents  # noqa: E402
import usage  # noqa: E402

BLOCK = 480


def main():
    agents.TAIL = 10 ** 10
    rows = [r for r in usage.load()[1] if "five_hour" in r]
    start, end = rows[0]["t"], rows[-1]["t"]
    calls = {}
    for path in (glob.glob(os.path.join(agents.ROOT, "projects", "*", "*.jsonl"))
                 + glob.glob(os.path.join(agents.ROOT, "projects", "*", "*", "subagents", "**", "agent-*.jsonl"), recursive=True)):
        if os.path.getmtime(path) >= start:
            for t, mid, model, u, _ in agents.rows(path):
                if start <= t <= end and model != "<synthetic>":
                    calls[mid] = (t, agents.cost(model, u) / 1e6)
    windows, points = [], []
    for r in rows:
        if windows and abs(windows[-1][-1]["r"] - r["r"]) <= 120:
            windows[-1].append(r)
        else:
            windows.append([r])
    for w in windows:
        t = w[0]["t"]
        while t + BLOCK <= w[-1]["t"]:
            def pct(at):
                return [r["five_hour"] for r in w if r["t"] <= at][-1]
            rise = pct(t + BLOCK) - pct(t)
            spent = sum(c for at, c in calls.values() if t < at <= t + BLOCK)
            if rise or spent:
                points.append((spent, rise))
                print(f"{time.strftime('%b %d %H:%M', time.localtime(t))}  ${spent:7.2f} at API prices  +{rise:g}%")
            t += BLOCK
    n = len(points)
    if n < 5:
        sys.exit(f"Only {n} blocks with activity so far. Try again after an hour or two of use.")
    mx, my = sum(p[0] for p in points) / n, sum(p[1] for p in points) / n
    spread = (sum((x - mx) ** 2 for x, _ in points) * sum((y - my) ** 2 for _, y in points)) ** .5
    corr = sum((x - mx) * (y - my) for x, y in points) / spread if spread else 0
    print(f"{n} blocks, correlation {corr:.2f}")


if __name__ == "__main__":
    main()
