// 지도: 출발지 → 관측지 경로. 네이버 지도 키가 있으면 네이버 지도 위에, 없으면 실제 경로 모양을 그린 약도로.
// 경로 선은 백엔드 /api/route (카카오모빌리티) 에서 받는다. 지도 키는 /api/client-config 로 받는다 (.env 에만 보관).
let _naverP = null;
let _naverAuthFailed = false;
window.navermap_authFailure = () => {          // 네이버 지도 인증 실패 시 SDK 가 부르는 함수
  _naverAuthFailed = true;
  document.querySelectorAll(".map-box[data-naver]").forEach((el) => el.dispatchEvent(new Event("naver-auth-failed")));
};

function loadNaver() {
  if (_naverP) return _naverP;
  _naverP = (async () => {
    const cfg = await api("GET", "/api/client-config");
    if (!cfg.naver_map_client_id) throw new Error("NO_KEY");
    await new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = `https://oapi.map.naver.com/openapi/v3/maps.js?${cfg.naver_map_key_param}=${encodeURIComponent(cfg.naver_map_client_id)}`;
      s.onload = resolve;
      s.onerror = () => reject(new Error("LOAD_FAIL"));
      document.head.appendChild(s);
    });
    if (!window.naver || !window.naver.maps) throw new Error("LOAD_FAIL");
    return window.naver;
  })();
  _naverP.catch(() => {});
  return _naverP;
}

const _routeCache = new Map();
function fetchRoute(o, s) {
  const key = [o.lat, o.lon, s.lat, s.lon].map((v) => Number(v).toFixed(4)).join(",");
  if (!_routeCache.has(key)) {
    _routeCache.set(key, api("GET", `/api/route?from_lat=${o.lat}&from_lon=${o.lon}&to_lat=${s.lat}&to_lon=${s.lon}`).catch((e) => ({ error: e.message })));
  }
  return _routeCache.get(key);
}

const MARK = {
  origin: (label) => `<div class="mk mk-origin"><i></i><span>${esc(label)}</span></div>`,
  site: (label) => `<div class="mk mk-site"><i></i><span>${esc(label)}</span></div>`,
  via: (label) => `<div class="mk mk-via"><i></i><span>${esc(label)}</span></div>`,
  end: (label) => `<div class="mk mk-end"><i></i><span>${esc(label)}</span></div>`,
};

// 경로 약도 (지도 키가 없을 때): 위경도를 화면 좌표로 단순 투영해 SVG 로
function sketchMap(el, { origin, site, path, note }) {
  const pts = [...(path || [])];
  if (origin) pts.push([origin.lat, origin.lon]);
  if (site) pts.push([site.lat, site.lon]);
  const lats = pts.map((p) => p[0]), lons = pts.map((p) => p[1]);
  const kx = Math.cos(((Math.min(...lats) + Math.max(...lats)) / 2) * Math.PI / 180);
  let minX = Math.min(...lons) * kx, maxX = Math.max(...lons) * kx, minY = -Math.max(...lats), maxY = -Math.min(...lats);
  const span = Math.max(maxX - minX, maxY - minY, 0.02);
  const cx = (minX + maxX) / 2, cy = (minY + maxY) / 2;
  const W = 600, H = 260, pad = 34, sc = Math.min((W - pad * 2) / span, (H - pad * 2) / span) * 0.95;
  const proj = ([la, lo]) => [W / 2 + (lo * kx - cx) * sc, H / 2 + (-la - cy) * sc];
  const line = (path && path.length ? path : origin && site ? [[origin.lat, origin.lon], [site.lat, site.lon]] : [])
    .map(proj).map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  const dot = (p, cls, label, anchor) => {
    const [x, y] = proj([p.lat, p.lon]);
    return `<g class="${cls}"><circle cx="${x}" cy="${y}" r="9" class="halo"/><circle cx="${x}" cy="${y}" r="5"/>`
      + `<text x="${x + (anchor === "end" ? -12 : 12)}" y="${y + 4}" text-anchor="${anchor}">${esc(label)}</text></g>`;
  };
  const oRight = origin && site && origin.lon > site.lon;
  el.innerHTML = `<svg class="sketch" viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="경로 약도">
      <defs><pattern id="grid" width="30" height="30" patternUnits="userSpaceOnUse"><path d="M30 0H0V30" fill="none" stroke="rgba(196,212,255,.07)"/></pattern></defs>
      <rect width="${W}" height="${H}" fill="url(#grid)"/>
      ${line ? `<polyline points="${line}" class="route-glow"/><polyline points="${line}" class="route"/>` : ""}
      ${origin ? dot(origin, "p-origin", origin.name || "출발지", oRight ? "start" : "end") : ""}
      ${site ? dot(site, "p-site", site.name || "관측지", oRight ? "end" : "start") : ""}
    </svg>${note ? `<div class="map-note">${note}</div>` : ""}`;
}

