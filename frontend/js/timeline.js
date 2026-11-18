// 실행 과정 (F3019): 단계 표시줄 + 실행 순서대로의 상세 이력, 재계획 지점 구분
const NODE_LABEL = {
  analyze: "요청 분석", plan: "작업 계획", execute: "Tool 실행", judge: "제약 판단", replan: "재계획", targets: "볼거리 계산",
  respond: "응답 생성", save: "계획 저장", calendar: "캘린더 등록",
  planner: "Planner · 작업 목록", worker: "Worker · Tool 수행", verify: "로깅 Agent 검증",
};
const STAGES = [
  ["분석", ["analyze"]], ["계획", ["plan", "planner"]], ["실행", ["execute", "worker", "verify"]],
  ["판단", ["judge", "replan", "targets"]], ["응답", ["respond", "save", "calendar"]],
];
const TOOL_LABEL = {
  search_observation_sites: "관측지 검색", get_dark_windows: "어두운 시간", get_astro_events: "천문현상",
  get_sky_forecast: "단기예보", get_drive_time: "이동 시간", search_astro_guide: "지식 문서",
  get_schedule: "내 일정", register_calendar: "캘린더 등록", get_sky_targets: "볼거리",
};
const ERROR_HINT = {
  NO_API_KEY: "API 키 없음 — 서버 .env 확인", AUTH_ERROR: "API 키 인증 실패", RATE_LIMIT: "호출 한도 초과",
  NO_FORECAST: "예보 범위 밖 — 날씨는 판단하지 않음", NO_RESULT: "결과 없음", NO_ROUTE: "경로 없음",
  INVALID_INPUT: "입력값 오류", MISSING_ARG: "필수 입력 누락", NETWORK_ERROR: "네트워크 오류", API_ERROR: "외부 API 오류",
  NO_INDEX: "지식 문서 색인 없음", NO_CALENDAR_AUTH: "캘린더 계정 연결 필요",
};
const tag = (kind, text) => `<span class="tag ${kind}">${text}</span>`;

class Timeline {
  constructor(root, stepperRoot = null) {
    this.root = root;
    this.root.classList.add("timeline");
    this.stepper = stepperRoot;
    this.clear();
  }

  clear() {
    this.root.innerHTML = "";
    this.step = null;
    this.stage = -1;
    this.replans = 0;
    this.visited = new Set();
    this.drawStepper();
  }

  drawStepper(done = false) {
    if (!this.stepper) return;
    this.stepper.innerHTML = STAGES.map(([label], i) => {
      // 끝난 실행에서 거치지 않은 단계(예: 인사 요청의 계획·실행·판단)는 '건너뜀'으로 흐리게
      const st = done ? (this.visited.has(i) ? "done" : "skip")
        : this.visited.has(i) && i !== this.stage ? "done" : i === this.stage ? "active" : "";
      const n = label === "판단" && this.replans ? `<span class="n">↻${this.replans}</span>` : "";
      return `<div class="step s${i} ${st}"><div class="bar"></div>${label}${n}</div>`;
    }).join("");
  }

  current() { return this.step ? this.step.dataset.node : null; }

