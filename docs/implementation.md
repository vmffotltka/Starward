# 요구사항별 구현

> 요구사항마다 **어떻게 구현했는지 · 어느 소스에 있는지 · 화면에서 어떻게 보이는지**를 정리했다. 코드는 실제 소스에서 그대로 잘라 온 것이고
> (`python scripts/gen_impl_doc.py` 로 다시 생성), 화면은 실제 요청을 보내 찍었다 (`scripts/capture_req_screens.py`).
> 요구사항 표·검증 결과는 [requirements.md](requirements.md) · [verification/README.md](verification/README.md).

**목차** · [F3001 Tool 명세 정의 및 등록](#f3001) · [F3002 후보 조회 Tool](#f3002) · [F3003 상세정보 조회 Tool](#f3003) · [F3004 보조 정보 검색 Tool](#f3004) · [F3005 사용자 요청 분석](#f3005) · [F3006 작업 계획 수립](#f3006) · [F3007 Tool 호출 및 결과 통합](#f3007) · [F3008 제약 적합성 판단](#f3008) · [F3009 재계획](#f3009) · [F3010 대화 맥락 유지](#f3010) · [F3011 최종 응답 생성](#f3011) · [F3012 실행 이벤트 발행](#f3012) · [F3013 실행 로그 저장](#f3013) · [F3014 실행 로그 조회 및 삭제](#f3014) · [F3015 계획 저장 및 조회](#f3015) · [F3016 계획 수정 및 삭제](#f3016) · [F3017 백엔드 API 서버](#f3017) · [F3018 프론트엔드 화면](#f3018) · [F3019 실행 과정 및 상태 표시](#f3019) · [F3020 이상 징후 판단](#f3020) · [F3021 Planner · Worker 구조](#f3021) · [F3022 RAG 검색 Tool](#f3022) · [F3023 캘린더 연동 Tool](#f3023) · [X3001 볼거리 계산 Tool](#x3001) · [X3003 일정 짜기](#x3003) · [X3005 볼거리 · 천문대 · 밤하늘 페이지](#x3005)

## Tool (F3001 ~ F3004)

<a id="f3001"></a>
### F3001 Tool 명세 정의 및 등록

모든 Tool 은 `Tool` 객체(이름 · '언제 쓰는가' 설명 · Pydantic 입력 스키마 · 출력 설명)로 레지스트리에 등록되고, Agent 에는 이름·설명·스키마만 넘긴다(`spec()`). `run()` 이 입력 검증 → 실행 → 예외를 `ok=false` + 실패 코드로 바꾸므로 어떤 예외도 밖으로 나가지 않는다. 외부 API 툴 5종과 로컬 서버 API 툴(RAG·일정)을 `kind` 로 구분한다.

**소스**: [`tools/base.py`](../backend/app/tools/base.py) · [`tools/registry.py`](../backend/app/tools/registry.py)

<img src="screenshots/req/f3002_f3007_tools.png" alt="F3001 화면" width="560">

<sub>[`tools/base.py` L69–98](../backend/app/tools/base.py#L69-98) · `Tool.run`</sub>

```python
def run(self, args: dict | None = None) -> dict:
    stats = CallStats()
    t0 = time.perf_counter()
    try:
        parsed = self.args_model(**(args or {}))
    except ValidationError as e:
        missing = [".".join(str(p) for p in err["loc"]) for err in e.errors() if err["type"] == "missing"]
        if missing:   # 필수 인자 누락: 고칠 값이 없으므로 재시도 판단(LLM) 대상이 아님
            res = fail("MISSING_ARG", f"필수 입력 누락: {', '.join(missing)}")
        else:
            # 필드 단위 오류는 필드 이름, 여러 필드를 함께 보는 검사(예: 시작~끝 길이)는 그 검사 메시지
            fields = ", ".join(".".join(str(p) for p in err["loc"]) or err.get("msg", "").replace("Value error, ", "")
                               for err in e.errors())
            res = fail("INVALID_INPUT", f"입력값 확인 필요: {fields}")
    else:
        try:
            res = self.func(parsed, stats)
        except ToolError as e:
            res = fail(e.code, e.message, **e.meta)
        except Exception as e:  # noqa: BLE001 - Tool 밖으로 예외를 내보내지 않는다
            res = fail("API_ERROR", f"처리 중 오류 ({type(e).__name__})")
    res.setdefault("meta", {})
    res["meta"].update({
        "tool": self.name,
        "source": self.source,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000),
        "api_calls": stats.api_calls,
        "cache_hits": stats.cache_hits,
    })
    return res
```

<sub>[`tools/registry.py` L11–23](../backend/app/tools/registry.py#L11-23) · `_TOOLS`</sub>

```python
_TOOLS: list[Tool] = [
    # 외부 API 툴 (필수)
    sites.TOOL,
    dark_windows.TOOL,
    astro_events.TOOL,
    sky_forecast.TOOL,
    drive_time.TOOL,
    # 로컬 서버 API 툴 (심화)
    astro_guide.TOOL,
    sky_targets.TOOL,
    schedule.SCHEDULE_TOOL,
    schedule.REGISTER_TOOL,
]
```

<a id="f3002"></a>
### F3002 후보 조회 Tool

`get_dark_windows` (한국천문연구원 출몰시각): 밤마다 천문박명 사이의 어두운 시간과 달이 떠 있는 시간을 빼서 관측 가능한 시간 창(후보)을 만든다. 날짜를 주지 않으면 오늘부터 3밤을 기본값으로 쓰고 그 사실을 `meta.defaulted` 로 밝힌다. 유성우처럼 날짜가 정해지는 요청은 `get_astro_events` (천문현상)로 극대일 밤을 보충한다.

**소스**: [`tools/dark_windows.py`](../backend/app/tools/dark_windows.py)

<sub>[`tools/dark_windows.py` L107–136](../backend/app/tools/dark_windows.py#L107-136) · `run`</sub>

```python
def run(a: Args, stats: CallStats) -> dict:
    defaulted = a.dates is None
    if defaulted:
        today = now_kst().date()
        nights = [today + timedelta(days=i) for i in range(DEFAULT_NIGHTS)]
    else:
        if not a.dates:
            raise ToolError("INVALID_INPUT", "밤 날짜가 비어 있습니다")
        nights = sorted({_parse_date(s) for s in a.dates})
        if len(nights) > MAX_NIGHTS:
            raise ToolError("INVALID_INPUT", f"한 번에 최대 {MAX_NIGHTS}밤까지 조회할 수 있습니다")

    results, failed, first_err = [], [], None
    for d in nights:
        try:
            r0 = _riseset(a.lat, a.lon, d, stats)
            r1 = _riseset(a.lat, a.lon, d + timedelta(days=1), stats)
            results.append(compute_night(d, r0, r1, a.moon_policy))
        except ToolError as e:
            if e.code in ("NO_API_KEY", "AUTH_ERROR", "RATE_LIMIT"):
                raise                                  # 다시 해도 같은 결과 -> 바로 실패
            failed.append({"date": d.isoformat(), "code": e.code, "message": e.message})
            first_err = first_err or e
    if not results:
        raise ToolError(first_err.code, first_err.message, failed=failed)

    return ok(
        {"lat": a.lat, "lon": a.lon, "moon_policy": a.moon_policy, "nights": results},
        requested_dates=a.dates,
        used_dates=[d.isoformat() for d in nights],
    # … (이하 생략 — 전체는 링크)
```

<a id="f3003"></a>
### F3003 상세정보 조회 Tool

`get_sky_forecast` (기상청 단기예보): 관측지 좌표를 격자로 바꿔 밤 18~07시의 하늘 상태(SKY)·강수(PTY/POP)를 시간별로 준다. 예보 범위 밖이면 값을 지어내지 않고 `NO_FORECAST` 로 실패해 판단을 '날씨 미확인'으로 남기고, 일부만 있으면 추정으로 표시한다.

**소스**: [`tools/sky_forecast.py`](../backend/app/tools/sky_forecast.py)

<sub>[`tools/sky_forecast.py` L66–97](../backend/app/tools/sky_forecast.py#L66-97) · `run`</sub>

```python
def run(a: Args, stats: CallStats) -> dict:
    try:
        d: date = datetime.strptime(a.date, "%Y-%m-%d").date()
    except ValueError:
        raise ToolError("INVALID_INPUT", f"날짜 형식이 올바르지 않습니다: {a.date} (YYYY-MM-DD)")

    nx, ny = latlon_to_grid(a.lat, a.lon)
    rows, base = _fetch(nx, ny, stats)

    by_time: dict[datetime, dict] = {}
    for r in rows:
        cat = r.get("category")
        if cat in ("SKY", "PTY", "POP"):
            at = datetime.strptime(f'{r["fcstDate"]}{r["fcstTime"]}', "%Y%m%d%H%M")
            by_time.setdefault(at, {})[cat] = str(r["fcstValue"])
    all_times = sorted(by_time)
    fc_range = [tl.fmt(all_times[0]), tl.fmt(all_times[-1])] if all_times else None

    start = datetime(d.year, d.month, d.day, NIGHT_FROM_HOUR)
    end = start + timedelta(hours=NIGHT_HOURS)
    hours = [t for t in all_times if start <= t < end]
    if not hours:
        raise ToolError("NO_FORECAST",
                        f"{d} 밤은 단기예보 범위({fc_range[0][:10]} ~ {fc_range[1][:10]}) 밖이라 날씨를 확인할 수 없습니다"
                        if fc_range else f"{d} 밤 예보가 없습니다",
                        forecast_range=fc_range, base=base)

    out = []
    for t in hours:
        v = by_time[t]
        out.append({
            "at": tl.fmt(t),
    # … (이하 생략 — 전체는 링크)
```

<a id="f3004"></a>
### F3004 보조 정보 검색 Tool

`search_observation_sites` (카카오 로컬): 관측지 이름·주소·좌표·링크·직선거리. `get_drive_time` (카카오모빌리티 미래 운행): '그 시각 출발' 기준 이동 시간. 결과가 없으면 `NO_RESULT` / `NO_ROUTE`.

**소스**: [`tools/sites.py`](../backend/app/tools/sites.py) · [`tools/drive_time.py`](../backend/app/tools/drive_time.py)

<sub>[`tools/sites.py` L56–83](../backend/app/tools/sites.py#L56-83) · `run`</sub>

```python
def run(a: Args, stats: CallStats) -> dict:
    has_origin = a.origin_lat is not None and a.origin_lon is not None
    # 카카오는 최대 45건만 주고, 좌표를 주면 출발지 근처만 나온다.
    # -> (1) 좌표 없이 전국 정확도순 1페이지  (2) 좌표 기준 정확도순 1~3페이지 를 합치고 거리는 직접 계산한다.
    docs: dict[str, dict] = {}
    for d in _search({"query": a.query, "size": 15}, stats):
        docs.setdefault(str(d["id"]), d)
    if has_origin:
        for page in (1, 2, 3):
            got = _search({"query": a.query, "size": 15, "page": page, "y": a.origin_lat, "x": a.origin_lon}, stats)
            for d in got:
                docs.setdefault(str(d["id"]), d)
            if len(got) < 15:
                break

    sites = []
    for d in docs.values():
        s = _to_site(d)
        if a.observatory_only and not (s["category"] or "").endswith("천문대"):
            continue
        if has_origin:
            s["distance_km"] = round(haversine_km(a.origin_lat, a.origin_lon, s["lat"], s["lon"]), 1)
        sites.append(s)

    excluded = set(a.exclude_ids)
    sites = [s for s in sites if s["site_id"] not in excluded]
    if has_origin:
        if a.min_km:
    # … (이하 생략 — 전체는 링크)
```

<sub>[`tools/drive_time.py` L25–48](../backend/app/tools/drive_time.py#L25-48) · `run`</sub>

```python
def run(a: Args, stats: CallStats) -> dict:
    now = now_kst()
    requested = a.depart_at
    note = None
    if requested:
        try:
            dep = tl.parse_dt(requested)
        except ValueError:
            raise ToolError("INVALID_INPUT", f"출발 시각 형식이 올바르지 않습니다: {requested} (YYYY-MM-DDTHH:MM)")
        if dep <= now:
            note = f"요청한 출발 시각({requested})이 이미 지나 지금 출발 기준으로 조회했습니다"
            dep = None
    else:
        dep = None
    if dep is None:
        dep = (now + timedelta(minutes=10)).replace(second=0, microsecond=0)
        if not note:
            note = "출발 시각을 지정하지 않아 지금 출발 기준으로 조회했습니다"

    params = {
        "origin": f"{a.from_lon:.6f},{a.from_lat:.6f}",
        "destination": f"{a.to_lon:.6f},{a.to_lat:.6f}",
        "departure_time": dep.strftime("%Y%m%d%H%M"),
        "summary": "true",
    # … (이하 생략 — 전체는 링크)
```

## 메인 Agent (F3005 ~ F3011)

<a id="f3005"></a>
### F3005 사용자 요청 분석

LLM 이 의도(PLAN/FACT/SAVE/CALENDAR/CHAT)와 조건을 JSON 으로 뽑고, 규칙(`sanitize`)이 형식을 검사한다. 조건은 기준(밤·출발지)·선호(관측지·지역·목표·거리)·제약(출발·귀가·체류·최소 관측)으로 나누고, 말하지 않은 값은 비워 둔다. 계산의 시작점이 없으면 Tool 을 부르기 전에 되묻는다.

**소스**: [`agent/nodes/analyze.py`](../backend/app/agent/nodes/analyze.py)

<img src="screenshots/req/f3005_f3006_analyze_plan.png" alt="F3005 화면" width="560">

<sub>[`agent/nodes/analyze.py` L13–52](../backend/app/agent/nodes/analyze.py#L13-52) · `analyze`</sub>

```python
@traced("analyze")
def analyze(state: dict, config, em) -> dict:
    mem = state["memory"]
    now = now_kst()
    system = ANALYZE_SYSTEM.format(now=f"{now:%Y-%m-%d}({WEEKDAYS[now.weekday()]}) {now:%H:%M}",
                                   calendar=calendar_hint(now))
    try:
        out = chat_json(system, analyze_user(state["message"], mem), em, "analyze", "intent_and_conditions")
    except LLMError as e:
        return {"fatal": {"code": e.code, "message": e.message, "source": "LLM"}}

    intent = out.get("intent") if out.get("intent") in INTENTS else "CHAT"
    changes, warnings = sanitize(out.get("changes") or {})
    prev = mem.get("conditions", {})
    if intent in ("PLAN", "FACT"):
        cond = merge(prev, changes, out.get("clear_fields") or [], bool(out.get("reset")) and intent == "PLAN")
    else:
        cond = dict(prev)

    # 되묻기: Tool 을 부르기 전에 계산의 시작점이 없는 경우 (규칙)
    missing: list[str] = []
    if intent == "PLAN":
        if out.get("unclear_dates") and not cond.get("nights"):
            missing.append("nights")
        if (cond.get("return_by") or cond.get("depart_after")) and not cond.get("origin"):
            missing.append("origin")
        if not any(cond.get(k) for k in ("origin", "site_name", "region")):
            missing.append("origin_or_site")
    save_choice = out.get("save_choice")
    if intent == "SAVE":
        if not mem.get("last_candidates"):
            missing.append("candidates")
        elif not isinstance(save_choice, int):
            save_choice = 1 if len(mem["last_candidates"]) == 1 else None
            if save_choice is None:
                missing.append("save_choice")

    calendar_plan_id = out.get("calendar_plan_id") if isinstance(out.get("calendar_plan_id"), int) else None
    if intent == "CALENDAR":
        calendar_plan_id = calendar_plan_id or mem.get("last_plan_id")
    # … (이하 생략 — 전체는 링크)
```

<a id="f3006"></a>
### F3006 작업 계획 수립

LLM 이 Tool 설명만 보고 필요한 Tool 과 순서를 고르고, 규칙(`validate_plan`)이 의존성·불필요 Tool 을 바로잡는다 (예: 출발지가 없으면 이동 시간 제외). 바로잡은 내용은 `plan_corrected` 이벤트로 남는다. 인사·사용법처럼 Tool 이 필요 없는 요청은 계획 단계를 건너뛴다.

**소스**: [`agent/nodes/plan.py`](../backend/app/agent/nodes/plan.py)

<sub>[`agent/nodes/plan.py` L31–70](../backend/app/agent/nodes/plan.py#L31-70) · `validate_plan`</sub>

```python
def validate_plan(intent: str, cond: dict, chosen: list[str]) -> tuple[list[str], list[str]]:
    """규칙으로 계획을 바로잡는다. (필수 Tool 추가, 쓸 수 없는 Tool 제거, 순서 정렬)"""
    tools = [t for t in dict.fromkeys(chosen) if registry.get(t)]
    fixes = []
    if intent == "PLAN":
        for t in ("search_observation_sites", "get_dark_windows", "get_sky_forecast"):
            if t not in tools:
                tools.append(t)
                fixes.append(f"관측 계획에는 {t} 가 필요해 추가")
        if "get_sky_targets" not in tools:
            tools.append("get_sky_targets")
            fixes.append("추천 후보마다 그 시간에 볼 수 있는 천체를 알려 주려고 get_sky_targets 추가")
    if "get_sky_targets" in tools and "get_dark_windows" not in tools:
        tools.append("get_dark_windows")
        fixes.append("볼거리를 계산할 관측 시간대(어두운 시간)가 필요해 get_dark_windows 추가")
        need_drive = bool(cond.get("origin") and (cond.get("return_by") or cond.get("depart_after")))
        if need_drive and "get_drive_time" not in tools:
            tools.append("get_drive_time")
            fixes.append("출발지와 시간 제약이 있어 get_drive_time 추가")
        if cond.get("goal") == "meteor" and not cond.get("nights") and "get_astro_events" not in tools:
            tools.append("get_astro_events")
            fixes.append("유성우 날짜를 정하지 않아 get_astro_events 추가")
    if intent == "FACT" and "search_observation_sites" in tools and not cond.get("site_name") \
            and any(cond.get(k) for k in ("origin", "region")) and "천문대" not in str(cond):
        tools.remove("search_observation_sites")
        fixes.append("사실 조회는 사용자가 말한 지역의 좌표로 충분해 관측지 검색 제외")
    if intent == "PLAN" and calendar_enabled() and "get_schedule" not in tools:
        tools.append("get_schedule")
        fixes.append("그 밤의 다른 일정을 제약에 반영하려고 get_schedule 추가")
    if "register_calendar" in tools:
        tools.remove("register_calendar")
        fixes.append("캘린더 등록은 저장된 계획에 대해서만 별도 요청으로 처리")
    if intent == "PLAN" and "search_astro_guide" in tools:
        tools.remove("search_astro_guide")
        fixes.append("관측 계획 계산에는 지식 문서 검색이 필요 없어 제외")
    if "get_drive_time" in tools and not cond.get("origin"):
        tools.remove("get_drive_time")
        fixes.append("출발지가 없어 get_drive_time 제외")
    if "get_drive_time" in tools and intent == "PLAN" and not (cond.get("return_by") or cond.get("depart_after")):
        tools.remove("get_drive_time")
    # … (이하 생략 — 전체는 링크)
```

<a id="f3007"></a>
### F3007 Tool 호출 및 결과 통합

LLM 없이 계획대로 실행한다. 관측지 좌표 → 출몰시각·예보·길찾기 입력, 천문현상 날짜 → 밤 날짜처럼 앞 결과가 다음 Tool 의 입력이 된다. 관측지별 작업은 병렬로 하고, Tool 하나가 실패해도 사유를 기록하고 나머지를 진행한다 (키 누락처럼 다시 해도 같은 실패만 즉시 중단).

**소스**: [`agent/nodes/execute.py`](../backend/app/agent/nodes/execute.py)

<img src="screenshots/req/f3002_f3007_tools.png" alt="F3007 화면" width="560">

<sub>[`agent/nodes/execute.py` L70–114](../backend/app/agent/nodes/execute.py#L70-114) · `_site_work`</sub>

```python
def _site_work(em, site: dict, rnd: int, ex: dict, cond: dict, tools: set[str], origin: dict | None, memo: dict,
               node: str = DEFAULT_NODE) -> dict:
    run = {"round": rnd, "site": site, "moon_policy": ex["moon_policy"], "nights": [],
           "forecast": {}, "back": {}, "go": {}, "go_est": {}, "errors": [], "fatal": None, "dark_meta": {}}
    if "get_dark_windows" in tools:
        res = call_tool(em, node, "get_dark_windows",
                        {"lat": site["lat"], "lon": site["lon"], "dates": ex.get("nights"), "moon_policy": ex["moon_policy"]}, rnd, memo)
        if res["ok"]:
            run["nights"] = res["data"]["nights"]
            run["dark_meta"] = {k: res["meta"].get(k) for k in ("defaulted", "default_note", "failed")}
        else:
            run["fatal"] = fatal_from(res, "get_dark_windows")
            run["errors"].append({"tool": "get_dark_windows", **res["error"]})
            return run
    night_dates = [n["date"] for n in run["nights"]] or (ex.get("nights") or [now_kst().date().isoformat()])

    if "get_sky_forecast" in tools:
        for n in night_dates:
            res = call_tool(em, node, "get_sky_forecast", {"lat": site["lat"], "lon": site["lon"], "date": n}, rnd, memo)
            run["forecast"][n] = {k: res.get(k) for k in ("ok", "data", "error", "meta")}
            if not res["ok"]:
                if fatal_from(res, "get_sky_forecast"):
                    run["fatal"] = fatal_from(res, "get_sky_forecast")
                    return run
                run["errors"].append({"tool": "get_sky_forecast", "night": n, **res["error"]})

    if "get_drive_time" in tools and origin:
        for night in run["nights"]:
            n = night["date"]
            nd = date.fromisoformat(n)
            rb = abs_time(nd, cond.get("return_by"))
            if rb:
                windows = [(tl.parse_dt(s), tl.parse_dt(e)) for s, e in night["windows"]]
                # 귀가 시각 전에 시작하는 관측 구간이 없으면 이동 시간과 관계없이 불충족 -> 호출 생략
                if any(s < rb for s, _ in windows):
                    back = _back_trip(em, site, origin, rb, rnd, memo, node)
                    run["back"][n] = back
                    if not back["ok"]:
                        if back["error"]["code"] in FATAL_CODES:
                            run["fatal"] = {**back["error"], "source": "get_drive_time"}
                            return run
                        run["errors"].append({"tool": "get_drive_time", "night": n, **back["error"]})
            dep = abs_time(nd, cond.get("depart_after"))
            if dep:
                res = call_tool(em, node, "get_drive_time",
    # … (이하 생략 — 전체는 링크)
```

<a id="f3008"></a>
### F3008 제약 적합성 판단

계산식: **달 없는 어두운 시간 ∩ [도착, 철수 시한] ∩ (맑음/구름많음 시간) − 다른 일정** 에서 가장 긴 연속 구간이 최소 관측 시간 이상인가. 철수 시한은 귀가 시각에서 실측 귀가 이동 시간을 빼서 역산한다. 광공해·운영 시간처럼 API 로 확인할 수 없는 값은 만들지 않고 직선거리 기준으로 대신해 밝힌다.

**소스**: [`domain/judge.py`](../backend/app/domain/judge.py)

<img src="screenshots/req/f3008_card_basis.png" alt="F3008 화면" width="560">

<sub>[`domain/judge.py` L52–111](../backend/app/domain/judge.py#L52-111) · `judge`</sub>

```python
def judge(
    *,
    night: dict,                       # get_dark_windows 의 nights[] 항목
    moon_policy: str,
    forecast: dict | None,             # get_sky_forecast 결과 (ok/실패 모두) 또는 None(조회 안 함)
    min_observe_min: int,
    leave_by: datetime | None = None,  # 관측지 철수 시한 (귀가 제약·체류 제약 중 이른 것)
    arrive_at: datetime | None = None, # 관측지 도착 가능 시각
    travel: dict | None = None,        # 표시용 이동 정보
    leave_reason: str | None = None,   # 철수 시한의 근거 설명
    hard_end: datetime | None = None,  # 이동 시간을 빼기 전의 시각 제약 (귀가 시각 / 체류 한계)
    busy: list[dict] | None = None,    # 그 밤의 다른 일정 [{title, start, end, block: [s, e]}] (F3023)
) -> dict[str, Any]:
    windows = _ivs(night["windows"])
    dark = (tl.parse_dt(night["dark_start"]), tl.parse_dt(night["dark_end"]))
    time_ok_free = tl.clip(windows, arrive_at, leave_by)
    busy_ivs = [(tl.parse_dt(b["block"][0]), tl.parse_dt(b["block"][1])) for b in (busy or [])]
    time_ok = tl.subtract(time_ok_free, busy_ivs)

    notes: list[str] = []
    reasons: list[str] = []
    weather: dict[str, Any] = {"checked": False, "summary": None, "note": None}

    clear = partly_or_clear = unknown_part = []
    if forecast and forecast.get("ok"):
        hours = forecast["data"]["hours"]
        clear = tl.hourly_to_intervals([tl.parse_dt(h["at"]) for h in hours if h["state"] == "clear"])
        partly_or_clear = tl.hourly_to_intervals([tl.parse_dt(h["at"]) for h in hours if h["state"] in ("clear", "partly")])
        covered = tl.hourly_to_intervals([tl.parse_dt(h["at"]) for h in hours])
        unknown_part = tl.subtract([dark], covered)
        weather.update(checked=True, summary=weather_summary(hours), covered=forecast["data"]["covered"],
                       hours=[[h["at"], h["state"]] for h in hours])   # 화면의 밤 리본(시간별 하늘)용
        if forecast["meta"].get("partial"):
            weather["note"] = forecast["meta"].get("estimate_note")
            notes.append(weather["note"])
    else:
        unknown_part = [dark]
        if forecast is not None:
            weather["note"] = forecast["error"]["message"] if forecast.get("error") else "예보 조회 실패"
            notes.append(weather["note"])

    min_obs = min_observe_min
    L = lambda ivs: tl.minutes(tl.longest(ivs)) if tl.longest(ivs) else 0  # noqa: E731
    best_clear = tl.intersect(time_ok, clear)
    best_partly = tl.intersect(time_ok, partly_or_clear)
    best_unknown = tl.intersect(time_ok, tl.normalize(partly_or_clear + unknown_part))

    cause = None
    if L(best_clear) >= min_obs:
        status, obs = "ok", tl.longest(best_clear)
    elif L(best_partly) >= min_obs:
        status, obs = "partial", tl.longest(best_partly)
        reasons.append(f"맑은 시간만으로는 {L(best_clear)}분이라, 구름많음 시간을 포함해 {L(best_partly)}분 관측 가능")
    elif L(best_unknown) >= min_obs:
        status, obs = "unknown_weather", tl.longest(best_unknown)
        reasons.append("예보가 없는 시간대가 포함되어 날씨는 확인하지 못함")
    else:
        status, obs = "fail", None
        # 이동 시간을 빼기 전의 시각 제약만 걸었을 때의 길이 -> 원인이 이동 시간인지, 달·어둠인지 가른다
        lw = L(tl.clip(windows, arrive_at, hard_end)) if hard_end else L(windows)
    # … (이하 생략 — 전체는 링크)
```

<a id="f3009"></a>
### F3009 재계획

충족 후보가 0개일 때만, 불충족의 주된 원인(달빛·이동 시간·어둠 부족·날씨·일정)에 맞는 전략을 규칙으로 고른다 (다른 날짜 / 더 가까운 관측지 / 목표 낮추기). 사용자가 말한 값은 바꾸지 않고, 이미 조회한 결과는 `tool_reused` 로 다시 쓰며, 상한(3회)에 닿으면 사유와 함께 멈춘다.

**소스**: [`agent/nodes/judge.py`](../backend/app/agent/nodes/judge.py)

<img src="screenshots/req/f3009_replan.png" alt="F3009 화면" width="560">

<sub>[`agent/nodes/judge.py` L12–21](../backend/app/agent/nodes/judge.py#L12-21) · `STRATEGIES`</sub>

```python
STRATEGIES = {
    "time": ["closer_sites", "other_nights", "lower_goal"],
    "moon": ["other_nights", "lower_goal"],
    "dark": ["other_nights"],          # 시각 제약 안의 어둠 길이는 관측지가 가까워져도 늘지 않는다
    "weather": ["other_sites", "other_nights"],
    "weather_unknown": ["other_nights"],
    "no_site": ["widen_sites"],
    "no_route": ["other_sites"],
    "schedule": ["other_nights"],      # 다른 일정은 사용자가 정한 것이라 날짜만 바꿔 본다
}
```

<sub>[`agent/nodes/judge.py` L138–163](../backend/app/agent/nodes/judge.py#L138-163) · `judge_node`</sub>

```python
@traced("judge")
def judge_node(state: dict, config, em) -> dict:
    if state["intent"] != "PLAN":
        return {"need_replan": False, "candidates": []}
    cands = build_candidates(state)
    rnd = state["exec"]["round"]
    for c in (x for x in cands if x["round"] == rnd):
        em.emit("judgment", "judge", candidate_id=c["candidate_id"], site=c["site"]["name"], night=c["night"],
                status=c["status"], cause=c["cause"], observe=c["observe"], observe_minutes=c["observe_minutes"],
                reasons=c["reasons"], round=rnd)

    count = state.get("replan_count", 0)
    used = state.get("used_strategies", [])
    if any(c["status"] == "ok" for c in cands):
        return {"candidates": cands, "need_replan": False, "stop_reason": "satisfied"}

    cause = _dominant_cause(state, cands)
    if count >= max_replan():
        em.emit("replan_stop", "judge", reason="limit", replan_count=count, cause=cause)
        return {"candidates": cands, "need_replan": False, "stop_reason": "limit"}
    strategy = next((s for s in STRATEGIES.get(cause, []) if s not in used and _applicable(s, state, cands)), None)
    if strategy is None:
        em.emit("replan_stop", "judge", reason="no_strategy", cause=cause, used=used)
        return {"candidates": cands, "need_replan": False, "stop_reason": "no_strategy" if cause else "no_replannable"}
    ex = {**state["exec"], "next_strategy": strategy, "last_cause": cause}
    return {"candidates": cands, "need_replan": True, "exec": ex}
```

<a id="f3010"></a>
### F3010 대화 맥락 유지

조건·직전 후보 요약(번호)·이미 본 관측지·최근 대화만 보관하고 Tool 원본 응답은 보관하지 않는다. 후속 요청에서는 바뀐 조건만 덮어쓴다 ("귀가는 1시로" → 출발지·날짜 유지). 맥락은 대화 저장소에도 남아 서버를 다시 켜도 이어진다.

**소스**: [`agent/conditions.py`](../backend/app/agent/conditions.py) · [`agent/memory.py`](../backend/app/agent/memory.py)

<img src="screenshots/req/f3010_context.png" alt="F3010 화면" width="560">

<sub>[`agent/conditions.py` L70–78](../backend/app/agent/conditions.py#L70-78) · `merge`</sub>

```python
def merge(prev: dict, changes: dict, clear: list[str], reset: bool) -> dict:
    """바뀐 조건만 갱신한다 (F3010). reset 이면 이전 조건을 버린다."""
    cond = {} if reset else dict(prev or {})
    for k in clear or []:
        cond.pop(k, None)
    cond.update(changes)
    if "nights" in changes and "nights_text" not in changes:
        cond.pop("nights_text", None)
    return cond
```

<sub>[`agent/memory.py` L49–68](../backend/app/agent/memory.py#L49-68) · `summarize_candidate`</sub>

```python
def summarize_candidate(no: int, c: dict) -> dict:
    """후보를 맥락용 요약으로 줄인다 (저장 요청 '1번 저장해줘' 처리에 필요한 값만)."""
    return {
        "no": no,
        "candidate_id": c["candidate_id"],
        "status": c["status"],
        "site": {k: c["site"].get(k) for k in ("site_id", "name", "address", "lat", "lon", "url", "distance_km")},
        "night": c["night"],
        "observe": c["observe"],
        "observe_minutes": c["observe_minutes"],
        "goal": c.get("goal"),
        "travel": c.get("travel", {}),
        "leave_by": c.get("leave_by"),
        "weather_summary": (c.get("weather") or {}).get("summary"),
        "weather_hours": (c.get("weather") or {}).get("hours"),
        "moon_up": c.get("moon_up"),
        "dark": c.get("dark"),
        "targets": c.get("targets"),
        "origin": c.get("origin"),
    }
```

<a id="f3011"></a>
### F3011 최종 응답 생성

LLM 에는 계산 결과 JSON 만 주고 숫자는 그대로 쓰게 한다. 추천·근거(출처)·제외 후보와 사유·판단 기준·재계획 이력을 함께 제시하고, 추천 후보 이름이 응답에 빠지면 LLM 응답을 버리고 규칙 템플릿으로 대체한다(`llm_output_rejected`). 화면의 후보 카드는 계산 결과에서 직접 그린다.

**소스**: [`agent/nodes/respond.py`](../backend/app/agent/nodes/respond.py)

<img src="screenshots/req/f3011_answer.png" alt="F3011 화면" width="560">

<img src="screenshots/req/f3011_excluded.png" alt="F3011 화면" width="560">

<sub>[`agent/nodes/respond.py` L267–290](../backend/app/agent/nodes/respond.py#L267-290) · `# PLAN`</sub>

```python
# PLAN
payload, mem_cands = plan_payload(state)
cands = state.get("candidates", [])
if any(c["status"] == "ok" for c in cands):
    status = "answered"
elif payload["recommended"]:
    status = "partial"
elif state.get("stop_reason") == "limit":
    status = "limit_reached"
else:
    status = "exhausted"
fut = _start_follow(state, payload, em)
try:
    reply = chat_text(RESPOND_PLAN_SYSTEM, "[계산 결과 JSON]\n" + json.dumps(payload, ensure_ascii=False),
                      em, "respond", "plan_answer", stream=True)
    # 계산 결과와 어긋난 응답 차단: 추천 후보 이름이 빠졌으면 LLM 응답을 버리고 템플릿 사용
    missing_sites = [r["site"] for r in payload["recommended"] if r["site"] not in reply]
    if missing_sites:
        em.emit("llm_output_rejected", "respond", reason="추천 후보가 응답에 없음", missing=missing_sites)
        reply = _plan_template(payload)
except LLMError:
    reply = _plan_template(payload)
reply = reply.rstrip() + f"\n\n_{SAFETY}_"
return {"status": status, "reply": reply, "memory_candidates": mem_cands, "payload": payload,
```

## 로깅 (F3012 ~ F3014)

<a id="f3012"></a>
### F3012 실행 이벤트 발행

노드 진입·종료(`traced`), Tool 요청·응답·소요 시간(`call_tool`), LLM 판단과 이유(`llm_decision`)를 이벤트로 발행한다. 발행자는 이벤트 버스만 알고 누가 구독하는지 모르며, 구독자 예외는 버스가 삼킨다.

**소스**: [`events/bus.py`](../backend/app/events/bus.py)

<sub>[`events/bus.py` L67–87](../backend/app/events/bus.py#L67-87) · `RunEmitter.emit`</sub>

```python
def emit(self, type_: str, node: str | None = None, **payload: Any) -> dict:
    with self._lock:
        seq = next(self._seq)
        if type_ == "tool_call":
            self.tool_calls += 1
        elif type_ == "llm_call":
            self.llm_calls += 1
    ev = {
        "event_id": uuid.uuid4().hex,
        "session_id": self.session_id,
        "run_id": self.run_id,
        "seq": seq,
        "ts": datetime.now().isoformat(timespec="milliseconds"),
        "type": type_,
        "node": node,
        "payload": payload,
    }
    with self._lock:
        self.trace.append(ev)
    self.bus.publish(ev)
    return ev
```

<sub>[`events/bus.py` L38–45](../backend/app/events/bus.py#L38-45) · `EventBus.publish`</sub>

```python
def publish(self, event: dict) -> None:
    with self._lock:
        subs = list(self._subs)
    for fn in subs:
        try:
            fn(event)
        except Exception:  # noqa: BLE001 - 구독자 실패는 발행자와 무관
            pass
```

<a id="f3013"></a>
### F3013 실행 로그 저장

로깅 서브 Agent 가 버스를 구독해 받은 이벤트를 그대로(요약·LLM 없이) 세션 단위로 발생 순서대로 저장한다. 저장에 실패해도 대화는 계속된다.

**소스**: [`logging_agent/agent.py`](../backend/app/logging_agent/agent.py)

<img src="screenshots/req/f3013_raw_events.png" alt="F3013 화면" width="560">

<sub>[`logging_agent/agent.py` L46–59](../backend/app/logging_agent/agent.py#L46-59) · `LoggingAgent.on_event`</sub>

```python
def on_event(self, event: dict) -> None:
    with self._lock:
        self.received += 1
    try:
        runlogs.append_event(event)
        with self._lock:
            self.stored += 1
    except Exception as e:  # noqa: BLE001 - 저장 실패가 대화를 막지 않는다
        with self._lock:
            self.failed += 1
        print(f"[logging-agent] 저장 실패: {type(e).__name__}", file=sys.stderr)
        return
    if event["type"] == "run_end" and env_str("LOGGING_EVAL", "on") != "off":
        self._pool.submit(self._safe_evaluate, event["run_id"], event["session_id"])
```

<a id="f3014"></a>
### F3014 실행 로그 조회 및 삭제

세션 목록 · 실행 순서대로의 상세 · 삭제(세션별·전체)만 제공하고 수정 API 는 두지 않는다 (PUT/PATCH 405).

**소스**: [`api/logs.py`](../backend/app/api/logs.py)

<img src="screenshots/03_logs.png" alt="F3014 화면" width="760">

<sub>[`api/logs.py` L17–22](../backend/app/api/logs.py#L17-22) · `get_log`</sub>

```python
@router.get("/{session_id}", response_model=SessionLog, summary="세션 실행 로그 상세 (요청 → 이벤트, 실행 순서)")
def get_log(session_id: str) -> dict:
    s = runlogs.get_session(session_id)
    if not s:
        raise HTTPException(404, "실행 로그를 찾을 수 없습니다")
    return s
```

<sub>[`api/logs.py` L48–52](../backend/app/api/logs.py#L48-52) · `delete_log`</sub>

```python
@router.delete("/{session_id}", response_model=Deleted, summary="세션 실행 로그 삭제")
def delete_log(session_id: str) -> dict:
    if not runlogs.delete_session(session_id):
        raise HTTPException(404, "실행 로그를 찾을 수 없습니다")
    return {"deleted": True}
```

## 계획 관리 (F3015 ~ F3016)

<a id="f3015"></a>
### F3015 계획 저장 및 조회

관측지·밤 날짜·관측 시작/끝·출발·귀가·판단 근거·생성 일시를 저장한다. 같은 밤에 시간이 겹치는 계획이 있으면 저장은 하되 겹치는 계획을 응답에 함께 돌려준다.

**소스**: [`storage/plans.py`](../backend/app/storage/plans.py)

<img src="screenshots/req/f3015_overlap.png" alt="F3015 화면" width="560">

<sub>[`storage/plans.py` L43–55](../backend/app/storage/plans.py#L43-55) · `find_overlaps`</sub>

```python
def find_overlaps(p: dict, exclude_id: int | None = None) -> list[dict]:
    s, e = _span(p)
    with connect() as c:
        rows = c.execute("SELECT * FROM plans WHERE night_date = ?", (p["night_date"],)).fetchall()
    out = []
    for r in rows:
        other = _row(r)
        if exclude_id is not None and other["id"] == exclude_id:
            continue
        os_, oe = _span(other)
        if s < oe and os_ < e:
            out.append({"id": other["id"], "title": other["title"], "span": [os_, oe]})
    return out
```

<sub>[`storage/plans.py` L58–74](../backend/app/storage/plans.py#L58-74) · `create`</sub>

```python
def create(data: dict[str, Any]) -> tuple[dict, list[dict]]:
    p = {k: data.get(k) for k in FIELDS}
    p["title"] = p["title"] or f'{p.get("site_name")} {p.get("night_date")} 관측'
    _validate(p)
    overlaps = find_overlaps(p)
    now = now_kst().isoformat(timespec="seconds")
    with connect() as c:
        cur = c.execute(
            """INSERT INTO plans (title, site_name, site_address, site_lat, site_lon, site_url, night_date,
               observe_start, observe_end, depart_at, return_at, goal, status, basis_json, memo, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (p["title"], p["site_name"], p["site_address"], p["site_lat"], p["site_lon"], p["site_url"], p["night_date"],
             p["observe_start"], p["observe_end"], p["depart_at"], p["return_at"], p["goal"], p["status"],
             json.dumps(p["basis"], ensure_ascii=False) if p["basis"] is not None else None, p["memo"], now, now),
        )
        new_id = cur.lastrowid
    return get(new_id), overlaps
```

<a id="f3016"></a>
### F3016 계획 수정 및 삭제

핵심 값(시간·관측지·메모)을 수정하면 겹침을 다시 확인하고, 삭제는 확인 대화 상자를 거친다. 결과는 목록에 바로 반영된다.

**소스**: [`storage/plans.py`](../backend/app/storage/plans.py)

<img src="screenshots/req/f3016_edit.png" alt="F3016 화면" width="560">

<img src="screenshots/req/f3016_delete.png" alt="F3016 화면" width="560">

<sub>[`storage/plans.py` L92–106](../backend/app/storage/plans.py#L92-106) · `update`</sub>

```python
def update(plan_id: int, changes: dict[str, Any]) -> tuple[dict, list[dict]] | None:
    cur = get(plan_id)
    if cur is None:
        return None
    merged = {**cur, **{k: v for k, v in changes.items() if k in FIELDS}}
    _validate(merged)
    overlaps = find_overlaps(merged, exclude_id=plan_id)
    now = now_kst().isoformat(timespec="seconds")
    cols = [k for k in FIELDS if k in changes]
    if cols:
        sets = ", ".join(f"{'basis_json' if k == 'basis' else k} = ?" for k in cols)
        vals = [json.dumps(changes[k], ensure_ascii=False) if k == "basis" else changes[k] for k in cols]
        with connect() as c:
            c.execute(f"UPDATE plans SET {sets}, updated_at = ? WHERE id = ?", (*vals, now, plan_id))
    return get(plan_id), overlaps
```

## 서버 · 화면 (F3017 ~ F3019)

<a id="f3017"></a>
### F3017 백엔드 API 서버

FastAPI 로 대화(`/api/chat`, SSE `/api/chat/stream`) · 계획(`/api/plans`) · 실행 로그(`/api/logs`)를 다른 경로로 나누고, 요청·응답을 Pydantic 모델로 정의했다.

**소스**: [`api/chat.py`](../backend/app/api/chat.py)

<img src="screenshots/04_api_docs.png" alt="F3017 화면" width="760">

<sub>[`api/chat.py` L24–63](../backend/app/api/chat.py#L24-63) · `chat_stream`</sub>

```python
@router.post("/stream", summary="대화 요청 (실행 이벤트를 SSE 로 실시간 전송, 마지막에 result)")
def chat_stream(req: ChatRequest) -> StreamingResponse:
    session_id = req.session_id or uuid.uuid4().hex[:12]
    q: queue.Queue = queue.Queue()

    def on_event(ev: dict) -> None:
        if ev["session_id"] == session_id:
            q.put(("trace", ev))

    def on_delta(d: dict) -> None:
        if d["session_id"] == session_id:
            q.put(("delta", {"kind": d["kind"], "text": d["text"]}))

    unsub_events = bus.subscribe(on_event)
    unsub_delta = stream_bus.subscribe(on_delta)

    def unsubscribe() -> None:
        unsub_events()
        unsub_delta()

    def worker() -> None:
        try:
            q.put(("result", run_turn(session_id, req.message)))
        except Exception:  # noqa: BLE001
            q.put(("error", {"message": "처리 중 오류가 발생했어요"}))
        finally:
            q.put(("done", None))

    threading.Thread(target=worker, daemon=True).start()

    def gen():
        try:
            yield f"event: session\ndata: {json.dumps({'session_id': session_id})}\n\n"
            while True:
                try:
                    kind, data = q.get(timeout=180)
                except queue.Empty:
                    yield "event: error\ndata: {\"message\": \"응답 시간이 초과되었어요\"}\n\n"
                    break
                if kind == "done":
    # … (이하 생략 — 전체는 링크)
```

<a id="f3018"></a>
### F3018 프론트엔드 화면

HTML/CSS/JavaScript 로 플래너(대화) · 내 계획 · 실행 기록 화면을 만들고 모두 백엔드 API 를 호출해 표시한다.

<img src="screenshots/01_chat_result.png" alt="F3018 화면" width="760">

<img src="screenshots/02_plans.png" alt="F3018 화면" width="760">

<a id="f3019"></a>
### F3019 실행 과정 및 상태 표시

SSE 로 받은 이벤트를 실행 순서대로 단계 표시줄·타임라인에 그린다. 재계획 지점은 주황색으로 구분하고, 처리 중에는 진행 중인 단계와 Tool 을 보여 준다. Tool 실패와 API 키 누락은 사용자용 안내로 바꿔 표시한다(키 값·오류 상세는 노출하지 않음).

**소스**: [`frontend/js/timeline.js`](../frontend/js/timeline.js)

<img src="screenshots/req/f3019_processing.png" alt="F3019 화면" width="760">

<img src="screenshots/05_api_key_missing.png" alt="F3019 화면" width="760">

<img src="screenshots/06_tool_failure_no_forecast.png" alt="F3019 화면" width="760">

<sub>[`frontend/js/timeline.js` L113–118](../frontend/js/timeline.js#L113-118) · `case "replan":`</sub>

```javascript
case "replan":
  this.replans = p.replan_count;
  this.drawStepper();
  this.item("replan", `↻ 재계획 ${p.replan_count} · ${esc(p.cause_label)} → ${esc(p.strategy_label)}`);
  break;
case "replan_stop":
```

## 심화 (F3020 ~ F3023)

<a id="f3020"></a>
### F3020 이상 징후 판단

로깅 Agent 가 실행 로그를 규칙으로 판정한다(같은 Tool·같은 입력 반복, 재계획 과다, 계획에 없던 호출, 응답 없는 호출, 응답 불일치). 근거 이벤트가 없으면 '판정 불가'. 경고가 있는 실행에만 LLM 이 원인을 진단해 판정과 따로 저장하고, 메인 Agent 는 다음 요청에서 직전 판정을 참조한다.

**소스**: [`logging_agent/evaluator.py`](../backend/app/logging_agent/evaluator.py)

<img src="screenshots/req/f3020_logs_warning.png" alt="F3020 화면" width="560">

<sub>[`logging_agent/evaluator.py` L42–86](../backend/app/logging_agent/evaluator.py#L42-86) · `evaluate`</sub>

```python
def evaluate(events: list[dict], max_replan: int, partial: bool = False) -> dict:
    """partial=True 는 실행 도중 검증 (Planner·Worker 구조의 verify 단계): 시작·종료 이벤트를 요구하지 않는다."""
    events = sorted(events, key=lambda e: e["seq"])
    types = Counter(e["type"] for e in events)
    rules: dict[str, dict] = {}

    if not partial and (not types.get("run_start") or not types.get("run_end")):
        return {"verdict": VERDICT_UNKNOWN, "warnings": [], "rules": {},
                "reason": "실행 시작·종료 이벤트가 없어 판정할 근거가 없음", "event_count": len(events)}

    calls = [e for e in events if e["type"] == "tool_call"]
    results = [e for e in events if e["type"] == "tool_result"]

    # R1 같은 Tool·같은 입력 반복 호출 (재사용 이벤트는 호출이 아니므로 제외, Worker 재시도는 입력이 달라 제외됨)
    groups = defaultdict(list)
    for e in calls:
        groups[_key(e["payload"])].append(e["seq"])
    dup = {k: v for k, v in groups.items() if len(v) > 1}
    rules["repeat_call"] = {"status": "warn" if dup else "pass",
                            "detail": [{"call": k[:160], "count": len(v), "seqs": v} for k, v in dup.items()]}

    # R2 재계획 과다
    replans = [e for e in events if e["type"] == "replan"]
    strategies = Counter(e["payload"].get("strategy") for e in replans)
    limit_hit = any(e["type"] == "replan_stop" and e["payload"].get("reason") == "limit" for e in events)
    repeated_strategy = [s for s, n in strategies.items() if n > 1]
    status = "warn" if (limit_hit or len(replans) >= max_replan or repeated_strategy) else "pass"
    rules["excessive_replan"] = {"status": status, "detail": {"replan_count": len(replans), "max": max_replan,
                                                              "limit_hit": limit_hit, "repeated_strategy": repeated_strategy,
                                                              "seqs": [e["seq"] for e in replans]}}

    # R3 계획에 없던 Tool 호출
    plan = planned_tools(events)
    if calls and plan is None:
        rules["unplanned_call"] = {"status": "unknown", "detail": "Tool 호출은 있는데 계획 이벤트가 없음"}
    else:
        extra = [{"tool": e["payload"]["tool"], "seq": e["seq"]} for e in calls if e["payload"]["tool"] not in (plan or set())]
        rules["unplanned_call"] = {"status": "warn" if extra else "pass", "detail": extra, "plan": sorted(plan or [])}

    # R4 응답 없는 호출
    c_cnt = Counter(e["payload"]["tool"] for e in calls)
    r_cnt = Counter(e["payload"]["tool"] for e in results)
    missing = {t: c_cnt[t] - r_cnt.get(t, 0) for t in c_cnt if c_cnt[t] > r_cnt.get(t, 0)}
    rules["unanswered_call"] = {"status": "warn" if missing else "pass", "detail": missing}

    # … (이하 생략 — 전체는 링크)
```

<a id="f3021"></a>
### F3021 Planner · Worker 구조

`AGENT_MODE=planner_worker`. Planner 는 요청을 작업 목록으로 나누며 사용자 조건으로 채운 인자를 고정 인자로 표시한다. Worker 는 평소 LLM 없이 수행하고, 인자를 고치면 결과가 달라질 수 있는 실패에서만 LLM 으로 재시도·건너뜀·계획 변경 요청을 판단한다(고정 인자는 못 바꿈). 수행 결과는 로깅 Agent 가 검증하고, 이상이면 Planner 가 작업 목록을 다시 짠다.

**소스**: [`agent/nodes/planner.py`](../backend/app/agent/nodes/planner.py) · [`agent/nodes/worker_llm.py`](../backend/app/agent/nodes/worker_llm.py)

<img src="screenshots/req/f3021_planner_worker.png" alt="F3021 화면" width="560">

<sub>[`agent/nodes/planner.py` L23–56](../backend/app/agent/nodes/planner.py#L23-56) · `make_tasks`</sub>

```python
def make_tasks(tools: list[str], cond: dict, ex: dict, message: str) -> list[dict]:
    """작업 목록. args 는 Planner 가 정한 값, fixed 는 사용자 조건으로 고정한 인자 (Worker 가 바꿀 수 없음)."""
    tasks = []

    def add(tool, args, fixed, for_each=None):
        tasks.append({"task_id": f"t{len(tasks) + 1}", "tool": tool, "purpose": TOOL_PURPOSE.get(tool, ""),
                      "for_each": for_each, "args": {k: v for k, v in args.items() if v is not None}, "fixed": fixed})

    for t in tools:
        if t == "search_astro_guide":
            add(t, {"query": message[:200], "k": 4}, [])
        elif t == "get_astro_events":
            add(t, {"keyword": "유성우" if cond.get("goal") == "meteor" else None}, [])
        elif t == "search_observation_sites":
            fixed = ["exclude_ids"]
            if cond.get("origin"):
                fixed += ["origin_lat", "origin_lon"]
            if cond.get("max_km"):
                fixed.append("max_km")
            add(t, {"query": ex["query"], "min_km": ex.get("min_km"), "max_km": ex.get("max_km"),
                    "observatory_only": ex["observatory_only"], "exclude_ids": ex["exclude_ids"], "size": ex["site_size"],
                    "origin": cond.get("origin")}, fixed)
        elif t == "get_dark_windows":
            add(t, {"dates": ex.get("nights"), "moon_policy": ex["moon_policy"]},
                ["lat", "lon"] + (["dates"] if ex.get("nights_fixed") else []), for_each="관측지")
        elif t == "get_sky_forecast":
            add(t, {}, ["lat", "lon", "date"], for_each="관측지 × 밤")
        elif t == "get_drive_time":
            add(t, {"return_by": cond.get("return_by"), "depart_after": cond.get("depart_after")},
                ["from_lat", "from_lon", "to_lat", "to_lon", "depart_at"], for_each="관측지 × 밤")
        elif t == "get_schedule":
            add(t, {}, ["date"], for_each="밤")
        elif t == "get_sky_targets":
            # 관측 계획은 판단이 끝난 뒤 추천 후보의 관측 구간으로, 사실 조회는 밤마다 어두운 시간으로 수행
    # … (이하 생략 — 전체는 링크)
```

<sub>[`agent/nodes/worker_llm.py` L33–72](../backend/app/agent/nodes/worker_llm.py#L33-72) · `recover`</sub>

```python
def recover(em, node: str, tool: str, args: dict, fixed: list[str], res: dict, rnd: int, memo: dict,
            task_id: str) -> tuple[dict, dict | None, list[dict]]:
    """실패한 호출을 처리한다. (최종 결과, Planner 에게 올릴 사유 또는 None, 시도 기록)"""
    attempts: list[dict] = []
    code = (res.get("error") or {}).get("code")
    modifiable = [k for k in args if k not in fixed]

    def escalate(reason: str) -> tuple[dict, dict, list[dict]]:
        esc = {"task_id": task_id, "tool": tool, "code": code, "reason": reason, "args": args, "fixed": fixed}
        em.emit("escalation", node, **esc)
        return res, esc, attempts

    if code not in RECOVERABLE:
        em.emit("worker_decision", node, task_id=task_id, tool=tool, decided_by="rule", action="request_replan",
                reason=f"{code}: 인자를 고쳐도 결과가 같은 실패라 LLM 에 묻지 않음")
        return escalate("재시도로 해결할 수 없는 실패")
    if not modifiable:
        em.emit("worker_decision", node, task_id=task_id, tool=tool, decided_by="rule", action="request_replan",
                reason="고칠 수 있는 인자가 없음 (모두 고정 인자)")
        return escalate("고칠 수 있는 인자가 없음")
    if not worker_llm_on():
        em.emit("worker_decision", node, task_id=task_id, tool=tool, decided_by="rule", action="request_replan",
                reason="Worker LLM 판단 꺼짐 (WORKER_LLM=off)")
        return escalate("Worker LLM 꺼짐")

    cur_args = dict(args)
    while len(attempts) < max_retry():
        user = json.dumps({"tool": tool, "args": cur_args, "fixed": fixed, "error": res.get("error"),
                           "previous_attempts": attempts}, ensure_ascii=False)
        try:
            out = chat_json(WORKER_SYSTEM, user, em, node, "worker_failure_decision")
        except LLMError as e:
            em.emit("worker_decision", node, task_id=task_id, tool=tool, decided_by="rule", action="request_replan",
                    reason=f"LLM 판단 실패({e.code})")
            return escalate("Worker LLM 호출 실패")
        action = out.get("action")
        patch = {k: v for k, v in (out.get("args_patch") or {}).items() if k in args or k in modifiable}
        violated = [k for k in patch if k in fixed]
        if violated:
            em.emit("worker_decision", node, task_id=task_id, tool=tool, decided_by="rule", action="rejected",
    # … (이하 생략 — 전체는 링크)
```

<a id="f3022"></a>
### F3022 RAG 검색 Tool

한국어 위키백과 관측 문서 45개를 Chroma 에 색인하고, 외부 API 로 확인할 수 없는 지식 질문에서 Agent 가 `search_astro_guide` 를 고른다. 근거 문서 제목·링크는 시스템이 응답에 붙이고, 색인이 없으면 `NO_INDEX`.

**소스**: [`tools/astro_guide.py`](../backend/app/tools/astro_guide.py)

<img src="screenshots/req/f3022_rag.png" alt="F3022 화면" width="560">

<sub>[`tools/astro_guide.py` L16–30](../backend/app/tools/astro_guide.py#L16-30) · `run`</sub>

```python
def run(a: Args, stats: CallStats) -> dict:
    col = store.collection()
    if col is None or col.count() == 0:
        raise ToolError("NO_INDEX", "아직 관측 지식 문서를 모으지 못했습니다 (색인 없음: scripts/build_rag_index.py 실행 필요)")
    try:
        vec = cache.get_or_fetch(("emb", a.query), lambda: store.embedder().embed_query(a.query), stats)
    except Exception as e:  # noqa: BLE001
        raise ToolError("API_ERROR", f"임베딩 생성 실패 ({type(e).__name__})")
    res = col.query(query_embeddings=[vec], n_results=a.k, include=["documents", "metadatas", "distances"])
    hits = []
    for doc, meta, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0]):
        hits.append({"title": meta["title"], "url": meta["url"], "text": doc, "score": round(1 - dist, 3)})
    if not hits:
        raise ToolError("NO_RESULT", "관련 문서를 찾지 못했습니다")
    return ok({"query": a.query, "hits": hits}, source=f"{store.SOURCE} ({store.LICENSE})", index_size=col.count())
```

<a id="f3023"></a>
### F3023 캘린더 연동 Tool

일정 조회·등록 Tool. 등록은 계획 식별자(plan_id)만 입력으로 받고 제목·시각은 저장소에서 읽는다. 로컬 구현체로 먼저 동작을 확인한 뒤 Google Calendar 로 교체했고, 조회한 그 밤의 일정은 관측 가능 시간에서 빼서 제약 판단에 반영한다.

**소스**: [`tools/schedule.py`](../backend/app/tools/schedule.py) · [`agent/nodes/judge.py`](../backend/app/agent/nodes/judge.py)

<img src="screenshots/req/f3023_calendar.png" alt="F3023 화면" width="560">

<img src="screenshots/req/f3023_schedule.png" alt="F3023 화면" width="560">

<sub>[`tools/schedule.py` L40–56](../backend/app/tools/schedule.py#L40-56) · `register_calendar`</sub>

```python
def register_calendar(a: RegisterArgs, stats: CallStats) -> dict:
    p = plans.get(a.plan_id)
    if not p:
        raise ToolError("NO_RESULT", f"#{a.plan_id} 계획을 찾을 수 없습니다")
    start = p.get("depart_at") or p["observe_start"]
    end = p.get("return_at") or p["observe_end"]
    desc = (f"관측 {p['observe_start'][11:16]}~{p['observe_end'][11:16]} · {p.get('site_address') or ''}\n"
            f"{p.get('site_url') or ''}\n별마중 관측 계획 #{p['id']}")
    provider = get_provider()
    try:
        ev = provider.create_event(title=f"🔭 {p['title']}", start=start, end=end,
                                   location=p["site_name"], description=desc, plan_id=p["id"])
    except CalendarError as e:
        raise ToolError(e.code, e.message)
    stats.api_calls += 1
    return ok({"plan_id": p["id"], "event": ev}, provider=provider.name,
              note="이미 등록된 계획이라 기존 일정을 돌려줍니다" if ev.get("already_registered") else None)
```

<sub>[`agent/nodes/judge.py` L35–47](../backend/app/agent/nodes/judge.py#L35-47) · `_busy_blocks`</sub>

```python
def _busy_blocks(state: dict, night: str, travel_min: int | None) -> list[dict]:
    """그 밤의 다른 일정을 관측 불가 구간으로. 이동 시간을 알면 일정 앞뒤로 그만큼 더 비운다."""
    sched = (state.get("extra") or {}).get("schedule", {}).get(night) or []
    pad = timedelta(minutes=travel_min or 0)
    out = []
    for e in sched:
        if e.get("plan_id"):
            # 이 플래너가 등록한 관측 계획 일정은 '다른 일정'이 아니다 (계획 간 겹침은 저장 시 따로 알림)
            continue
        s, en = tl.parse_dt(e["start"]), tl.parse_dt(e["end"])
        out.append({"title": e["title"], "start": e["start"], "end": e["end"],
                    "block": [tl.fmt(s - pad), tl.fmt(en + pad)]})
    return out
```

## 확장 (X3001 ~ X3006)

<a id="x3001"></a>
### X3001 볼거리 계산 Tool

PyEphem 으로 관측 구간에 높이 뜨는 행성·성단·별자리·밝은 별과 가장 높은 시각·방향·고도를 계산한다(외부 호출 없음). 판단 뒤 `targets` 단계에서 추천 후보에만 붙인다.

**소스**: [`agent/nodes/targets.py`](../backend/app/agent/nodes/targets.py)

<img src="screenshots/07_tonight_sky.png" alt="X3001 화면" width="760">

<img src="screenshots/08_sky_guide.png" alt="X3001 화면" width="760">

<sub>[`agent/nodes/targets.py` L19–40](../backend/app/agent/nodes/targets.py#L19-40) · `targets`</sub>

```python
@traced("targets")
def targets(state: dict, config, em) -> dict:
    node = "targets"
    memo = state.get("tool_memo") or {}
    errors = list(state.get("errors") or [])
    cands = [dict(c) for c in state.get("candidates", [])]
    rnd = (state.get("exec") or {}).get("round")
    tid = next((t["task_id"] for t in state.get("task_list") or [] if t["tool"] == "get_sky_targets"), None)
    rec = [c for c in cands if c["status"] != "fail" and c.get("observe")][:TOP_N]
    wanted = find_requested(state.get("message", ""))       # 사용자가 콕 집어 말한 천체 (예: 목성)
    for c in rec:
        site = c["site"]
        res = call_tool(em, node, "get_sky_targets",
                        {"lat": site["lat"], "lon": site["lon"], "start": c["observe"][0], "end": c["observe"][1], "limit": 20},
                        rnd, memo, task_id=tid)
        if res["ok"]:
            c["targets"] = res["data"]["targets"][:8]
            c["targets_moon"] = res["data"]["moon"]
        else:
            errors.append({"tool": "get_sky_targets", "site": site["name"], "night": c["night"], **res["error"]})
            continue
        if wanted:
    # … (이하 생략 — 전체는 링크)
```

<a id="x3003"></a>
### X3003 일정 짜기

출발지 → 들를 곳 → 관측지 → 들를 곳 → 귀가지. 관측 시작에 도착하도록 거꾸로, 철수 뒤는 앞으로, 구간마다 그 시각 출발 이동 시간으로 시간표를 계산한다.

**소스**: [`api/trips.py`](../backend/app/api/trips.py)

<img src="screenshots/req/x3003_trip.png" alt="X3003 화면" width="560">

<sub>[`api/trips.py` L66–95](../backend/app/api/trips.py#L66-95) · `plan_trip`</sub>

```python
@router.post("", summary="일정 시간표 계산 (출발지 → 경유지 → 관측지 → 경유지 → 귀가지)")
def plan_trip(req: TripRequest) -> dict:
    stops = req.stops
    si = next(i for i, s in enumerate(stops) if s.kind == "site")
    obs_s, obs_e = tl.parse_dt(req.observe[0]), tl.parse_dt(req.observe[1])
    leave = tl.parse_dt(req.leave_at) if req.leave_at else obs_e
    times: list[dict] = [{} for _ in stops]
    legs: list[dict] = []
    estimated = False

    # 가는 길: 관측지 도착 = 관측 시작, 뒤에서부터
    t = obs_s
    times[si]["arrive"] = obs_s
    for i in range(si, 0, -1):
        a, b = stops[i - 1], stops[i]
        first = _drive(a, b, t - timedelta(minutes=90))           # 대략 출발 시각으로 한 번
        d = _drive(a, b, t - timedelta(minutes=first["min"]))     # 그 시각 출발로 다시
        dep = t - timedelta(minutes=d["min"])
        estimated |= d["estimated"]
        legs.insert(0, {"from": i - 1, "to": i, "depart_at": tl.fmt(dep), "arrive_at": tl.fmt(t), "duration_min": d["min"],
                        "distance_km": d["km"], "path": _path(a, b)})
        times[i - 1]["depart"] = dep
        t = dep - timedelta(minutes=a.stay_min if a.kind == "via" else 0)
        if a.kind == "via":
            times[i - 1]["arrive"] = t

    # 오는 길: 철수 시각에 출발, 앞으로
    t = leave
    times[si]["depart"] = leave
    for i in range(si, len(stops) - 1):
    # … (이하 생략 — 전체는 링크)
```

<a id="x3005"></a>
### X3005 볼거리 · 천문대 · 밤하늘 페이지

하늘 시뮬레이터는 하늘 밝기(광공해 단계) · 달빛 · 박명으로 맨눈 한계 등급을 계산하고, 지평선 쪽 대기 감쇠를 더해 그보다 어두운 별은 그리지 않는다. 구름은 기상청 시간별 예보로 덮는다.

**소스**: [`frontend/js/sim.js`](../frontend/js/sim.js)

<img src="screenshots/09_sky_simulator.png" alt="X3005 화면" width="760">

<img src="screenshots/10_guide_page.png" alt="X3005 화면" width="760">

<img src="screenshots/11_observatories.png" alt="X3005 화면" width="760">

<img src="screenshots/12_sky_page.png" alt="X3005 화면" width="760">

<sub>[`frontend/js/sim.js` L146–153](../frontend/js/sim.js#L146-153) · `// 맨눈 한계 등급`</sub>

```javascript
// 맨눈 한계 등급: 광공해 단계 기본값에서 달빛·박명만큼 밝아진 하늘을 뺀다
const limitMag = () => {
  let lim = BORTLE_LIMIT[bortle] || 5.6;
  if (S.moonAlt > 0) lim -= 1.9 * S.illum * Math.sqrt(Math.sin(S.moonAlt));
  const sa = (S.sunAlt * 180) / Math.PI;
  const tw = sa >= 0 ? -1.5 : sa > -6 ? (-sa / 6) * 2 : sa > -12 ? 2 + ((-sa - 6) / 6) * 2 : sa > -18 ? 4 + ((-sa - 12) / 6) * (lim - 4) : 99;
  return Math.min(lim, tw);
};
```