// 일정 짜기로 만든 여러 구간 일정: 구간마다 선, 장소마다 표시 (가는 길 금색, 오는 길 보라)
async function tripMapMulti(el, trip) {
  el.classList.add("map-box");
  el.hidden = false;
  const si = trip.stops.findIndex((s) => s.kind === "site");
  const st = trip.stops[0], en = trip.stops[trip.stops.length - 1];
  const stops = trip.stops.filter((s, i) => !(s.kind === "end" && s.lat === st.lat && s.lon === st.lon && i > 0));
  const all = trip.legs.flatMap((l) => l.path || []);
  const info = `총 ${trip.distance_km}km · 운전 ${Math.floor(trip.drive_min / 60) ? `${Math.floor(trip.drive_min / 60)}시간 ` : ""}${trip.drive_min % 60}분 · 경로: 카카오모빌리티`;
  let naver;
  try { naver = await loadNaver(); if (_naverAuthFailed) throw new Error("AUTH"); } catch {
    sketchMap(el, { origin: { ...st, name: st.name }, site: trip.stops[si], path: all, note: `${info} · <span class="dim">네이버 지도 키를 설정하면 실제 지도 위에 표시돼요</span>` });
    return;
  }
  el.dataset.naver = "1";
  el.innerHTML = `<div class="map-canvas"></div><div class="map-note">${info}</div>`;
  const m = naver.maps;
  const map = new m.Map(el.querySelector(".map-canvas"), { center: new m.LatLng(trip.stops[si].lat, trip.stops[si].lon), zoom: 10, mapDataControl: false, scaleControl: false });
  const bounds = new m.LatLngBounds();
  trip.legs.forEach((l) => {
    if (!l.path) return;
    const line = l.path.map(([la, lo]) => new m.LatLng(la, lo));
    line.forEach((p) => bounds.extend(p));
    new m.Polyline({ map, path: line, strokeColor: l.to <= si ? "#f0b44c" : "#9b7cf0", strokeWeight: 5, strokeOpacity: 0.9, strokeLineJoin: "round" });
  });
  stops.forEach((s) => {
    const pos = new m.LatLng(s.lat, s.lon);
    bounds.extend(pos);
    const label = s.kind === "start" && en.kind === "end" && en.lat === st.lat && en.lon === st.lon ? `${s.name} (출발·귀가)` : s.name;
    const html = s.kind === "start" ? MARK.origin(label) : s.kind === "site" ? MARK.site(label) : s.kind === "end" ? MARK.end(label) : MARK.via(label);
    new m.Marker({ position: pos, map, icon: { content: html, anchor: new m.Point(9, 9) } });
  });
  map.fitBounds(bounds, { top: 40, right: 40, bottom: 40, left: 40 });
}

async function tripMap(el, { origin, site, trip }) {
  if (trip && trip.legs) return tripMapMulti(el, trip);
  el.classList.add("map-box");
  el.innerHTML = `<div class="map-loading">지도 불러오는 중</div>`;
  const route = origin ? await fetchRoute(origin, site) : null;
  const path = route && !route.error ? route.path : null;
  const info = route && !route.error ? `${route.distance_km}km · 지금 출발 시 ${route.duration_min}분 · 경로: 카카오모빌리티` : route?.error ? `경로를 불러오지 못했어요 (${esc(route.error)})` : "";
  let naver;
  try {
    naver = await loadNaver();
  } catch (e) {
    if (!origin) { el.hidden = true; return; }     // 출발지가 없으면 점 하나뿐인 약도는 의미가 없어 숨긴다
    sketchMap(el, { origin, site, path, note: `${info}${info ? " · " : ""}<span class="dim">네이버 지도 키를 설정하면 실제 지도 위에 표시돼요</span>` });
    return;
  }
  el.dataset.naver = "1";
  el.innerHTML = `<div class="map-canvas"></div>${info ? `<div class="map-note">${info}</div>` : ""}`;
  el.addEventListener("naver-auth-failed", () => sketchMap(el, { origin, site, path, note: `${info} · <span class="dim">네이버 지도 인증 실패 — Client ID 와 서비스 URL(http://localhost:5500) 등록을 확인해 주세요</span>` }), { once: true });
  if (_naverAuthFailed) return el.dispatchEvent(new Event("naver-auth-failed"));
  const m = naver.maps;
  const map = new m.Map(el.querySelector(".map-canvas"), { center: new m.LatLng(site.lat, site.lon), zoom: 11, scaleControl: false, mapDataControl: false, logoControlOptions: { position: m.Position.BOTTOM_LEFT } });
  const bounds = new m.LatLngBounds();
  const add = (p, html) => {
    const pos = new m.LatLng(p.lat, p.lon);
    bounds.extend(pos);
    new m.Marker({ position: pos, map, icon: { content: html, anchor: new m.Point(9, 9) } });
  };
  if (path) {
    const line = path.map(([la, lo]) => new m.LatLng(la, lo));
    line.forEach((p) => bounds.extend(p));
    new m.Polyline({ map, path: line, strokeColor: "#f0b44c", strokeWeight: 5, strokeOpacity: 0.9, strokeLineJoin: "round" });
  }
  if (origin) add(origin, MARK.origin(origin.name || "출발지"));
  add(site, MARK.site(site.name || "관측지"));
  if (origin) map.fitBounds(bounds, { top: 40, right: 40, bottom: 40, left: 40 });
}

