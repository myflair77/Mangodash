"""Parser for 업무현황.md (work-system-note protocol)."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import markdown

from .frontmatter import (
    extract_links,
    normalize_local_path,
    parse_markdown_tables,
    split_frontmatter,
    split_h2_sections,
    strip_md_inline,
)

ACTIVE_MARKER_RE = re.compile(
    r"<!--\s*AUTO:ACTIVE_TASKS_START\s*-->(.*?)<!--\s*AUTO:ACTIVE_TASKS_END\s*-->",
    re.DOTALL,
)
DONE_MARKER_RE = re.compile(
    r"<!--\s*AUTO:RECENT_DONE_START\s*-->(.*?)<!--\s*AUTO:RECENT_DONE_END\s*-->",
    re.DOTALL,
)
CODE_BLOCK_RE = re.compile(r"```[a-zA-Z0-9_-]*\r?\n(.*?)```", re.DOTALL)
MONTH_NUM_RE = re.compile(r"(\d{1,2})\s*월")


def _render_md(text: str) -> str:
    return markdown.markdown(
        text,
        extensions=["tables", "fenced_code", "nl2br", "sane_lists"],
    )


def _cell_by_keywords(row: dict[str, str], keywords: list[str], fallback_idx: int = -1) -> str:
    for k, v in row.items():
        for kw in keywords:
            if kw in k:
                return v
    if fallback_idx >= 0:
        vals = list(row.values())
        if fallback_idx < len(vals):
            return vals[fallback_idx]
    return ""


def parse_work_status_file(path_str: str) -> dict[str, Any]:
    """Parse 업무현황.md into structured sections for MangoDash."""
    result: dict[str, Any] = {
        "exists": False,
        "path": path_str,
        "meta": {},
        "work_root": "",
        "active_tasks_table": [],
        "recent_done_table": [],
        "long_term_issues": [],
        "folder_tree_text": "",
        "work_areas": [],
        "annual_calendar": [],
        "systems": [],
        "contacts": [],
        "doc_manuals": [],
        "rules_markdown": "",
        "handover_markdown": "",
        "sections": [],
        "raw_markdown": "",
        "rendered_html": "",
    }
    if not path_str:
        return result
    path = Path(path_str)
    if not path.exists() or not path.is_file():
        return result

    raw = path.read_text(encoding="utf-8", errors="replace")
    meta, body, _ = split_frontmatter(raw)
    work_root = str(meta.get("업무루트") or "").strip()
    if not work_root:
        work_root = str(path.parent)

    result["exists"] = True
    result["meta"] = {k: (str(v) if not isinstance(v, list) else v) for k, v in meta.items()}
    result["work_root"] = work_root
    result["raw_markdown"] = raw
    result["rendered_html"] = _render_md(body)

    # 1. Auto-sync markers
    active_m = ACTIVE_MARKER_RE.search(body)
    if active_m:
        tables = parse_markdown_tables(active_m.group(1))
        if tables:
            for r in tables[0]["rows"]:
                task_cell = _cell_by_keywords(r, ["작업명", "작업"], 1)
                links = extract_links(task_cell)
                result["active_tasks_table"].append(
                    {
                        "work_area": strip_md_inline(_cell_by_keywords(r, ["업무 영역", "업무영역"], 0)),
                        "title": strip_md_inline(task_cell),
                        "link": links[0]["target"] if links else "",
                        "status": strip_md_inline(_cell_by_keywords(r, ["현재 상태", "상태", "단계"], 2)),
                        "deadline": strip_md_inline(_cell_by_keywords(r, ["마감"], 3)),
                        "updated": strip_md_inline(_cell_by_keywords(r, ["갱신"], 4)),
                    }
                )

    done_m = DONE_MARKER_RE.search(body)
    if done_m:
        tables = parse_markdown_tables(done_m.group(1))
        if tables:
            for r in tables[0]["rows"]:
                task_cell = _cell_by_keywords(r, ["작업명", "작업"], 1)
                links = extract_links(task_cell)
                result["recent_done_table"].append(
                    {
                        "work_area": strip_md_inline(_cell_by_keywords(r, ["업무 영역", "업무영역"], 0)),
                        "title": strip_md_inline(task_cell),
                        "link": links[0]["target"] if links else "",
                        "summary": strip_md_inline(_cell_by_keywords(r, ["완료", "요약"], 2)),
                        "completed_date": strip_md_inline(_cell_by_keywords(r, ["완료일", "일자"], 3)),
                    }
                )

    # 2. Parse H2 sections
    sections = split_h2_sections(body)
    result["sections"] = [
        {"title": s["title"], "content": s["content"], "html": _render_md(s["content"])}
        for s in sections
    ]

    for sec in sections:
        title = sec["title"]
        content = sec["content"]
        tables = parse_markdown_tables(content)

        # Section 1: 담당 업무 한눈에 보기 -> 장기 추적 현안 표
        if "한눈에" in title or "개요" in title or "현황" in title:
            for t in tables:
                header_str = " ".join(t["headers"])
                if any(kw in header_str for kw in ["현안", "이슈", "미결", "추적"]):
                    for r in t["rows"]:
                        result["long_term_issues"].append(
                            {k: strip_md_inline(v) for k, v in r.items()}
                        )

        # Section 2: 업무별 폴더 지도
        if "폴더 지도" in title or "업무별" in title:
            code_m = CODE_BLOCK_RE.search(content)
            if code_m:
                result["folder_tree_text"] = code_m.group(1).strip()
            for t in tables:
                header_str = " ".join(t["headers"])
                if any(kw in header_str for kw in ["폴더", "업무", "경로", "산출물"]):
                    for r in t["rows"]:
                        folder_cell = _cell_by_keywords(r, ["폴더", "경로", "업무"], 0)
                        links = extract_links(folder_cell)
                        name = strip_md_inline(folder_cell)
                        if not name:
                            continue
                        folder_path = ""
                        if links and links[0]["kind"] == "path":
                            folder_path = links[0]["target"]
                        else:
                            # Try resolving under work_root
                            cand = Path(work_root) / name.split("(")[0].strip()
                            if cand.exists():
                                folder_path = str(cand)
                        result["work_areas"].append(
                            {
                                "name": name,
                                "path": folder_path,
                                "folder_exists": bool(folder_path and Path(folder_path).exists()),
                                "description": strip_md_inline(_cell_by_keywords(r, ["담당", "내용", "설명"], 1)),
                                "cadence": strip_md_inline(_cell_by_keywords(r, ["성격", "주기"], 2)),
                                "outputs": strip_md_inline(_cell_by_keywords(r, ["산출물", "결과"], 3)),
                            }
                        )

        # Section 3: 월별 연간 캘린더
        if "캘린더" in title or "정기" in title or "반복" in title:
            for t in tables:
                for r in t["rows"]:
                    month_cell = _cell_by_keywords(r, ["월", "시기", "분기"], 0)
                    month_clean = strip_md_inline(month_cell)
                    if not month_clean:
                        continue
                    months = [int(m) for m in MONTH_NUM_RE.findall(month_clean) if 1 <= int(m) <= 12]
                    ref_cell = _cell_by_keywords(r, ["참고", "전년도", "폴더", "링크"], 3)
                    ref_links = extract_links(ref_cell)
                    result["annual_calendar"].append(
                        {
                            "month_label": month_clean,
                            "months": months,
                            "tasks": strip_md_inline(_cell_by_keywords(r, ["정기", "업무", "내용"], 1)),
                            "system_channel": strip_md_inline(_cell_by_keywords(r, ["시스템", "채널"], 2)),
                            "ref_label": strip_md_inline(ref_cell),
                            "ref_path": ref_links[0]["target"] if ref_links else "",
                        }
                    )

        # Section 4: 핵심 서식·시스템·협업처 및 운영 규칙
        if "시스템" in title or "협업" in title or "서식" in title or "운영 규칙" in title:
            result["rules_markdown"] = content
            for t in tables:
                header_str = " ".join(t["headers"])
                if any(kw in header_str for kw in ["시스템", "권한", "접속", "URL"]):
                    for r in t["rows"]:
                        all_links = []
                        for v in r.values():
                            all_links.extend(extract_links(v))
                        url = next((l["target"] for l in all_links if l["kind"] == "url"), "")
                        result["systems"].append(
                            {
                                "name": strip_md_inline(_cell_by_keywords(r, ["시스템", "명칭"], 0)),
                                "purpose": strip_md_inline(_cell_by_keywords(r, ["용도", "업무", "설명"], 1)),
                                "access": strip_md_inline(_cell_by_keywords(r, ["권한", "신청", "접속", "비고"], 2)),
                                "url": url,
                            }
                        )
                elif any(kw in header_str for kw in ["협업", "부서", "유관", "기관", "담당자", "연락"]):
                    for r in t["rows"]:
                        result["contacts"].append(
                            {
                                "org": strip_md_inline(_cell_by_keywords(r, ["부서", "기관", "협업"], 0)),
                                "role": strip_md_inline(_cell_by_keywords(r, ["업무", "역할", "내용"], 1)),
                                "contact": strip_md_inline(_cell_by_keywords(r, ["담당", "연락", "채널", "비고"], 2)),
                            }
                        )
                elif any(kw in header_str for kw in ["매뉴얼", "마스터", "바로가기", "서식"]):
                    for r in t["rows"]:
                        links = []
                        for v in r.values():
                            links.extend(extract_links(v))
                        target = links[0]["target"] if links else ""
                        result["doc_manuals"].append(
                            {
                                "title": strip_md_inline(_cell_by_keywords(r, ["매뉴얼", "문서", "서식", "명칭"], 0)),
                                "work_area": strip_md_inline(_cell_by_keywords(r, ["업무", "영역", "분류"], 1)),
                                "path_or_url": target or normalize_local_path(_cell_by_keywords(r, ["경로", "링크", "위치"], 2)),
                                "note": strip_md_inline(_cell_by_keywords(r, ["비고", "설명", "용도"], 2)),
                                "source": "업무현황.md",
                            }
                        )

        # Section 5: 체계 변경 이력 및 인수인계 메모
        if "인수인계" in title or "변경 이력" in title or "주의사항" in title:
            result["handover_markdown"] = content

    return result


def create_default_work_status_file(target_path: Path, work_root: str = "") -> Path:
    """Create a starter 업무현황.md following work-system-note protocol."""
    from datetime import datetime

    today = datetime.now().strftime("%Y-%m-%d")
    root_val = work_root or str(target_path.parent)
    template = f"""---
