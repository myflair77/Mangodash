"""Automated verification test for MangoDash parsers, indexer, reconciler, and exporter."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from api import MangoDashAPI  # noqa: E402
from engine.exporter import generate_handover_html, generate_report_csv, generate_report_markdown  # noqa: E402
from engine.indexer import SearchAndStatsEngine, compute_analytics  # noqa: E402
from engine.reconciler import run_reconcile  # noqa: E402
from parsers.frontmatter import toggle_checkbox_at_line, update_yaml_field_safely  # noqa: E402
from parsers.task_note import parse_task_note  # noqa: E402
from parsers.work_status import create_default_work_status_file, parse_work_status_file  # noqa: E402


def test_synthetic_workspace() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        inbox = base / "00. Inbox(태스크)"
        notes = base / "작업노트"
        work_dir = base / "01. 예산관리"
        inbox.mkdir()
        notes.mkdir()
        work_dir.mkdir()

        # 1. Create 업무현황.md with realistic content
        ws_path = base / "업무현황.md"
        create_default_work_status_file(ws_path, work_root=str(base))
        ws_text = ws_path.read_text(encoding="utf-8")
        ws_text = ws_text.replace(
            "| 폴더명(경로) | 담당 업무 내용 | 성격·주기 | 주요 산출물 |\n|---|---|---|---|",
            f"| 폴더명(경로) | 담당 업무 내용 | 성격·주기 | 주요 산출물 |\n|---|---|---|---|\n| [01. 예산관리](file:///{work_dir.as_posix()}) | 예산 편성·집행 | 상시/월간 | 집행현황표 |",
        ).replace(
            "| 월 | 정기 업무 | 관련 시스템·채널 | 참고할 전년도 폴더 |\n|---|---|---|---|",
            "| 월 | 정기 업무 | 관련 시스템·채널 | 참고할 전년도 폴더 |\n|---|---|---|---|\n| 12월 | 연말 결산 준비 | e호조 / 공문 | 2025 결산 |",
        )
        ws_path.write_text(ws_text, encoding="utf-8")

        ws = parse_work_status_file(str(ws_path))
        assert ws["exists"], "업무현황.md should exist"
        assert len(ws["work_areas"]) == 1, f"Expected 1 work area, got {ws['work_areas']}"
        assert ws["work_areas"][0]["folder_exists"], "Work area folder should resolve"
        assert len(ws["annual_calendar"]) == 1 and 12 in ws["annual_calendar"][0]["months"]

        # 2. Create task folders (1 linked, 1 orphan)
        t1_folder = inbox / "261207 하반기 예산 조사"
        t1_folder.mkdir()
        (inbox / "261206 미분석 고아폴더").mkdir()

        n1 = notes / "261207 하반기 예산 조사.md"
        n1.write_text(
            f"""---
업무영역: "01. 예산관리"
작업폴더: "{t1_folder}"
작업유형: "요청대응"
진행상태: "진행"
우선순위: "높음"
마감일시: "2026-12-10"
요청자: "기획조정실(홍길동)"
요청경로: "공문"
요청일시: "2026-12-07 09:00"
제출처: "기획조정실(홍길동)"
제출경로: "공문"
제출일시: ""
tags: [예산, 집행현황, 자료제출]
---

## 업무 요약
- 하반기 예산 집행 현황 취합 및 제출.

## 할 일과 확인 사항
- [ ] 부서별 집행 내역 취합
- [x] 서식 검토 완료

## 산출물과 참고 자료
| 파일명 | 버전 | 상태 |
|---|---|---|
| [집행현황.xlsx](file:///{(t1_folder / 'missing.xlsx').as_posix()}) | v1 | 작성 |

## 처리 이력
- 2026-12-07 09:30 | 분석 | 초기 분석 완료
""",
            encoding="utf-8",
        )

        t1 = parse_task_note(n1, inbox_folder=str(inbox))
        assert t1["status"] == "진행"
        assert t1["checklist_done"] == 1 and t1["checklist_total"] == 2
        assert t1["is_in_inbox"] is True
        assert t1["folder_exists"] is True

        # 3. Safe checkbox toggle & YAML update
        first_cb_line = t1["checklist"][0]["line_no"]
        new_done = toggle_checkbox_at_line(n1, first_cb_line)
        assert new_done is True
        update_yaml_field_safely(n1, "진행상태", "완료")
        t1_after = parse_task_note(n1, inbox_folder=str(inbox))
        assert t1_after["status"] == "완료"
        assert t1_after["checklist_done"] == 2

        # 4. Reconciler check (1 orphan folder, 1 archive candidate, 1 broken artifact link)
        profile = {"workspace": {"inbox_folder": str(inbox), "archive_roots": [str(base)]}}
        rec = run_reconcile(profile, ws, [t1_after])
        assert len(rec["orphan_inbox_folders"]) == 1
        assert len(rec["archive_candidates"]) == 1
        assert len(rec["broken_links"]) == 1

        # 5. FTS5 search & analytics & exports
        idx = SearchAndStatsEngine(base / "test.db")
        idx.rebuild_index([t1_after], ws, [])
        hits = idx.search("예산")
        assert len(hits) >= 1, "FTS5 search should return results"

        stats = compute_analytics([t1_after])
        assert stats["total"] == 1 and stats["status_counts"]["완료"] == 1

        md_rep = generate_report_markdown([t1_after], "all", "테스트")
        csv_rep = generate_report_csv([t1_after], "all")
        html_ho = generate_handover_html(ws, [t1_after], [])
        assert "하반기 예산 조사" in md_rep
        assert "하반기 예산 조사" in csv_rep
        assert "업무 인수인계 브리핑" in html_ho
        print("[PASS] Synthetic workspace full pipeline test")


def test_real_user_profile_readonly() -> None:
    api = MangoDashAPI()
    try:
        st = api.get_state()
        print(
            f"[PASS] Real profile read-only load: work_status_exists={st['work_status']['exists']}, "
            f"work_areas={len(st['work_status']['work_areas'])}, "
            f"tasks={len(st['tasks'])}, manuals={len(st['manuals'])}, "
            f"issues={st['reconcile']['total_issues']}"
        )
    finally:
        api.shutdown()


if __name__ == "__main__":
    test_synthetic_workspace()
    test_real_user_profile_readonly()
