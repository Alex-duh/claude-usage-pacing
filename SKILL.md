---
name: usage-pacing
description: Check how much of the Claude 5-hour and weekly plan limits is used and pace work so a window is neither wasted nor hit early. Use before starting several agents, a swarm, a long job or a loop, when the user mentions usage, limits or resets, and before stopping because of limits.
---

# Usage pacing

Goal: use each 5-hour window well (up to 95 % by default) without losing work to the limit.

## Check
```bash
python3 ~/.claude/skills/usage-pacing/scripts/usage.py          # report that starts with one word of advice
python3 ~/.claude/skills/usage-pacing/scripts/usage.py --json   # for scripts
```
The limits cover the whole account. Other sessions, other computers and claude.ai use them too.

## Act on the advice
| Advice | Do this |
|---|---|
| **PUSH** | Capacity will be left over. Start more independent, useful work from the plan. |
| **STEADY** | Carry on. Start one agent when one finishes. |
| **EASE** | Start nothing new. If the projection is far above 100 %, pause the least urgent agents. |
| **LAND** | Tell every agent to commit and write its handoff now. |
| **STOP** | Everything is committed and handed off. Wait for the reset. |

- **Useful work is the goal, not a full window.** Never invent work, repeat finished work or raise effort to burn percent.
- **The week matters more than the window.** The report shows how many full windows are left this week. The tool holds back PUSH
  when the week would run out early.
- **During a long job**, run `usage.py watch` with the Monitor tool. It prints only when the advice changes, at each 10 % step and
  at a reset. Start it again when the Monitor times out.
- **After a reset**, wait about a minute, check once, then resume paused work.
- **Pause agents** with TaskStop, least urgent first. They keep their transcript and can be resumed with SendMessage.

## Spend less for the same work
- Set `model` on every subagent; otherwise it inherits the session's model. Use the cheapest one that does the job:
  small models for lookups and file inventories, mid-size for normal coding and docs, the top model for architecture, design
  judgement, final review and bugs the others could not solve.
- Start agents one or two at a time and read the burn rate before adding more.
- Long contexts are re-read on every turn. Give each agent a short brief and its own files.

## Handoff rule
Agents commit in small steps. Before STOP, each one writes three lines: done, in progress, exact next step.
