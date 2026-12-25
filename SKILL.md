---
name: usagemaxxer
description: Check how much of the Claude 5-hour and weekly plan limits is used, which agent is using it, and pace work so a window is neither wasted nor hit early. Use before starting several agents, a swarm, a long job or a loop, when the user mentions usage, limits or resets, and before stopping because of limits.
allowed-tools: Bash(python3 ~/.claude/skills/usagemaxxer/scripts/usage.py *)
hooks:
  PreToolUse:
    - matcher: "Agent"
      hooks:
        - type: command
          command: 'python3 "$HOME/.claude/skills/usagemaxxer/scripts/usage.py" hook || true'
          timeout: 10
  PostToolBatch:
    - hooks:
        - type: command
          command: 'python3 "$HOME/.claude/skills/usagemaxxer/scripts/usage.py" hook || true'
          timeout: 10
---

# usagemaxxer

Goal: use each 5-hour window well (up to 95 % by default) without losing work to the limit.

## Right now
!`python3 ~/.claude/skills/usagemaxxer/scripts/usage.py agents 2>&1 || true`

## Check again later
```bash
python3 ~/.claude/skills/usagemaxxer/scripts/usage.py agents    # numbers, one word of advice, and who uses how much
python3 ~/.claude/skills/usagemaxxer/scripts/usage.py windows   # how full past windows ended
```
The limits cover the whole account: other sessions, other computers and claude.ai use them too.

- **"No usage data yet":** offer to set up the status line as the README in this folder describes. Show the change to the user's
  settings or status line script before making it.
- **The user's own rules** are in `~/.claude/usage/rules.md` if that file exists. Read it; it wins over this page.

## Act on the advice
| Advice | Do this |
|---|---|
| **PUSH** | Capacity will be left over. Start more independent, useful work, up to the "Room for" line. |
| **STEADY** | Carry on. Start one agent when one finishes. |
| **EASE** | Start nothing new. If the projection stays far above 100 %, pause what the "To slow down" line names, least urgent first. |
| **LAND** | Tell every agent to commit and write its handoff now. |
| **STOP** | Everything is committed and handed off. Set the resume timer, then wait. |

- **Useful work is the goal, not a full window.** Never invent work, repeat finished work or raise effort to burn percent.
- **The week matters more than the window.** The tool holds back PUSH when the week would run out early.
- **Pause** an agent with TaskStop. It keeps its transcript, and SendMessage resumes it.
- **Resume by itself:** on STOP, create a one-shot timer with CronCreate from the "Resume at" line. Its prompt says what was paused
  and where the handoffs are. It only fires while this session stays open; tell the user that.
- **While this skill is active**, hooks report a change of advice by themselves, so do not poll. To be woken during a long wait, run
  `usage.py watch` with the Monitor tool and start it again when it times out.

## Spend less for the same work
- Set `model` on every agent; otherwise it can inherit the session's model. Use the cheapest one that does the job: small models for
  lookups and file inventories, mid-size for normal coding and docs, the top model for architecture, design judgement, final
  review and bugs the others could not solve.
- Start agents one or two at a time and read the burn rate before adding more.
- A long chat is read again on every turn. When a chat is itself the biggest user, save the state to a file and suggest a new chat.
- Give each agent a short brief and its own files.

## Handoff rule
Agents commit in small steps. Before STOP, each one writes three lines: done, in progress, exact next step.