// 천문대 찾기 지도: 기준 위치 + 천문대 여러 곳 표시. onPick(i) — 표시를 누른 곳. 지도 키가 없으면 null
async function placesMap(el, origin, sites, onPick) {
  el.classList.add("map-box");
  let naver;
  try { naver = await loadNaver(); if (_naverAuthFailed) throw new Error("AUTH"); } catch { return null; }
  const m = naver.maps;
  el.innerHTML = `<div class="map-canvas"></div>`;
  const map = new m.Map(el.querySelector(".map-canvas"), { center: new m.LatLng(origin.lat, origin.lon), zoom: 9, mapDataControl: false, scaleControl: true });
  new m.Marker({ position: new m.LatLng(origin.lat, origin.lon), map, icon: { content: MARK.origin(origin.name), anchor: new m.Point(9, 9) } });
  const markers = sites.map((s, i) => {
    const mk = new m.Marker({ position: new m.LatLng(s.lat, s.lon), map,
      icon: { content: `<div class="mk mk-obs" data-i="${i}"><i></i><span>${esc(s.name)}</span></div>`, anchor: new m.Point(8, 8) } });
    m.Event.addListener(mk, "click", () => onPick(i));
    return mk;
  });
  const fit = (n) => {
    const b = new m.LatLngBounds();
    b.extend(new m.LatLng(origin.lat, origin.lon));
    sites.slice(0, n).forEach((s) => b.extend(new m.LatLng(s.lat, s.lon)));
    map.fitBounds(b, { top: 50, right: 50, bottom: 50, left: 50 });
  };
  fit(8);
  return {
    select(i) {
      const s = sites[i];
      markers.forEach((mk, j) => mk.setIcon({ content: `<div class="mk mk-obs${j === i ? " on" : ""}" data-i="${j}"><i></i><span>${esc(sites[j].name)}</span></div>`, anchor: new m.Point(8, 8) }));
      markers[i].setZIndex(100);
      map.panTo(new m.LatLng(s.lat, s.lon));
      if (map.getZoom() < 10) map.setZoom(10);
    },
    fit,
  };
}

// 관측지 고르기 지도 (계획 수정). onPick({lat, lon}) — 지도를 누른 곳. 지도 키가 없으면 null
async function pickerMap(el, point, onPick) {
  el.classList.add("map-box");
  try {
    const naver = await loadNaver();
    if (_naverAuthFailed) throw new Error("AUTH");
    const m = naver.maps;
    el.innerHTML = `<div class="map-canvas"></div><div class="map-note">지도를 누르면 그 위치로 관측지를 옮겨요</div>`;
    const map = new m.Map(el.querySelector(".map-canvas"), { center: new m.LatLng(point.lat, point.lon), zoom: 12, mapDataControl: false });
    const marker = new m.Marker({ position: new m.LatLng(point.lat, point.lon), map, icon: { content: MARK.site(point.name || "관측지"), anchor: new m.Point(9, 9) } });
    m.Event.addListener(map, "click", (e) => { marker.setPosition(e.coord); onPick({ lat: e.coord.lat(), lon: e.coord.lng() }); });
    return {
      move(p) { const ll = new m.LatLng(p.lat, p.lon); marker.setPosition(ll); marker.setIcon({ content: MARK.site(p.name || "관측지"), anchor: new m.Point(9, 9) }); map.panTo(ll); },
    };
  } catch {
    const draw = (p) => sketchMap(el, { site: p, note: `<span class="dim">위 검색 결과에서 장소를 고르세요 · 네이버 지도 키를 설정하면 지도를 눌러서도 고를 수 있어요</span>` });
    draw(point);
    return { move: draw };
  }
}
