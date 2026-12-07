"""JavaScript <-> Python bridge API exposed via pywebview."""
from __future__ import annotations

import os
import re
import subprocess
import urllib.parse
import uuid
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any

import markdown
import webview

from config_manager import ConfigManager
from engine.exporter import (
    generate_handover_html,
    generate_report_csv,
    generate_report_markdown,
    save_export_file,
)
from engine.indexer import SearchAndStatsEngine, compute_analytics
from engine.reconciler import run_reconcile
from engine.updater import check_for_updates, download_and_launch_installer
from engine.watcher import WorkspaceWatcher
from parsers.frontmatter import normalize_local_path, toggle_checkbox_at_line, update_yaml_field_safely
from parsers.task_note import discover_task_notes, parse_task_note, render_task_html
from parsers.work_status import create_default_work_status_file, parse_work_status_file
from version import APP_VERSION


class MangoDashAPI:
    def __init__(self) -> None:
        self.cfg = ConfigManager()
        self._window: Any = None
        self._watcher = WorkspaceWatcher(self._notify_frontend_refresh)
        self._profile: dict[str, Any] = {}
        self._work_status: dict[str, Any] = {}
        self._tasks: list[dict[str, Any]] = []
        self._tasks_by_id: dict[str, dict[str, Any]] = {}
        self._meta: dict[str, Any] = {}
        self._indexer: SearchAndStatsEngine | None = None

    def attach_window(self, window: Any) -> None:
        self._window = window

    def shutdown(self) -> None:
        self._watcher.stop()

    def _notify_frontend_refresh(self) -> None:
        if self._window:
            try:
                self._window.evaluate_js("window.__mangoOnExternalChange && window.__mangoOnExternalChange()")
            except Exception:
                pass

    # ------------------------------------------------------------------
    # State loading & indexing
    # ------------------------------------------------------------------
    def get_state(self) -> dict[str, Any]:
        profile = self.cfg.load_skill_profile()
        ws_note_path = (profile.get("note", {}).get("work_system_note") or "").strip()
        inbox_folder = (profile.get("workspace", {}).get("inbox_folder") or "").strip()

        work_status = parse_work_status_file(ws_note_path)
        note_files = discover_task_notes(profile)

        db_path = self.cfg.get_index_db_path(profile)
        self._indexer = SearchAndStatsEngine(db_path)
        cached = self._indexer.load_cached_tasks(inbox_folder)

        tasks = []
        cache_dirty = len(cached) != len(note_files)
        for nf in note_files:
            try:
                st = nf.stat()
                key = str(nf)
                hit = cached.get(key)
                if hit and abs(hit[0] - st.st_mtime) < 1e-4 and hit[1] == st.st_size:
                    tasks.append(hit[2])
                else:
                    tasks.append(parse_task_note(nf, inbox_folder=inbox_folder, include_html=False))
                    cache_dirty = True
            except Exception:
                continue

        if cache_dirty:
            self._indexer.save_cached_tasks(tasks, inbox_folder)

        meta = self.cfg.load_dashboard_meta(profile)

        # Merge registered manuals + manuals found inside 업무현황.md
        merged_manuals = list(meta.get("manuals", []))
        existing_targets = {m.get("path_or_url", "").lower() for m in merged_manuals}
        for dm in work_status.get("doc_manuals", []):
            key = (dm.get("path_or_url") or "").lower()
            if key and key not in existing_targets:
                merged_manuals.append(
                    {
                        "id": f"doc-{uuid.uuid5(uuid.NAMESPACE_URL, key).hex[:8]}",
                        "title": dm.get("title", ""),
                        "work_area": dm.get("work_area", "공통"),
                        "category": "문서연결",
                        "path_or_url": dm.get("path_or_url", ""),
                        "version": "",
                        "updated_at": work_status.get("meta", {}).get("최종갱신일", ""),
                        "note": dm.get("note", ""),
                        "pinned": False,
                        "from_doc": True,
                    }
                )

        # Enrich manuals with file existence check
        for m in merged_manuals:
            target = m.get("path_or_url", "")
            if target.lower().startswith(("http://", "https://")):
                m["kind"] = "url"
                m["exists"] = True
            elif target:
                p = Path(target)
                m["kind"] = "folder" if p.is_dir() else "file"
                m["exists"] = p.exists()
            else:
                m["kind"] = "text"
                m["exists"] = False

        # Ensure work_areas also include any work_area appearing in tasks even if not in 업무현황.md
        known_areas = {wa["name"] for wa in work_status.get("work_areas", [])}
        extra_areas = []
        for t in tasks:
            wa = t["work_area"]
            if wa and wa not in known_areas and wa != "미분류":
                known_areas.add(wa)
                extra_areas.append(
                    {
                        "name": wa,
                        "path": "",
                        "folder_exists": False,
                        "description": "작업 노트에서 자동 감지된 업무 영역",
                        "cadence": "",
                        "outputs": "",
                        "auto_detected": True,
                    }
                )
        work_status["work_areas"] = work_status.get("work_areas", []) + extra_areas

        # Rebuild FTS5 search index only when files changed (or first run)
        if cache_dirty:
            self._indexer.rebuild_index(tasks, work_status, merged_manuals)

        analytics = compute_analytics(tasks)
        reconcile = run_reconcile(profile, work_status, tasks)

        # Start file watcher on key directories
        watch_paths = [
            profile.get("note", {}).get("folder", ""),
            ws_note_path,
            inbox_folder,
        ]
        self._watcher.start([p for p in watch_paths if p])

        self._profile = profile
        self._work_status = work_status
        self._tasks = tasks
        self._tasks_by_id = {t["id"]: t for t in tasks}
        self._meta = meta

        # Lightweight payload for snappy WebView bridge transfer
        ui_tasks = [{k: v for k, v in t.items() if k not in ("body_snippet", "rendered_html")} for t in tasks]
        ui_ws = {k: v for k, v in work_status.items() if k not in ("raw_markdown", "sections")}

        return {
            "app_version": APP_VERSION,
            "update_settings": self.cfg.get_update_settings(),
            "profile": profile,
            "profiles_info": self.cfg.list_profiles(),
            "theme": self.cfg.app_settings.get("theme", "light"),
            "work_status": ui_ws,
            "tasks": ui_tasks,
            "manuals": merged_manuals,
            "pins": meta.get("pins", []),
            "quick_notes": meta.get("quick_notes", []),
            "analytics": analytics,
            "reconcile": reconcile,
            "current_month": datetime.now().month,
            "today": datetime.now().strftime("%Y-%m-%d"),
        }

    def get_task_detail(self, task_id: str) -> dict[str, Any]:
        """Lazily render a single task note's Markdown body to HTML."""
        task = self._tasks_by_id.get(task_id)
        if not task:
            return {"ok": False, "html": "<p>작업을 찾을 수 없습니다.</p>"}
        p = Path(task["file_path"])
        if not p.exists():
            return {"ok": False, "html": "<p>작업 노트 파일을 찾을 수 없습니다.</p>"}
        return {"ok": True, "html": render_task_html(p)}

    # ------------------------------------------------------------------
    # Search
    # ------------------------------------------------------------------
    def search(self, query: str) -> list[dict[str, Any]]:
        if not self._indexer:
            return []
        return self._indexer.search(query, limit=40)

    # ------------------------------------------------------------------
    # OS Integration (Open files, folders, URLs, dialogs)
    # ------------------------------------------------------------------
    def open_path(self, path_or_url: str, mode: str = "default") -> dict[str, Any]:
        target = normalize_local_path(path_or_url or "")
        if not target:
            return {"ok": False, "error": "경로가 비어 있습니다."}
        try:
            if target.lower().startswith(("http://", "https://")):
                webbrowser.open(target)
                return {"ok": True}

            p = Path(target)
            if not p.exists():
                return {"ok": False, "error": f"경로를 찾을 수 없습니다: {target}"}

            if mode == "folder":
                if p.is_file():
                    subprocess.Popen(["explorer", f"/select,{p}"])
                else:
                    os.startfile(str(p))
                return {"ok": True}

            os.startfile(str(p))
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def pick_file(self, title: str = "파일 선택") -> str:
        if not self._window:
            return ""
        res = self._window.create_file_dialog(webview.OPEN_DIALOG, allow_multiple=False)
        if res and len(res) > 0:
            return str(res[0])
        return ""

    def pick_folder(self, title: str = "폴더 선택") -> str:
        if not self._window:
            return ""
        res = self._window.create_file_dialog(webview.FOLDER_DIALOG)
        if res and len(res) > 0:
            return str(res[0])
        return ""

    # ------------------------------------------------------------------
    # Manuals Registry (+ optional sync to 업무현황.md)
    # ------------------------------------------------------------------
    def add_manual(self, payload: dict[str, Any]) -> dict[str, Any]:
        meta = self.cfg.load_dashboard_meta(self._profile)
        entry = {
            "id": f"man-{uuid.uuid4().hex[:8]}",
            "title": (payload.get("title") or "").strip(),
            "work_area": (payload.get("work_area") or "공통").strip(),
            "category": (payload.get("category") or "업무 매뉴얼").strip(),
            "path_or_url": (payload.get("path_or_url") or "").strip(),
            "version": (payload.get("version") or "").strip(),
            "updated_at": datetime.now().strftime("%Y-%m-%d"),
            "note": (payload.get("note") or "").strip(),
            "pinned": bool(payload.get("pinned", False)),
        }
        if not entry["title"] and entry["path_or_url"]:
            entry["title"] = Path(entry["path_or_url"]).stem
        meta.setdefault("manuals", []).insert(0, entry)
        self.cfg.save_dashboard_meta(self._profile, meta)

        if payload.get("sync_to_doc"):
            self._append_manual_to_work_status(entry)

        return {"ok": True, "manual": entry}

    def delete_manual(self, manual_id: str) -> dict[str, Any]:
        meta = self.cfg.load_dashboard_meta(self._profile)
        before = len(meta.get("manuals", []))
        meta["manuals"] = [m for m in meta.get("manuals", []) if m.get("id") != manual_id]
        self.cfg.save_dashboard_meta(self._profile, meta)
        return {"ok": len(meta["manuals"]) < before}

    def toggle_manual_pin(self, manual_id: str) -> dict[str, Any]:
        meta = self.cfg.load_dashboard_meta(self._profile)
        for m in meta.get("manuals", []):
            if m.get("id") == manual_id:
                m["pinned"] = not bool(m.get("pinned"))
                self.cfg.save_dashboard_meta(self._profile, meta)
                return {"ok": True, "pinned": m["pinned"]}
        return {"ok": False}

    def read_manual_preview(self, path_str: str) -> dict[str, Any]:
        p = Path(path_str)
        if not p.exists() or not p.is_file():
            return {"ok": False, "error": "파일을 찾을 수 없습니다."}
        ext = p.suffix.lower()
        if ext in (".md", ".txt", ".yaml", ".yml", ".json"):
            text = p.read_text(encoding="utf-8", errors="replace")[:50000]
            if ext == ".md":
                html_out = markdown.markdown(text, extensions=["tables", "fenced_code", "nl2br"])
            else:
                html_out = f"<pre><code>{text}</code></pre>"
            return {"ok": True, "kind": "html", "title": p.name, "html": html_out}
        return {"ok": False, "error": f"{ext} 형식은 기본 프로그램으로 열어주세요."}

    def _append_manual_to_work_status(self, entry: dict[str, Any]) -> None:
        ws_path_str = (self._profile.get("note", {}).get("work_system_note") or "").strip()
        if not ws_path_str:
            return
        ws_path = Path(ws_path_str)
        if not ws_path.exists():
            return
        try:
            text = ws_path.read_text(encoding="utf-8")
            target = entry["path_or_url"]
            if target.lower().startswith(("http://", "https://")):
                link_md = f"[{entry['title']}]({target})"
            else:
                uri = "file:///" + urllib.parse.quote(target.replace("\\", "/"), safe="/:")
                link_md = f"[{entry['title']}](<{uri}>)"
            row = f"| {link_md} | {entry['work_area']} | {entry['note'] or entry['category']} |"

            # Find manual table heading if present
            m = re.search(r"(###[^\n]*매뉴얼[^\n]*\r?\n(?:\|[^\n]*\r?\n)+)", text)
            if m:
                block = m.group(1)
                if target not in block:
                    new_block = block.rstrip("\r\n") + "\n" + row + "\n"
                    text = text.replace(block, new_block, 1)
                    ws_path.write_text(text, encoding="utf-8")
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Safe Task Editing (Status & Checklist)
    # ------------------------------------------------------------------
    def update_task_status(self, task_id: str, new_status: str) -> dict[str, Any]:
        if new_status not in ("분석", "진행", "완료", "보류"):
            return {"ok": False, "error": "유효하지 않은 상태입니다."}
        task = self._tasks_by_id.get(task_id)
        if not task:
            return {"ok": False, "error": "작업을 찾을 수 없습니다."}
        p = Path(task["file_path"])
        if not p.exists():
            return {"ok": False, "error": "작업 노트 파일이 없습니다."}
        update_yaml_field_safely(p, "진행상태", new_status)
        return {"ok": True}

    def toggle_task_checkbox(self, task_id: str, line_no: int) -> dict[str, Any]:
        task = self._tasks_by_id.get(task_id)
        if not task:
            return {"ok": False, "error": "작업을 찾을 수 없습니다."}
        p = Path(task["file_path"])
        if not p.exists():
            return {"ok": False, "error": "작업 노트 파일이 없습니다."}
        new_state = toggle_checkbox_at_line(p, int(line_no))
        if new_state is None:
            return {"ok": False, "error": "체크박스 위치를 찾을 수 없습니다."}
        return {"ok": True, "done": new_state}

    def create_quick_task(self, title: str, work_area: str = "") -> dict[str, Any]:
        clean_title = re.sub(r'[\\/:*?"<>|]', "_", (title or "").strip())
        if not clean_title:
            return {"ok": False, "error": "작업명을 입력해 주세요."}

        yymmdd = datetime.now().strftime("%y%m%d")
        today_iso = datetime.now().strftime("%Y-%m-%d %H:%M")
        folder_name = f"{yymmdd} {clean_title}"

        inbox = (self._profile.get("workspace", {}).get("inbox_folder") or "").strip()
        note_folder = (self._profile.get("note", {}).get("folder") or "").strip()
        task_folder = ""

        if inbox:
            tf = Path(inbox) / folder_name
            tf.mkdir(parents=True, exist_ok=True)
            task_folder = str(tf)

        if note_folder:
            nf = Path(note_folder)
            nf.mkdir(parents=True, exist_ok=True)
            note_path = nf / f"{folder_name}.md"
        elif task_folder:
            note_path = Path(task_folder) / "작업노트.md"
        else:
            return {"ok": False, "error": "설정에서 작업 노트 폴더 또는 Inbox 폴더를 먼저 지정해 주세요."}

        if note_path.exists():
            return {"ok": False, "error": f"동일한 이름의 작업 노트가 이미 존재합니다: {note_path.name}"}

        content = f"""---
업무영역: "{work_area or '미분류'}"
작업폴더: "{task_folder}"
작업유형: "자체기획"
진행상태: "분석"
우선순위: "보통"
마감일시: "미정"
요청자: "자체"
요청경로: "자체"
요청일시: "{today_iso}"
제출처: "내부보관"
제출경로: "해당없음"
제출일시: ""
tags: []
---

## 업무 요약
- MangoDash에서 생성한 신규 작업.

## 할 일과 확인 사항
- [ ] 관련 자료 정리 및 세부 일정 확정

## 확정 사항과 근거
- 해당 없음

## 산출물과 참고 자료
| 파일명 | 버전 | 상태 | 비고 |
|---|---|---|---|

## 처리 이력
- {today_iso} | 생성 | MangoDash 빠른 작업 생성
"""
        note_path.write_text(content, encoding="utf-8")
        return {"ok": True, "note_path": str(note_path), "task_folder": task_folder}

    # ------------------------------------------------------------------
    # Pins & Quick Notes (Scratchpad)
    # ------------------------------------------------------------------
    def add_pin(self, title: str, path_or_url: str) -> dict[str, Any]:
        meta = self.cfg.load_dashboard_meta(self._profile)
        t = (path_or_url or "").strip()
        entry = {
            "id": f"pin-{uuid.uuid4().hex[:8]}",
            "title": (title or "").strip() or Path(t).name or t,
            "path_or_url": t,
            "kind": "url" if t.lower().startswith(("http://", "https://")) else "path",
        }
        meta.setdefault("pins", []).append(entry)
        self.cfg.save_dashboard_meta(self._profile, meta)
        return {"ok": True, "pin": entry}

    def delete_pin(self, pin_id: str) -> dict[str, Any]:
        meta = self.cfg.load_dashboard_meta(self._profile)
        meta["pins"] = [p for p in meta.get("pins", []) if p.get("id") != pin_id]
        self.cfg.save_dashboard_meta(self._profile, meta)
        return {"ok": True}

    def add_quick_note(self, text: str) -> dict[str, Any]:
        t = (text or "").strip()
        if not t:
            return {"ok": False}
        meta = self.cfg.load_dashboard_meta(self._profile)
        entry = {
            "id": f"qn-{uuid.uuid4().hex[:8]}",
            "text": t,
            "done": False,
            "created_at": datetime.now().strftime("%m-%d %H:%M"),
        }
        meta.setdefault("quick_notes", []).insert(0, entry)
        self.cfg.save_dashboard_meta(self._profile, meta)
        return {"ok": True, "note": entry}

    def toggle_quick_note(self, note_id: str) -> dict[str, Any]:
        meta = self.cfg.load_dashboard_meta(self._profile)
        for q in meta.get("quick_notes", []):
            if q.get("id") == note_id:
                q["done"] = not bool(q.get("done"))
                self.cfg.save_dashboard_meta(self._profile, meta)
                return {"ok": True}
        return {"ok": False}

    def delete_quick_note(self, note_id: str) -> dict[str, Any]:
        meta = self.cfg.load_dashboard_meta(self._profile)
        meta["quick_notes"] = [q for q in meta.get("quick_notes", []) if q.get("id") != note_id]
        self.cfg.save_dashboard_meta(self._profile, meta)
        return {"ok": True}

    # ------------------------------------------------------------------
    # Profile & Settings
    # ------------------------------------------------------------------
    def set_theme(self, theme: str) -> str:
        return self.cfg.set_theme(theme)

    def save_profile(self, updated: dict[str, Any]) -> dict[str, Any]:
        saved = self.cfg.save_skill_profile(updated)
        return {"ok": True, "profile": saved}

    def switch_profile(self, profile_id: str) -> dict[str, Any]:
        ok = self.cfg.switch_profile(profile_id)
        return {"ok": ok}

    def add_profile(self, payload: dict[str, Any]) -> dict[str, Any]:
        entry = self.cfg.add_profile(
            name=payload.get("name", ""),
            work_system_note=payload.get("work_system_note", ""),
            note_folder=payload.get("note_folder", ""),
            inbox_folder=payload.get("inbox_folder", ""),
            profile_yaml=payload.get("profile_yaml", ""),
        )
        return {"ok": True, "profile": entry}

    def delete_profile(self, profile_id: str) -> dict[str, Any]:
        return {"ok": self.cfg.delete_profile(profile_id)}

    def create_starter_work_status(self, folder_path: str) -> dict[str, Any]:
        if not folder_path:
            return {"ok": False, "error": "폴더를 선택해 주세요."}
        target = Path(folder_path) / "업무현황.md"
        if not target.exists():
            create_default_work_status_file(target, work_root=folder_path)
        updated = dict(self._profile)
        updated.setdefault("note", {})["work_system_note"] = str(target)
        self.cfg.save_skill_profile(updated)
        return {"ok": True, "path": str(target)}

    # ------------------------------------------------------------------
    # Export Reports & Handover Package
    # ------------------------------------------------------------------
    def export_report(self, period: str = "month", fmt: str = "md") -> dict[str, Any]:
        if not self._window:
            return {"ok": False, "error": "창이 초기화되지 않았습니다."}
        today = datetime.now().strftime("%y%m%d")
        ext = "csv" if fmt == "csv" else "md"
        default_name = f"업무실적리포트_{period}_{today}.{ext}"
        file_types = ("CSV 파일 (*.csv)",) if fmt == "csv" else ("Markdown 파일 (*.md)",)
        save_path = self._window.create_file_dialog(
            webview.SAVE_DIALOG, save_filename=default_name, file_types=file_types
        )
        if not save_path:
            return {"ok": False, "cancelled": True}
        if isinstance(save_path, (list, tuple)):
            save_path = save_path[0]

        if fmt == "csv":
            content = generate_report_csv(self._tasks, period=period)
        else:
            prof_name = self._profile.get("_meta", {}).get("active_profile_name", "")
            content = generate_report_markdown(self._tasks, period=period, profile_name=prof_name)

        out = save_export_file(Path(save_path), content)
        return {"ok": True, "path": out}

    def export_handover(self) -> dict[str, Any]:
        if not self._window:
            return {"ok": False, "error": "창이 초기화되지 않았습니다."}
        today = datetime.now().strftime("%y%m%d")
        save_path = self._window.create_file_dialog(
            webview.SAVE_DIALOG,
            save_filename=f"업무인수인계_브리핑_{today}.html",
            file_types=("HTML 문서 (*.html)",),
        )
        if not save_path:
            return {"ok": False, "cancelled": True}
        if isinstance(save_path, (list, tuple)):
            save_path = save_path[0]

        manuals = self._meta.get("manuals", [])
        html_doc = generate_handover_html(self._work_status, self._tasks, manuals)
        out = save_export_file(Path(save_path), html_doc)
        webbrowser.open(Path(out).as_uri())
        return {"ok": True, "path": out}

    # ------------------------------------------------------------------
    # App Updates
    # ------------------------------------------------------------------
    def check_update(self) -> dict[str, Any]:
        settings = self.cfg.get_update_settings()
        return check_for_updates(settings.get("update_url", ""))

    def save_update_settings(self, auto_check: bool, update_url: str) -> dict[str, Any]:
        saved = self.cfg.save_update_settings(auto_check, update_url)
        return {"ok": True, "update_settings": saved}

    def install_update(self, download_url: str = "", release_url: str = "") -> dict[str, Any]:
        if download_url and download_url.lower().endswith(".exe"):
            res = download_and_launch_installer(download_url)
            if res.get("ok") and self._window:
                # Close current app shortly after installer starts so in-place upgrade succeeds cleanly
                import threading

                def _close_later() -> None:
                    try:
                        self.shutdown()
                        self._window.destroy()
                    except Exception:
                        pass

                threading.Timer(1.2, _close_later).start()
            return res
        if release_url:
            webbrowser.open(release_url)
            return {"ok": True, "opened_browser": True}
        return {"ok": False, "error": "다운로드할 설치 파일 URL이 없습니다."}
