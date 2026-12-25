"""Which chats and agents on this computer are using the plan right now.

Reads only token counts, model names, times and agent titles from Claude Code's local transcripts. The transcript format is not
documented, so anything unexpected is skipped.

The split is an estimate: tokens are weighed by API list price, and how a plan really counts them may differ.
"""
import datetime
import glob
import json
import os

ROOT = os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude"))
TAIL = 6_000_000  # bytes read from the end of a transcript

# Relative cost: input, cache write 5 min, cache write 1 h, cache read, output.
# From https://platform.claude.com/docs/en/about-claude/pricing (2026-12-24)
PRICES = {
    "fable": (8, 10, 16, .2, 40),
    "opus": (4, 5, 8, .2, 20),
    "sonnet": (2, 2.5, 4, .1, 10),
    "haiku": (.1, .125, .2, .01, .5),
}


def family(model):
    return next((f for f in PRICES if f in (model or "")), "opus")


def cost(model, u):
    p = PRICES[family(model)]
    if family(model) == "haiku" and sum(u.get(k) or 0 for k in (
            "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")) > 100_000:
        p = tuple(5 * x for x in p)
    writes = u.get("cache_creation_input_tokens") or 0
    hour = (u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
    return (p[0] * (u.get("input_tokens") or 0) + p[1] * (writes - hour) + p[2] * hour
            + p[3] * (u.get("cache_read_input_tokens") or 0) + p[4] * (u.get("output_tokens") or 0))


def rows(path):
    with open(path, "rb") as f:
        size = os.path.getsize(path)
        if size > TAIL:
            f.seek(size - TAIL)
            f.readline()
        for line in f:
            if b'"usage"' not in line:
                continue
            try:
                d = json.loads(line)
                m = d["message"]
                t = datetime.datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")).timestamp()
                yield t, m["id"], m["model"], m["usage"], d
            except (ValueError, KeyError, TypeError):
                continue


def active(now, minutes=10):
    """Everything that used tokens in the last `minutes`, biggest first, with its share of the total."""
    since, found = now - minutes * 60, []
    paths = glob.glob(os.path.join(ROOT, "projects", "*", "*.jsonl"))
    paths += glob.glob(os.path.join(ROOT, "projects", "*", "*", "subagents", "**", "agent-*.jsonl"), recursive=True)
    for path in paths:
        try:
            if os.path.getmtime(path) < since:
                continue
            calls, model, where = {}, None, ""
            for t, mid, mod, u, d in rows(path):
                if since <= t <= now and mod != "<synthetic>":
                    calls[mid] = cost(mod, u)  # one reply is stored in several lines; the last one is complete
                    model, where = mod, d.get("cwd") or where
            if not calls:
                continue
            sub = os.path.basename(path).startswith("agent-")
            meta = {}
            if sub:
                try:
                    with open(path[:-len(".jsonl")] + ".meta.json", encoding="utf-8") as f:
                        meta = json.load(f)
                except (OSError, ValueError):
                    pass
            found.append({"name": meta.get("description") or ("agent" if sub else "chat in " + (os.path.basename(where) or "?")),
                          "id": os.path.basename(path)[:-len(".jsonl")], "agent": sub, "model": family(model),
                          "running": sub and not meta.get("finished"), "cost": sum(calls.values())})
        except OSError:
            continue
    total = sum(x["cost"] for x in found) or 1
    for x in found:
        x["share"] = x.pop("cost") / total
    return sorted(found, key=lambda x: -x["share"])


def advise(r, stop, now, minutes=10):
    """Who is using the plan, what to pause to last until the reset, or how much more would fit."""
    users = active(now, minutes)
    burn, left, pct = r["burn_pct_per_min"], r["minutes_to_reset"], r["session_pct"]
    out = {"minutes": minutes, "users": users, "pause": [], "projected_after_pause": None, "room": {}}
    if not users or burn is None or left <= 0:
        return out
    fits = max(0.0, (stop - pct) / left)
    if burn > fits:
        rest = burn
        for x in (u for u in users if u["running"]):
            if rest <= fits:
                break
            rest -= burn * x["share"]
            out["pause"].append(x["name"])
        if out["pause"]:
            out["projected_after_pause"] = round(pct + rest * left)
    else:
        for m in PRICES:
            each = [burn * u["share"] for u in users if u["agent"] and u["model"] == m]
            if each and sum(each) > 0:
                out["room"][m] = int((fits - burn) / (sum(each) / len(each)))
    return out


def text(a):
    if not a["users"]:
        return "No token use on this computer in the last %d min" % a["minutes"]
    out = ["Used by, last %d min (estimate):" % a["minutes"]]
    out += [f"  {u['share']:4.0%}  {u['model']:<6}  {u['name'][:60]}{'' if u['running'] or not u['agent'] else ' (finished)'}"
            for u in a["users"][:8]]
    if a["pause"]:
        out.append("To slow down, pause: " + ", ".join(a["pause"]) + f". Projection without it: {a['projected_after_pause']}%")
    if a["users"][0]["share"] > .5 and not a["users"][0]["agent"]:
        out.append("The biggest user is a chat itself. A long chat is read again on every turn: finish, save the state, start a new one")
    if a["room"]:
        out.append("Room for about: " + ", ".join(f"{n} more {m}" for m, n in a["room"].items()) + " (agents like the recent ones)")
    return "\n".join(out)
