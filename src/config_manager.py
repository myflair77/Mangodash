"""Configuration manager for MangoDash.

Reads and safely updates:
1. ~/.config/task-skills/profile.yaml (shared with the 5 task skills)
2. App-level settings (%APPDATA%/MangoDash/app-settings.json)
3. Workspace metadata (<work_root>/.work-dashboard/dashboard.yaml)
"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from version import DEFAULT_UPDATE_URL

DEFAULT_SKILL_PROFILE_PATH = Path.home() / ".config" / "task-skills" / "profile.yaml"


def get_app_data_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    d = Path(base) / "MangoDash"
    d.mkdir(parents=True, exist_ok=True)
    return d


def default_profile() -> dict[str, Any]:
    return {
        "version": 1,
        "user": {
            "org_name": "",
            "team_short_name": "",
            "role_context": "",
        },
        "workspace": {
            "inbox_folder": "",
            "archive_roots": [],
        },
        "note": {
            "mode": "central",
            "viewer": "mangomd",
            "folder": "",
            "per_task_filename": "작업노트.md",
            "template_path": "",
            "work_system_note": "",
            "tag_limit": "3-5",
            "preferred_tags": [],
            "sections": [
                "업무 요약",
                "할 일과 확인 사항",
                "확정 사항과 근거",
                "산출물과 참고 자료",
                "처리 이력",
            ],
        },
        "naming": {
            "folder_rule": "YYMMDD {제목}",
            "file_rule": "{원본명}({약칭}) v{버전}({YYMMDD})",
            "save_in_same_folder": True,
        },
        "channels": {
            "allowed": ["이메일", "사내메신저", "협업툴", "구두", "공문"],
            "aliases": {"전화": "구두", "메일": "이메일"},
        },
        "recipient_format": "{기관/회사} {부서}({담당자})",
        "agent_behavior": {
            "rename_chat_on_folder": True,
            "confirm_before_computer_use": True,
        },
        "custom_rules": [],
    }


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(result.get(k), dict):
            result[k] = deep_merge(result[k], v)
        else:
            result[k] = v
    return result


class ConfigManager:
    def __init__(self) -> None:
        self.app_dir = get_app_data_dir()
        self.app_settings_path = self.app_dir / "app-settings.json"
        self.app_settings = self._load_app_settings()

    def _load_app_settings(self) -> dict[str, Any]:
        default = {
            "theme": "light",
            "auto_check_updates": True,
            "update_url": DEFAULT_UPDATE_URL,
            "active_profile_id": "default",
            "profiles": [
                {
                    "id": "default",
                    "name": "기본 업무 프로필",
                    "profile_yaml": str(DEFAULT_SKILL_PROFILE_PATH),
                    "work_system_note_override": "",
                    "note_folder_override": "",
                    "inbox_folder_override": "",
                }
            ],
        }
        if not self.app_settings_path.exists():
            return default
        try:
            loaded = json.loads(self.app_settings_path.read_text(encoding="utf-8"))
            merged = deep_merge(default, loaded)
            if not merged.get("profiles"):
                merged["profiles"] = default["profiles"]
            return merged
        except Exception:
            return default

    def save_app_settings(self) -> None:
        self.app_settings_path.write_text(
            json.dumps(self.app_settings, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def get_active_profile_entry(self) -> dict[str, Any]:
        active_id = self.app_settings.get("active_profile_id", "default")
        for p in self.app_settings.get("profiles", []):
            if p.get("id") == active_id:
                return p
        return self.app_settings["profiles"][0]

    def set_theme(self, theme: str) -> str:
        self.app_settings["theme"] = "dark" if theme == "dark" else "light"
        self.save_app_settings()
        return self.app_settings["theme"]

    def get_update_settings(self) -> dict[str, Any]:
        return {
            "auto_check_updates": bool(self.app_settings.get("auto_check_updates", True)),
            "update_url": str(self.app_settings.get("update_url") or DEFAULT_UPDATE_URL),
        }

    def save_update_settings(self, auto_check: bool, update_url: str) -> dict[str, Any]:
        self.app_settings["auto_check_updates"] = bool(auto_check)
        self.app_settings["update_url"] = (update_url or "").strip() or DEFAULT_UPDATE_URL
        self.save_app_settings()
        return self.get_update_settings()

    def list_profiles(self) -> dict[str, Any]:
        return {
            "active_profile_id": self.app_settings.get("active_profile_id", "default"),
            "profiles": self.app_settings.get("profiles", []),
        }

    def switch_profile(self, profile_id: str) -> bool:
        for p in self.app_settings.get("profiles", []):
            if p.get("id") == profile_id:
                self.app_settings["active_profile_id"] = profile_id
                self.save_app_settings()
                return True
        return False

    def add_profile(
        self,
        name: str,
        work_system_note: str = "",
        note_folder: str = "",
        inbox_folder: str = "",
        profile_yaml: str = "",
    ) -> dict[str, Any]:
        entry = {
            "id": f"prof-{uuid.uuid4().hex[:8]}",
            "name": name.strip() or "새 워크스페이스",
            "profile_yaml": profile_yaml.strip(),
            "work_system_note_override": work_system_note.strip(),
            "note_folder_override": note_folder.strip(),
            "inbox_folder_override": inbox_folder.strip(),
        }
        self.app_settings.setdefault("profiles", []).append(entry)
        self.app_settings["active_profile_id"] = entry["id"]
        self.save_app_settings()
        return entry

    def delete_profile(self, profile_id: str) -> bool:
        if profile_id == "default":
            return False
        profiles = self.app_settings.get("profiles", [])
        new_list = [p for p in profiles if p.get("id") != profile_id]
        if len(new_list) == len(profiles):
            return False
        self.app_settings["profiles"] = new_list
        if self.app_settings.get("active_profile_id") == profile_id:
            self.app_settings["active_profile_id"] = "default"
        self.save_app_settings()
        return True

    def get_profile_yaml_path(self) -> Path:
        entry = self.get_active_profile_entry()
        raw = (entry.get("profile_yaml") or "").strip()
        if raw:
            return Path(os.path.expandvars(os.path.expanduser(raw)))
        return DEFAULT_SKILL_PROFILE_PATH

    def load_skill_profile(self) -> dict[str, Any]:
        entry = self.get_active_profile_entry()
        path = self.get_profile_yaml_path()
        profile = default_profile()
        exists = False
        if path.exists():
            try:
                data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
                if isinstance(data, dict):
                    profile = deep_merge(profile, data)
                    exists = True
            except Exception:
                pass

        # Apply profile entry overrides (for standalone / multi-workspace)
        if entry.get("work_system_note_override"):
            profile["note"]["work_system_note"] = entry["work_system_note_override"]
        if entry.get("note_folder_override"):
            profile["note"]["folder"] = entry["note_folder_override"]
        if entry.get("inbox_folder_override"):
            profile["workspace"]["inbox_folder"] = entry["inbox_folder_override"]

        profile["_meta"] = {
            "profile_yaml_path": str(path),
            "profile_yaml_exists": exists,
            "active_profile_id": entry.get("id", "default"),
            "active_profile_name": entry.get("name", "기본 업무 프로필"),
        }
        return profile

    def save_skill_profile(self, updated: dict[str, Any]) -> dict[str, Any]:
        """Safely save profile.yaml preserving unknown keys."""
        path = self.get_profile_yaml_path()
        existing: dict[str, Any] = {}
        if path.exists():
            try:
                loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    existing = loaded
            except Exception:
                existing = {}

        clean_update = {k: v for k, v in updated.items() if not k.startswith("_")}
        merged = deep_merge(existing or default_profile(), clean_update)

        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            yaml.safe_dump(merged, allow_unicode=True, sort_keys=False, width=120),
            encoding="utf-8",
        )
        return self.load_skill_profile()

    def get_dashboard_meta_path(self, profile: dict[str, Any]) -> Path:
        """Store dashboard-specific metadata (manuals, pins, quick_notes) near work_system_note or app_dir."""
        ws_note = (profile.get("note", {}).get("work_system_note") or "").strip()
        if ws_note:
            p = Path(ws_note)
            if p.parent.exists():
                meta_dir = p.parent / ".work-dashboard"
                try:
                    meta_dir.mkdir(parents=True, exist_ok=True)
                    return meta_dir / "dashboard.yaml"
                except Exception:
                    pass
        active_id = profile.get("_meta", {}).get("active_profile_id", "default")
        return self.app_dir / f"dashboard-{active_id}.yaml"

    def load_dashboard_meta(self, profile: dict[str, Any]) -> dict[str, Any]:
        path = self.get_dashboard_meta_path(profile)
        default = {
            "version": 1,
            "manuals": [],
            "pins": [],
            "quick_notes": [],
            "saved_views": [],
        }
        if not path.exists():
            return default
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            if isinstance(data, dict):
                return deep_merge(default, data)
        except Exception:
            pass
        return default

    def save_dashboard_meta(self, profile: dict[str, Any], meta: dict[str, Any]) -> dict[str, Any]:
        path = self.get_dashboard_meta_path(profile)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            yaml.safe_dump(meta, allow_unicode=True, sort_keys=False, width=120),
            encoding="utf-8",
        )
        return meta

    def get_index_db_path(self, profile: dict[str, Any]) -> Path:
        active_id = profile.get("_meta", {}).get("active_profile_id", "default")
        return self.app_dir / f"index-{active_id}.db"

    @staticmethod
    def now_str() -> str:
        return datetime.now().strftime("%Y-%m-%d %H:%M")
