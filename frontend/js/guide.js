// 볼거리 페이지: 밤 고르기 → 그 밤 볼거리 사진 카드 → 상세(설명·밤별 시각) → 하늘 미리 보기 / 계획 짜기
renderHeader("guide");

const $tabs = document.getElementById("night-tabs");
const $gallery = document.getElementById("gallery");
const $filter = document.getElementById("filter");
const $sum = document.getElementById("night-sum");
let data = null, nightIdx = 0, kind = "all";
const KINDS = [["all", "전체"], ["planet", "행성"], ["deep_sky", "성단·성운"], ["constellation", "별자리"], ["star", "밝은 별"]];

const planUrl = (o, date) => `chat.html?q=${encodeURIComponent(planPrompt(o, date, getPlace().name))}`;
const skyUrl = (o, date, at) => skyPageUrl({ ...getPlace(), date, at, focus: { key: o.key, name: shortName(o.name) } });

function openDetail(o) {
  openSkyDetail(o, { nights: data.nights, place: data.place, lat: data.lat, lon: data.lon,
    onPlan: (date) => { location.href = planUrl(o, date); } });
}

function drawNight() {
  const n = data.nights[nightIdx];
  $tabs.querySelectorAll("button").forEach((b, j) => b.classList.toggle("on", j === nightIdx));
  const moonless = n.moonless.length ? `${fmt.hm(n.moonless[0][0])}–${fmt.hm(n.moonless[n.moonless.length - 1][1])}` : "없음 (밤새 달)";
  $sum.innerHTML = `<div><span class="dim">어두운 시간</span> <b class="mono">${fmt.hm(n.dark[0])}–${fmt.hm(n.dark[1])}</b></div>
    <div><span class="dim">달 없는 시간</span> <b class="mono">${moonless}</b></div>
    <div>${n.moon ? `${moonGlyph(n.moon.illumination, n.moon.waxing)} <span class="dim">달</span> <b class="mono">${Math.round(n.moon.illumination * 100)}%</b>` : ""}</div>
    <div class="tip">${n.moon && n.moon.illumination > 0.6 ? "달이 밝아 행성·밝은 별·달 관측에 좋은 밤이에요" : "달빛이 약해 성운·은하·은하수까지 노려볼 만한 밤이에요"}</div>
    <a class="btn sm gold" href="${esc(skyPageUrl({ ...getPlace(), date: n.date, at: n.dark[0] }))}">${icon("moon")} 이 밤 하늘 미리 보기</a>`;
  const list = data.objects.filter((o) => (kind === "all" || o.kind === kind) && o.nights.some((x) => x.date === n.date))
    .map((o) => ({ ...o, ...o.nights.find((x) => x.date === n.date) }));
  $gallery.innerHTML = list.length ? targetCards(list, 60).replace('class="tgallery"', 'class="tgallery wide"')
    : `<div class="empty">이 밤에는 이 종류가 높이 뜨지 않아요</div>`;
  $gallery.querySelectorAll(".tcard[data-id]").forEach((c) => {
    const o = data.objects.find((x) => x.id === c.dataset.id);
    const v = o.nights.find((x) => x.date === n.date);
    c.insertAdjacentHTML("beforeend", `<div class="tc-acts"><a class="btn sm" href="${esc(skyUrl(o, n.date, v.best_at))}">${icon("moon")} 하늘에서 보기</a>
      <a class="btn sm gold" href="${esc(planUrl(o, n.date))}">보러 가기 →</a></div>`);
    c.querySelectorAll(".tc-acts a").forEach((a) => a.addEventListener("click", (e) => e.stopPropagation()));
    c.onclick = () => openDetail(o);
    c.onkeydown = (e) => { if (e.key === "Enter") openDetail(o); };
  });
}

async function load() {
  const p = getPlace();
  $gallery.innerHTML = `<div class="empty">볼거리를 계산하는 중</div>`;
  try {
    data = await api("GET", `/api/sky/upcoming?lat=${p.lat}&lon=${p.lon}&name=${encodeURIComponent(p.name)}`);
  } catch (e) { $gallery.innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
  $tabs.innerHTML = data.nights.map((n, i) => {
    const m = n.moon, d = new Date(n.date + "T12:00");
    return `<button type="button" data-i="${i}"><span class="nt-d">${i === 0 ? "오늘" : i === 1 ? "내일" : `${d.getMonth() + 1}/${d.getDate()}`}</span>
      <span class="nt-w">${"일월화수목금토"[d.getDay()]}</span>${m ? `${moonGlyph(m.illumination, m.waxing)}<span class="nt-m">${Math.round(m.illumination * 100)}%</span>` : ""}</button>`;
  }).join("");
  $tabs.querySelectorAll("button").forEach((b) => (b.onclick = () => { nightIdx = Number(b.dataset.i); drawNight(); }));
  nightIdx = Math.min(nightIdx, data.nights.length - 1);
  drawNight();
}

// 이번 달·다음 달 천문현상 (유성우는 설명과 함께 크게)
async function loadEvents() {
  const $ev = document.getElementById("events");
  let r;
  try { r = await api("GET", "/api/sky/events?months=2"); } catch { $ev.hidden = true; return; }
  const big = r.notes.slice(0, 2).map((n) => `<article class="ev-note"><div class="eyebrow">천문현상</div><h3>${esc(n.title)}</h3><p>${esc(n.text.slice(0, 220))}${n.text.length > 220 ? "…" : ""}</p>
    ${/유성우/.test(n.title) ? `<a class="btn sm gold" href="chat.html?q=${encodeURIComponent(n.title.replace(/^\d+월 [\d~]+일\s*/, "") + " 보러 가고 싶어. " + getPlace().name + " 출발이야")}">이 유성우 보러 가기 →</a>` : ""}</article>`).join("");
  const rows = r.events.slice(0, 10).map((e) => `<li><span class="mono">${fmt.md(e.date)}${e.time ? ` ${e.time}` : ""}</span>${esc(e.name)}</li>`).join("");
  $ev.innerHTML = `<div class="ev-grid">${big}<div class="ev-list"><div class="eyebrow">다가오는 천문현상</div><ul>${rows || "<li>예정된 현상이 없어요</li>"}</ul>
    <div class="dim" style="font-size:11.5px;margin-top:6px">출처: 한국천문연구원 천문현상 정보</div></div></div>`;
}

$filter.innerHTML = KINDS.map(([k, l]) => `<button type="button" class="${k === kind ? "on" : ""}" data-k="${k}">${l}</button>`).join("");
$filter.querySelectorAll("button").forEach((b) => (b.onclick = () => { kind = b.dataset.k; $filter.querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b)); drawNight(); }));
placePicker(document.getElementById("place-pill"), () => load());
load();
loadEvents();
