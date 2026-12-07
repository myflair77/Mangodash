"""Export performance reports (Markdown / CSV) and Handover Briefing packages (HTML / Markdown)."""
from __future__ import annotations

import csv
import html
import io
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any


def filter_tasks_by_period(tasks: list[dict[str, Any]], period: str) -> list[dict[str, Any]]:
    today = date.today()
    if period == "week":
        start = today - timedelta(days=7)
    elif period == "month":
        start = today.replace(day=1)
    elif period == "year":
        start = today.replace(month=1, day=1)
    else:
        return tasks

    start_str = start.strftime("%Y-%m-%d")
    filtered = []
    for t in tasks:
        ref = (t.get("submitted_at") or t.get("updated_at") or "")[:10]
        if ref >= start_str:
            filtered.append(t)
    return filtered


def generate_report_markdown(
    tasks: list[dict[str, Any]],
    period: str = "month",
    profile_name: str = "",
) -> str:
    label_map = {"week": "주간 (최근 7일)", "month": "월간 (이달)", "year": "연간 (올해)", "all": "전체 기간"}
    period_label = label_map.get(period, period)
    subset = filter_tasks_by_period(tasks, period)
    done = [t for t in subset if t["status"] == "완료"]
    active = [t for t in subset if t["status"] != "완료"]

    lines = [
        f"# 업무 실적 리포트 — {period_label}",
        "",
        f"- **생성일시**: {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"- **프로필**: {profile_name or '기본 업무'}",
        f"- **요약**: 전체 {len(subset)}건 (완료 {len(done)}건 / 진행·분석·보류 {len(active)}건)",
        "",
        "## 1. 완료 작업 목록",
        "",
        "| 업무영역 | 작업명 | 작업유형 | 요청자 | 제출처 | 완료·제출일 |",
        "|---|---|---|---|---|---|",
    ]
    for t in done:
        lines.append(
            f"| {t['work_area']} | {t['title']} | {t['task_type']} | {t['requester'] or '-'} | {t['submit_target'] or '-'} | {t['submitted_at'] or t['updated_at']} |"
        )
    if not done:
        lines.append("| - | 해당 기간 완료 작업 없음 | - | - | - | - |")

    lines.extend(
        [
            "",
            "## 2. 진행 중 · 예정 작업",
            "",
            "| 업무영역 | 작업명 | 상태 | 우선순위 | 마감일시 | 진행률 |",
            "|---|---|---|---|---|---|",
        ]
    )
    for t in active:
        prog = f"{t['checklist_done']}/{t['checklist_total']}" if t["checklist_total"] else "-"
        lines.append(
            f"| {t['work_area']} | {t['title']} | {t['status']} | {t['priority']} | {t['deadline'] or '미정'} | {prog} |"
        )
    if not active:
        lines.append("| - | 진행 중 작업 없음 | - | - | - | - |")

    return "\n".join(lines) + "\n"


def generate_report_csv(tasks: list[dict[str, Any]], period: str = "all") -> str:
    subset = filter_tasks_by_period(tasks, period)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "업무영역",
            "작업명",
            "작업유형",
            "진행상태",
            "우선순위",
            "마감일시",
            "요청자",
            "요청경로",
            "제출처",
            "제출경로",
            "제출일시",
            "태그",
            "작업폴더",
            "작업노트",
        ]
    )
    for t in subset:
        writer.writerow(
            [
                t["work_area"],
                t["title"],
                t["task_type"],
                t["status"],
                t["priority"],
                t["deadline"],
                t["requester"],
                t["request_channel"],
                t["submit_target"],
                t["submit_channel"],
                t["submitted_at"],
                ", ".join(t.get("tags", [])),
                t["task_folder"],
                t["file_path"],
            ]
        )
    return buf.getvalue()


