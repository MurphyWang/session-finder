"""
Scan ~/.claude/projects/ and ~/.claude/history.jsonl, build session-index.json.

Topic extraction uses:
1. First user message from session JSONL (original intent)
2. Sampled user messages from the conversation
3. User display messages from history.jsonl (cc-connect bridge records)
   This captures the actual text users typed in messaging apps.

Usage:
    python build_index.py              # scan all projects, write index
    python build_index.py --list       # pretty-print current index
    python build_index.py --search "wechat multi-session"  # keyword search
"""

import json
import sys
import time
from pathlib import Path
from collections import defaultdict


CLAUDE_PROJECTS = Path.home() / ".claude" / "projects"
HISTORY_PATH = Path.home() / ".claude" / "history.jsonl"
INDEX_PATH = Path.home() / ".claude" / "session-index.json"

MAX_TOPIC_CHARS = 800


def load_history_by_session():
    """Load history.jsonl and return dict: session_id -> list of display texts."""
    if not HISTORY_PATH.exists():
        return {}

    sessions = defaultdict(list)
    try:
        with open(HISTORY_PATH, "r", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                sid = obj.get("sessionId", "")
                display = obj.get("display", "")
                if sid and display:
                    sessions[sid].append(display)
    except OSError:
        pass
    return sessions


def extract_all_user_texts(jsonl_path):
    """Return all user message texts from a session JSONL."""
    texts = []
    try:
        with open(jsonl_path, "r", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if obj.get("type") != "user":
                    continue
                msg = obj.get("message", {})
                content = msg.get("content", "")
                text = ""
                if isinstance(content, list):
                    for c in content:
                        if isinstance(c, dict) and c.get("type") == "text":
                            text = c["text"]
                            break
                elif isinstance(content, str):
                    text = content
                if text:
                    texts.append(text)
    except OSError:
        pass
    return texts


def build_topic_summary(user_texts, history_texts):
    """Build a topic summary from session JSONL + history.jsonl texts."""
    all_texts = []

    if user_texts:
        first_text = user_texts[0]
        if len(first_text) > 200:
            first_text = first_text[:200] + "..."
        all_texts.append(first_text)

    if history_texts:
        all_texts.extend(history_texts)

    if not all_texts:
        return "", []

    # Deduplicate while preserving order
    seen = set()
    unique = []
    for t in all_texts:
        if t not in seen:
            seen.add(t)
            unique.append(t)
    all_texts = unique

    # If short enough, include all
    total = sum(len(t) + 3 for t in all_texts)
    if total <= MAX_TOPIC_CHARS:
        return " | ".join(all_texts), [all_texts[0]] if all_texts else []

    # Otherwise: first message + sample
    first = all_texts[0]
    sampled = [first]
    remaining = MAX_TOPIC_CHARS - len(first) - 3

    if remaining > 0 and len(all_texts) > 1:
        n_samples = max(2, remaining // 60)
        n_remaining = len(all_texts) - 1
        if n_samples >= n_remaining:
            sampled.extend(all_texts[1:])
        else:
            step = max(1, n_remaining // (n_samples + 1))
            for i in range(step, n_remaining, step):
                sampled.append(all_texts[i])

    # Truncate to fit
    topic_parts = []
    chars = 0
    for t in sampled:
        if chars >= MAX_TOPIC_CHARS:
            break
        budget = MAX_TOPIC_CHARS - chars
        if len(t) > budget:
            t = t[:budget - 3] + "..."
        topic_parts.append(t)
        chars += len(t) + 3

    topic = " | ".join(topic_parts)
    return topic, [first] if first else []


def count_messages(jsonl_path):
    user_count = 0
    assistant_count = 0
    try:
        with open(jsonl_path, "r", errors="replace") as f:
            for line in f:
                try:
                    obj = json.loads(line.strip())
                except json.JSONDecodeError:
                    continue
                if obj.get("type") == "user":
                    user_count += 1
                elif obj.get("role") == "assistant":
                    assistant_count += 1
    except OSError:
        pass
    return user_count, assistant_count


def scan_index():
    """Scan all projects and build index."""
    if not CLAUDE_PROJECTS.exists():
        print(f"ERROR: {CLAUDE_PROJECTS} not found", file=sys.stderr)
        sys.exit(1)

    history_by_session = load_history_by_session()

    entries = []
    for project_dir in sorted(CLAUDE_PROJECTS.iterdir()):
        if not project_dir.is_dir():
            continue

        project_name = project_dir.name
        jsonl_files = sorted(project_dir.glob("*.jsonl"))

        for jsonl_path in jsonl_files:
            session_id = jsonl_path.stem
            mtime = jsonl_path.stat().st_mtime
            user_texts = extract_all_user_texts(jsonl_path)
            hist_texts = history_by_session.get(session_id, [])
            topic, first_msgs = build_topic_summary(user_texts, hist_texts)
            last_msg = ""
            if hist_texts:
                last_msg = hist_texts[-1]
            elif user_texts:
                lt = user_texts[-1]
                last_msg = lt[:200] + ("..." if len(lt) > 200 else "")

            user_count, assistant_count = count_messages(jsonl_path)

            entries.append({
                "session_id": session_id,
                "project": project_name,
                "topic": topic,
                "first_messages": first_msgs,
                "history_texts_sample": hist_texts,
                "last_message": last_msg,
                "user_msg_count": user_count,
                "assistant_msg_count": assistant_count,
                "modified_at": mtime,
                "modified_at_iso": time.strftime(
                    "%Y-%m-%d %H:%M:%S", time.localtime(mtime)
                ),
                "jsonl_path": str(jsonl_path),
            })

    entries.sort(key=lambda e: e["modified_at"], reverse=True)
    return entries


def save_index(entries):
    data = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total_sessions": len(entries),
        "sessions": entries,
    }
    INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(INDEX_PATH, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return INDEX_PATH


def load_index():
    if not INDEX_PATH.exists():
        return None
    with open(INDEX_PATH, "r") as f:
        return json.load(f)


def keyword_search(query, entries=None):
    """Hybrid search: OR scoring with AND bonus."""
    if entries is None:
        data = load_index()
        if data is None:
            print("No index found. Run without --search first.", file=sys.stderr)
            sys.exit(1)
        entries = data["sessions"]

    q = query.lower()
    keywords = q.split()
    results = []

    for e in entries:
        searchable = " ".join([
            e.get("topic", ""),
            e.get("last_message", ""),
            e.get("project", ""),
            e.get("session_id", ""),
        ] + e.get("first_messages", [])
          + e.get("history_texts_sample", [])).lower()

        matched = 0
        score = 0
        for kw in keywords:
            count = searchable.count(kw)
            if count > 0:
                matched += 1
                score += count

        if matched > 0:
            score += matched * 5
            if matched == len(keywords):
                score += 20
            results.append((score, e))

    results.sort(key=lambda x: x[0], reverse=True)
    return results


def format_entry(e, numbered=True, idx=0):
    prefix = f"{idx}. " if numbered else ""
    when = e.get("modified_at_iso", "?")
    pid = e.get("project", "?")
    sid = e.get("session_id", "?")[:12]
    msgs = e.get("user_msg_count", 0)
    topic = e.get("topic", "(no topic)")[:120]
    return f"{prefix}[{when}] {pid}/{sid} ({msgs} msgs)\n   {topic}"


def main():
    if "--list" in sys.argv:
        data = load_index()
        if data is None:
            print("No index found. Run first to generate.", file=sys.stderr)
            sys.exit(1)
        print(f"Index: {data['generated_at']} — {data['total_sessions']} sessions\n")
        for i, e in enumerate(data["sessions"], 1):
            print(format_entry(e, idx=i))
        return

    if "--search" in sys.argv:
        idx = sys.argv.index("--search")
        if idx + 1 >= len(sys.argv):
            print("Usage: --search <query>", file=sys.stderr)
            sys.exit(1)
        query = sys.argv[idx + 1]
        results = keyword_search(query)
        if not results:
            print(f"No sessions match: {query}")
            return
        print(f"Found {len(results)} sessions for '{query}':\n")
        for i, (score, e) in enumerate(results, 1):
            print(format_entry(e, idx=i))
        return

    # Default: scan and build
    entries = scan_index()
    path = save_index(entries)
    print(f"Index built: {len(entries)} sessions")
    for i, e in enumerate(entries, 1):
        print(format_entry(e, idx=i))


if __name__ == "__main__":
    main()
