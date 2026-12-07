"""Non-blocking update checker & Windows installer downloader.

Supports:
1. GitHub Releases API: https://api.github.com/repos/<owner>/<repo>/releases/latest
2. Custom JSON manifest: {"version": "0.2.0", "download_url": "...", "release_url": "...", "notes": "..."}
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from version import APP_NAME, APP_VERSION, DEFAULT_UPDATE_URL


def parse_semver(ver: str) -> tuple[int, ...]:
    cleaned = re.sub(r"^[^0-9]*", "", (ver or "").strip())
    nums = [int(x) for x in re.findall(r"\d+", cleaned)[:4]]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums)


def is_newer_version(latest: str, current: str = APP_VERSION) -> bool:
    return parse_semver(latest) > parse_semver(current)


def check_for_updates(update_url: str = "", timeout: float = 5.0) -> dict[str, Any]:
    url = (update_url or DEFAULT_UPDATE_URL).strip()
    if not url:
        return {"ok": False, "has_update": False, "current_version": APP_VERSION, "error": "업데이트 URL이 비어 있습니다."}

    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"{APP_NAME}/{APP_VERSION}",
            "Accept": "application/vnd.github+json, application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {
                "ok": True,
                "has_update": False,
                "current_version": APP_VERSION,
                "latest_version": APP_VERSION,
                "status": "no_release_yet",
                "message": "아직 게시된 배포 버전이 없습니다.",
            }
        return {"ok": False, "has_update": False, "current_version": APP_VERSION, "error": f"HTTP {exc.code}"}
    except Exception as exc:
        return {"ok": False, "has_update": False, "current_version": APP_VERSION, "error": str(exc)}

    # Parse either GitHub Release schema or custom release.json schema
    if "tag_name" in data:
        latest = str(data.get("tag_name") or "").lstrip("vV").strip()
        release_url = str(data.get("html_url") or "")
        notes = str(data.get("body") or "")
        download_url = ""
        for asset in data.get("assets") or []:
            name = str(asset.get("name") or "")
            if name.lower().endswith(".exe") and "setup" in name.lower():
                download_url = str(asset.get("browser_download_url") or "")
                break
        if not download_url:
            for asset in data.get("assets") or []:
                if str(asset.get("name") or "").lower().endswith(".exe"):
                    download_url = str(asset.get("browser_download_url") or "")
                    break
    else:
        latest = str(data.get("version") or "").lstrip("vV").strip()
        download_url = str(data.get("download_url") or data.get("url") or "")
        release_url = str(data.get("release_url") or download_url)
        notes = str(data.get("notes") or data.get("changelog") or "")

    if not latest:
        return {"ok": False, "has_update": False, "current_version": APP_VERSION, "error": "버전 정보를 파싱할 수 없습니다."}

    has_update = is_newer_version(latest, APP_VERSION)
    return {
        "ok": True,
        "has_update": has_update,
        "current_version": APP_VERSION,
        "latest_version": latest,
        "download_url": download_url,
        "release_url": release_url,
        "notes": notes[:2000],
    }


def download_and_launch_installer(download_url: str) -> dict[str, Any]:
    """Download the Setup .exe into temp folder and launch it for seamless in-place upgrade."""
    url = (download_url or "").strip()
    if not url.lower().startswith(("http://", "https://")):
        return {"ok": False, "error": "유효한 다운로드 URL이 아닙니다."}

    fname = Path(url.split("?")[0]).name or "MangoDash-Setup.exe"
    if not fname.lower().endswith(".exe"):
        fname = "MangoDash-Setup.exe"

    target = Path(tempfile.gettempdir()) / fname
    req = urllib.request.Request(url, headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp, target.open("wb") as fh:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                fh.write(chunk)
        # Launch installer (Inno Setup preserves installation dir & shortcuts automatically)
        subprocess.Popen([str(target)], close_fds=True)
        return {"ok": True, "installer_path": str(target)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