  add(ev) {
    const p = ev.payload || {};
    switch (ev.type) {
      case "node_start": {
        if (this.step) this.step.classList.remove("active");
        const div = document.createElement("div");
        const si = STAGES.findIndex(([, nodes]) => nodes.includes(ev.node));
        div.className = `tl-step active s${si} ${ev.node === "replan" ? "replan" : ""}`;
        div.dataset.node = ev.node;
        div.innerHTML = `<div class="name">${esc(NODE_LABEL[ev.node] || ev.node)}<span class="ms"></span></div>`;
        this.root.appendChild(div);
        this.step = div;
        if (si >= 0) { this.stage = si; this.visited.add(si); this.drawStepper(); }
        break;
      }
      case "node_end":
        if (this.step && this.step.dataset.node === ev.node) {
          this.step.querySelector(".ms").textContent = fmt.ms(p.elapsed_ms);
          this.step.classList.remove("active");
        }
        break;
      case "run_end":
        this.stage = STAGES.length;
        this.drawStepper(true);
        this.compact();
        break;
      case "tool_result": {
        const ok = p.ok;
        const how = p.api_calls === 0 && p.cache_hits ? `<span class="cache">캐시</span>` : `API ${p.api_calls ?? "-"}`;
        const err = ok ? "" : ` — ${esc(p.error.code)} ${esc(ERROR_HINT[p.error.code] || "")}`;
        const el = this.item("tool" + (ok ? "" : " err"),
          `<details><summary><span class="${ok ? "ok" : "no"}">${ok ? "●" : "✕"}</span> <b>${esc(TOOL_LABEL[p.tool] || p.tool)}</b> `
          + `<span class="tn">${esc(p.tool)} · ${fmt.ms(p.elapsed_ms)} · ${how}${p.round ? ` · R${p.round}` : ""}</span>${err}</summary>`
          + `<pre>${esc(JSON.stringify(ok ? summarizeData(p.tool, p.data) : p.error, null, 1))}</pre></details>`);
        Object.assign(el.dataset, { tool: p.tool, ok: ok ? "1" : "0", cache: p.api_calls === 0 && p.cache_hits ? "1" : "0", ms: p.elapsed_ms || 0 });
        break;
      }
      case "tool_reused":
        Object.assign(this.item("tool", `<span class="cache">↺</span>`
          + ` <b>${esc(TOOL_LABEL[p.tool] || p.tool)}</b> <span class="tn">${esc(p.tool)}</span> · `
          + `<span class="cache">호출 생략 — 라운드 ${p.from_round ?? 0} 결과 재사용</span>`).dataset, { tool: p.tool, ok: "1", reused: "1", ms: 0 });
        break;
      case "llm_decision":
        this.item("llm", `${tag("llm", "LLM")}${p.kind === "intent" ? "의도" : "계획"} <b>${esc(Array.isArray(p.decision) ? p.decision.map((t) => TOOL_LABEL[t] || t).join(" → ") : p.decision)}</b>`
          + (p.reason ? `<div class="k">${esc(p.reason)}</div>` : "")
          + (p.missing && p.missing.length ? `<div class="k">부족한 정보: ${esc(p.missing.join(", "))}</div>` : ""));
        break;
      case "plan_corrected":
        this.item("warn", `${tag("rule", "규칙")}계획 보정 — ${esc(p.fixes.join(" / "))}`);
        break;
      case "llm_call":
        if (!p.ok) this.item("tool err", `LLM 호출 실패 (${esc(p.error_code)})`);
        break;
      case "judgment":
        this.item(`judge ${p.status}`, `<div class="jl"><b>${esc(p.site)}</b><span class="badge ${p.status}">${STATUS[p.status]}</span></div>`
          + `<div class="k">${fmt.md(p.night)} 밤`
          + (p.observe ? ` · <span class="mono nowrap">${fmt.hm(p.observe[0])}–${fmt.hm(p.observe[1])}</span>` : "")
          + (p.reasons && p.reasons.length ? ` · ${esc(p.reasons[0])}` : "") + `</div>`);
        break;
      case "replan":
        this.replans = p.replan_count;
        this.drawStepper();
        this.item("replan", `↻ 재계획 ${p.replan_count} · ${esc(p.cause_label)} → ${esc(p.strategy_label)}`);
        break;
      case "replan_stop":
        this.item("warn", p.reason === "limit" ? `재계획 상한(${p.replan_count}회) 도달 — 중단` : `더 바꿀 수 있는 조건이 없어 재계획 중단`);
        break;
      case "llm_output_rejected":
        this.item("warn", `${tag("rule", "규칙")}LLM 응답이 계산 결과와 달라 템플릿으로 대체`);
        break;
      case "origin_resolved":
        this.item("", `출발지 좌표 · ${esc(p.origin.name)} <span class="tn">${p.origin.lat.toFixed(3)}, ${p.origin.lon.toFixed(3)}</span>`);
        break;
      case "nights_from_events":
        this.item("", `천문현상 극대일로 날짜 결정 · ${esc(p.nights.join(", "))}`);
        break;
      case "plan_saved":
        this.item("", `계획 #${p.plan_id} 저장` + (p.overlaps.length ? ` · 시간 겹침 ${p.overlaps.length}건` : ""));
        break;
      case "evaluation_referenced":
        this.item(p.verdict === "이상" ? "warn" : "", `직전 실행 판정 참조 · <b>${esc(p.verdict)}</b>${p.warnings?.length ? ` (${esc(p.warnings.join(", "))})` : ""}`);
        break;
      case "task_list":
        this.item("llm", `${tag(p.decided_by === "llm" ? "llm" : "rule", p.decided_by === "llm" ? "LLM" : "규칙")}작업 목록 · `
          + p.tasks.map((t) => `${esc(t.task_id)} ${esc(TOOL_LABEL[t.tool] || t.tool)}`).join(" → ")
          + `<div class="k">고정 인자 ${esc(p.tasks.filter((t) => t.fixed.length).map((t) => `${t.task_id}[${t.fixed.join(",")}]`).join(" "))}</div>`);
        break;
      case "worker_decision":
        this.item(p.action === "retry" ? "llm" : "warn", `${tag(p.decided_by === "llm" ? "llm" : "rule", p.decided_by === "llm" ? "LLM" : "규칙")}Worker · <b>${esc(p.action)}</b> `
          + `${p.args_patch && Object.keys(p.args_patch).length ? esc(JSON.stringify(p.args_patch)) : ""}<div class="k">${esc(p.reason || "")}</div>`);
        break;
      case "escalation":
        this.item("warn", `Worker → Planner 보고 · ${esc(TOOL_LABEL[p.tool] || p.tool)} ${esc(p.code)} — ${esc(p.reason)}`);
        break;
      case "planner_decision":
        this.item("warn", `${tag(p.decided_by === "llm" ? "llm" : "rule", p.decided_by === "llm" ? "LLM" : "규칙")}Planner · <b>${esc(p.action)}</b> — ${esc(p.reason || "")}`);
        break;
      case "worker_report":
        this.item("", `Worker 수행 결과 · ` + p.tasks.map((t) => `${esc(t.task_id)} ${esc(t.status)}${t.retries ? `(재시도 ${t.retries})` : ""}`).join(", "));
        break;
      case "verification":
        this.item(p.verdict === "이상" ? "replan" : "", `로깅 Agent 검증 · <b>${esc(p.verdict)}</b>${p.warnings.length ? ` (${esc(p.warnings.join(", "))})` : ""}`);
        break;
      case "fault_injected":
        this.item("tool err", `검증용 결함 주입 · ${esc(p.kind)}`);
        break;
      case "node_error":
      case "run_error":
        this.item("tool err", `내부 오류 (${esc(p.error)})`);
        break;
      default:
        break;
    }
    this.root.parentElement && (this.root.parentElement.scrollTop = this.root.parentElement.scrollHeight);
  }

