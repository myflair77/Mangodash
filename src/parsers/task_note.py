"""Parser for task notes (*.md) following the note-protocol 13-property YAML standard."""
from __future__ import annotations

import hashlib
import os
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

import markdown

from .frontmatter import (
    CHECKBOX_RE,
    extract_links,
    normalize_local_path,
    parse_markdown_tables,
    split_frontmatter,
    split_h2_sections,
    strip_md_inline,
)

DATE_PREFIX_RE = re.compile(r"^(\d{6})\s+(.+)$")
ISO_DATE_RE = re.compile(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})")

EXCLUDED_DIRS = {
    ".git",
    ".obsidian",
    ".venv",
    "node_modules",
    "__pycache__",
    ".work-dashboard",
    "98. 정리대기(검토후삭제)",
}


def _parse_date(value: str) -> date | None:
    if not value:
        return None
    s = str(value).strip()
    if s in ("미정", "없음", "해당없음", "-"):
        return None
    m = ISO_DATE_RE.search(s)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    return None


def _compute_dday(deadline_str: str, status: str) -> dict[str, Any]:
    if status == "완료":
        return {"days": None, "label": "완료", "urgency": "done"}
    dt = _parse_date(deadline_str)
    if not dt:
        return {"days": None, "label": "기한 미정", "urgency": "none"}
    diff = (dt - date.today()).days
    if diff < 0:
        return {"days": diff, "label": f"D+{abs(diff)} 지연", "urgency": "overdue"}
    if diff == 0:
        return {"days": 0, "label": "D-Day", "urgency": "today"}
    if diff <= 3:
        return {"days": diff, "label": f"D-{diff}", "urgency": "soon"}
    if diff <= 7:
        return {"days": diff, "label": f"D-{diff}", "urgency": "week"}
    return {"days": diff, "label": f"D-{diff}", "urgency": "normal"}


def _as_str(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, list):
        return ", ".join(str(x) for x in val if x is not None)
    return str(val).strip()


def _as_tags(val: Any) -> list[str]:
    if not val:
        return []
    if isinstance(val, list):
        return [str(x).strip().lstrip("#") for x in val if str(x).strip()]
    return [x.strip().lstrip("#") for x in str(val).split(",") if x.strip()]


