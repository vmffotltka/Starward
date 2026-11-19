// 일정 짜기: 출발지 → (가는 길 경유지) → 관측지 → (오는 길 경유지) → 귀가지
// 장소는 검색(/api/places)이나 내 위치(/api/geo/region)로 정하고, 시간표는 /api/trip 이 구간별 실제 이동 시간으로 계산한다.
const STAY_CHOICES = [0, 15, 30, 45, 60, 90, 120];
const STOP_LABEL = { start: "출발", via: "경유", site: "관측지", end: "귀가" };

// 계산된 일정(trip) -> 일정표 단계
function tripStepsFromTrip(trip) {
  const steps = [];
  const si = trip.stops.findIndex((s) => s.kind === "site");
  trip.stops.forEach((s, i) => {
    if (s.kind === "start") steps.push({ k: "출발", at: s.depart_at, place: s.name, sub: "", cls: "go" });
    else if (s.kind === "via") steps.push({ k: i < si ? "가는 길" : "오는 길", at: s.arrive_at, end: s.depart_at, place: s.name, sub: `머묾 ${s.stay_min}분`, cls: "via" });
    else if (s.kind === "site") {
      steps.push({ k: "도착", at: s.arrive_at, place: s.name, sub: "", cls: "arrive" });
      steps.push({ k: "관측", at: trip.observe[0], end: trip.observe[1], place: s.name,
        sub: `${Math.round((new Date(trip.observe[1]) - new Date(trip.observe[0])) / 60000)}분`, cls: "obs" });
      if (trip.leave_at < trip.observe[1]) steps.push({ k: "철수", at: trip.leave_at, place: s.name, sub: "귀가 시각에 맞춘 철수 시한", cls: "leave" });
    } else steps.push({ k: "귀가", at: s.arrive_at, place: s.name, sub: "", cls: "home" });
  });
  // 구간 이동 시간을 다음 단계 설명에 붙인다
  trip.legs.forEach((l) => {
    const target = steps.find((x) => x.at === l.arrive_at && x.cls !== "obs");
    if (target) target.sub = `${target.sub ? target.sub + " · " : ""}이동 ${l.duration_min}분`;
  });
  return steps;
}
function itineraryHtml(steps, vertical = false) {
  if (!steps.length) return "";
  return `<ol class="trip${vertical || steps.length > 5 ? " vertical" : ""}">${steps.map((s) => `<li class="${s.cls}"><div class="tk">${s.k}</div>
      <div class="tt mono">${fmt.hm(s.at)}${s.end ? `<span>–</span>${fmt.hm(s.end)}` : ""}</div>
      <div class="tp">${esc(s.place || "")}</div>${s.sub ? `<div class="ts">${esc(s.sub)}</div>` : ""}</li>`).join("")}</ol>`;
}

async function myLocation() {
  if (!navigator.geolocation) throw new Error("이 브라우저는 위치 정보를 지원하지 않아요");
  const pos = await new Promise((ok, no) => navigator.geolocation.getCurrentPosition(ok, () => no(new Error("위치 권한이 없어 현재 위치를 가져오지 못했어요")),
    { timeout: 10000, maximumAge: 600000 }));
  const lat = Number(pos.coords.latitude.toFixed(5)), lon = Number(pos.coords.longitude.toFixed(5));
  let name = "내 위치", address = null;
  try { const r = await api("GET", `/api/geo/region?lat=${lat}&lon=${lon}`); name = `내 위치 (${r.name})`; address = r.full; } catch { /* 좌표만 */ }
  return { name, lat, lon, address };
}