  item(cls, html) {
    const target = this.step || this.root;
    const div = document.createElement("div");
    div.className = `tl-item ${cls}`;
    div.innerHTML = html;
    target.appendChild(div);
    return div;
  }

  // 실행이 끝나면 단계마다 Tool 호출이 많을 때(4건 이상) 한 줄 요약으로 접는다. 눌러서 펼치면 하나하나 보인다
  compact() {
    this.root.querySelectorAll(".tl-step").forEach((step) => {
      const items = [...step.querySelectorAll(":scope > .tl-item.tool")];
      if (items.length < 4) return;
      const by = {};
      let fail = 0, cache = 0, reused = 0, ms = 0;
      for (const it of items) {
        const d = it.dataset;
        by[d.tool] = (by[d.tool] || 0) + 1;
        if (d.ok === "0") fail++;
        if (d.cache === "1") cache++;
        if (d.reused === "1") reused++;
        ms += Number(d.ms || 0);
      }
      const det = document.createElement("details");
      det.className = "tl-group" + (fail ? " has-err" : "");
      det.innerHTML = `<summary><span class="gc">${items.length}</span><span class="gt">Tool 호출</span>
          ${Object.entries(by).map(([t, n]) => `<span class="gchip">${esc(TOOL_LABEL[t] || t)} <b>${n}</b></span>`).join("")}
          <span class="gmeta">${fail ? `<span class="no">실패 ${fail}</span> · ` : ""}${cache ? `캐시 ${cache} · ` : ""}${reused ? `재사용 ${reused} · ` : ""}${fmt.ms(ms)}</span></summary>`;
      items[0].before(det);
      items.forEach((it) => det.appendChild(it));
    });
  }

  render(events) { this.clear(); events.forEach((e) => this.add(e)); }
}

function summarizeData(tool, data) {
  if (!data) return data;
  if (tool === "search_observation_sites") return data.sites.map((s) => `${s.name} (${s.distance_km ?? "-"}km)`);
  if (tool === "get_dark_windows") return data.nights.map((n) => ({ 밤: n.date, 어두운시간: [fmt.hm(n.dark_start), fmt.hm(n.dark_end)], 달: n.moon_up, 관측가능: n.windows }));
  if (tool === "get_sky_forecast") return data.hours.map((h) => `${h.at.slice(11, 16)} ${h.text}`);
  if (tool === "get_drive_time") return `${data.depart_at} 출발 → ${data.duration_min}분 (${data.distance_km}km)`;
  if (tool === "get_astro_events") return data.events.map((e) => `${e.date} ${e.time || ""} ${e.name}`);
  if (tool === "search_astro_guide") return data.hits.map((h) => `${h.title} (${h.score})`);
  if (tool === "get_schedule") return data.events.length ? data.events.map((e) => `${e.title} ${e.start}~${e.end}`) : "일정 없음";
  if (tool === "register_calendar") return `${data.event.title} ${data.event.start}`;
  if (tool === "get_sky_targets") return data.targets.map((t) => `${t.name} (${t.how}) ${t.best_at.slice(11, 16)} ${t.dir} ${t.alt}°`);
  return data;
}
