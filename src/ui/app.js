/* MangoDash Frontend SPA — 7-Module Personal Work OS */
(function () {
  "use strict";

  const state = {
    data: null,
    view: "home",
    selectedWorkArea: null,
    taskSubView: "table", // table | kanban | calendar
    resourceTab: "calendar", // calendar | systems | contacts | rules
    filters: {
      q: "",
      work_area: "",
      status: "",
      priority: "",
      task_type: "",
      unsubmittedOnly: false,
    },
    calendarMonthOffset: 0,
    openTaskId: null,
    updateInfo: null,
    updateCheckedOnce: false,
  };

  const VIEW_META = {
    home: ["홈 브리핑", "오늘의 마감 · 이달의 정기 업무 · Inbox 현황"],
    works: ["업무 · 매뉴얼 허브", "업무별 폴더 지도, 매뉴얼 연결 및 관련 작업"],
    tasks: ["작업 DB", "작업 노트 통합 뷰어 (테이블 · 칸반 · 캘린더)"],
    resources: ["업무 리소스 센터", "연간 캘린더 · 시스템 · 협업처 · 운영 규칙"],
    reconcile: ["정합성 · 스킬 브리지", "누락·불일치 레이더 및 AI 5종 스킬 연동"],
    analytics: ["통계 · 인수인계", "업무 실적 분석, 리포트 및 인수인계 패키지"],
    settings: ["설정", "profile.yaml 관리 및 다중 워크스페이스"],
  };

  // Helpers
  const $ = (id) => document.getElementById(id);
  const esc = (s) =>
    String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");

  function toast(msg) {
    const el = $("toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(toast._t);
    toast._t = setTimeout(() => el.classList.add("hidden"), 2600);
  }

  async function copyText(text, label = "클립보드에 복사되었습니다.") {
    try {
      await navigator.clipboard.writeText(text);
      toast(label);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
      toast(label);
    }
  }

  function api() {
    return window.pywebview && window.pywebview.api;
  }

  async function openPath(target, mode = "default") {
    if (!target) return toast("연결된 경로가 없습니다.");
    const res = await api().open_path(target, mode);
    if (!res.ok) toast(res.error || "열 수 없습니다.");
  }

  // Bootstrap & Refresh
  async function loadState(silent = false) {
    if (!api()) return;
    try {
      const data = await api().get_state();
      state.data = data;
      document.documentElement.setAttribute("data-theme", data.theme || "light");
      $("btnTheme").textContent = data.theme === "dark" ? "☀️" : "🌙";
      renderSidebarMeta();
      renderCurrentView();
      if (state.openTaskId) {
        const found = data.tasks.find((t) => t.id === state.openTaskId);
        if (found) renderTaskDrawer(found);
      }
      if (!silent) {
        $("syncStatus").textContent = `동기화됨 · v${data.app_version || ""} · ${new Date().toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit" })}`;
      }
      if (!state.updateCheckedOnce && data.update_settings?.auto_check_updates) {
        state.updateCheckedOnce = true;
        checkUpdateAsync(true);
      }
    } catch (err) {
      $("mainContent").innerHTML = `<div class="card"><h3>데이터 로드 오류</h3><p>${esc(err)}</p></div>`;
    }
  }

  window.__mangoOnExternalChange = () => {
    loadState(true).then(() => toast("로컬 파일 변경을 감지해 자동 갱신했습니다."));
  };

  function renderSidebarMeta() {
    const d = state.data;
    if (!d) return;

    // Profile dropdown
    const sel = $("profileSelect");
    const pi = d.profiles_info;
    sel.innerHTML = (pi.profiles || [])
      .map((p) => `<option value="${esc(p.id)}" ${p.id === pi.active_profile_id ? "selected" : ""}>${esc(p.name)}</option>`)
      .join("");

    // Badges
    $("badgeWorks").textContent = d.work_status.work_areas.length;
    $("badgeTasks").textContent = d.tasks.length;
    const issueCnt = d.reconcile.total_issues || 0;
    const badgeIssues = $("badgeIssues");
    if (issueCnt > 0) {
      badgeIssues.textContent = issueCnt;
      badgeIssues.style.display = "inline-flex";
    } else {
      badgeIssues.style.display = "none";
    }

    // Pins
    const pinsEl = $("pinsList");
    if (!d.pins || d.pins.length === 0) {
      pinsEl.innerHTML = `<div style="font-size:12px;color:var(--text-muted);padding:4px 6px;">자주 쓰는 파일·URL 고정</div>`;
    } else {
      pinsEl.innerHTML = d.pins
        .map(
          (p) => `
          <div class="pin-item" data-pin-target="${esc(p.path_or_url)}">
            <span>${p.kind === "url" ? "🔗" : "📌"}</span>
            <span class="pin-item-title" title="${esc(p.path_or_url)}">${esc(p.title)}</span>
            <button class="pin-del" data-pin-del="${esc(p.id)}" title="핀 제거">✕</button>
          </div>`
        )
        .join("");
      pinsEl.querySelectorAll(".pin-item").forEach((el) => {
        el.addEventListener("click", (e) => {
          if (e.target.dataset.pinDel) return;
          openPath(el.dataset.pinTarget);
        });
      });
      pinsEl.querySelectorAll(".pin-del").forEach((btn) => {
        btn.addEventListener("click", async (e) => {
          e.stopPropagation();
          await api().delete_pin(btn.dataset.pinDel);
          await loadState(true);
        });
      });
    }
  }

  function switchView(view) {
    state.view = view;
    document.querySelectorAll(".nav-item").forEach((b) => {
      b.classList.toggle("active", b.dataset.view === view);
    });
    const [title, sub] = VIEW_META[view] || ["MangoDash", ""];
    $("viewTitle").textContent = title;
    $("viewSubtitle").textContent = sub;
    renderCurrentView();
  }

  function renderCurrentView() {
    if (!state.data) return;
    const el = $("mainContent");
    if (state.view === "home") renderHome(el);
    else if (state.view === "works") renderWorks(el);
    else if (state.view === "tasks") renderTasks(el);
    else if (state.view === "resources") renderResources(el);
    else if (state.view === "reconcile") renderReconcile(el);
    else if (state.view === "analytics") renderAnalytics(el);
    else if (state.view === "settings") renderSettings(el);
  }

  // =========================================================================
  // MODULE 1: HOME / COMMAND CENTER
  // =========================================================================
  function renderHome(el) {
    const d = state.data;
    const ws = d.work_status;
    const activeTasks = d.tasks.filter((t) => t.status !== "완료");
    const urgentTasks = activeTasks
      .filter((t) => ["overdue", "today", "soon", "week"].includes(t.dday.urgency) || t.priority === "높음")
      .sort((a, b) => (a.dday.days ?? 999) - (b.dday.days ?? 999));

    const curMonth = d.current_month;
    const nextMonth = curMonth === 12 ? 1 : curMonth + 1;
    const thisMonthCal = ws.annual_calendar.filter((c) => c.months.includes(curMonth));
    const nextMonthCal = ws.annual_calendar.filter((c) => c.months.includes(nextMonth));

    const pinnedManuals = d.manuals.filter((m) => m.pinned).slice(0, 6);

    const setupBanner = !ws.exists
      ? `<div class="banner-warn">
          <div>
            <strong>업무현황.md가 아직 연결되지 않았습니다.</strong>
            <div style="font-size:12.5px;color:var(--text-muted)">기존 <code>업무현황.md</code> 경로를 설정하거나 새 템플릿을 생성해 시작하세요.</div>
          </div>
          <div style="display:flex;gap:8px;">
            <button class="btn sm primary" id="btnHomeCreateWs">업무현황.md 생성</button>
            <button class="btn sm" id="btnHomeGoSettings">설정 열기</button>
          </div>
        </div>`
      : "";

    el.innerHTML = `
      ${setupBanner}
      <div class="kpi-grid">
        <div class="kpi-card" data-jump="tasks:active">
          <div class="kpi-label">진행 · 분석 · 보류 작업</div>
          <div class="kpi-value accent">${activeTasks.length}</div>
          <div class="kpi-sub">전체 ${d.tasks.length}건 중 미완료</div>
        </div>
        <div class="kpi-card" data-jump="tasks:urgent">
          <div class="kpi-label">마감 지연 · 임박 (3일 이내)</div>
          <div class="kpi-value ${d.analytics.overdue_count + d.analytics.due_soon_count > 0 ? "danger" : ""}">${d.analytics.overdue_count + d.analytics.due_soon_count}</div>
          <div class="kpi-sub">지연 ${d.analytics.overdue_count}건 · 임박 ${d.analytics.due_soon_count}건</div>
        </div>
        <div class="kpi-card" data-jump="reconcile">
          <div class="kpi-label">Inbox 폴더 / 점검 필요</div>
          <div class="kpi-value">${d.reconcile.inbox_folder_count} <span style="font-size:14px;color:var(--text-muted)">/ ${d.reconcile.total_issues}건</span></div>
          <div class="kpi-sub">아카이브 대기 ${d.reconcile.archive_candidates.length} · 고아폴더 ${d.reconcile.orphan_inbox_folders.length}</div>
        </div>
        <div class="kpi-card" data-jump="works">
          <div class="kpi-label">담당 업무 / 연결 매뉴얼</div>
          <div class="kpi-value success">${ws.work_areas.length} <span style="font-size:14px;color:var(--text-muted)">/ ${d.manuals.length}개</span></div>
          <div class="kpi-sub">${ws.meta.소속 || ws.meta.담당역할 || "업무 마스터 허브"}</div>
        </div>
      </div>

      <div class="grid-home">
        <div>
          <div class="card">
            <div class="card-header">
              <h3 class="card-title">🔥 마감 임박 · 최우선 대응 작업</h3>
              <button class="btn sm" id="btnGoAllTasks">전체 작업 DB →</button>
            </div>
            ${
              urgentTasks.length
                ? `<div class="table-wrap"><table class="data-table">
                    <thead><tr><th>마감</th><th>업무영역</th><th>작업명</th><th>상태</th><th>진행률</th></tr></thead>
                    <tbody>
                      ${urgentTasks
                        .slice(0, 8)
                        .map(
                          (t) => `<tr data-open-task="${t.id}">
                            <td><span class="pill urg-${t.dday.urgency}">${esc(t.dday.label)}</span></td>
                            <td><span class="pill">${esc(t.work_area)}</span></td>
                            <td><strong>${esc(t.title)}</strong></td>
                            <td><span class="pill status-${t.status}">${esc(t.status)}</span></td>
                            <td>${t.checklist_total ? `${t.checklist_done}/${t.checklist_total}` : "-"}</td>
                          </tr>`
                        )
                        .join("")}
                    </tbody>
                  </table></div>`
                : `<div class="empty-hint">마감이 임박하거나 지연된 작업이 없습니다. 여유롭게 다음 업무를 준비하세요!</div>`
            }
          </div>

          <div class="card">
            <div class="card-header">
              <h3 class="card-title">📅 ${curMonth}월 정기 업무 (및 ${nextMonth}월 예고)</h3>
              <button class="btn sm" id="btnGoCalendar">연간 캘린더 →</button>
            </div>
            ${
              thisMonthCal.length
                ? thisMonthCal
                    .map(
                      (c) => `<div class="manual-card">
                        <div>
                          <span class="pill status-진행">${esc(c.month_label)}</span>
                          <strong style="margin-left:6px">${esc(c.tasks)}</strong>
                          <div style="font-size:12px;color:var(--text-muted);margin-top:3px">${esc(c.system_channel || "")}</div>
                        </div>
                        ${c.ref_path ? `<button class="btn sm" data-open-path="${esc(c.ref_path)}">전년도 폴더</button>` : ""}
                      </div>`
                    )
                    .join("")
                : `<div class="empty-hint">${curMonth}월에 등록된 정기 업무가 없습니다.</div>`
            }
            ${
              nextMonthCal.length
                ? `<div style="margin-top:10px;padding-top:10px;border-top:1px dashed var(--border);">
                    <div style="font-size:12px;font-weight:700;color:var(--text-muted);margin-bottom:6px;">다음 달(${nextMonth}월) 미리보기</div>
                    ${nextMonthCal
                      .map((c) => `<div style="font-size:12.5px;margin-bottom:4px;">• <strong>${esc(c.tasks)}</strong> <span style="color:var(--text-muted)">(${esc(c.system_channel)})</span></div>`)
                      .join("")}
                  </div>`
                : ""
            }
          </div>
        </div>

        <div>
          <div class="card">
            <div class="card-header">
              <h3 class="card-title">⚡ 빠른 메모 · 미니 할 일</h3>
              <span style="font-size:11.5px;color:var(--text-muted)">정식 폴더 없이 바로 기록</span>
            </div>
            <div class="input-with-btn" style="margin-bottom:10px;">
              <input id="quickNoteInput" type="text" placeholder="전화 메모, 단발성 할 일 입력 후 Enter..." />
              <button class="btn primary sm" id="btnAddQuickNote">추가</button>
            </div>
            <div id="quickNotesList">
              ${
                d.quick_notes.length
                  ? d.quick_notes
                      .slice(0, 10)
                      .map(
                        (q) => `<div class="check-item ${q.done ? "done" : ""}" style="justify-content:space-between;">
                          <div style="display:flex;align-items:center;gap:8px;flex:1;" data-qn-toggle="${q.id}">
                            <input type="checkbox" ${q.done ? "checked" : ""} />
                            <span>${esc(q.text)}</span>
                          </div>
                          <div style="display:flex;gap:4px;">
                            <button class="icon-btn sm" title="정식 작업으로 승격" data-qn-promote="${esc(q.text)}">↗</button>
                            <button class="icon-btn sm" title="삭제" data-qn-del="${q.id}">✕</button>
                          </div>
                        </div>`
                      )
                      .join("")
                  : `<div class="empty-hint" style="padding:14px;">가벼운 메모를 남겨두고 필요하면 ↗ 버튼으로 정식 작업 폴더로 승격하세요.</div>`
              }
            </div>
          </div>

          <div class="card">
            <div class="card-header">
              <h3 class="card-title">📚 고정 매뉴얼 & 빠른 실행</h3>
              ${ws.exists ? `<button class="btn sm" data-open-path="${esc(ws.path)}">업무현황.md 열기</button>` : ""}
            </div>
            ${
              pinnedManuals.length
                ? pinnedManuals
                    .map(
                      (m) => `<div class="manual-card">
                        <div>
                          <div style="font-weight:700;font-size:13px;">${esc(m.title)}</div>
                          <div style="font-size:11.5px;color:var(--text-muted)">${esc(m.work_area)} · ${esc(m.category)}</div>
                        </div>
                        <button class="btn sm" data-open-path="${esc(m.path_or_url)}">열기</button>
                      </div>`
                    )
                    .join("")
                : `<div class="empty-hint" style="padding:14px;">자주 보는 업무 매뉴얼에 ⭐ 고정하면 여기에 바로 표시됩니다.</div>`
            }
            <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:10px;padding-top:10px;border-top:1px solid var(--border);">
              <button class="btn sm" data-copy-cmd="/업무현황">📋 /업무현황 복사</button>
              <button class="btn sm" data-copy-cmd="/작업정리">📋 /작업정리 복사</button>
              ${d.profile.workspace.inbox_folder ? `<button class="btn sm" data-open-path="${esc(d.profile.workspace.inbox_folder)}">📂 Inbox 폴더</button>` : ""}
            </div>
          </div>
        </div>
      </div>
    `;

    // Bind events
    el.querySelectorAll("[data-open-task]").forEach((r) => r.addEventListener("click", () => openTaskDrawer(r.dataset.openTask)));
    el.querySelectorAll("[data-open-path]").forEach((b) => b.addEventListener("click", () => openPath(b.dataset.openPath)));
    el.querySelectorAll("[data-copy-cmd]").forEach((b) => b.addEventListener("click", () => copyText(b.dataset.copyCmd, `${b.dataset.copyCmd} 명령어 복사됨`)));
    el.querySelectorAll("[data-jump]").forEach((c) =>
      c.addEventListener("click", () => {
        const j = c.dataset.jump;
        if (j === "tasks:active") {
          state.filters.status = "";
          switchView("tasks");
        } else if (j === "tasks:urgent") {
          state.filters.status = "";
          switchView("tasks");
        } else switchView(j);
      })
    );
    $("btnGoAllTasks")?.addEventListener("click", () => switchView("tasks"));
    $("btnGoCalendar")?.addEventListener("click", () => {
      state.resourceTab = "calendar";
      switchView("resources");
    });
    $("btnHomeGoSettings")?.addEventListener("click", () => switchView("settings"));
    $("btnHomeCreateWs")?.addEventListener("click", async () => {
      const folder = await api().pick_folder("업무현황.md를 생성할 업무 루트 폴더 선택");
      if (!folder) return;
      const res = await api().create_starter_work_status(folder);
      if (res.ok) {
        toast("업무현황.md가 생성·연결되었습니다.");
        await loadState();
      }
    });

    const addQn = async () => {
      const inp = $("quickNoteInput");
      if (!inp.value.trim()) return;
      await api().add_quick_note(inp.value.trim());
      inp.value = "";
      await loadState(true);
    };
    $("btnAddQuickNote")?.addEventListener("click", addQn);
    $("quickNoteInput")?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") addQn();
    });
    el.querySelectorAll("[data-qn-toggle]").forEach((x) =>
      x.addEventListener("click", async () => {
        await api().toggle_quick_note(x.dataset.qnToggle);
        await loadState(true);
      })
    );
    el.querySelectorAll("[data-qn-del]").forEach((x) =>
      x.addEventListener("click", async () => {
        await api().delete_quick_note(x.dataset.qnDel);
        await loadState(true);
      })
    );
    el.querySelectorAll("[data-qn-promote]").forEach((x) =>
      x.addEventListener("click", () => openNewTaskModal(x.dataset.qnPromote))
    );
  }

  // =========================================================================
  // MODULE 2: WORK MASTER & MANUAL HUB
  // =========================================================================
  function renderWorks(el) {
    const d = state.data;
    const areas = d.work_status.work_areas || [];
    if (!state.selectedWorkArea && areas.length) {
      state.selectedWorkArea = areas[0].name;
    }
    const currentArea = areas.find((a) => a.name === state.selectedWorkArea) || null;

    const areaManuals = currentArea
      ? d.manuals.filter((m) => m.work_area === currentArea.name || m.work_area === "공통")
      : d.manuals;
    const areaTasks = currentArea
      ? d.tasks.filter((t) => t.work_area === currentArea.name || currentArea.name.includes(t.work_area) || t.work_area.includes(currentArea.name))
      : [];

    el.innerHTML = `
      <div class="work-split">
        <div>
          <div class="card" style="padding:12px;">
            <div class="card-header" style="margin-bottom:8px;">
              <h3 class="card-title">🗂️ 담당 업무 영역 (${areas.length})</h3>
            </div>
            ${
              areas.length
                ? areas
                    .map((a) => {
                      const cnt = d.tasks.filter((t) => t.work_area === a.name && t.status !== "완료").length;
                      const mCnt = d.manuals.filter((m) => m.work_area === a.name).length;
                      return `<div class="work-list-item ${a.name === state.selectedWorkArea ? "active" : ""}" data-select-area="${esc(a.name)}">
                        <div style="font-weight:700;font-size:13.5px;">${esc(a.name)}</div>
                        <div style="font-size:11.5px;color:var(--text-muted);margin-top:3px;display:flex;gap:8px;">
                          <span>진행 ${cnt}</span>
                          <span>·</span>
                          <span>매뉴얼 ${mCnt}</span>
                          ${a.cadence ? `<span>· ${esc(a.cadence)}</span>` : ""}
                        </div>
                      </div>`;
                    })
                    .join("")
                : `<div class="empty-hint">업무현황.md에 업무 영역이 아직 없습니다.</div>`
            }
          </div>
          ${
            d.work_status.folder_tree_text
              ? `<div class="card" style="padding:12px;">
                  <div style="font-size:12.5px;font-weight:700;margin-bottom:6px;">🌲 폴더 지도 요약</div>
                  <pre style="font-size:11px;margin:0;overflow-x:auto;background:var(--surface-2);padding:8px;border-radius:6px;">${esc(d.work_status.folder_tree_text)}</pre>
                </div>`
              : ""
          }
        </div>

        <div>
          ${
            currentArea
              ? `<div class="card">
                  <div class="card-header">
                    <div>
                      <h3 class="card-title" style="font-size:17px;">${esc(currentArea.name)}</h3>
                      <div style="font-size:12.5px;color:var(--text-muted);margin-top:3px;">${esc(currentArea.description || "설명 없음")}</div>
                    </div>
                    <div style="display:flex;gap:6px;">
                      ${currentArea.path ? `<button class="btn sm" data-open-path="${esc(currentArea.path)}">📂 폴더 열기</button>` : ""}
                      <button class="btn sm primary" id="btnAddAreaManual">+ 이 업무에 매뉴얼 연결</button>
                    </div>
                  </div>
                  <div style="display:flex;flex-wrap:wrap;gap:8px;font-size:12.5px;color:var(--text-muted);">
                    ${currentArea.cadence ? `<span class="pill">주기: ${esc(currentArea.cadence)}</span>` : ""}
                    ${currentArea.outputs ? `<span class="pill">주요 산출물: ${esc(currentArea.outputs)}</span>` : ""}
                    ${currentArea.path ? `<span class="pill">경로: ${esc(currentArea.path)}</span>` : ""}
                  </div>
                </div>`
              : ""
          }

          <div class="card">
            <div class="card-header">
              <h3 class="card-title">📖 연결된 매뉴얼 · 표준 서식 (${areaManuals.length})</h3>
              <button class="btn sm" id="btnAddManualInline">+ 매뉴얼 등록</button>
            </div>
            ${
              areaManuals.length
                ? areaManuals
                    .map(
                      (m) => `<div class="manual-card">
                        <div style="min-width:0;flex:1;">
                          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                            <span class="pill status-진행">${esc(m.category || "매뉴얼")}</span>
                            <strong>${esc(m.title)}</strong>
                            ${m.version ? `<span class="pill">v${esc(m.version)}</span>` : ""}
                            ${!m.exists ? `<span class="pill prio-높음">경로 확인 필요</span>` : ""}
                            ${m.from_doc ? `<span class="pill">업무현황.md</span>` : ""}
                          </div>
                          ${m.note ? `<div style="font-size:12.5px;color:var(--text-muted);margin-top:4px;">${esc(m.note)}</div>` : ""}
                          <div style="font-size:11.5px;color:var(--text-muted);margin-top:3px;word-break:break-all;">${esc(m.path_or_url)}</div>
                        </div>
                        <div style="display:flex;gap:5px;flex-shrink:0;">
                          ${
                            m.kind === "file" && /\.(md|txt|yaml|yml)$/i.test(m.path_or_url)
                              ? `<button class="btn sm" data-preview-manual="${esc(m.path_or_url)}">미리보기</button>`
                              : ""
                          }
                          <button class="btn sm primary" data-open-path="${esc(m.path_or_url)}">열기</button>
                          ${m.kind === "file" ? `<button class="btn sm" data-open-folder="${esc(m.path_or_url)}" title="폴더에서 보기">📂</button>` : ""}
                          ${
                            !m.from_doc
                              ? `<button class="icon-btn sm" data-pin-manual="${m.id}" title="홈에 고정">${m.pinned ? "⭐" : "☆"}</button>
                                 <button class="icon-btn sm" data-del-manual="${m.id}" title="연결 삭제">✕</button>`
                              : ""
                          }
                        </div>
                      </div>`
                    )
                    .join("")
                : `<div class="empty-hint">이 업무에 연결된 매뉴얼이 없습니다. 우측 상단 버튼으로 로컬 파일(.md, .pdf, .hwp, .xlsx 등)이나 URL을 연결하세요.</div>`
            }
          </div>

          <div class="card">
            <div class="card-header">
              <h3 class="card-title">📋 이 업무의 작업 이력 (${areaTasks.length})</h3>
            </div>
            ${
              areaTasks.length
                ? `<div class="table-wrap"><table class="data-table">
                    <thead><tr><th>상태</th><th>작업명</th><th>유형</th><th>마감/제출</th><th>진행률</th></tr></thead>
                    <tbody>
                      ${areaTasks
                        .map(
                          (t) => `<tr data-open-task="${t.id}">
                            <td><span class="pill status-${t.status}">${esc(t.status)}</span></td>
                            <td><strong>${esc(t.title)}</strong></td>
                            <td>${esc(t.task_type)}</td>
                            <td>${esc(t.submitted_at || t.deadline || "-")}</td>
                            <td>${t.checklist_total ? `${t.checklist_done}/${t.checklist_total}` : "-"}</td>
                          </tr>`
                        )
                        .join("")}
                    </tbody>
                  </table></div>`
                : `<div class="empty-hint">연결된 작업 노트가 없습니다.</div>`
            }
          </div>
        </div>
      </div>
    `;

    el.querySelectorAll("[data-select-area]").forEach((item) =>
      item.addEventListener("click", () => {
        state.selectedWorkArea = item.dataset.selectArea;
        renderWorks(el);
      })
    );
    el.querySelectorAll("[data-open-path]").forEach((b) => b.addEventListener("click", () => openPath(b.dataset.openPath)));
    el.querySelectorAll("[data-open-folder]").forEach((b) => b.addEventListener("click", () => openPath(b.dataset.openFolder, "folder")));
    el.querySelectorAll("[data-open-task]").forEach((r) => r.addEventListener("click", () => openTaskDrawer(r.dataset.openTask)));
    el.querySelectorAll("[data-preview-manual]").forEach((b) => b.addEventListener("click", () => previewManual(b.dataset.previewManual)));
    el.querySelectorAll("[data-pin-manual]").forEach((b) =>
      b.addEventListener("click", async () => {
        await api().toggle_manual_pin(b.dataset.pinManual);
        await loadState(true);
      })
    );
    el.querySelectorAll("[data-del-manual]").forEach((b) =>
      b.addEventListener("click", async () => {
        await api().delete_manual(b.dataset.delManual);
        toast("매뉴얼 연결을 제거했습니다.");
        await loadState(true);
      })
    );
    $("btnAddAreaManual")?.addEventListener("click", () => openManualModal(currentArea?.name || ""));
    $("btnAddManualInline")?.addEventListener("click", () => openManualModal(currentArea?.name || ""));
  }

  // =========================================================================
  // MODULE 3: TASK DATABASE (TABLE / KANBAN / CALENDAR)
  // =========================================================================
  function getFilteredTasks() {
    const f = state.filters;
    return (state.data.tasks || []).filter((t) => {
      if (f.work_area && t.work_area !== f.work_area) return false;
      if (f.status && t.status !== f.status) return false;
      if (f.priority && t.priority !== f.priority) return false;
      if (f.task_type && t.task_type !== f.task_type) return false;
      if (f.unsubmittedOnly && !t.is_unsubmitted) return false;
      if (f.q) {
        const q = f.q.toLowerCase();
        const hay = `${t.title} ${t.work_area} ${t.requester} ${t.submit_target} ${(t.tags || []).join(" ")}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function renderTasks(el) {
    const d = state.data;
    const f = state.filters;
    const uniqueAreas = [...new Set(d.tasks.map((t) => t.work_area).filter(Boolean))];
    const filtered = getFilteredTasks();

    el.innerHTML = `
      <div class="toolbar">
        <div class="filter-group">
          <input id="taskFilterQ" type="text" placeholder="작업명·요청자·태그 필터..." value="${esc(f.q)}" style="width:200px;" />
          <select id="taskFilterArea">
            <option value="">모든 업무영역</option>
            ${uniqueAreas.map((a) => `<option value="${esc(a)}" ${f.work_area === a ? "selected" : ""}>${esc(a)}</option>`).join("")}
          </select>
          <select id="taskFilterStatus">
            <option value="">모든 상태</option>
            ${["분석", "진행", "보류", "완료"].map((s) => `<option value="${s}" ${f.status === s ? "selected" : ""}>${s}</option>`).join("")}
          </select>
          <select id="taskFilterPrio">
            <option value="">모든 우선순위</option>
            ${["높음", "보통", "낮음"].map((p) => `<option value="${p}" ${f.priority === p ? "selected" : ""}>${p}</option>`).join("")}
          </select>
          <label style="display:inline-flex;align-items:center;gap:5px;font-size:12.5px;cursor:pointer;">
            <input type="checkbox" id="taskFilterUnsub" ${f.unsubmittedOnly ? "checked" : ""} /> 미제출만
          </label>
        </div>

        <div class="seg-tabs">
          <button class="seg-tab ${state.taskSubView === "table" ? "active" : ""}" data-subview="table">테이블 (${filtered.length})</button>
          <button class="seg-tab ${state.taskSubView === "kanban" ? "active" : ""}" data-subview="kanban">칸반 보드</button>
          <button class="seg-tab ${state.taskSubView === "calendar" ? "active" : ""}" data-subview="calendar">캘린더</button>
        </div>
      </div>

      <div id="taskViewBody"></div>
    `;

    $("taskFilterQ").addEventListener("input", (e) => {
      state.filters.q = e.target.value;
      renderTaskSubView(filteredTasksRefresh());
    });
    $("taskFilterArea").addEventListener("change", (e) => {
      state.filters.work_area = e.target.value;
      renderTasks(el);
    });
    $("taskFilterStatus").addEventListener("change", (e) => {
      state.filters.status = e.target.value;
      renderTasks(el);
    });
    $("taskFilterPrio").addEventListener("change", (e) => {
      state.filters.priority = e.target.value;
      renderTasks(el);
    });
    $("taskFilterUnsub").addEventListener("change", (e) => {
      state.filters.unsubmittedOnly = e.target.checked;
      renderTasks(el);
    });
    el.querySelectorAll("[data-subview]").forEach((b) =>
      b.addEventListener("click", () => {
        state.taskSubView = b.dataset.subview;
        renderTasks(el);
      })
    );

    renderTaskSubView(filtered);
  }

  function filteredTasksRefresh() {
    return getFilteredTasks();
  }

  function renderTaskSubView(tasks) {
    const body = $("taskViewBody");
    if (!body) return;

    if (state.taskSubView === "table") {
      body.innerHTML = `<div class="card" style="padding:0;overflow:hidden;">
        ${
          tasks.length
            ? `<div class="table-wrap"><table class="data-table">
                <thead>
                  <tr>
                    <th>상태</th>
                    <th>업무영역</th>
                    <th>작업명</th>
                    <th>우선순위</th>
                    <th>마감일시</th>
                    <th>요청자 · 채널</th>
                    <th>진행률</th>
                    <th>바로가기</th>
                  </tr>
                </thead>
                <tbody>
                  ${tasks
                    .map(
                      (t) => `<tr data-open-task="${t.id}">
                        <td><span class="pill status-${t.status}">${esc(t.status)}</span></td>
                        <td><span class="pill">${esc(t.work_area)}</span></td>
                        <td>
                          <div style="font-weight:700;">${esc(t.title)}</div>
                          <div style="display:flex;gap:4px;margin-top:3px;flex-wrap:wrap;">
                            ${(t.tags || []).slice(0, 4).map((tg) => `<span class="pill tag">#${esc(tg)}</span>`).join("")}
                          </div>
                        </td>
                        <td><span class="pill prio-${t.priority}">${esc(t.priority)}</span></td>
                        <td>
                          <span class="pill urg-${t.dday.urgency}">${esc(t.dday.label)}</span>
                          <div style="font-size:11px;color:var(--text-muted);margin-top:2px;">${esc(t.deadline || "")}</div>
                        </td>
                        <td style="font-size:12px;">
                          <div>${esc(t.requester || "-")}</div>
                          <div style="color:var(--text-muted)">${esc(t.request_channel || "")}</div>
                        </td>
                        <td style="font-size:12px;">${t.checklist_total ? `${t.checklist_done}/${t.checklist_total}` : "-"}</td>
                        <td onclick="event.stopPropagation()">
                          <div style="display:flex;gap:4px;">
                            ${t.task_folder ? `<button class="icon-btn sm" data-open-path="${esc(t.task_folder)}" title="작업 폴더 열기">📂</button>` : ""}
                            <button class="icon-btn sm" data-open-path="${esc(t.file_path)}" title="작업 노트 열기">📝</button>
                          </div>
                        </td>
                      </tr>`
                    )
                    .join("")}
                </tbody>
              </table></div>`
            : `<div class="empty-hint">조건에 맞는 작업 노트가 없습니다.</div>`
        }
      </div>`;
      body.querySelectorAll("[data-open-task]").forEach((r) => r.addEventListener("click", () => openTaskDrawer(r.dataset.openTask)));
      body.querySelectorAll("[data-open-path]").forEach((b) => b.addEventListener("click", () => openPath(b.dataset.openPath)));
    } else if (state.taskSubView === "kanban") {
      const cols = ["분석", "진행", "보류", "완료"];
      body.innerHTML = `<div class="kanban-board">
        ${cols
          .map((col) => {
            const items = tasks.filter((t) => t.status === col);
            return `<div class="kanban-col" data-kanban-col="${col}">
              <div class="kanban-col-header">
                <span class="pill status-${col}">${col}</span>
                <span style="font-size:12px;color:var(--text-muted)">${items.length}</span>
              </div>
              ${items
                .map(
                  (t) => `<div class="kanban-card" draggable="true" data-task-id="${t.id}">
                    <div class="kanban-card-meta">
                      <span class="pill">${esc(t.work_area)}</span>
                      <span class="pill urg-${t.dday.urgency}">${esc(t.dday.label)}</span>
                    </div>
                    <div class="kanban-card-title">${esc(t.title)}</div>
                    <div class="kanban-card-meta">
                      <span>${esc(t.requester || "자체")}</span>
                      ${t.checklist_total ? `<span>· ☑ ${t.checklist_done}/${t.checklist_total}</span>` : ""}
                    </div>
                  </div>`
                )
                .join("")}
            </div>`;
          })
          .join("")}
      </div>`;

      body.querySelectorAll(".kanban-card").forEach((card) => {
        card.addEventListener("click", () => openTaskDrawer(card.dataset.taskId));
        card.addEventListener("dragstart", (e) => e.dataTransfer.setData("text/plain", card.dataset.taskId));
      });
      body.querySelectorAll(".kanban-col").forEach((colEl) => {
        colEl.addEventListener("dragover", (e) => {
          e.preventDefault();
          colEl.classList.add("drag-over");
        });
        colEl.addEventListener("dragleave", () => colEl.classList.remove("drag-over"));
        colEl.addEventListener("drop", async (e) => {
          e.preventDefault();
          colEl.classList.remove("drag-over");
          const tid = e.dataTransfer.getData("text/plain");
          const newStatus = colEl.dataset.kanbanCol;
          if (!tid || !newStatus) return;
          const res = await api().update_task_status(tid, newStatus);
          if (res.ok) {
            toast(`진행상태를 '${newStatus}'(으)로 안전 갱신했습니다.`);
            await loadState(true);
          } else {
            toast(res.error || "상태 변경 실패");
          }
        });
      });
    } else if (state.taskSubView === "calendar") {
      const base = new Date();
      base.setDate(1);
      base.setMonth(base.getMonth() + state.calendarMonthOffset);
      const year = base.getFullYear();
      const month = base.getMonth() + 1;
      const ymPrefix = `${year}-${String(month).padStart(2, "0")}`;

      const monthTasks = tasks.filter(
        (t) => (t.deadline || "").startsWith(ymPrefix) || (t.submitted_at || "").startsWith(ymPrefix)
      );
      const monthCal = (state.data.work_status.annual_calendar || []).filter((c) => c.months.includes(month));

      body.innerHTML = `<div class="card">
        <div class="card-header">
          <h3 class="card-title">📅 ${year}년 ${month}월 마감 · 제출 · 정기 업무</h3>
          <div style="display:flex;gap:6px;">
            <button class="btn sm" id="calPrev">◀ 이전 달</button>
            <button class="btn sm" id="calToday">이번 달</button>
            <button class="btn sm" id="calNext">다음 달 ▶</button>
          </div>
        </div>
        ${
          monthCal.length
            ? `<div style="margin-bottom:14px;padding:10px 12px;background:var(--accent-soft);border:1px solid var(--accent-border);border-radius:8px;">
                <div style="font-size:12px;font-weight:700;color:var(--accent-hover);margin-bottom:4px;">${month}월 정기 업무</div>
                ${monthCal.map((c) => `<div style="font-size:13px;">• <strong>${esc(c.tasks)}</strong> <span style="color:var(--text-muted)">(${esc(c.system_channel)})</span></div>`).join("")}
              </div>`
            : ""
        }
        ${
          monthTasks.length
            ? `<table class="data-table">
                <thead><tr><th>일자</th><th>구분</th><th>업무영역</th><th>작업명</th><th>상태</th></tr></thead>
                <tbody>
                  ${monthTasks
                    .sort((a, b) => (a.deadline || a.submitted_at).localeCompare(b.deadline || b.submitted_at))
                    .map((t) => {
                      const isSub = (t.submitted_at || "").startsWith(ymPrefix);
                      return `<tr data-open-task="${t.id}">
                        <td><strong>${esc(isSub ? t.submitted_at : t.deadline)}</strong></td>
                        <td><span class="pill">${isSub ? "제출완료" : "마감예정"}</span></td>
                        <td>${esc(t.work_area)}</td>
                        <td><strong>${esc(t.title)}</strong></td>
                        <td><span class="pill status-${t.status}">${esc(t.status)}</span></td>
                      </tr>`;
                    })
                    .join("")}
                </tbody>
              </table>`
            : `<div class="empty-hint">${year}년 ${month}월에 마감·제출 일정이 등록된 작업이 없습니다.</div>`
        }
      </div>`;
      $("calPrev").addEventListener("click", () => {
        state.calendarMonthOffset--;
        renderTaskSubView(tasks);
      });
      $("calToday").addEventListener("click", () => {
        state.calendarMonthOffset = 0;
        renderTaskSubView(tasks);
      });
      $("calNext").addEventListener("click", () => {
        state.calendarMonthOffset++;
        renderTaskSubView(tasks);
      });
      body.querySelectorAll("[data-open-task]").forEach((r) => r.addEventListener("click", () => openTaskDrawer(r.dataset.openTask)));
    }
  }

  // =========================================================================
  // MODULE 4 (SIDE DRAWER): TASK DETAIL INSPECTOR
  // =========================================================================
  function openTaskDrawer(taskId) {
    const t = state.data.tasks.find((x) => x.id === taskId);
    if (!t) return;
    state.openTaskId = taskId;
    renderTaskDrawer(t);
    $("taskDrawer").classList.remove("hidden");
  }

  function closeTaskDrawer() {
    state.openTaskId = null;
    $("taskDrawer").classList.add("hidden");
  }

  function renderTaskDrawer(t) {
    $("drawerAreaBadge").textContent = t.work_area;
    $("drawerTitle").textContent = t.title;

    const analyzeCmd = t.task_folder ? `/작업분석 "${t.task_folder}"` : `/작업분석 ${t.title}`;
    const execCmd = t.task_folder ? `/작업처리 "${t.task_folder}"` : `/작업처리 ${t.title}`;
    const archiveCmd = t.task_folder ? `/작업정리 "${t.task_folder}"` : `/작업정리`;

    $("drawerBody").innerHTML = `
      <div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:14px;">
        <select id="drawerStatusSelect" style="padding:5px 8px;font-weight:700;">
          ${["분석", "진행", "보류", "완료"].map((s) => `<option value="${s}" ${t.status === s ? "selected" : ""}>상태: ${s}</option>`).join("")}
        </select>
        ${t.task_folder ? `<button class="btn sm primary" data-open-path="${esc(t.task_folder)}">📂 작업 폴더 열기</button>` : ""}
        <button class="btn sm" data-open-path="${esc(t.file_path)}">📝 노트 원문 열기</button>
        <button class="btn sm" data-copy-cmd="${esc(execCmd)}">📋 /작업처리 복사</button>
        ${t.is_in_inbox ? `<button class="btn sm" data-copy-cmd="${esc(archiveCmd)}">📦 /작업정리 복사</button>` : ""}
      </div>

      <div class="card" style="padding:12px 14px;">
        <div class="grid-2" style="gap:8px;font-size:12.5px;">
          <div><span style="color:var(--text-muted)">우선순위:</span> <span class="pill prio-${t.priority}">${esc(t.priority)}</span></div>
          <div><span style="color:var(--text-muted)">마감일시:</span> <strong>${esc(t.deadline || "미정")}</strong> <span class="pill urg-${t.dday.urgency}">${esc(t.dday.label)}</span></div>
          <div><span style="color:var(--text-muted)">요청자:</span> ${esc(t.requester || "-")} (${esc(t.request_channel || "-")})</div>
          <div><span style="color:var(--text-muted)">제출처:</span> ${esc(t.submit_target || "-")} (${esc(t.submit_channel || "-")})</div>
          <div><span style="color:var(--text-muted)">제출일시:</span> ${esc(t.submitted_at || "미제출")}</div>
          <div><span style="color:var(--text-muted)">최근수정:</span> ${esc(t.updated_at)}</div>
        </div>
        ${
          t.tags.length
            ? `<div style="margin-top:8px;display:flex;gap:4px;flex-wrap:wrap;">${t.tags.map((tg) => `<span class="pill tag">#${esc(tg)}</span>`).join("")}</div>`
            : ""
        }
      </div>

      ${
        t.checklist.length
          ? `<div class="card" style="padding:12px 14px;">
              <div class="card-header" style="margin-bottom:6px;">
                <h3 class="card-title">☑ 체크리스트 (${t.checklist_done}/${t.checklist_total})</h3>
                <span style="font-size:11px;color:var(--text-muted)">클릭 시 원본 .md 안전 갱신</span>
              </div>
              ${t.checklist
                .map(
                  (c) => `<div class="check-item ${c.done ? "done" : ""}" data-cb-line="${c.line_no}">
                    <input type="checkbox" ${c.done ? "checked" : ""} />
                    <span>${esc(c.text)}</span>
                  </div>`
                )
                .join("")}
            </div>`
          : ""
      }

      ${
        t.artifacts.length
          ? `<div class="card" style="padding:12px 14px;">
              <h3 class="card-title" style="margin-bottom:8px;">📎 산출물 (${t.artifacts.length})</h3>
              ${t.artifacts
                .map(
                  (a) => `<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;padding:6px 0;border-bottom:1px solid var(--border);font-size:12.5px;">
                    <div style="min-width:0;">
                      <strong>${esc(a.name)}</strong>
                      ${!a.exists ? `<span class="pill prio-높음" style="margin-left:4px;">파일 없음</span>` : ""}
                      <div style="font-size:11.5px;color:var(--text-muted)">${esc(a.meta)}</div>
                    </div>
                    ${a.target ? `<button class="btn sm" data-open-path="${esc(a.target)}">열기</button>` : ""}
                  </div>`
                )
                .join("")}
            </div>`
          : ""
      }

      <div class="card" style="padding:14px 16px;">
        <h3 class="card-title" style="margin-bottom:8px;">📄 작업 노트 본문</h3>
        <div id="drawerMdBody" class="md-prose"><div class="empty-hint" style="padding:12px;">본문을 불러오는 중...</div></div>
      </div>

      <div style="display:flex;gap:6px;margin-top:8px;">
        <button class="btn sm" data-copy-cmd="${esc(analyzeCmd)}">📋 /작업분석 복사</button>
        ${t.task_folder ? `<button class="btn sm" data-copy-cmd="${esc(t.task_folder)}">📁 폴더 경로 복사</button>` : ""}
      </div>
    `;

    $("drawerStatusSelect").addEventListener("change", async (e) => {
      const res = await api().update_task_status(t.id, e.target.value);
      if (res.ok) {
        toast(`상태를 '${e.target.value}'(으)로 변경했습니다.`);
        await loadState(true);
      }
    });
    $("drawerBody").querySelectorAll("[data-open-path]").forEach((b) => b.addEventListener("click", () => openPath(b.dataset.openPath)));
    $("drawerBody").querySelectorAll("[data-copy-cmd]").forEach((b) => b.addEventListener("click", () => copyText(b.dataset.copyCmd)));
    $("drawerBody").querySelectorAll("[data-cb-line]").forEach((row) =>
      row.addEventListener("click", async () => {
        const res = await api().toggle_task_checkbox(t.id, Number(row.dataset.cbLine));
        if (res.ok) await loadState(true);
      })
    );

    // Lazily load rendered Markdown body for this task only
    api()
      .get_task_detail(t.id)
      .then((res) => {
        const box = $("drawerMdBody");
        if (box && state.openTaskId === t.id) {
          box.innerHTML = res.html || "";
        }
      });
  }

  // =========================================================================
  // MODULE 5: WORK RESOURCES CENTER
  // =========================================================================
  function renderResources(el) {
    const d = state.data;
    const ws = d.work_status;
    const tab = state.resourceTab;

    el.innerHTML = `
      <div class="toolbar">
        <div class="seg-tabs">
          <button class="seg-tab ${tab === "calendar" ? "active" : ""}" data-rtab="calendar">📅 1~12월 연간 캘린더</button>
          <button class="seg-tab ${tab === "systems" ? "active" : ""}" data-rtab="systems">🖥️ 필수 시스템 (${ws.systems.length})</button>
          <button class="seg-tab ${tab === "contacts" ? "active" : ""}" data-rtab="contacts">🤝 협업처 · 이력</button>
          <button class="seg-tab ${tab === "rules" ? "active" : ""}" data-rtab="rules">📏 운영 규칙 · 주의사항</button>
        </div>
        ${ws.exists ? `<button class="btn sm" data-open-path="${esc(ws.path)}">업무현황.md 편집</button>` : ""}
      </div>
      <div id="resourceBody"></div>
    `;

    el.querySelectorAll("[data-rtab]").forEach((b) =>
      b.addEventListener("click", () => {
        state.resourceTab = b.dataset.rtab;
        renderResources(el);
      })
    );
    el.querySelectorAll("[data-open-path]").forEach((b) => b.addEventListener("click", () => openPath(b.dataset.openPath)));

    const body = $("resourceBody");
    if (tab === "calendar") {
      body.innerHTML = `<div class="month-grid">
        ${Array.from({ length: 12 }, (_, i) => i + 1)
          .map((m) => {
            const items = ws.annual_calendar.filter((c) => c.months.includes(m));
            return `<div class="month-card ${m === d.current_month ? "current" : ""}">
              <div class="month-card-head">
                <span>${m}월</span>
                ${m === d.current_month ? `<span class="pill status-진행">이번 달</span>` : ""}
              </div>
              ${
                items.length
                  ? items
                      .map(
                        (c) => `<div style="font-size:12.5px;margin-bottom:6px;padding-bottom:5px;border-bottom:1px dashed var(--border);">
                          <div style="font-weight:600;">${esc(c.tasks)}</div>
                          <div style="font-size:11.5px;color:var(--text-muted)">${esc(c.system_channel || "")}</div>
                          ${c.ref_path ? `<button class="btn sm" style="margin-top:4px;" data-open-path="${esc(c.ref_path)}">전년도 폴더</button>` : ""}
                        </div>`
                      )
                      .join("")
                  : `<div style="font-size:12px;color:var(--text-muted)">등록 항목 없음</div>`
              }
            </div>`;
          })
          .join("")}
      </div>`;
      body.querySelectorAll("[data-open-path]").forEach((b) => b.addEventListener("click", () => openPath(b.dataset.openPath)));
    } else if (tab === "systems") {
      body.innerHTML = `<div class="card">
        ${
          ws.systems.length
            ? `<table class="data-table">
                <thead><tr><th>시스템명</th><th>용도</th><th>권한 신청 · 접속 안내</th><th>열기</th></tr></thead>
                <tbody>
                  ${ws.systems
                    .map(
                      (s) => `<tr>
                        <td><strong>${esc(s.name)}</strong></td>
                        <td>${esc(s.purpose)}</td>
                        <td>${esc(s.access)}</td>
                        <td>${s.url ? `<button class="btn sm primary" data-open-path="${esc(s.url)}">접속</button>` : "-"}</td>
                      </tr>`
                    )
                    .join("")}
                </tbody>
              </table>`
            : `<div class="empty-hint">업무현황.md에 등록된 필수 시스템 표가 없습니다.</div>`
        }
      </div>`;
      body.querySelectorAll("[data-open-path]").forEach((b) => b.addEventListener("click", () => openPath(b.dataset.openPath)));
    } else if (tab === "contacts") {
      const partners = d.analytics.partner_history || [];
      body.innerHTML = `
        <div class="grid-2">
          <div class="card">
            <h3 class="card-title" style="margin-bottom:10px;">🏢 업무현황.md 등록 협업처 (${ws.contacts.length})</h3>
            ${
              ws.contacts.length
                ? `<table class="data-table">
                    <thead><tr><th>부서·기관</th><th>협업 업무</th><th>담당·채널</th></tr></thead>
                    <tbody>
                      ${ws.contacts.map((c) => `<tr><td><strong>${esc(c.org)}</strong></td><td>${esc(c.role)}</td><td>${esc(c.contact)}</td></tr>`).join("")}
                    </tbody>
                  </table>`
                : `<div class="empty-hint">등록된 협업처가 없습니다.</div>`
            }
          </div>
          <div class="card">
            <h3 class="card-title" style="margin-bottom:10px;">🔄 작업 노트 기반 협업 이력 (${partners.length})</h3>
            ${
              partners.length
                ? partners
                    .map(
                      (p) => `<div style="padding:8px 0;border-bottom:1px solid var(--border);">
                        <div style="display:flex;justify-content:space-between;font-weight:700;">
                          <span>${esc(p.partner)}</span>
                          <span class="pill">${p.count}건</span>
                        </div>
                        <div style="margin-top:4px;display:flex;flex-wrap:wrap;gap:5px;">
                          ${p.tasks.map((tk) => `<button class="btn sm" data-open-task="${tk.id}">${esc(tk.title)}</button>`).join("")}
                        </div>
                      </div>`
                    )
                    .join("")
                : `<div class="empty-hint">집계된 요청자·제출처 이력이 없습니다.</div>`
            }
          </div>
        </div>
      `;
      body.querySelectorAll("[data-open-task]").forEach((b) => b.addEventListener("click", () => openTaskDrawer(b.dataset.openTask)));
    } else if (tab === "rules") {
      const naming = d.profile.naming || {};
      const customRules = d.profile.custom_rules || [];
      body.innerHTML = `
        <div class="grid-2">
          <div class="card">
            <h3 class="card-title" style="margin-bottom:10px;">📐 profile.yaml 명명 · 개인 규칙</h3>
            <div style="font-size:13px;line-height:1.8;">
              <div><strong>폴더명 규칙:</strong> <code>${esc(naming.folder_rule || "-")}</code></div>
              <div><strong>산출물 파일명:</strong> <code>${esc(naming.file_rule || "-")}</code></div>
              <div><strong>허용 채널:</strong> ${(d.profile.channels?.allowed || []).map((c) => `<span class="pill">${esc(c)}</span>`).join(" ")}</div>
            </div>
            <h4 style="margin:14px 0 6px;font-size:13.5px;">나만의 업무 규칙 (custom_rules)</h4>
            ${
              customRules.length
                ? `<ul style="margin:0;padding-left:18px;">${customRules.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>`
                : `<div style="font-size:12.5px;color:var(--text-muted)">등록된 custom_rules가 없습니다. 설정 탭에서 추가할 수 있습니다.</div>`
            }
          </div>
          <div class="card">
            <h3 class="card-title" style="margin-bottom:10px;">⚠️ 실무 주의사항 · 인수인계 메모</h3>
            <div class="md-prose">${ws.handover_markdown ? `<pre style="white-space:pre-wrap;font-family:inherit;">${esc(ws.handover_markdown)}</pre>` : `<div class="empty-hint">업무현황.md에 인수인계 메모가 없습니다.</div>`}</div>
          </div>
        </div>
      `;
    }
  }

  // =========================================================================
  // MODULE 6: RECONCILE RADAR & SKILL BRIDGE
  // =========================================================================
  function renderReconcile(el) {
    const d = state.data;
    const r = d.reconcile;
    const ws = d.work_status;

    el.innerHTML = `
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">🤖 AI 업무 5종 스킬 원클릭 브리지</h3>
          <span style="font-size:12px;color:var(--text-muted)">클릭하면 채팅창에 바로 붙여넣을 수 있는 정확한 경로 명령어가 복사됩니다.</span>
        </div>
        <div style="display:flex;flex-wrap:wrap;gap:8px;">
          <button class="btn primary" data-copy-cmd="/업무현황">📋 /업무현황 (전체 현행화)</button>
          <button class="btn" data-copy-cmd="/작업정리">📦 /작업정리 (Inbox 일괄 아카이브)</button>
          <button class="btn" data-copy-cmd="/폴더정리">🗂️ /폴더정리 (폴더 체계 설계·이주)</button>
          ${r.inbox_folder ? `<button class="btn" data-open-path="${esc(r.inbox_folder)}">📂 Inbox 폴더 열기</button>` : ""}
          ${r.cleanup_waiting.path ? `<button class="btn" data-open-path="${esc(r.cleanup_waiting.path)}">🗑️ 98. 정리대기 (${r.cleanup_waiting.count}건)</button>` : ""}
        </div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">📦 완료 · 아카이브 대기 (${r.archive_candidates.length})</h3>
            ${r.archive_candidates.length ? `<button class="btn sm" data-copy-cmd="/작업정리">일괄 /작업정리 복사</button>` : ""}
          </div>
          ${
            r.archive_candidates.length
              ? r.archive_candidates
                  .map(
                    (c) => `<div class="manual-card">
                      <div>
                        <strong>${esc(c.title)}</strong>
                        <div style="font-size:11.5px;color:var(--text-muted)">${esc(c.work_area)} · Inbox 잔류 중</div>
                      </div>
                      <button class="btn sm" data-copy-cmd="${esc(c.command)}">명령 복사</button>
                    </div>`
                  )
                  .join("")
              : `<div class="empty-hint">Inbox에 남아 있는 완료 작업이 없습니다.</div>`
          }
        </div>

        <div class="card">
          <div class="card-header">
            <h3 class="card-title">👻 작업 노트 없는 Inbox 폴더 (${r.orphan_inbox_folders.length})</h3>
          </div>
          ${
            r.orphan_inbox_folders.length
              ? r.orphan_inbox_folders
                  .map(
                    (o) => `<div class="manual-card">
                      <div>
                        <strong>${esc(o.name)}</strong>
                        <div style="font-size:11.5px;color:var(--text-muted)">${esc(o.path)}</div>
                      </div>
                      <div style="display:flex;gap:5px;">
                        <button class="btn sm" data-open-path="${esc(o.path)}">열기</button>
                        <button class="btn sm primary" data-copy-cmd="${esc(o.command)}">/작업분석 복사</button>
                      </div>
                    </div>`
                  )
                  .join("")
              : `<div class="empty-hint">모든 Inbox 폴더에 작업 노트가 연결되어 있습니다.</div>`
          }
        </div>

        <div class="card">
          <div class="card-header">
            <h3 class="card-title">🔗 깨진 폴더 · 산출물 경로 (${r.broken_links.length})</h3>
          </div>
          ${
            r.broken_links.length
              ? r.broken_links
                  .map(
                    (b) => `<div class="manual-card">
                      <div style="min-width:0;">
                        <span class="pill prio-높음">${esc(b.kind)}</span>
                        <strong style="margin-left:5px;">${esc(b.title)}</strong>
                        <div style="font-size:11.5px;color:var(--text-muted);word-break:break-all;margin-top:3px;">${esc(b.target)}</div>
                      </div>
                      <button class="btn sm" data-open-task="${b.id}">노트 확인</button>
                    </div>`
                  )
                  .join("")
              : `<div class="empty-hint">깨진 로컬 경로가 감지되지 않았습니다.</div>`
          }
        </div>

        <div class="card">
          <div class="card-header">
            <h3 class="card-title">⏱️ 장기 미갱신(14일+) · 표 불일치 (${r.stale_tasks.length + r.status_mismatches.length})</h3>
          </div>
          ${
            r.stale_tasks.length || r.status_mismatches.length
              ? [
                  ...r.stale_tasks.map(
                    (s) => `<div class="manual-card">
                      <div>
                        <span class="pill status-보류">${s.age_days}일 미갱신</span>
                        <strong style="margin-left:5px;">${esc(s.title)}</strong>
                      </div>
                      <button class="btn sm" data-open-task="${s.id}">열기</button>
                    </div>`
                  ),
                  ...r.status_mismatches.map(
                    (m) => `<div class="manual-card">
                      <div>
                        <span class="pill">표 불일치</span>
                        <strong style="margin-left:5px;">${esc(m.title)}</strong>
                        <div style="font-size:11.5px;color:var(--text-muted);margin-top:2px;">${esc(m.reason)}</div>
                      </div>
                      <button class="btn sm" data-copy-cmd="/업무현황">/업무현황</button>
                    </div>`
                  ),
                ].join("")
              : `<div class="empty-hint">장기 방치 작업이나 현황 표 불일치가 없습니다.</div>`
          }
        </div>
      </div>

      ${
        ws.exists
          ? `<div class="card">
              <div class="card-header">
                <h3 class="card-title">📄 업무현황.md 전체 미리보기</h3>
                <button class="btn sm" data-open-path="${esc(ws.path)}">외부 앱으로 열기</button>
              </div>
              <div class="md-prose">${ws.rendered_html}</div>
            </div>`
          : ""
      }
    `;

    el.querySelectorAll("[data-copy-cmd]").forEach((b) => b.addEventListener("click", () => copyText(b.dataset.copyCmd, `${b.dataset.copyCmd} 복사됨`)));
    el.querySelectorAll("[data-open-path]").forEach((b) => b.addEventListener("click", () => openPath(b.dataset.openPath)));
    el.querySelectorAll("[data-open-task]").forEach((b) => b.addEventListener("click", () => openTaskDrawer(b.dataset.openTask)));
  }

  // =========================================================================
  // MODULE 7: ANALYTICS & HANDOVER
  // =========================================================================
  function renderBarList(pairs, total) {
    if (!pairs.length) return `<div class="empty-hint">데이터 없음</div>`;
    const max = Math.max(...pairs.map((p) => p[1]), 1);
    return pairs
      .map(
        ([label, val]) => `<div class="bar-row">
          <div class="bar-label" title="${esc(label)}">${esc(label)}</div>
          <div class="bar-track"><div class="bar-fill" style="width:${Math.round((val / max) * 100)}%"></div></div>
          <div class="bar-val">${val}건</div>
        </div>`
      )
      .join("");
  }

  function renderAnalytics(el) {
    const a = state.data.analytics;
    el.innerHTML = `
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">📤 실적 리포트 & 인수인계 패키지 내보내기</h3>
        </div>
        <div style="display:flex;flex-wrap:wrap;gap:8px;">
          <button class="btn" data-export="week:md">주간 실적 (.md)</button>
          <button class="btn" data-export="month:md">월간 실적 (.md)</button>
          <button class="btn" data-export="year:md">연간 실적 (.md)</button>
          <button class="btn" data-export="all:csv">전체 작업 DB (.csv)</button>
          <button class="btn primary" id="btnExportHandover">🎁 후임자 인수인계 브리핑 패키지 (.html)</button>
        </div>
      </div>

      <div class="kpi-grid">
        <div class="kpi-card">
          <div class="kpi-label">총 누적 작업</div>
          <div class="kpi-value">${a.total}</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">완료 작업</div>
          <div class="kpi-value success">${a.status_counts["완료"] || 0}</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">마감 준수율</div>
          <div class="kpi-value accent">${a.on_time_rate !== null ? a.on_time_rate + "%" : "-"}</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">미제출 진행 작업</div>
          <div class="kpi-value">${a.unsubmitted_active}</div>
        </div>
      </div>

      <div class="grid-2">
        <div class="card">
          <h3 class="card-title" style="margin-bottom:12px;">🗂️ 업무영역별 비중</h3>
          ${renderBarList(a.by_work_area, a.total)}
        </div>
        <div class="card">
          <h3 class="card-title" style="margin-bottom:12px;">📆 월별 완료 추이</h3>
          ${renderBarList(a.monthly_done, a.total)}
        </div>
        <div class="card">
          <h3 class="card-title" style="margin-bottom:12px;">📌 작업유형 · 요청채널</h3>
          ${renderBarList(a.by_task_type, a.total)}
          <div style="margin-top:14px;padding-top:12px;border-top:1px solid var(--border);">
            ${renderBarList(a.by_request_channel, a.total)}
          </div>
        </div>
        <div class="card">
          <h3 class="card-title" style="margin-bottom:12px;">🏷️ 자주 사용된 태그 TOP 15</h3>
          <div style="display:flex;flex-wrap:wrap;gap:6px;">
            ${
              a.top_tags.length
                ? a.top_tags.map(([t, c]) => `<span class="pill tag">#${esc(t)} (${c})</span>`).join("")
                : `<div class="empty-hint">태그 데이터 없음</div>`
            }
          </div>
        </div>
      </div>
    `;

    el.querySelectorAll("[data-export]").forEach((b) =>
      b.addEventListener("click", async () => {
        const [period, fmt] = b.dataset.export.split(":");
        const res = await api().export_report(period, fmt);
        if (res.ok) toast(`리포트 저장 완료: ${res.path}`);
      })
    );
    $("btnExportHandover").addEventListener("click", async () => {
      const res = await api().export_handover();
      if (res.ok) toast(`인수인계 패키지를 생성하고 브라우저로 열었습니다.`);
    });
  }

  // =========================================================================
  // SETTINGS (profile.yaml GUI Editor & Workspaces)
  // =========================================================================
  function renderSettings(el) {
    const p = state.data.profile;
    const meta = p._meta || {};
    el.innerHTML = `
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">⚙️ 업무 스킬 공통 설정 (profile.yaml)</h3>
          <span class="pill">${esc(meta.profile_yaml_path || "")}</span>
        </div>

        <div class="grid-2">
          <div class="form-row">
            <label>업무현황.md 파일 경로 (note.work_system_note)</label>
            <div class="input-with-btn">
              <input id="setWsNote" type="text" value="${esc(p.note?.work_system_note || "")}" />
              <button class="btn sm" data-pick-file="setWsNote">찾기</button>
            </div>
          </div>
          <div class="form-row">
            <label>작업 노트 폴더 경로 (note.folder)</label>
            <div class="input-with-btn">
              <input id="setNoteFolder" type="text" value="${esc(p.note?.folder || "")}" />
              <button class="btn sm" data-pick-folder="setNoteFolder">찾기</button>
            </div>
          </div>
          <div class="form-row">
            <label>Inbox 폴더 경로 (workspace.inbox_folder)</label>
            <div class="input-with-btn">
              <input id="setInboxFolder" type="text" value="${esc(p.workspace?.inbox_folder || "")}" />
              <button class="btn sm" data-pick-folder="setInboxFolder">찾기</button>
            </div>
          </div>
          <div class="form-row">
            <label>작업 노트 저장 모드 (note.mode)</label>
            <select id="setNoteMode">
              <option value="central" ${p.note?.mode === "central" ? "selected" : ""}>central (한 폴더에 모아 관리)</option>
              <option value="per-task" ${p.note?.mode === "per-task" ? "selected" : ""}>per-task (각 태스크 폴더 안에 저장)</option>
            </select>
          </div>
          <div class="form-row">
            <label>허용 채널 (쉼표 구분)</label>
            <input id="setChannels" type="text" value="${esc((p.channels?.allowed || []).join(", "))}" />
          </div>
          <div class="form-row">
            <label>표준 추천 태그 (쉼표 구분)</label>
            <input id="setTags" type="text" value="${esc((p.note?.preferred_tags || []).join(", "))}" />
          </div>
        </div>

        <div class="form-row">
          <label>아카이브 상위 폴더 목록 (줄바꿈 구분)</label>
          <textarea id="setArchives" rows="3">${esc((p.workspace?.archive_roots || []).join("\n"))}</textarea>
        </div>

        <div class="form-row">
          <label>나만의 업무 규칙 — custom_rules (줄바꿈 구분)</label>
          <textarea id="setRules" rows="4">${esc((p.custom_rules || []).join("\n"))}</textarea>
        </div>

        <div style="display:flex;gap:8px;justify-content:flex-end;">
          <button class="btn" id="btnCreateStarterWs">새 업무현황.md 템플릿 생성</button>
          <button class="btn primary" id="btnSaveSettings">설정 저장 및 재동기화</button>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">🔔 앱 버전 및 자동 업데이트 설정</h3>
          <span class="pill status-진행">현재 버전 v${esc(state.data.app_version || "")}</span>
        </div>
        <div class="form-row">
          <label>업데이트 확인 URL (GitHub Releases API 또는 release.json)</label>
          <input id="setUpdateUrl" type="url" value="${esc(state.data.update_settings?.update_url || "")}" />
        </div>
        <div class="form-row">
          <label style="display:inline-flex;align-items:center;gap:6px;cursor:pointer;color:var(--text);">
            <input type="checkbox" id="setAutoUpdate" ${state.data.update_settings?.auto_check_updates ? "checked" : ""} />
            앱 시작 시 새 버전 자동 확인 (알림 배지 표시)
          </label>
        </div>
        <div style="display:flex;gap:8px;justify-content:flex-end;">
          <button class="btn" id="btnCheckUpdateNow">지금 업데이트 확인</button>
          <button class="btn primary" id="btnSaveUpdateSettings">업데이트 설정 저장</button>
        </div>
      </div>
    `;

    el.querySelectorAll("[data-pick-file]").forEach((b) =>
      b.addEventListener("click", async () => {
        const picked = await api().pick_file("파일 선택");
        if (picked) $(b.dataset.pickFile).value = picked;
      })
    );
    el.querySelectorAll("[data-pick-folder]").forEach((b) =>
      b.addEventListener("click", async () => {
        const picked = await api().pick_folder("폴더 선택");
        if (picked) $(b.dataset.pickFolder).value = picked;
      })
    );
    $("btnCreateStarterWs").addEventListener("click", async () => {
      const folder = await api().pick_folder("업무현황.md를 생성할 업무 루트 폴더");
      if (!folder) return;
      const res = await api().create_starter_work_status(folder);
      if (res.ok) {
        toast("업무현황.md를 생성했습니다.");
        await loadState();
      }
    });
    $("btnSaveSettings").addEventListener("click", async () => {
      const updated = {
        workspace: {
          inbox_folder: $("setInboxFolder").value.trim(),
          archive_roots: $("setArchives").value.split("\n").map((s) => s.trim()).filter(Boolean),
        },
        note: {
          mode: $("setNoteMode").value,
          folder: $("setNoteFolder").value.trim(),
          work_system_note: $("setWsNote").value.trim(),
          preferred_tags: $("setTags").value.split(",").map((s) => s.trim()).filter(Boolean),
        },
        channels: {
          allowed: $("setChannels").value.split(",").map((s) => s.trim()).filter(Boolean),
        },
        custom_rules: $("setRules").value.split("\n").map((s) => s.trim()).filter(Boolean),
      };
      await api().save_profile(updated);
      toast("profile.yaml을 안전하게 저장했습니다.");
      await loadState();
    });
    $("btnSaveUpdateSettings").addEventListener("click", async () => {
      await api().save_update_settings($("setAutoUpdate").checked, $("setUpdateUrl").value.trim());
      toast("업데이트 설정을 저장했습니다.");
      await loadState(true);
    });
    $("btnCheckUpdateNow").addEventListener("click", () => checkUpdateAsync(false));
  }

  async function checkUpdateAsync(silent = true) {
    try {
      const res = await api().check_update();
      state.updateInfo = res;
      const btn = $("btnUpdateNotice");
      if (res && res.ok && res.has_update) {
        if (btn) {
          btn.textContent = `🔔 v${res.latest_version} 업데이트`;
          btn.style.display = "inline-flex";
        }
        if (!silent) openUpdateModal(res);
        else toast(`새 버전 v${res.latest_version}이 출시되었습니다! 상단 버튼을 눌러 업데이트하세요.`);
      } else if (!silent) {
        if (res && res.ok) toast(res.message || `현재 최신 버전(v${res.current_version})을 사용 중입니다.`);
        else toast(`업데이트 확인 실패: ${res?.error || "네트워크 오류"}`);
      }
    } catch {
      if (!silent) toast("업데이트 서버에 연결할 수 없습니다.");
    }
  }

  function openUpdateModal(info) {
    if (!info) return;
    openGenericModal(
      `🔔 MangoDash v${info.latest_version} 업데이트`,
      `
      <div style="margin-bottom:12px;font-size:13.5px;">
        현재 버전 <strong>v${esc(info.current_version)}</strong> → 최신 버전 <strong>v${esc(info.latest_version)}</strong>
      </div>
      ${
        info.notes
          ? `<div class="card" style="padding:10px 12px;max-height:220px;overflow-y:auto;font-size:12.5px;white-space:pre-wrap;">${esc(info.notes)}</div>`
          : ""
      }
      <div style="font-size:12px;color:var(--text-muted);margin-bottom:14px;">
        업데이트를 설치해도 기존 바탕화면·작업표시줄 단축아이콘과 개인 설정·데이터는 그대로 유지됩니다.
      </div>
      <div style="display:flex;justify-content:flex-end;gap:8px;">
        <button class="btn" id="updLater">나중에</button>
        ${info.release_url ? `<button class="btn" id="updBrowser">릴리스 페이지 열기</button>` : ""}
        <button class="btn primary" id="updInstall">${info.download_url ? "지금 다운로드 및 설치" : "다운로드 페이지 열기"}</button>
      </div>
    `
    );
    $("updLater").addEventListener("click", closeGenericModal);
    $("updBrowser")?.addEventListener("click", () => openPath(info.release_url));
    $("updInstall").addEventListener("click", async () => {
      const btn = $("updInstall");
      btn.disabled = true;
      btn.textContent = "설치 파일 다운로드 중...";
      const res = await api().install_update(info.download_url || "", info.release_url || "");
      if (!res.ok) {
        btn.disabled = false;
        btn.textContent = "다시 시도";
        toast(res.error || "업데이트 실행 실패");
      } else if (res.opened_browser) {
        closeGenericModal();
      } else {
        toast("설치 마법사를 실행했습니다. 잠시 후 앱이 자동으로 닫힙니다.");
      }
    });
  }

  // =========================================================================
  // MODALS (Manual, New Task, Pin, Profile, Preview, Global Search)
  // =========================================================================
  function openGenericModal(title, htmlContent, wide = false) {
    $("genericModalTitle").textContent = title;
    $("genericModalBody").innerHTML = htmlContent;
    $("genericModalBox").classList.toggle("wide", wide);
    $("genericModal").classList.remove("hidden");
  }

  function closeGenericModal() {
    $("genericModal").classList.add("hidden");
  }

  function openManualModal(defaultArea = "") {
    const areas = (state.data?.work_status?.work_areas || []).map((a) => a.name);
    const areaOptions = ["공통", ...areas];
    openGenericModal(
      "📖 업무 매뉴얼 · 표준 서식 연결",
      `
      <div class="form-row">
        <label>연결할 파일 / 폴더 / URL</label>
        <div class="input-with-btn">
          <input id="manPath" type="text" placeholder="파일 경로 또는 https://..." />
          <button class="btn sm" id="manPickFile">파일</button>
          <button class="btn sm" id="manPickFolder">폴더</button>
        </div>
      </div>
      <div class="form-row">
        <label>매뉴얼 제목</label>
        <input id="manTitle" type="text" placeholder="예: 2026년 예산 편성 실무 매뉴얼" />
      </div>
      <div class="grid-2">
        <div class="form-row">
          <label>연결 업무영역</label>
          <select id="manArea">
            ${areaOptions.map((a) => `<option value="${esc(a)}" ${a === defaultArea ? "selected" : ""}>${esc(a)}</option>`).join("")}
          </select>
        </div>
        <div class="form-row">
          <label>분류</label>
          <select id="manCat">
            ${["업무 매뉴얼", "표준 서식", "법령·지침", "참고 사례", "시스템 가이드"].map((c) => `<option value="${c}">${c}</option>`).join("")}
          </select>
        </div>
      </div>
      <div class="grid-2">
        <div class="form-row">
          <label>버전 (선택)</label>
          <input id="manVer" type="text" placeholder="예: 1.2 또는 2026개정" />
        </div>
        <div class="form-row">
          <label>설명 (선택)</label>
          <input id="manNote" type="text" placeholder="한 줄 설명" />
        </div>
      </div>
      <div class="form-row" style="display:flex;gap:14px;align-items:center;">
        <label style="display:inline-flex;align-items:center;gap:5px;margin:0;cursor:pointer;">
          <input type="checkbox" id="manPin" /> 홈 대시보드에 고정
        </label>
        <label style="display:inline-flex;align-items:center;gap:5px;margin:0;cursor:pointer;">
          <input type="checkbox" id="manSyncDoc" checked /> 업무현황.md 매뉴얼 표에도 반영
        </label>
      </div>
      <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:14px;">
        <button class="btn" id="manCancel">취소</button>
        <button class="btn primary" id="manSave">매뉴얼 등록</button>
      </div>
    `
    );
    $("manPickFile").addEventListener("click", async () => {
      const f = await api().pick_file("매뉴얼 파일 선택");
      if (f) {
        $("manPath").value = f;
        if (!$("manTitle").value) $("manTitle").value = f.split(/[\\/]/).pop().replace(/\.[^.]+$/, "");
      }
    });
    $("manPickFolder").addEventListener("click", async () => {
      const f = await api().pick_folder("매뉴얼 폴더 선택");
      if (f) {
        $("manPath").value = f;
        if (!$("manTitle").value) $("manTitle").value = f.split(/[\\/]/).pop();
      }
    });
    $("manCancel").addEventListener("click", closeGenericModal);
    $("manSave").addEventListener("click", async () => {
      const path_or_url = $("manPath").value.trim();
      if (!path_or_url) return toast("파일 경로나 URL을 입력해 주세요.");
      await api().add_manual({
        title: $("manTitle").value.trim(),
        work_area: $("manArea").value,
        category: $("manCat").value,
        path_or_url,
        version: $("manVer").value.trim(),
        note: $("manNote").value.trim(),
        pinned: $("manPin").checked,
        sync_to_doc: $("manSyncDoc").checked,
      });
      closeGenericModal();
      toast("매뉴얼이 등록되었습니다.");
      await loadState(true);
    });
  }

  async function previewManual(pathStr) {
    const res = await api().read_manual_preview(pathStr);
    if (!res.ok) return toast(res.error || "미리보기 불가");
    openGenericModal(
      `📖 ${res.title}`,
      `<div style="display:flex;justify-content:flex-end;margin-bottom:10px;">
        <button class="btn sm primary" id="btnPrevOpenExt">기본 앱으로 열기</button>
      </div>
      <div class="md-prose">${res.html}</div>`,
      true
    );
    $("btnPrevOpenExt").addEventListener("click", () => openPath(pathStr));
  }

  function openNewTaskModal(prefillTitle = "") {
    const areas = (state.data?.work_status?.work_areas || []).map((a) => a.name);
    openGenericModal(
      "✨ 새 작업 생성 (Inbox + 표준 작업 노트)",
      `
      <div class="form-row">
        <label>작업명</label>
        <input id="newTaskTitle" type="text" value="${esc(prefillTitle)}" placeholder="예: 하반기 예산 집행 현황 조사" />
      </div>
      <div class="form-row">
        <label>업무영역</label>
        <select id="newTaskArea">
          <option value="미분류">미분류</option>
          ${areas.map((a) => `<option value="${esc(a)}">${esc(a)}</option>`).join("")}
        </select>
      </div>
      <div style="font-size:12px;color:var(--text-muted);margin-bottom:14px;">
        <code>YYMMDD 작업명</code> 규칙으로 Inbox 폴더와 13개 표준 YAML 속성이 포함된 작업 노트를 생성합니다.
      </div>
      <div style="display:flex;justify-content:flex-end;gap:8px;">
        <button class="btn" id="ntCancel">취소</button>
        <button class="btn primary" id="ntCreate">생성</button>
      </div>
    `
    );
    $("ntCancel").addEventListener("click", closeGenericModal);
    $("ntCreate").addEventListener("click", async () => {
      const title = $("newTaskTitle").value.trim();
      if (!title) return toast("작업명을 입력해 주세요.");
      const res = await api().create_quick_task(title, $("newTaskArea").value);
      if (!res.ok) return toast(res.error || "생성 실패");
      closeGenericModal();
      toast("새 작업 폴더와 작업 노트를 생성했습니다.");
      await loadState(true);
    });
  }

  function openPinModal() {
    openGenericModal(
      "📌 즐겨찾기 핀 추가",
      `
      <div class="form-row">
        <label>파일 / 폴더 / URL</label>
        <div class="input-with-btn">
          <input id="pinPath" type="text" placeholder="경로 또는 https://..." />
          <button class="btn sm" id="pinPickFile">파일</button>
          <button class="btn sm" id="pinPickFolder">폴더</button>
        </div>
      </div>
      <div class="form-row">
        <label>표시 이름</label>
        <input id="pinTitle" type="text" placeholder="예: 조직도 / 내부 포털" />
      </div>
      <div style="display:flex;justify-content:flex-end;gap:8px;">
        <button class="btn" id="pinCancel">취소</button>
        <button class="btn primary" id="pinSave">고정</button>
      </div>
    `
    );
    $("pinPickFile").addEventListener("click", async () => {
      const f = await api().pick_file("파일 선택");
      if (f) $("pinPath").value = f;
    });
    $("pinPickFolder").addEventListener("click", async () => {
      const f = await api().pick_folder("폴더 선택");
      if (f) $("pinPath").value = f;
    });
    $("pinCancel").addEventListener("click", closeGenericModal);
    $("pinSave").addEventListener("click", async () => {
      if (!$("pinPath").value.trim()) return toast("경로나 URL을 입력해 주세요.");
      await api().add_pin($("pinTitle").value.trim(), $("pinPath").value.trim());
      closeGenericModal();
      await loadState(true);
    });
  }

  function openAddProfileModal() {
    openGenericModal(
      "🗂️ 새 워크스페이스 프로필 추가",
      `
      <div class="form-row">
        <label>프로필 이름</label>
        <input id="profName" type="text" placeholder="예: 사이드 프로젝트 / 전임자 아카이브" />
      </div>
      <div class="form-row">
        <label>업무현황.md 경로 (선택)</label>
        <div class="input-with-btn">
          <input id="profWs" type="text" />
          <button class="btn sm" id="profPickWs">찾기</button>
        </div>
      </div>
      <div class="form-row">
        <label>작업 노트 폴더 (선택)</label>
        <div class="input-with-btn">
          <input id="profNote" type="text" />
          <button class="btn sm" id="profPickNote">찾기</button>
        </div>
      </div>
      <div style="display:flex;justify-content:flex-end;gap:8px;">
        <button class="btn" id="profCancel">취소</button>
        <button class="btn primary" id="profSave">추가 및 전환</button>
      </div>
    `
    );
    $("profPickWs").addEventListener("click", async () => {
      const f = await api().pick_file("업무현황.md 선택");
      if (f) $("profWs").value = f;
    });
    $("profPickNote").addEventListener("click", async () => {
      const f = await api().pick_folder("작업 노트 폴더 선택");
      if (f) $("profNote").value = f;
    });
    $("profCancel").addEventListener("click", closeGenericModal);
    $("profSave").addEventListener("click", async () => {
      await api().add_profile({
        name: $("profName").value.trim() || "새 워크스페이스",
        work_system_note: $("profWs").value.trim(),
        note_folder: $("profNote").value.trim(),
      });
      closeGenericModal();
      toast("새 워크스페이스로 전환했습니다.");
      await loadState();
    });
  }

  // Global Search (Ctrl+K)
  function openSearchModal() {
    $("searchModal").classList.remove("hidden");
    const inp = $("globalSearchInput");
    inp.value = "";
    inp.focus();
    $("searchResults").innerHTML = `<div class="empty-hint">검색어를 입력하면 작업 노트·매뉴얼·업무현황·협업처를 즉시 검색합니다.</div>`;
  }

  function closeSearchModal() {
    $("searchModal").classList.add("hidden");
  }

  let searchTimer = null;
  async function handleGlobalSearch(q) {
    if (!q.trim()) {
      $("searchResults").innerHTML = `<div class="empty-hint">검색어를 입력하세요...</div>`;
      return;
    }
    const rows = await api().search(q);
    const kindLabel = {
      task: "작업",
      work_area: "업무영역",
      manual: "매뉴얼",
      system: "시스템",
      contact: "협업처",
      calendar: "정기업무",
    };
    if (!rows.length) {
      $("searchResults").innerHTML = `<div class="empty-hint">'${esc(q)}'에 대한 검색 결과가 없습니다.</div>`;
      return;
    }
    $("searchResults").innerHTML = rows
      .map(
        (r, idx) => `<div class="search-row" data-sidx="${idx}">
          <div style="display:flex;align-items:center;gap:6px;">
            <span class="pill status-진행">${kindLabel[r.kind] || r.kind}</span>
            <strong>${esc(r.title)}</strong>
            <span style="font-size:12px;color:var(--text-muted)">${esc(r.subtitle || "")}</span>
          </div>
          ${r.snippet ? `<div style="font-size:12px;color:var(--text-muted)">${r.snippet}</div>` : ""}
        </div>`
      )
      .join("");

    $("searchResults").querySelectorAll(".search-row").forEach((el) => {
      el.addEventListener("click", () => {
        const r = rows[Number(el.dataset.sidx)];
        closeSearchModal();
        if (r.kind === "task") {
          openTaskDrawer(r.doc_id);
        } else if (r.kind === "work_area") {
          state.selectedWorkArea = r.doc_id;
          switchView("works");
        } else if (r.kind === "manual" || r.kind === "system" || r.kind === "calendar") {
          if (r.target_path) openPath(r.target_path);
          else switchView("resources");
        } else {
          switchView("resources");
        }
      });
    });
  }

  // Event Wiring
  function bindGlobalEvents() {
    document.querySelectorAll(".nav-item").forEach((btn) =>
      btn.addEventListener("click", () => switchView(btn.dataset.view))
    );
    $("btnCloseDrawer").addEventListener("click", closeTaskDrawer);
    $("btnUpdateNotice").addEventListener("click", () => openUpdateModal(state.updateInfo));
    $("btnSearchTrigger").addEventListener("click", openSearchModal);
    $("btnQuickTask").addEventListener("click", () => openNewTaskModal(""));
    $("btnAddManual").addEventListener("click", () => openManualModal(""));
    $("btnAddPin").addEventListener("click", openPinModal);
    $("btnAddProfile").addEventListener("click", openAddProfileModal);
    $("btnRefresh").addEventListener("click", () => loadState().then(() => toast("새로고침 완료")));
    $("btnTheme").addEventListener("click", async () => {
      const cur = document.documentElement.getAttribute("data-theme") || "light";
      const next = cur === "dark" ? "light" : "dark";
      await api().set_theme(next);
      document.documentElement.setAttribute("data-theme", next);
      $("btnTheme").textContent = next === "dark" ? "☀️" : "🌙";
    });
    $("profileSelect").addEventListener("change", async (e) => {
      await api().switch_profile(e.target.value);
      state.selectedWorkArea = null;
      closeTaskDrawer();
      await loadState();
    });
    $("btnCloseGenericModal").addEventListener("click", closeGenericModal);
    $("genericModal").addEventListener("click", (e) => {
      if (e.target === $("genericModal")) closeGenericModal();
    });
    $("searchModal").addEventListener("click", (e) => {
      if (e.target === $("searchModal")) closeSearchModal();
    });
    $("globalSearchInput").addEventListener("input", (e) => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => handleGlobalSearch(e.target.value), 120);
    });

    document.addEventListener("click", (e) => {
      const a = e.target.closest("a[href]");
      if (!a) return;
      const rawHref = a.getAttribute("href") || "";
      if (!rawHref || rawHref.startsWith("#")) return;
      e.preventDefault();
      openPath(rawHref);
    });

    document.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        openSearchModal();
      } else if (e.key === "Escape") {
        closeSearchModal();
        closeGenericModal();
        closeTaskDrawer();
      }
    });
  }

  // Wait for pywebview ready
  window.addEventListener("pywebviewready", () => {
    bindGlobalEvents();
    loadState();
  });
})();
