---
name: session-finder
description: >
  Find any Claude Code session by natural language across all projects and work
  directories. Use this skill whenever the user wants to find a past session, resume
  a conversation, search through session history, or switch to a different session.
  Trigger when the user asks "找之前关于xxx的对话", "切换session", "show all sessions",
  "搜索session", "找回之前的对话", "我之前的session在哪", or references any past work.
---

# Session Finder

Find sessions by natural language and return their session ID + work directory.

## Purpose

Claude Code stores sessions under `~/.claude/projects/` with directory names derived
from the workDir path (e.g., `/home/murphy/workspace/cc-connect` → `-home-murphy-workspace-cc-connect`).
This skill scans all of them and lets you find any session by what you discussed,
regardless of where or how it was started.

## Workflow

### 1. Refresh the index

```bash
python3 ~/.claude/skills/session-finder/scripts/build_index.py
```

### 2. Match the user's query

Read `~/.claude/session-index.json`. The best fields for matching:

- **history_texts_sample** — ALL user commands from history.jsonl (richest source)
- **topic** — first message + sampled conversation text
- **last_message** — most recent user command
- **modified_at_iso** — when last active

Match by **meaning**, not keywords.

### 3. Return the session info

**Single match:**
```
找到匹配的 session：

[2026-04-08 01:09] ~/workspace/cc-connect / 93854adb-302e (77 msgs)
主题：需要创建一个skill能够找到我在其他设备上面随时切换到我想要的目录和session

Session ID: 93854adb-302e-4816-b3bd-4c938b84f790
工作目录: /home/murphy/workspace/cc-connect
```

**Multiple matches:** Show top 3-5 with topics, let the user pick.

### 4. Keyword fallback

```bash
python3 ~/.claude/skills/session-finder/scripts/build_index.py --search "关键词"
```

## Script commands

| Flag | What it does |
|------|-------------|
| (no flags) | Scan all projects + history.jsonl, build index, print all sessions |
| `--list` | Print the current index without re-scanning |
| `--search "query"` | Keyword search against the index |

## Mapping project key to workDir

The index `project` field is an encoded path. To show the user the real directory:

| Project key | Real workDir |
|---|---|
| `-home-murphy` | `/home/murphy` |
| `-home-murphy-workspace-cc-connect` | `/home/murphy/workspace/cc-connect` |
| `-home-murphy-models` | `/home/murphy/models` |

Rule: replace `-` with `/`, drop leading empty segment.

## Edge cases

- **Empty topic**: Sessions starting with images — fall back to `history_texts_sample`.
- **No history.jsonl**: Falls back to session JSONL user messages only.
