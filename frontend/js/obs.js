// 천문대 찾기: 기준 위치 주변 천문대 목록·지도 → 하나 고르면 오늘 밤 그곳 하늘(어두운 시간·달·구름)·이동 시간 → 하늘 보기 / 계획 짜기
renderHeader("obs");

const $list = document.getElementById("list"), $detail = document.getElementById("detail"), $map = document.getElementById("map");
const RADII = [[30, "30km"], [60, "60km"], [120, "120km"], [300, "전체"]];
let radius = Number(store.get("obsRadius") || 120), sites = [], all = [], mapCtl = null, sel = -1, query = "천문대";

async function load() {
  const p = getPlace();
  $list.innerHTML = `<div class="empty">천문대를 찾는 중</div>`;
  try {
    const r = await api("GET", `/api/observatories?lat=${p.lat}&lon=${p.lon}&q=${encodeURIComponent(query)}&max_km=300`);
    all = r.sites;
  } catch (e) { $list.innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
  draw();
}

function draw() {
  const p = getPlace();
  sites = all.filter((s) => s.distance_km <= radius);
  if (!sites.length) {
    $list.innerHTML = `<div class="empty">${radius}km 안에 천문대가 없어요.<br>거리를 넓혀 보세요.</div>`;
    $detail.innerHTML = "";
    return;
  }
  $list.innerHTML = `<div class="list-group">${esc(p.name)}에서 가까운 순 · ${sites.length}곳</div>` + sites.map((s, i) => `
    <button class="row obs-row" data-i="${i}">
      <div class="t">${esc(s.name)}<span class="mono km">${s.distance_km}km</span></div>
      <div class="s">${esc(s.address || "")}</div>
    </button>`).join("");
  $list.querySelectorAll(".obs-row").forEach((b) => (b.onclick = () => pick(Number(b.dataset.i))));
  placesMap($map, { ...p, name: p.name }, sites, (i) => pick(i, true)).then((c) => {
    mapCtl = c;
    $map.hidden = !c;               // 지도 키가 없으면 목록·상세만
  });
  sel = -1;
  pick(0);
}

async function pick(i, fromMap = false) {
  sel = i;
  const s = sites[i], p = getPlace();
  $list.querySelectorAll(".obs-row").forEach((b) => b.classList.toggle("on", Number(b.dataset.i) === i));
  if (fromMap) $list.querySelector(`.obs-row[data-i="${i}"]`)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  mapCtl?.select(i);
  const bortle = guessBortle(s.distance_km);
  $detail.innerHTML = `
    <div class="od-head">
      <div><div class="eyebrow">Observatory</div><h2>${esc(s.name)}</h2>
        <div class="od-addr">${icon("pin")}${esc(s.address || "")} · <span class="mono">${esc(p.name)}에서 직선 ${s.distance_km}km</span>
          ${s.url ? ` · <a href="${esc(s.url)}" target="_blank" rel="noopener">카카오맵에서 보기</a>` : ""}</div></div>
      <div class="od-acts">
        <button class="btn sm" id="od-sky">${icon("moon")} 오늘 밤 하늘 보기</button>
        <a class="btn sm" href="${esc(`guide.html`)}" id="od-guide">${icon("star")} 볼거리</a>
        <a class="btn sm gold" href="chat.html?q=${encodeURIComponent(`오늘 밤 ${s.name}에서 별 보고 싶어. ${p.name} 출발이야`)}">여기로 계획 짜기 →</a>
      </div>
    </div>
    <div class="od-grid">
      <div class="od-tonight" id="od-tonight"><div class="thinking"><div class="spinner"></div>오늘 밤 이곳 하늘을 조회하는 중</div></div>
      <div class="od-side">
        <div class="stat"><div class="k">지금 출발하면</div><div class="v" id="od-drive"><span class="dim">계산 중</span></div><div class="s">카카오모빌리티 · 자동차</div></div>
        <div class="stat"><div class="k">하늘 밝기 (추정)</div><div class="v">${esc(SIM_QUALITY.reduce((a, q) => (Math.abs(q[0] - bortle) < Math.abs(a[0] - bortle) ? q : a))[1])}</div><div class="s">공개 자료로 확인할 수 없어 거리로 어림</div></div>
      </div>
    </div>`;
  document.getElementById("od-guide").onclick = (e) => { e.preventDefault(); setPlace(s); location.href = "guide.html"; };
  const today = new Date(); const d = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;
  document.getElementById("od-sky").onclick = () => openSkySim({ lat: s.lat, lon: s.lon, name: s.name, date: d, bortle, bortleNote: "거리로 추정" });
  // 오늘 밤 그곳 (출몰시각·단기예보·볼거리)
  try {
    const r = await api("GET", `/api/sky/tonight?lat=${s.lat}&lon=${s.lon}&name=${encodeURIComponent(s.name)}`);
    if (sel !== i) return;
    const n = r.night;
    const ds = new Date(n.dark_start).getTime(), de = new Date(n.dark_end).getTime();
    const inDark = r.hours.filter(([at]) => { const t = new Date(at).getTime(); return t >= ds - 3600e3 && t < de; });
    const clear = inDark.filter(([, st]) => st === "clear").length;
    const moonless = n.windows.length ? `${fmt.hm(n.windows[0][0])}–${fmt.hm(n.windows[n.windows.length - 1][1])}` : "없음";
    document.getElementById("od-tonight").innerHTML = `
      <div class="od-cells">
        <div><span>어두워짐</span><b class="mono">${fmt.hm(n.dark_start)}</b></div><div><span>밝아짐</span><b class="mono">${fmt.hm(n.dark_end)}</b></div>
        <div><span>달 없는 시간</span><b class="mono">${moonless}</b></div>
        <div><span>맑은 시간</span><b class="mono">${r.hours.length ? `${clear}/${inDark.length}시간` : "예보 없음"}</b></div>
        ${r.moon ? `<div><span>달</span><b>${moonGlyph(r.moon.illumination, r.moon.waxing)} ${Math.round(r.moon.illumination * 100)}%</b></div>` : ""}
      </div>
      ${nightRibbon({ night: r.date, dark: [n.dark_start, n.dark_end], moon: n.moon_up, observe: n.windows[0] || null, hours: r.hours })}
      ${targetList(r.targets, { max: 6, compact: true, title: "오늘 밤 이곳 볼거리", sub: "가장 높이 뜨는 시각 · 방향" })}`;
  } catch (e) {
    if (sel === i) document.getElementById("od-tonight").innerHTML = `<div class="dim">${esc(e.message)}</div>`;
  }
  try {
    const rt = await api("GET", `/api/route?from_lat=${p.lat}&from_lon=${p.lon}&to_lat=${s.lat}&to_lon=${s.lon}`);
    if (sel === i) document.getElementById("od-drive").innerHTML = `<span class="mono">${Math.floor(rt.duration_min / 60) ? `${Math.floor(rt.duration_min / 60)}시간 ` : ""}${rt.duration_min % 60}분</span> <span class="dim" style="font-size:13px">${rt.distance_km}km</span>`;
  } catch { if (sel === i) document.getElementById("od-drive").innerHTML = `<span class="dim">경로 없음</span>`; }
}

const $radius = document.getElementById("radius");
$radius.innerHTML = RADII.map(([k, l]) => `<button type="button" class="${k === radius ? "on" : ""}" data-k="${k}">${l}</button>`).join("");
$radius.querySelectorAll("button").forEach((b) => (b.onclick = () => {
  radius = Number(b.dataset.k); store.set("obsRadius", radius);
  $radius.querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
  draw();
}));
const go = () => { query = document.getElementById("q").value.trim() || "천문대"; if (!/천문대|관측/.test(query)) query += " 천문대"; load(); };
document.getElementById("go").onclick = go;
document.getElementById("q").addEventListener("keydown", (e) => { if (e.key === "Enter") go(); });
placePicker(document.getElementById("place-pill"), () => load());
load();
