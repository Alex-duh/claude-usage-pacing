# usagemaxxer

**Use all of your Claude limits. Waste none.**

A [Claude Code](https://code.claude.com/docs) skill that lets Claude see how much of your plan is used, and manage its own agents so
the window lasts.

Claude doesn't see your usage limits by default. So if you ask for a big job with several agents, it may burn the whole 5-hour
window in minutes, or leave half of it unused. This skill gives it the real numbers, one word of advice, and what to do next:

```
EASE: at this speed the limit arrives before the reset: let agents finish, start none
5-hour window: 49.0% used, 102 min to reset (9:00 PM), plan says 60%
Burn: 0.83%/min, heading for 134%; 0.45%/min would fill it
Week: 19.0% used, resets in 150 h; a full window costs about 12.8%, so 6.3 full windows left
Used by, last 10 min (estimate):
   55%  opus    Redesign the checkout page
   25%  sonnet  Write the API tests
   20%  opus    chat in my-shop
To slow down, pause: Redesign the checkout page. Projection without it: 87%
```

- **Names the agent to pause**, and says where that would leave you at the reset.
- **Says how many more agents fit** when there is room, based on what your recent ones used.
- **Speaks up by itself.** Once the skill is loaded, Claude hears when the advice changes and gets a reminder before it starts an
  agent while usage is high. Agents are told to commit and hand off before the limit.
- **Picks up again after the reset.** At the limit it gives Claude a ready timer, so paused work can continue without you.
- **Shows wasted capacity:** `usage.py windows` lists how full each past window ended.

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
   git clone https://github.com/Alex-duh/usagemaxxer ~/.claude/skills/usagemaxxer
   ```

2. Let your status line record the numbers. Claude Code only gives them to the status line.

   **No status line yet?** Add this to `~/.claude/settings.json`:

   ```json
   {
     "statusLine": {
       "type": "command",
       "command": "python3 ~/.claude/skills/usagemaxxer/scripts/capture.py --line"
     }
   }
   ```

   **On Windows,** write the full path with forward slashes, because PowerShell doesn't expand `~` here:
   `python3 C:/Users/<name>/.claude/skills/usagemaxxer/scripts/capture.py --line`

   **Already have a shell script?** Put these lines at the top, then use `$INPUT` wherever the script read stdin:

   ```bash
   INPUT=$(cat)
   printf '%s' "$INPUT" | python3 ~/.claude/skills/usagemaxxer/scripts/capture.py
   ```

3. Send Claude one message, then check:

   ```bash
   python3 ~/.claude/skills/usagemaxxer/scripts/usage.py
   ```

Now type `/usagemaxxer`, or ask Claude things like "check my usage before you start more agents". Or do steps 2 and 3 the lazy way:
after step 1, type `/usagemaxxer` and let Claude set up the status line for you.

## Settings

All optional, in `~/.claude/usage/`:

- `config.json`, with any of these (defaults shown). By default it plans to use 45 % in the first 3 hours, then push to 95 %:

  ```json
  { "stop_pct": 95, "steady_hours": 3, "steady_pct": 45 }
  ```
- `rules.md`: your own rules in plain words, such as which models to use or what may be paused without asking. Claude follows them
  over the skill, and updates never touch them.

Set `CLAUDE_USAGE_DIR` to keep this folder somewhere else.

**Update:** `git -C ~/.claude/skills/usagemaxxer pull`

**Installed it under its first name, `usage-pacing`?** Run `mv ~/.claude/skills/usage-pacing ~/.claude/skills/usagemaxxer`, then pull, and
change the path in your status line.

## How it works

| File | Job |
|---|---|
| `scripts/capture.py` | Saves the [`rate_limits`](https://code.claude.com/docs/en/statusline) percentages Claude Code passes to your status line |
| `scripts/usage.py` | Burn rate over the last 6 minutes, projection, advice, timer, past windows, hooks |
| `scripts/agents.py` | Splits the burn between chats and agents, using token counts from Claude Code's local transcripts |
| `scripts/check_estimate.py` | Tests that split against the real percentages on your account |
| `SKILL.md` | Tells Claude what to do with it all |

**Privacy:** no network calls and no login or API key. It reads token counts, model names, folder names and agent titles from your
local transcripts. It stores percentages, times and, so it does not repeat itself, the IDs of your sessions and agents.

## How accurate is it?

- The **percentages and reset times** are Claude Code's own.
- The **split between agents is an estimate.** It weighs tokens by API price, and your plan may count them differently. On my account it
  tracked the real percentages closely (correlation 0.99), but that is only seven 8-minute blocks from one afternoon. Check yours
  with `python3 ~/.claude/skills/usagemaxxer/scripts/check_estimate.py`.
- The **projection** assumes the last 6 minutes continue, so it swings a lot just after agents start.

## Limits

- The percentages update only when Claude Code redraws a status line. The report warns you when they are more than 5 minutes old.
- Usage from claude.ai or another computer counts in the total, but can't be split by agent.
- The transcript format isn't documented, so a Claude Code update could break the split. The rest would keep working.
- The resume timer works only while that Claude Code session stays open.
- It advises. It never blocks anything.
- It is new and has been used on one Mac. On Windows the scripts, the skill and its messages to Claude work, but the live status
  line has not been tried there yet. Linux should work.

## Similar tools

There are many good usage monitors. Pick one of these if it fits you better:

- [pacekeeper](https://github.com/decentralizeallengineering/pacekeeper): the closest one. Pace targets, budgets, cost per project, and
  hooks that can block expensive agents.
- [Claude Code Usage Monitor](https://github.com/Maciek-roboblog/Claude-Code-Usage-Monitor): a live terminal dashboard.
- [ccusage](https://github.com/ryoppippi/ccusage): token and cost reports.

This one is written for Claude to act on rather than for you to watch, and it cares as much about wasted capacity as about hitting
the limit.

## Tests

```bash
python3 -m unittest discover tests
```

MIT license. Not made by or affiliated with Anthropic, or related to other tools with a similar name.