def generate_handover_html(
    work_status: dict[str, Any],
    tasks: list[dict[str, Any]],
    manuals: list[dict[str, Any]],
) -> str:
    meta = work_status.get("meta", {})
    active = [t for t in tasks if t["status"] != "완료"]
    esc = html.escape

    manual_rows = "\n".join(
        f"<tr><td>{esc(m.get('work_area', '-'))}</td><td><strong>{esc(m.get('title', ''))}</strong></td>"
        f"<td>{esc(m.get('category', '매뉴얼'))}</td><td><code>{esc(m.get('path_or_url', ''))}</code></td>"
        f"<td>{esc(m.get('note', ''))}</td></tr>"
        for m in manuals
    ) or "<tr><td colspan='5'>등록된 매뉴얼 없음</td></tr>"

    active_rows = "\n".join(
        f"<tr><td>{esc(t['work_area'])}</td><td><strong>{esc(t['title'])}</strong></td>"
        f"<td>{esc(t['status'])}</td><td>{esc(t['deadline'] or '미정')}</td>"
        f"<td><code>{esc(t['task_folder'] or '-')}</code></td></tr>"
        for t in active
    ) or "<tr><td colspan='5'>진행 중인 작업 없음</td></tr>"

    cal_rows = "\n".join(
        f"<tr><td>{esc(c['month_label'])}</td><td>{esc(c['tasks'])}</td><td>{esc(c['system_channel'])}</td></tr>"
        for c in work_status.get("annual_calendar", [])
    ) or "<tr><td colspan='3'>등록된 정기 업무 없음</td></tr>"

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8" />
<title>업무 인수인계 브리핑 — MangoDash</title>
<style>
  body {{ font-family: 'Malgun Gothic', 'Pretendard', sans-serif; color: #1f2937; max-width: 1040px; margin: 32px auto; padding: 0 24px; line-height: 1.6; }}
  h1 {{ color: #ea580c; border-bottom: 2px solid #fed7aa; padding-bottom: 10px; }}
  h2 {{ color: #111827; margin-top: 32px; border-left: 4px solid #f97316; padding-left: 10px; }}
  .meta {{ background: #fff7ed; border: 1px solid #fed7aa; border-radius: 10px; padding: 14px 18px; display: flex; flex-wrap: wrap; gap: 20px; font-size: 14px; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 12px; font-size: 13px; }}
  th, td {{ border: 1px solid #e5e7eb; padding: 8px 10px; text-align: left; vertical-align: top; }}
  th {{ background: #f9fafb; font-weight: 600; }}
  code {{ background: #f3f4f6; padding: 2px 5px; border-radius: 4px; font-size: 12px; word-break: break-all; }}
</style>
</head>
<body>
  <h1>업무 인수인계 브리핑 패키지</h1>
  <div class="meta">
    <div><strong>소속:</strong> {esc(str(meta.get('소속') or '-'))}</div>
    <div><strong>담당역할:</strong> {esc(str(meta.get('담당역할') or '-'))}</div>
    <div><strong>업무루트:</strong> <code>{esc(str(work_status.get('work_root') or '-'))}</code></div>
    <div><strong>생성일시:</strong> {datetime.now().strftime('%Y-%m-%d %H:%M')}</div>
  </div>

  <h2>1. 진행 중 주요 작업 ({len(active)}건)</h2>
  <table>
    <thead><tr><th>업무영역</th><th>작업명</th><th>상태</th><th>마감일시</th><th>작업폴더</th></tr></thead>
    <tbody>{active_rows}</tbody>
  </table>

  <h2>2. 업무별 핵심 매뉴얼 · 서식 ({len(manuals)}건)</h2>
  <table>
    <thead><tr><th>업무영역</th><th>매뉴얼명</th><th>분류</th><th>경로 / URL</th><th>설명</th></tr></thead>
    <tbody>{manual_rows}</tbody>
  </table>

  <h2>3. 월별 연간 정기 업무 캘린더</h2>
  <table>
    <thead><tr><th>월</th><th>정기 업무</th><th>관련 시스템·채널</th></tr></thead>
    <tbody>{cal_rows}</tbody>
  </table>

  <h2>4. 업무현황 원문 요약</h2>
  <div>{work_status.get('rendered_html') or '<p>업무현황.md 파일이 연결되지 않았습니다.</p>'}</div>
</body>
</html>
"""


def save_export_file(target_path: Path, content: str) -> str:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(content, encoding="utf-8-sig" if target_path.suffix == ".csv" else "utf-8")
    return str(target_path)
