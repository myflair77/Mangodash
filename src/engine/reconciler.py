"""Real-time workspace & task consistency radar (Reconcile Engine)."""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any


def run_reconcile(
    profile: dict[str, Any],
    work_status: dict[str, Any],
    tasks: list[dict[str, Any]],
) -> dict[str, Any]:
    """Detect Inbox orphan folders, archive candidates, broken links, stale tasks, and table drift."""
    inbox_str = (profile.get("workspace", {}).get("inbox_folder") or "").strip()
    work_root = work_status.get("work_root") or ""

    orphan_inbox_folders: list[dict[str, Any]] = []
    archive_candidates: list[dict[str, Any]] = []
    broken_links: list[dict[str, Any]] = []
    stale_tasks: list[dict[str, Any]] = []
    status_mismatches: list[dict[str, Any]] = []
    cleanup_waiting: dict[str, Any] = {"path": "", "count": 0}

    # Map normalized task_folder -> task
    folder_to_task: dict[str, dict[str, Any]] = {}
    for t in tasks:
        if t.get("task_folder"):
            folder_to_task[os.path.normcase(os.path.abspath(t["task_folder"]))] = t

    # 1. Scan Inbox for orphan folders
    inbox_folder_count = 0
    if inbox_str and Path(inbox_str).exists():
        inbox_path = Path(inbox_str)
        for child in sorted(inbox_path.iterdir()):
            if not child.is_dir() or child.name.startswith("."):
                continue
            inbox_folder_count += 1
            norm = os.path.normcase(os.path.abspath(str(child)))
            if norm not in folder_to_task:
                # Also check if any task note title/stem matches folder name
                matched = any(t["file_name"].startswith(child.name) for t in tasks)
                if not matched:
                    orphan_inbox_folders.append(
                        {
                            "name": child.name,
                            "path": str(child),
                            "command": f'/작업분석 "{child}"',
                        }
                    )

    now_ts = time.time()
    stale_days_threshold = 14

    for t in tasks:
        # 2. Archive candidates: Completed but still in Inbox
        if t["status"] == "완료" and t.get("is_in_inbox"):
            archive_candidates.append(
                {
                    "id": t["id"],
                    "title": t["title"],
                    "work_area": t["work_area"],
                    "task_folder": t["task_folder"],
                    "command": f'/작업정리 "{t["task_folder"]}"',
                }
            )

        # 3. Broken task_folder or artifact links
        if t.get("task_folder") and not t.get("folder_exists"):
            broken_links.append(
                {
                    "id": t["id"],
                    "title": t["title"],
                    "kind": "작업폴더 없음",
                    "target": t["task_folder"],
                    "note_path": t["file_path"],
                }
            )
        for art in t.get("artifacts", []):
            if art.get("kind") == "path" and art.get("target") and not art.get("exists"):
                broken_links.append(
                    {
                        "id": t["id"],
                        "title": t["title"],
                        "kind": f"산출물 누락 ({art['name']})",
                        "target": art["target"],
                        "note_path": t["file_path"],
                    }
                )

        # 4. Stale active/hold tasks (not modified in >14 days)
        if t["status"] in ("분석", "진행", "보류"):
            age_days = int((now_ts - t.get("updated_ts", now_ts)) / 86400)
            if age_days >= stale_days_threshold:
                stale_tasks.append(
                    {
                        "id": t["id"],
                        "title": t["title"],
                        "status": t["status"],
                        "work_area": t["work_area"],
                        "age_days": age_days,
                        "updated_at": t["updated_at"],
                    }
                )

    # 5. Drift between 업무현황.md active_tasks_table and actual task notes
    if work_status.get("exists"):
        active_titles_in_doc = {row["title"] for row in work_status.get("active_tasks_table", [])}
        active_notes = [t for t in tasks if t["status"] in ("분석", "진행", "보류")]
        for t in active_notes:
            if not any(t["title"] in dt or dt in t["title"] for dt in active_titles_in_doc):
                status_mismatches.append(
                    {
                        "id": t["id"],
                        "title": t["title"],
                        "reason": f"작업 노트는 '{t['status']}' 상태이나 업무현황.md 진행 중 표에 없음",
                    }
                )
        for row in work_status.get("active_tasks_table", []):
            matched_done = next(
                (t for t in tasks if t["status"] == "완료" and (t["title"] in row["title"] or row["title"] in t["title"])),
                None,
            )
            if matched_done:
                status_mismatches.append(
                    {
                        "id": matched_done["id"],
                        "title": matched_done["title"],
                        "reason": "작업 노트는 '완료' 상태이나 업무현황.md 진행 중 표에 남아 있음",
                    }
                )

    # 6. Check 98. 정리대기(검토후삭제)
    if work_root:
        c_dir = Path(work_root) / "98. 정리대기(검토후삭제)"
        if c_dir.exists() and c_dir.is_dir():
            try:
                items = list(c_dir.iterdir())
                cleanup_waiting = {"path": str(c_dir), "count": len(items)}
            except Exception:
                pass

    total_issues = (
        len(orphan_inbox_folders)
        + len(archive_candidates)
        + len(broken_links)
        + len(stale_tasks)
        + len(status_mismatches)
    )

    return {
        "inbox_folder": inbox_str,
        "inbox_folder_count": inbox_folder_count,
        "total_issues": total_issues,
        "orphan_inbox_folders": orphan_inbox_folders,
        "archive_candidates": archive_candidates,
        "broken_links": broken_links,
        "stale_tasks": stale_tasks,
        "status_mismatches": status_mismatches,
        "cleanup_waiting": cleanup_waiting,
    }
