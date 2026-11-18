// 배경 밤하늘: 반짝이는 별, 천천히 떠다니는 별, 가까워지면 별자리처럼 이어지는 선, 마우스 상호작용, 가끔 유성
(() => {
  const canvas = document.createElement("canvas");
  canvas.id = "sky";
  canvas.setAttribute("aria-hidden", "true");
  document.body.prepend(canvas);
  const ctx = canvas.getContext("2d");
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const LINK_DIST = 150;          // 이 거리 안의 별끼리 선으로 잇는다
  const MOUSE_DIST = 190;         // 마우스와 이어지는 거리
  const COLORS = ["#ffffff", "#dbe6ff", "#c9d8ff", "#fff1d6", "#e9dcff"];

  let W = 0, H = 0, DPR = 1;
  let dust = [];                   // 반짝이기만 하는 작은 별 (아주 느린 표류)
  let nodes = [];                  // 떠다니며 별자리를 만드는 밝은 별
  let meteors = [];
  const mouse = { x: -9999, y: -9999, active: false };
  let nextMeteor = performance.now() + 2500;
  let running = true;

  const rand = (a, b) => a + Math.random() * (b - a);
  const pick = (arr) => arr[(Math.random() * arr.length) | 0];

  function resize() {
    DPR = Math.min(window.devicePixelRatio || 1, 2);
    W = window.innerWidth;
    H = window.innerHeight;
    canvas.width = W * DPR;
    canvas.height = H * DPR;
    canvas.style.width = W + "px";
    canvas.style.height = H + "px";
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    const area = W * H;
    dust = Array.from({ length: Math.min(420, Math.round(area / 3800)) }, () => ({
      x: Math.random() * W, y: Math.random() * H,
      r: rand(0.25, 1.15), base: rand(0.25, 0.8),
      tw: rand(0.6, 2.2), ph: Math.random() * Math.PI * 2,
      vx: rand(-0.012, 0.012), vy: rand(0.004, 0.02),
      c: pick(COLORS),
    }));
    nodes = Array.from({ length: Math.min(110, Math.round(area / 15000)) }, () => ({
      x: Math.random() * W, y: Math.random() * H,
      vx: rand(-0.16, 0.16), vy: rand(-0.16, 0.16),
      r: rand(0.9, 2.1), tw: rand(0.8, 1.8), ph: Math.random() * Math.PI * 2,
      c: pick(COLORS),
    }));
  }

  function spawnMeteor() {
    const fromLeft = Math.random() < 0.5;
    const angle = rand(0.35, 0.6) * (fromLeft ? 1 : -1);    // 대각선 낙하
    const speed = rand(9, 14);
    meteors.push({
      x: fromLeft ? rand(-50, W * 0.6) : rand(W * 0.4, W + 50), y: rand(-40, H * 0.35),
      vx: Math.cos(angle) * speed * (fromLeft ? 1 : -1) * (fromLeft ? 1 : 1),
      vy: Math.abs(Math.sin(angle)) * speed + 2,
      life: 0, max: rand(55, 80), len: rand(140, 240),
    });
  }

  function drawStar(x, y, r, alpha, color, glow) {
    ctx.globalAlpha = alpha;
    if (glow) {
      const g = ctx.createRadialGradient(x, y, 0, x, y, r * 5);
      g.addColorStop(0, color);
      g.addColorStop(1, "rgba(255,255,255,0)");
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(x, y, r * 5, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.arc(x, y, r, 0, Math.PI * 2);
    ctx.fill();
  }

  function frame(now) {
    if (!running) return;
    const t = now / 1000;
    ctx.clearRect(0, 0, W, H);

    // 1) 반짝이는 먼지 별
    for (const s of dust) {
      if (!reduced) {
        s.x += s.vx; s.y += s.vy;
        if (s.y > H + 2) { s.y = -2; s.x = Math.random() * W; }
        if (s.x < -2) s.x = W + 2; else if (s.x > W + 2) s.x = -2;
      }
      const a = s.base * (0.55 + 0.45 * Math.sin(t * s.tw + s.ph));
      drawStar(s.x, s.y, s.r, a, s.c, false);
    }

    // 2) 떠다니는 별 + 마우스 쪽으로 살짝 끌림
    for (const n of nodes) {
      if (!reduced) {
        if (mouse.active) {
          const dx = mouse.x - n.x, dy = mouse.y - n.y, d = Math.hypot(dx, dy);
          if (d < MOUSE_DIST && d > 1) { n.vx += (dx / d) * 0.004; n.vy += (dy / d) * 0.004; }
        }
        const sp = Math.hypot(n.vx, n.vy), max = 0.45;
        if (sp > max) { n.vx *= max / sp; n.vy *= max / sp; }
        n.x += n.vx; n.y += n.vy;
        if (n.x < -20) n.x = W + 20; else if (n.x > W + 20) n.x = -20;
        if (n.y < -20) n.y = H + 20; else if (n.y > H + 20) n.y = -20;
      }
    }

    // 3) 별자리 선
    ctx.lineWidth = 0.8;
    for (let i = 0; i < nodes.length; i++) {
      const a = nodes[i];
      for (let j = i + 1; j < nodes.length; j++) {
        const b = nodes[j];
        const dx = a.x - b.x, dy = a.y - b.y;
        if (Math.abs(dx) > LINK_DIST || Math.abs(dy) > LINK_DIST) continue;
        const d = Math.hypot(dx, dy);
        if (d < LINK_DIST) {
          ctx.globalAlpha = (1 - d / LINK_DIST) * 0.32;
          ctx.strokeStyle = "#a9c1ff";
          ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
        }
      }
      if (mouse.active) {
        const d = Math.hypot(a.x - mouse.x, a.y - mouse.y);
        if (d < MOUSE_DIST) {
          ctx.globalAlpha = (1 - d / MOUSE_DIST) * 0.55;
          ctx.strokeStyle = "#ffe2a8";
          ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(mouse.x, mouse.y); ctx.stroke();
        }
      }
    }
    for (const n of nodes) {
      const a = 0.7 + 0.3 * Math.sin(t * n.tw + n.ph);
      drawStar(n.x, n.y, n.r, a, n.c, true);
    }

    // 4) 유성
    if (!reduced && now > nextMeteor) {
      spawnMeteor();
      nextMeteor = now + rand(5000, 12000);
    }
    for (const m of meteors) {
      m.x += m.vx; m.y += m.vy; m.life++;
      const fade = m.life < 10 ? m.life / 10 : Math.max(0, 1 - (m.life - 10) / (m.max - 10));
      const sp = Math.hypot(m.vx, m.vy);
      const tx = m.x - (m.vx / sp) * m.len, ty = m.y - (m.vy / sp) * m.len;
      const g = ctx.createLinearGradient(m.x, m.y, tx, ty);
      g.addColorStop(0, "rgba(255,255,255,0.95)");
      g.addColorStop(0.25, "rgba(196,215,255,0.5)");
      g.addColorStop(1, "rgba(196,215,255,0)");
      ctx.globalAlpha = fade;
      ctx.strokeStyle = g;
      ctx.lineWidth = 1.6;
      ctx.beginPath(); ctx.moveTo(m.x, m.y); ctx.lineTo(tx, ty); ctx.stroke();
      drawStar(m.x, m.y, 1.4, fade, "#ffffff", true);
    }
    meteors = meteors.filter((m) => m.life < m.max);

    ctx.globalAlpha = 1;
    if (!reduced) requestAnimationFrame(frame);
  }

  window.addEventListener("resize", () => { resize(); if (reduced) frame(performance.now()); });
  window.addEventListener("pointermove", (e) => { mouse.x = e.clientX; mouse.y = e.clientY; mouse.active = true; });
  window.addEventListener("pointerleave", () => { mouse.active = false; });
  document.addEventListener("mouseleave", () => { mouse.active = false; });
  document.addEventListener("visibilitychange", () => {
    // 탭이 보이지 않으면 멈춰서 배터리·CPU 를 아낀다
    running = !document.hidden;
    if (running && !reduced) requestAnimationFrame(frame);
  });

  resize();
  requestAnimationFrame(frame);
})();