문서유형: "업무현황"
소속: ""
담당역할: ""
업무루트: "{root_val}"
최종갱신일: "{today}"
tags: [업무체계, 업무현황, 인수인계]
---

## 담당 업무 한눈에 보기

- **업무 루트**: `{root_val}`

### 진행 중 주요 작업 현황 (자동 갱신)
<!-- AUTO:ACTIVE_TASKS_START -->
| 업무 영역 | 작업명 (작업 노트 링크) | 현재 상태 / 단계 | 다음 마감 | 최근 갱신 |
|---|---|---|---|---|
<!-- AUTO:ACTIVE_TASKS_END -->

### 최근 완료 주요 작업 (최근 10건 유지 · 자동 갱신)
<!-- AUTO:RECENT_DONE_START -->
| 업무 영역 | 작업명 (작업 노트 링크) | 완료·제출 요약 | 완료일 |
|---|---|---|---|
<!-- AUTO:RECENT_DONE_END -->

### 장기 추적 현안 · 미결 이슈
| 구분 | 현안명 | 현재 상태 | 다음 확인 시점 | 비고 |
|---|---|---|---|---|

## 업무별 폴더 지도

| 폴더명(경로) | 담당 업무 내용 | 성격·주기 | 주요 산출물 |
|---|---|---|---|

## 주요 반복·정기 업무 흐름 (월별 연간 캘린더)

| 월 | 정기 업무 | 관련 시스템·채널 | 참고할 전년도 폴더 |
|---|---|---|---|

## 핵심 서식·시스템·협업처 및 운영 규칙

### 필수 사용 시스템 · 권한 신청처
| 시스템명 | 용도 | 권한 신청·접속 안내 |
|---|---|---|

### 핵심 협업 부서 · 유관기관
| 부서·기관 | 협업 업무 | 담당·채널 |
|---|---|---|

### 핵심 마스터 · 자체 매뉴얼 바로가기
| 매뉴얼·서식명 | 업무 영역 | 경로 / 링크 |
|---|---|---|

## 체계 변경 이력 및 인수인계 메모

- {today}: MangoDash 초기 업무현황 문서 생성
"""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(template, encoding="utf-8")
    return target_path
