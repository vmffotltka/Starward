// 밤하늘 페이지: 장소·밤 고르기 + 찾아볼 천체 목록 + 하늘 시뮬레이터(화면 가득)
// 주소: sky.html?lat=&lon=&name=&date=&at=&focus=&fname=&b=  (다른 화면의 '하늘 보기'가 이 주소로 넘어온다)
renderHeader("sky");

const P = new URLSearchParams(location.search);
if (P.get("lat") && P.get("lon")) setPlace({ name: P.get("name") || "관측지", lat: P.get("lat"), lon: P.get("lon") });
let date = P.get("date"), at = P.get("at"), focus = P.get("focus") ? { key: P.get("focus"), name: P.get("fname") || P.get("focus") } : null;
let bortle = Number(P.get("b")) || null;
let sim = null, up = null;
const $stage = document.getElementById("stage");

const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };

async function mount() {
  const p = getPlace();
  sim?.destroy();
  $stage.innerHTML = "";
  // 하늘 밝기: 주소로 받은 값 > 서울 도심 > 교외로 가정
  const b = bortle || (p.name === "서울" ? 8 : 5);
  sim = await openSkySim({ lat: p.lat, lon: p.lon, name: p.name, date, at, focus, bortle: b,
    bortleNote: bortle ? "추정" : p.name === "서울" ? "도심 기준 — 관측지로 가면 훨씬 많이 보여요" : "교외로 가정" }, $stage);
  history.replaceState(null, "", skyPageUrl({ ...p, date, at, focus, bortle: b }));
  document.getElementById("plan").href = `chat.html?q=${encodeURIComponent(`${fmt.md(date).replace("/", "월 ")}일 밤 ${p.name}${/천문대|관측/.test(p.name) ? "에서" : " 근처에서"} 별 보고 싶어.${focus ? ` ${focus.name} 보고 싶어.` : ""}`)}`;
}

async function loadNights() {
  const p = getPlace();
  try { up = await api("GET", `/api/sky/upcoming?lat=${p.lat}&lon=${p.lon}&name=${encodeURIComponent(p.name)}`); } catch { up = null; }
  if (!date || (up && !up.nights.some((n) => n.date === date))) date = up?.nights[0]?.date || today();
  drawNights();
  drawObjs();
  await mount();
}

function drawNights() {
  const $n = document.getElementById("nights");
  if (!up) { $n.innerHTML = `<input type="date" id="d" value="${date}">`; document.getElementById("d").onchange = (e) => { date = e.target.value; at = null; mount(); }; return; }
  $n.innerHTML = up.nights.map((n, i) => {
    const d = new Date(n.date + "T12:00"), m = n.moon;
    return `<button type="button" class="${n.date === date ? "on" : ""}" data-d="${n.date}"><span class="nt-d">${i === 0 ? "오늘" : i === 1 ? "내일" : `${d.getMonth() + 1}/${d.getDate()}`}</span>
      ${m ? moonGlyph(m.illumination, m.waxing) : ""}<span class="nt-m">${m ? Math.round(m.illumination * 100) + "%" : ""}</span></button>`;
  }).join("");
  $n.querySelectorAll("button").forEach((b) => (b.onclick = () => { date = b.dataset.d; at = null; drawNights(); drawObjs(); mount(); }));
}

function drawObjs() {
  const $o = document.getElementById("objs");
  if (!up) { $o.innerHTML = `<div class="dim">목록을 불러오지 못했어요</div>`; return; }
  const list = up.objects.filter((o) => o.nights.some((x) => x.date === date)).map((o) => ({ ...o, ...o.nights.find((x) => x.date === date) }));
  $o.innerHTML = list.map((o) => `<button type="button" class="gi ${esc(o.kind)}${focus && focus.key === (o.star ? undefined : o.key) ? " on" : ""}" data-id="${esc(o.id)}">${skyThumb(o)}
      <span class="gi-t">${esc(shortName(o.name))}</span><span class="gi-s"><span class="mono">${fmt.hm(o.best_at)}</span> · ${esc(o.dir)} ${o.alt}° · ${esc(o.how)}</span></button>`).join("")
    || `<div class="dim">이 밤에 높이 뜨는 대상이 없어요</div>`;
  $o.querySelectorAll(".gi").forEach((b) => (b.onclick = () => {
    const o = list.find((x) => x.id === b.dataset.id);
    focus = { key: o.key, name: shortName(o.name), ra: o.ra, dec: o.dec };
    $o.querySelectorAll(".gi").forEach((x) => x.classList.toggle("on", x === b));
    at = o.best_at;
    sim?.setTime(o.best_at);
    sim?.focus(focus);
    history.replaceState(null, "", skyPageUrl({ ...getPlace(), date, at, focus, bortle }));
  }));
}

placePicker(document.getElementById("place-pill"), () => { bortle = null; focus = null; at = null; loadNights(); });
loadNights();