def parse_task_note(
    file_path: Path,
    inbox_folder: str = "",
    include_html: bool = False,
    max_scan_bytes: int = 131072,
) -> dict[str, Any]:
    """Parse a single task note Markdown file into a normalized DB record.

    By default (`include_html=False`), skips full Markdown->HTML rendering and caps
    huge files (e.g. embedded base64 images) for fast list/index loading.
    """
    stat = file_path.stat()
    if include_html or stat.st_size <= max_scan_bytes:
        raw = file_path.read_text(encoding="utf-8", errors="replace")
    else:
        with file_path.open("rb") as fh:
            raw = fh.read(max_scan_bytes).decode("utf-8", errors="replace")

    meta, body, body_start_line = split_frontmatter(raw)
    mtime_dt = datetime.fromtimestamp(stat.st_mtime)

    stem = file_path.stem
    m_prefix = DATE_PREFIX_RE.match(stem)
    date_code = m_prefix.group(1) if m_prefix else ""
    display_title = m_prefix.group(2) if m_prefix else stem

    status = _as_str(meta.get("진행상태")) or "분석"
    if status not in ("분석", "진행", "완료", "보류"):
        if "완료" in status:
            status = "완료"
        elif "보류" in status:
            status = "보류"
        elif "진행" in status:
            status = "진행"
        else:
            status = "분석"

    priority = _as_str(meta.get("우선순위")) or "보통"
    task_folder = normalize_local_path(_as_str(meta.get("작업폴더")))
    if not task_folder and file_path.name.lower() in ("작업노트.md", "task-note.md"):
        task_folder = str(file_path.parent)

    deadline = _as_str(meta.get("마감일시"))
    submitted_at = _as_str(meta.get("제출일시"))
    submit_target = _as_str(meta.get("제출처"))
    submit_channel = _as_str(meta.get("제출경로"))
    requester = _as_str(meta.get("요청자"))
    request_channel = _as_str(meta.get("요청경로"))
    requested_at = _as_str(meta.get("요청일시"))
    work_area = _as_str(meta.get("업무영역")) or "미분류"
    task_type = _as_str(meta.get("작업유형")) or "요청대응"
    tags = _as_tags(meta.get("tags"))

    # Parse body sections & checkboxes
    sections = split_h2_sections(body)
    summary_text = ""
    checklist: list[dict[str, Any]] = []
    artifacts: list[dict[str, Any]] = []
    references: list[dict[str, Any]] = []
    history: list[str] = []

    current_sec = ""
    for offset, line in enumerate(body.splitlines()):
        abs_line = body_start_line + offset
        if line.startswith("## "):
            current_sec = line[3:].strip()
            continue
        cb_m = CHECKBOX_RE.match(line)
        if cb_m:
            checklist.append(
                {
                    "line_no": abs_line,
                    "done": cb_m.group(2).lower() == "x",
                    "text": strip_md_inline(cb_m.group(4)),
                    "section": current_sec,
                }
            )

    for sec in sections:
        stitle = sec["title"]
        scontent = sec["content"]
        if "요약" in stitle:
            summary_text = scontent
        elif "산출물" in stitle or "참고" in stitle:
            tables = parse_markdown_tables(scontent)
            for t in tables:
                h_str = " ".join(t["headers"])
                is_ref = "용도" in h_str or "참고" in h_str
                for r in t["rows"]:
                    first_cell = next(iter(r.values()), "")
                    links = extract_links(first_cell)
                    if not links:
                        for v in r.values():
                            links = extract_links(v)
                            if links:
                                break
                    target = links[0]["target"] if links else ""
                    kind = links[0]["kind"] if links else "text"
                    exists = True
                    if kind == "path" and target:
                        exists = Path(target).exists()
                    entry = {
                        "name": strip_md_inline(first_cell),
                        "target": target,
                        "kind": kind,
                        "exists": exists,
                        "meta": " · ".join(
                            strip_md_inline(v) for k, v in list(r.items())[1:] if strip_md_inline(v)
                        ),
                    }
                    if is_ref:
                        references.append(entry)
                    else:
                        artifacts.append(entry)
        elif "이력" in stitle:
            for line in scontent.splitlines():
                ls = line.strip()
                if ls.startswith(("-", "*")):
                    history.append(strip_md_inline(ls[1:].strip()))

    done_count = sum(1 for c in checklist if c["done"])
    total_count = len(checklist)

    # Check if folder is inside inbox
    is_in_inbox = False
    if inbox_folder and task_folder:
        try:
            inb = os.path.normcase(os.path.abspath(inbox_folder))
            tf = os.path.normcase(os.path.abspath(task_folder))
            is_in_inbox = tf.startswith(inb + os.sep) or tf == inb
        except Exception:
            pass

    folder_exists = bool(task_folder and Path(task_folder).exists())
    dday = _compute_dday(deadline, status)
    is_unsubmitted = (
        not submitted_at
        and submit_target not in ("내부보관", "해당없음")
        and submit_channel not in ("해당없음",)
    )

    task_id = hashlib.md5(str(file_path).lower().encode("utf-8")).hexdigest()[:12]

    return {
        "id": task_id,
        "file_path": str(file_path),
        "file_name": file_path.name,
        "date_code": date_code,
        "title": display_title,
        "work_area": work_area,
        "task_folder": task_folder,
        "folder_exists": folder_exists,
        "is_in_inbox": is_in_inbox,
        "task_type": task_type,
        "status": status,
        "priority": priority,
        "deadline": deadline,
        "dday": dday,
        "requester": requester,
        "request_channel": request_channel,
        "requested_at": requested_at,
        "submit_target": submit_target,
        "submit_channel": submit_channel,
        "submitted_at": submitted_at,
        "is_unsubmitted": is_unsubmitted,
        "tags": tags,
        "summary": summary_text[:500],
        "checklist": checklist,
        "checklist_done": done_count,
        "checklist_total": total_count,
        "artifacts": artifacts,
        "references": references,
        "history": history[:30],
        "updated_at": mtime_dt.strftime("%Y-%m-%d %H:%M"),
        "updated_ts": stat.st_mtime,
        "file_size": stat.st_size,
        "body_snippet": body[:4000],
        "rendered_html": (
            markdown.markdown(body, extensions=["tables", "fenced_code", "nl2br", "sane_lists"])
            if include_html
            else ""
        ),
    }


