# claude-usage-pacing

A [Claude Code](https://code.claude.com/docs) skill that lets Claude see how much of your plan is used, and pace its own work.

Claude doesn't see your usage limits by default. So if you ask for a big job with several agents, it may burn the whole 5-hour window in
minutes, or leave half of it unused. This skill gives it the real numbers and one word of advice:

```
EASE: at this speed the limit arrives before the reset: let agents finish, start none
5-hour window: 47.0% used, 264 min to reset (9:00 PM), plan says 9%
Burn: 1.0%/min, heading for 311%; 0.18%/min would fill it
Week: 19.0% used, resets in 150 h; a full window costs about 13.0%, so 6.2 full windows left
```

| Advice | Meaning |
|---|---|
| PUSH | Capacity will be left over: start more useful work |
| STEADY | On track |
| EASE | Too fast: start nothing new |
| LAND | Nearly full: commit and write handoffs |
| STOP | Full: wait for the reset |

## Install

You need Claude Code with a Pro, Max or Ultra plan, and Python 3.9 or newer. There is nothing else to install.

1. Clone it into your skills folder:

   ```bash
   git clone https://github.com/Alex-duh/claude-usage-pacing ~/.claude/skills/usage-pacing
   ```

2. Let your status line record the numbers. Claude Code only gives them to the status line.

   **No status line yet?** Add this to `~/.claude/settings.json`:

   ```json
   {
     "statusLine": {
       "type": "command",
       "command": "python3 ~/.claude/skills/usage-pacing/scripts/capture.py --line"
     }
   }
   ```

   **Already have a shell script?** Put these lines at the top, then use `$INPUT` wherever the script read stdin:

   ```bash
   INPUT=$(cat)
   printf '%s' "$INPUT" | python3 ~/.claude/skills/usage-pacing/scripts/capture.py
   ```

3. Send Claude one message, then check:

   ```bash
   python3 ~/.claude/skills/usage-pacing/scripts/usage.py
   ```

Now ask Claude things like "check my usage before you start more agents", or type `/usage-pacing`.

## Settings

Optional. Create `~/.claude/usage/config.json` with any of these (defaults shown):

```json
{ "stop_pct": 95, "steady_hours": 3, "steady_pct": 45 }
```

By default it plans to use 45 % in the first 3 hours, then push to 95 % by the reset. Set `CLAUDE_USAGE_DIR` to keep the data
somewhere else.

## How it works

- `capture.py` reads the [`rate_limits`](https://code.claude.com/docs/en/statusline) that Claude Code passes to your status line and
  saves the percentages and reset times in `~/.claude/usage/`.
- `usage.py` works out the burn rate over the last 6 minutes, where you will be at the reset, and what one full window costs of
  your week.
- `usage.py watch` prints a line only when something changes, for Claude Code's Monitor tool.
- `SKILL.md` tells Claude what to do with it.

**Privacy:** no network calls, no login or API key, and none of your prompts or code are stored.

## Limits

- The numbers update only when Claude Code redraws a status line. The report warns you when they are more than 5 minutes old.
- Usage from claude.ai or another computer shows up only after your next message here.
- The projection assumes the last 6 minutes continue, so it swings a lot just after agents start.
- It advises. It can't stop anything by itself.
- It is new and has been used on one Mac. Linux should work; Windows is untested.

## Similar tools

There are many good usage monitors, so check these first if you mainly want a display:

- [pacekeeper](https://github.com/decentralizeallengineering/pacekeeper): the closest one. Pace targets, cost per project, and hooks
  that can block expensive agents.
- [Claude Code Usage Monitor](https://github.com/Maciek-roboblog/Claude-Code-Usage-Monitor): a live terminal dashboard.
- [ccusage](https://github.com/ryoppippi/ccusage): token and cost reports.

This one is small, and written for Claude to read rather than for you to watch. It cares as much about wasted capacity as about
hitting the limit.

## Tests

```bash
python3 -m unittest discover tests
```

MIT license. Not made by or affiliated with Anthropic.