// opts: {site, observe:[s,e], leave_by, origin, trip, title, saveLabel, onSave(trip) -> Promise<bool|void>}
function openTripEditor(opts) {
  const site = { kind: "site", name: opts.site.name, lat: opts.site.lat, lon: opts.site.lon, address: opts.site.address };
  const leaveAt = opts.leave_by && opts.leave_by < opts.observe[1] ? opts.leave_by : opts.observe[1];
  let stops, endSame = true;
  if (opts.trip) {
    stops = opts.trip.stops.map(({ arrive_at, depart_at, ...s }) => ({ ...s }));
    const st = stops[0], en = stops[stops.length - 1];
    endSame = en.kind !== "end" || (en.lat === st.lat && en.lon === st.lon);
  } else {
    const o = opts.origin ? { name: opts.origin.name, lat: opts.origin.lat, lon: opts.origin.lon } : null;
    stops = [{ kind: "start", ...(o || { name: "", lat: null, lon: null }) }, site, { kind: "end", ...(o || { name: "", lat: null, lon: null }) }];
  }
  let result = opts.trip || null, searching = null, timer = 0, seq = 0;

  const body = `<div class="trip-ed">
      <div class="te-left"><div class="te-list" id="te-list"></div>
        <div class="te-add"><button type="button" class="sm" id="te-add-go">+ 가는 길에 들르기</button><button type="button" class="sm" id="te-add-back">+ 오는 길에 들르기</button></div>
        <p class="dim te-help">관측 시작(${fmt.hm(opts.observe[0])})에 관측지에 도착하도록 거꾸로, 철수(${fmt.hm(leaveAt)}) 뒤는 앞으로 계산해요. 구간마다 그 시각에 출발하는 실제 이동 시간(카카오모빌리티)을 써요.</p>
      </div>
      <div class="te-right"><div id="te-sum" class="te-sum"></div><div id="te-steps"></div><div class="trip-map small" id="te-map"></div></div></div>`;

  const valid = () => stops.every((s) => s.lat != null);
  const syncEnd = () => {
    const end = stops[stops.length - 1];
    if (endSame && end.kind === "end") Object.assign(end, { name: stops[0].name, lat: stops[0].lat, lon: stops[0].lon, address: stops[0].address });
  };

  const draw = (root) => {
    syncEnd();
    const list = root.querySelector("#te-list");
    list.innerHTML = stops.map((s, i) => {
      const missing = s.lat == null;
      const canMove = s.kind === "via";
      const searchBox = searching === i ? `<div class="te-search"><div class="search-row"><input id="te-q" placeholder="장소 이름 (예: 양평 해장국, 편의점)" value="">
          <button type="button" class="sm" id="te-go">검색</button></div><div class="place-results" id="te-res"></div></div>` : "";
      const endToggle = s.kind === "end" ? `<label class="te-same"><input type="checkbox" id="te-same" ${endSame ? "checked" : ""}> 출발지로 돌아오기</label>` : "";
      return `<div class="te-stop ${s.kind}${missing ? " missing" : ""}" data-i="${i}">
          <span class="te-k">${STOP_LABEL[s.kind]}</span>
          <div class="te-name">${missing ? `<span class="dim">${s.kind === "start" ? "출발지를 정해 주세요" : s.kind === "end" ? "귀가지를 정해 주세요" : "장소를 정해 주세요"}</span>` : esc(s.name)}
            ${s.kind === "site" ? `<span class="dim mono"> · 관측 ${fmt.hm(opts.observe[0])}–${fmt.hm(opts.observe[1])}</span>` : ""}
            ${s.kind === "via" ? `<select class="te-stay" data-i="${i}" aria-label="머무는 시간">${STAY_CHOICES.map((m) => `<option value="${m}" ${m === s.stay_min ? "selected" : ""}>${m ? `${m}분 머묾` : "잠깐 들름"}</option>`).join("")}</select>` : ""}
            ${endToggle}</div>
          <div class="te-act">
            ${s.kind !== "site" && !(s.kind === "end" && endSame) ? `<button type="button" class="quiet sm" data-act="search" data-i="${i}" title="장소 검색">${icon("pin")}</button>
              <button type="button" class="quiet sm" data-act="here" data-i="${i}" title="내 위치">${icon("loc")}</button>` : ""}
            ${canMove ? `<button type="button" class="quiet sm" data-act="up" data-i="${i}" title="앞으로">↑</button><button type="button" class="quiet sm" data-act="down" data-i="${i}" title="뒤로">↓</button>
              <button type="button" class="quiet sm" data-act="del" data-i="${i}" title="빼기">✕</button>` : ""}
          </div>${searchBox}</div>`;
    }).join("");
    list.querySelectorAll("[data-act]").forEach((b) => (b.onclick = () => act(root, b.dataset.act, Number(b.dataset.i))));
    list.querySelectorAll(".te-stay").forEach((sel) => (sel.onchange = () => { stops[Number(sel.dataset.i)].stay_min = Number(sel.value); compute(root); }));
    const same = list.querySelector("#te-same");
    if (same) same.onchange = () => { endSame = same.checked; if (!endSame) { const e = stops[stops.length - 1]; Object.assign(e, { name: "", lat: null, lon: null }); searching = stops.length - 1; } draw(root); compute(root); };
    if (searching != null) {
      const $q = list.querySelector("#te-q"), $res = list.querySelector("#te-res");
      const go = async () => {
        if (!$q.value.trim()) return;
        $res.innerHTML = `<div class="dim">검색 중</div>`;
        try {
          const found = await api("GET", `/api/places?q=${encodeURIComponent($q.value.trim())}`);
          $res.innerHTML = found.length ? found.map((x, k) => `<button type="button" class="place" data-k="${k}"><b>${esc(x.name)}</b><span>${esc(x.address || "")}</span></button>`).join("") : `<div class="dim">검색 결과가 없어요</div>`;
          $res.querySelectorAll(".place").forEach((b) => (b.onclick = () => {
            const x = found[Number(b.dataset.k)];
            Object.assign(stops[searching], { name: x.name, lat: x.lat, lon: x.lon, address: x.address });
            searching = null;
            draw(root); compute(root);
          }));
        } catch (e) { $res.innerHTML = `<div class="dim">${esc(e.message)}</div>`; }
      };
      list.querySelector("#te-go").onclick = go;
      $q.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); go(); } });
      $q.focus();
    }
  };

  const act = async (root, a, i) => {
    if (a === "search") { searching = searching === i ? null : i; draw(root); return; }
    if (a === "here") {
      try { Object.assign(stops[i], await myLocation()); toast(`${esc(stops[i].name)}(으)로 정했어요`); } catch (e) { toast(esc(e.message), "warn"); }
      draw(root); compute(root); return;
    }
    // 경유지는 이웃과 자리를 바꾼다. 관측지와 바꾸면 가는 길 <-> 오는 길로 넘어간다. 출발지·귀가지는 움직이지 않는다
    const swap = (j) => { [stops[i], stops[j]] = [stops[j], stops[i]]; };
    if (a === "del") stops.splice(i, 1);
    if (a === "up" && i - 1 > 0) swap(i - 1);
    if (a === "down" && i + 1 < stops.length && stops[i + 1].kind !== "end") swap(i + 1);
    searching = null;
    draw(root); compute(root);
  };

  const addVia = (root, where) => {
    const si = stops.findIndex((s) => s.kind === "site");
    const at = where === "go" ? si : si + 1;
    stops.splice(at, 0, { kind: "via", name: "", lat: null, lon: null, stay_min: 30 });
    searching = at;
    draw(root);
  };

  const compute = (root) => {
    clearTimeout(timer);
    const $sum = root.querySelector("#te-sum"), $steps = root.querySelector("#te-steps");
    if (!valid()) { $sum.innerHTML = `<span class="dim">장소를 모두 정하면 시간표를 계산해요</span>`; return; }
    $sum.innerHTML = `<div class="thinking"><div class="spinner"></div>구간별 이동 시간 계산 중</div>`;
    const my = ++seq;
    timer = setTimeout(async () => {
      try {
        const r = await api("POST", "/api/trip", { stops: stops.map(({ kind, name, lat, lon, stay_min, address }) => ({ kind, name, lat, lon, stay_min: stay_min || 0, address })),
          observe: opts.observe, leave_at: leaveAt });
        if (my !== seq) return;
        result = r;
        const h = Math.floor(r.drive_min / 60), m = r.drive_min % 60;
        $sum.innerHTML = `<b class="mono">${fmt.hm(r.depart_at)}</b> 출발 → ${r.return_at ? `<b class="mono">${fmt.hm(r.return_at)}</b> 귀가 · ` : ""}운전 ${h ? `${h}시간 ` : ""}${m}분 · ${r.distance_km}km${r.note ? `<div class="dim">${esc(r.note)}</div>` : ""}`;
        $steps.innerHTML = itineraryHtml(tripStepsFromTrip(r), true);
        tripMap(root.querySelector("#te-map"), { trip: r, site });
      } catch (e) {
        if (my !== seq) return;
        result = null;
        $sum.innerHTML = `<span class="no">${esc(e.message)}</span>`;
      }
    }, 350);
  };

  return modal({
    title: opts.title || "일정 짜기", body, wide: true, confirmText: opts.saveLabel || "이 일정으로 저장",
    onOpen: (root) => {
      root.querySelector("#te-add-go").onclick = () => addVia(root, "go");
      root.querySelector("#te-add-back").onclick = () => addVia(root, "back");
      if (stops[0].lat == null) searching = 0;
      draw(root);
      compute(root);
    },
    onConfirm: async () => {
      if (!result) { toast("장소를 모두 정하고 시간표가 계산된 뒤 저장할 수 있어요", "warn"); return false; }
      const ok = await opts.onSave(result);
      return ok !== false;
    },
  });
}