def render_task_html(file_path: Path, max_render_bytes: int = 512000) -> str:
    """Lazily render a single task note's Markdown body to HTML when opened in the drawer."""
    stat = file_path.stat()
    if stat.st_size <= max_render_bytes:
        raw = file_path.read_text(encoding="utf-8", errors="replace")
        truncated = False
    else:
        with file_path.open("rb") as fh:
            raw = fh.read(max_render_bytes).decode("utf-8", errors="replace")
        truncated = True
    _, body, _ = split_frontmatter(raw)
    # Strip huge inline base64 data URIs from drawer preview so WebView stays snappy
    body_clean = re.sub(r"!\[([^\]]*)\]\(data:image/[^)]+\)", r"*[임베디드 이미지 생략: \1 — 원문 열기로 확인]*", body)
    html_out = markdown.markdown(body_clean, extensions=["tables", "fenced_code", "nl2br", "sane_lists"])
    if truncated:
        html_out += "<p style='color:var(--text-muted);font-size:12px;'>※ 대용량 노트여서 앞부분만 미리 표시했습니다. 전체 내용은 상단 '노트 원문 열기'로 확인하세요.</p>"
    return html_out


def discover_task_notes(profile: dict[str, Any]) -> list[Path]:
    """Discover task note .md files according to profile.yaml (central & per-task)."""
    note_cfg = profile.get("note", {})
    ws_cfg = profile.get("workspace", {})
    mode = (note_cfg.get("mode") or "central").lower()
    note_folder = (note_cfg.get("folder") or "").strip()
    ws_note = (note_cfg.get("work_system_note") or "").strip()
    ws_note_norm = os.path.normcase(os.path.abspath(ws_note)) if ws_note else ""

    found: dict[str, Path] = {}

    def _add(p: Path) -> None:
        norm = os.path.normcase(os.path.abspath(str(p)))
        if norm == ws_note_norm:
            return
        if p.name.lower().startswith(("folder-plan-draft", "folder-migration-log", "readme")):
            return
        found[norm] = p

    # 1. Central note folder
    if note_folder:
        nf = Path(note_folder)
        if nf.exists() and nf.is_dir():
            for p in nf.rglob("*.md"):
                if any(part in EXCLUDED_DIRS for part in p.parts):
                    continue
                _add(p)

    # 2. Per-task notes inside inbox and archive roots (always scan if mode == per-task or no central notes)
    per_task_name = (note_cfg.get("per_task_filename") or "작업노트.md").strip()
    if mode == "per-task" or not found:
        roots: list[Path] = []
        inbox = (ws_cfg.get("inbox_folder") or "").strip()
        if inbox and Path(inbox).exists():
            roots.append(Path(inbox))
        for ar in ws_cfg.get("archive_roots") or []:
            if ar and Path(ar).exists():
                roots.append(Path(ar))

        for root in roots:
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [d for d in dirnames if d not in EXCLUDED_DIRS]
                depth = len(Path(dirpath).relative_to(root).parts)
                if depth > 4:
                    dirnames.clear()
                    continue
                for fn in filenames:
                    if not fn.lower().endswith(".md"):
                        continue
                    if fn == per_task_name or (
                        per_task_name == "{폴더명}.md" and fn == f"{Path(dirpath).name}.md"
                    ):
                        _add(Path(dirpath) / fn)

    return sorted(found.values(), key=lambda p: p.stat().st_mtime, reverse=True)
