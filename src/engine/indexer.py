"""SQLite FTS5 global search index and analytics aggregator."""
from __future__ import annotations

import contextlib
import json
import sqlite3
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any


class SearchAndStatsEngine:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextlib.contextmanager
    def _connect(self):
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS search_docs USING fts5(
                    doc_id UNINDEXED,
                    kind UNINDEXED,
                    title,
                    subtitle,
                    tags,
                    content,
                    target_path UNINDEXED
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS task_cache (
                    file_path TEXT PRIMARY KEY,
                    mtime REAL NOT NULL,
                    file_size INTEGER NOT NULL,
                    inbox_folder TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                )
                """
            )

    def load_cached_tasks(self, inbox_folder: str) -> dict[str, tuple[float, int, dict[str, Any]]]:
        """Load cached parsed task records keyed by file_path."""
        cache: dict[str, tuple[float, int, dict[str, Any]]] = {}
        try:
            with self._connect() as conn:
                cur = conn.execute(
                    "SELECT file_path, mtime, file_size, payload_json FROM task_cache WHERE inbox_folder = ?",
                    (inbox_folder,),
                )
                for r in cur.fetchall():
                    cache[r["file_path"]] = (r["mtime"], r["file_size"], json.loads(r["payload_json"]))
        except Exception:
            pass
        return cache

    def save_cached_tasks(self, tasks: list[dict[str, Any]], inbox_folder: str) -> None:
        """Persist parsed task records to SQLite cache."""
        try:
            with self._connect() as conn:
                conn.execute("DELETE FROM task_cache")
                conn.executemany(
                    "INSERT INTO task_cache (file_path, mtime, file_size, inbox_folder, payload_json) VALUES (?, ?, ?, ?, ?)",
                    [
                        (
                            t["file_path"],
                            float(t.get("updated_ts", 0)),
                            int(t.get("file_size", 0)),
                            inbox_folder,
                            json.dumps(t, ensure_ascii=False),
                        )
                        for t in tasks
                    ],
                )
        except Exception:
            pass

    def rebuild_index(
        self,
        tasks: list[dict[str, Any]],
        work_status: dict[str, Any],
        manuals: list[dict[str, Any]],
    ) -> None:
        rows: list[tuple[str, str, str, str, str, str, str]] = []

        for t in tasks:
            rows.append(
                (
                    t["id"],
                    "task",
                    t["title"],
                    f"{t['work_area']} · {t['status']} · {t['priority']}",
                    " ".join(t.get("tags", [])),
                    f"{t.get('requester', '')} {t.get('submit_target', '')} {t.get('body_snippet', '')}",
                    t["file_path"],
                )
            )

        for wa in work_status.get("work_areas", []):
            rows.append(
                (
                    wa["name"],
                    "work_area",
                    wa["name"],
                    wa.get("cadence", ""),
                    "",
                    f"{wa.get('description', '')} {wa.get('outputs', '')}",
                    wa.get("path", ""),
                )
            )

        for m in manuals:
            extra_text = ""
            p_str = m.get("path_or_url", "")
            if p_str and not p_str.lower().startswith(("http://", "https://")):
                p = Path(p_str)
                if p.exists() and p.is_file() and p.suffix.lower() in (".md", ".txt", ".yaml", ".yml"):
                    try:
                        extra_text = p.read_text(encoding="utf-8", errors="ignore")[:4000]
                    except Exception:
                        pass
            rows.append(
                (
                    m.get("id", m.get("title", "")),
                    "manual",
                    m.get("title", ""),
                    f"{m.get('work_area', '')} · {m.get('category', '매뉴얼')}",
                    m.get("category", ""),
                    f"{m.get('note', '')} {extra_text}",
                    p_str,
                )
            )

        for s in work_status.get("systems", []):
            rows.append(
                (
                    s["name"],
                    "system",
                    s["name"],
                    s.get("purpose", ""),
                    "시스템",
                    s.get("access", ""),
                    s.get("url", ""),
                )
            )

        for c in work_status.get("contacts", []):
            rows.append(
                (
                    c["org"],
                    "contact",
                    c["org"],
                    c.get("role", ""),
                    "협업처",
                    c.get("contact", ""),
                    "",
                )
            )

        for cal in work_status.get("annual_calendar", []):
            rows.append(
                (
                    f"cal-{cal['month_label']}-{cal['tasks'][:20]}",
                    "calendar",
                    f"[{cal['month_label']}] {cal['tasks']}",
                    cal.get("system_channel", ""),
                    "정기업무",
                    cal.get("ref_label", ""),
                    cal.get("ref_path", ""),
                )
            )

        with self._connect() as conn:
            conn.execute("DELETE FROM search_docs")
            conn.executemany(
                "INSERT INTO search_docs (doc_id, kind, title, subtitle, tags, content, target_path) VALUES (?, ?, ?, ?, ?, ?, ?)",
                rows,
            )

    def search(self, query: str, limit: int = 30) -> list[dict[str, Any]]:
        q = (query or "").strip()
        if not q:
            return []
        # Escape FTS5 special chars and use prefix matching per token
        tokens = [t.replace('"', "").replace("'", "") for t in q.split() if t.strip()]
        if not tokens:
            return []
        fts_query = " AND ".join(f'"{t}"*' for t in tokens)

        try:
            with self._connect() as conn:
                cur = conn.execute(
                    """
                    SELECT doc_id, kind, title, subtitle, tags, target_path,
                           snippet(search_docs, 5, '<mark>', '</mark>', '...', 18) AS snippet
                    FROM search_docs
                    WHERE search_docs MATCH ?
                    ORDER BY rank
                    LIMIT ?
                    """,
                    (fts_query, limit),
                )
                return [dict(r) for r in cur.fetchall()]
        except Exception:
            # Fallback LIKE search
            like_q = f"%{q}%"
            with self._connect() as conn:
                cur = conn.execute(
                    """
                    SELECT doc_id, kind, title, subtitle, tags, target_path,
                           substr(content, 1, 140) AS snippet
                    FROM search_docs
                    WHERE title LIKE ? OR content LIKE ? OR tags LIKE ? OR subtitle LIKE ?
                    LIMIT ?
                    """,
                    (like_q, like_q, like_q, like_q, limit),
                )
                return [dict(r) for r in cur.fetchall()]


def compute_analytics(tasks: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute summary KPIs and distributions from parsed task notes."""
    status_counts = Counter(t["status"] for t in tasks)
    area_counts = Counter(t["work_area"] for t in tasks)
    type_counts = Counter(t["task_type"] for t in tasks)
    req_channel_counts = Counter(t["request_channel"] or "미기재" for t in tasks)
    priority_counts = Counter(t["priority"] for t in tasks)
    tag_counts = Counter(tag for t in tasks for tag in t.get("tags", []))

    monthly_done: Counter[str] = Counter()
    on_time = 0
    with_deadline_done = 0

    for t in tasks:
        if t["status"] == "완료":
            ref_date = t.get("submitted_at") or t.get("updated_at") or ""
            ym = ref_date[:7] if len(ref_date) >= 7 else "기타"
            monthly_done[ym] += 1
            if t.get("deadline") and t["deadline"] not in ("미정", "없음") and t.get("submitted_at"):
                with_deadline_done += 1
                if t["submitted_at"][:10] <= t["deadline"][:10]:
                    on_time += 1

    # Aggregate contacts from tasks (requester / submit_target)
    partner_tasks: dict[str, list[dict[str, str]]] = {}
    for t in tasks:
        for party in (t.get("requester", ""), t.get("submit_target", "")):
            p = party.strip()
            if not p or p in ("자체", "내부보관", "해당없음", "미정"):
                continue
            partner_tasks.setdefault(p, []).append(
                {
                    "id": t["id"],
                    "title": t["title"],
                    "status": t["status"],
                    "updated_at": t["updated_at"],
                }
            )

    overdue_count = sum(1 for t in tasks if t["dday"]["urgency"] == "overdue")
    due_soon_count = sum(1 for t in tasks if t["dday"]["urgency"] in ("today", "soon"))
    unsubmitted_active = sum(
        1 for t in tasks if t["status"] != "완료" and t.get("is_unsubmitted")
    )

    return {
        "total": len(tasks),
        "status_counts": dict(status_counts),
        "overdue_count": overdue_count,
        "due_soon_count": due_soon_count,
        "unsubmitted_active": unsubmitted_active,
        "by_work_area": area_counts.most_common(12),
        "by_task_type": type_counts.most_common(),
        "by_request_channel": req_channel_counts.most_common(10),
        "by_priority": dict(priority_counts),
        "top_tags": tag_counts.most_common(15),
        "monthly_done": sorted(monthly_done.items())[-12:],
        "on_time_rate": round((on_time / with_deadline_done) * 100, 1) if with_deadline_done else None,
        "partner_history": [
            {"partner": k, "count": len(v), "tasks": v[:6]}
            for k, v in sorted(partner_tasks.items(), key=lambda x: len(x[1]), reverse=True)[:20]
        ],
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
