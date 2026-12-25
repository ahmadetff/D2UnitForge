(function () {
  const STORAGE_KEY = "d2uf_ui_theme_v1";
  const SNOW_STORAGE_KEY = "d2uf_ui_snow_v1";

  const THEMES = {
    empire: {
      name: "👑 Империя (Золото и сапфир)",
      bgRadial: "#1c1e2b",
      bgDeep: "#0a0b10",
      panelBg: "#141722",
      cardBg: "#1c2030",
      cardBg2: "#121520",
      inputBg: "#0d1018",
      borderDim: "#363e59",
      accent: "#f1c40f",
      accentRgb: "241, 196, 15",
      accent2: "#4aa3ff",
      accent2Rgb: "74, 163, 255",
      textMain: "#e6e8f0",
      textMuted: "#8992ab",
    },
    clans: {
      name: "🪓 Горные Кланы (Руны и лёд)",
      bgRadial: "#16242f",
      bgDeep: "#080e14",
      panelBg: "#111c26",
      cardBg: "#172736",
      cardBg2: "#0f1924",
      inputBg: "#0b131b",
      borderDim: "#2d485e",
      accent: "#e67e22",
      accentRgb: "230, 126, 34",
      accent2: "#48dbfb",
      accent2Rgb: "72, 219, 251",
      textMain: "#e4edf5",
      textMuted: "#829bb0",
    },
    legions: {
      name: "🔥 Легионы Проклятых (Инферно)",
      bgRadial: "#291215",
      bgDeep: "#0d0506",
      panelBg: "#1e0d10",
      cardBg: "#291216",
      cardBg2: "#180a0d",
      inputBg: "#120709",
      borderDim: "#52232b",
      accent: "#ff4757",
      accentRgb: "255, 71, 87",
      accent2: "#ffa502",
      accent2Rgb: "255, 165, 2",
      textMain: "#f2e2e4",
      textMuted: "#a37a80",
    },
    undead: {
      name: "💀 Орды Нежити (Аметист и скверна)",
      bgRadial: "#142f30",
      bgDeep: "#0a0610",
      panelBg: "#170e24",
      cardBg: "#211533",
      cardBg2: "#130b1f",
      inputBg: "#0e0817",
      borderDim: "#422b63",
      accent: "#5eea9f",
      accentRgb: "165, 94, 234",
      accent2: "#0aa8a0",
      accent2Rgb: "29, 209, 161",
      textMain: "#ebe3f5",
      textMuted: "#9482ab",
    },
    elves: {
      name: "🌿 Эльфийский Союз (Лес и луна)",
      bgRadial: "#13261b",
      bgDeep: "#07100b",
      panelBg: "#0f2016",
      cardBg: "#152d1f",
      cardBg2: "#0c1911",
      inputBg: "#09130d",
      borderDim: "#28523a",
      accent: "#2ecc71",
      accentRgb: "46, 204, 113",
      accent2: "#f7d794",
      accent2Rgb: "247, 215, 148",
      textMain: "#e3f2e8",
      textMuted: "#7fa38c",
    },
    steel: {
      name: "⚔️ Холодная сталь (Нейтральная)",
      bgRadial: "#1d1f24",
      bgDeep: "#0b0c0f",
      panelBg: "#15171c",
      cardBg: "#1e2128",
      cardBg2: "#13151a",
      inputBg: "#0e1014",
      borderDim: "#383d4a",
      accent: "#a4b0be",
      accentRgb: "164, 176, 190",
      accent2: "#eccc68",
      accent2Rgb: "236, 204, 104",
      textMain: "#e4e7ec",
      textMuted: "#88909c",
    },
  };
function buildThemeCss(t) {
    return `
      :root {
        --d2-bg-radial: ${t.bgRadial}; --d2-bg-deep: ${t.bgDeep};
        --d2-panel-bg: ${t.panelBg}; --d2-card-bg: ${t.cardBg};
        --d2-card-bg2: ${t.cardBg2}; --d2-input-bg: ${t.inputBg};
        --d2-border-dim: ${t.borderDim}; --d2-accent: ${t.accent};
        --d2-accent-rgb: ${t.accentRgb}; --d2-accent2: ${t.accent2};
        --d2-accent2-rgb: ${t.accent2Rgb}; --d2-text-main: ${t.textMain};
        --d2-text-muted: ${t.textMuted};
      }
      body {
        background-color: var(--d2-bg-deep) !important;
        color: var(--d2-text-main) !important;
        background-image: radial-gradient(circle at center, var(--d2-bg-radial) 0%, var(--d2-bg-deep) 100%) !important;
      }
      .carousel-container { position: relative !important; z-index: 2 !important; }
      .card.active { filter: grayscale(0%) brightness(1) drop-shadow(0 0 25px rgba(var(--d2-accent-rgb), 0.55)) !important; }
      .card.active .name, .create-plus, .create-label, #det-name, .details-right h1, .dyn-bonus, .u-edit-num, .busy-header { color: var(--d2-accent) !important; }
      .card.create-card { background: rgba(var(--d2-accent-rgb), 0.05) !important; border-color: var(--d2-border-dim) !important; }
      .card.create-card:hover { border-color: var(--d2-accent) !important; background: rgba(var(--d2-accent-rgb), 0.12) !important; }
      .menu-open-btn { background: rgba(12, 12, 16, 0.9) !important; color: var(--d2-accent) !important; border-color: var(--d2-accent) !important; }
      .menu-open-btn:hover { background: rgba(var(--d2-accent-rgb), 0.18) !important; box-shadow: 0 0 16px rgba(var(--d2-accent-rgb), 0.4) !important; }
      .side-drawer { background: linear-gradient(180deg, var(--d2-panel-bg) 0%, var(--d2-bg-deep) 100%) !important; border-right-color: var(--d2-accent) !important; }
      .drawer-section, .drawer-cap-slot { border-color: var(--d2-border-dim) !important; }
      .drawer-btn, .filter-btn, .filter-control, .btn-back, .port-tile { background-color: var(--d2-card-bg) !important; border-color: var(--d2-border-dim) !important; color: var(--d2-text-main) !important; }
      .drawer-btn:hover, .filter-btn:hover, .btn-back:hover, .port-tile:hover, .port-tile.create-port-tile { border-color: var(--d2-accent) !important; color: var(--d2-accent) !important; }
      .drawer-btn.active, .filter-btn.active { border-color: var(--d2-accent) !important; color: var(--d2-accent) !important; background: rgba(var(--d2-accent-rgb), 0.16) !important; }
      .drawer-cap-btn { border-color: var(--d2-accent) !important; background: rgba(var(--d2-accent-rgb), 0.1) !important; }
      .bottom-adv-drawer, .quick-search-overlay { background: var(--d2-panel-bg) !important; border-color: var(--d2-accent) !important; color: var(--d2-accent) !important; }
      .details-content, .save-choice-box, .port-picker-box, .busy-box, #capital-modal-box, #portrait-studio-modal > div { background: linear-gradient(145deg, var(--d2-card-bg), var(--d2-card-bg2)) !important; border-color: var(--d2-accent) !important; box-shadow: 0 0 45px rgba(var(--d2-accent-rgb), 0.22) !important; }
      .u-edit-input, .u-edit-textarea, .busy-console { background: var(--d2-input-bg) !important; border-color: var(--d2-border-dim) !important; color: var(--d2-text-main) !important; }
      .u-edit-input:focus, .u-edit-textarea:focus { border-color: var(--d2-accent) !important; }
      .busy-spinner { border-color: rgba(var(--d2-accent-rgb), 0.25) !important; border-top-color: var(--d2-accent) !important; }
      .port-studio-tooltip { color: var(--d2-accent) !important; border-color: var(--d2-accent) !important; }
      img.portrait.editable-port:hover { filter: drop-shadow(0 0 6px var(--d2-accent)) drop-shadow(0 0 14px rgba(var(--d2-accent-rgb), 0.75)) !important; }
      .anim-studio-tooltip { color: var(--d2-accent2) !important; border-color: var(--d2-accent2) !important; }
      .details-left img.anim.editable-anim:hover { filter: drop-shadow(0 0 6px var(--d2-accent2)) drop-shadow(0 0 14px rgba(var(--d2-accent2-rgb), 0.75)) !important; }
      #battle-studio-modal, #battle-studio-modal .bs-main { background: var(--d2-bg-deep) !important; color: var(--d2-text-main) !important; }
      #battle-studio-modal .bs-sidebar, #battle-studio-modal .bs-right-panel { background: var(--d2-panel-bg) !important; }
      #battle-studio-modal .bs-card { background: var(--d2-card-bg) !important; border-color: var(--d2-border-dim) !important; }
      #battle-studio-modal .bs-stage-wrap { border-color: var(--d2-accent) !important; }
      #battle-studio-modal h2 { color: var(--d2-accent2) !important; }
      #battle-studio-modal .bs-resizer:hover, #battle-studio-modal .bs-resizer.active { background: var(--d2-accent2) !important; }
      #battle-studio-modal button.bs-primary { background: linear-gradient(135deg, var(--d2-accent), rgba(var(--d2-accent-rgb), 0.78)) !important; color: #111 !important; }
    `;
  }
  function applyTheme(themeKey, persistToServer = false) {
    const key = THEMES[themeKey] ? themeKey : "empire";
    const theme = THEMES[key];
    let styleEl = document.getElementById("d2uf-theme-style");
    if (!styleEl) {
      styleEl = document.createElement("style");
      styleEl.id = "d2uf-theme-style";
      document.head.appendChild(styleEl);
    }
    styleEl.textContent = buildThemeCss(theme);
    document.documentElement.dataset.d2Theme = key;

    const sel = document.getElementById("d2uf-theme-select");
    if (sel && sel.value !== key) sel.value = key;

    try {
      localStorage.setItem(STORAGE_KEY, key);
    } catch (e) {}

    if (persistToServer) {
      fetch("/api/ui_theme", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ theme: key, snow: isSnowEnabled() }),
      }).catch(() => {});
    }
  }

  function injectThemeSelectorIntoDrawer() {
    const drawer = document.getElementById("side-drawer");
    if (!drawer || document.getElementById("d2uf-theme-box")) return;

    const savedKey = (() => {
      try {
        return localStorage.getItem(STORAGE_KEY) || "empire";
      } catch (e) {
        return "empire";
      }
    })();

    const box = document.createElement("div");
    box.id = "d2uf-theme-box";
    box.className = "drawer-section";
    box.innerHTML = `
      <div style="display:flex; flex-direction:column; gap:6px; width:100%; background:var(--d2-card-bg); border:1px solid var(--d2-border-dim); border-radius:7px; padding:7px 8px; box-sizing:border-box;">
        <span style="font-size:0.8em; color:var(--d2-text-muted); font-weight:600;">🎨 Тема оформления</span>
        <select id="d2uf-theme-select" class="drawer-btn" style="width:100%; cursor:pointer; padding:0 8px;" title="Выбрать цветовую тему интерфейса">
          ${Object.entries(THEMES)
            .map(([k, v]) => `<option value="${k}" ${k === savedKey ? "selected" : ""}>${v.name}</option>`)
            .join("")}
        </select>
        <label style="display:flex; align-items:center; justify-content:space-between; font-size:0.82em; color:var(--d2-text-main); cursor:pointer; user-select:none; padding:2px 2px 0; border-top:1px solid var(--d2-border-dim);" title="Включить или выключить падающий снег на фоне главного экрана">
          <span>❄️ Снег на фоне</span>
          <input type="checkbox" id="d2uf-snow-toggle" ${isSnowEnabled() ? "checked" : ""} style="accent-color:var(--d2-accent); width:15px; height:15px; cursor:pointer; margin:0;">
        </label>
      </div>
    `;

    const capSlot = drawer.querySelector(".drawer-cap-slot");
    if (capSlot) {
      drawer.insertBefore(box, capSlot);
    } else {
      drawer.appendChild(box);
    }

    const sel = document.getElementById("d2uf-theme-select");
    if (sel) {
      sel.addEventListener("change", (e) => applyTheme(e.target.value, true));
    }
    const snowChk = document.getElementById("d2uf-snow-toggle");
    if (snowChk) {
      snowChk.addEventListener("change", (e) => setSnowEnabled(e.target.checked));
    }
  }

  let snowRafId = 0;
  let snowFlakes = [];

  function isSnowEnabled() {
    try {
      return localStorage.getItem(SNOW_STORAGE_KEY) !== "0";
    } catch (e) {
      return true;
    }
  }

  function stopSnow() {
    if (snowRafId) {
      cancelAnimationFrame(snowRafId);
      snowRafId = 0;
    }
    const oldCanvas = document.getElementById("d2uf-snow-canvas");
    if (oldCanvas) oldCanvas.remove();
  }

  function startSnow() {
    stopSnow();
    const canvas = document.createElement("canvas");
    canvas.id = "d2uf-snow-canvas";
    canvas.style.cssText = "position:fixed; inset:0; width:100vw; height:100vh; pointer-events:none; z-index:0;";
    document.body.prepend(canvas);

    const ctx = canvas.getContext("2d");
    const resize = () => {
      canvas.width = window.innerWidth;
      canvas.height = window.innerHeight;
    };
    resize();
    window.addEventListener("resize", resize);

    snowFlakes = Array.from({ length: 75 }, () => ({
      x: Math.random() * canvas.width,
      y: Math.random() * canvas.height,
      r: 1.2 + Math.random() * 2.4,
      vy: 0.45 + Math.random() * 1.15,
      vx: (Math.random() - 0.5) * 0.45,
      alpha: 0.14 + Math.random() * 0.24,
      phase: Math.random() * Math.PI * 2,
    }));

    const tick = () => {
      if (!document.getElementById("d2uf-snow-canvas")) return;
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      for (const f of snowFlakes) {
        f.phase += 0.015;
        f.x += f.vx + Math.sin(f.phase) * 0.35;
        f.y += f.vy;
        if (f.y > canvas.height + 6) { f.y = -6; f.x = Math.random() * canvas.width; }
        if (f.x > canvas.width + 6) f.x = -6;
        if (f.x < -6) f.x = canvas.width + 6;
        ctx.fillStyle = `rgba(255, 255, 255, ${f.alpha})`;
        ctx.beginPath();
        ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2);
        ctx.fill();
      }
      snowRafId = requestAnimationFrame(tick);
    };
    snowRafId = requestAnimationFrame(tick);
  }

  function setSnowEnabled(enabled, persistToServer = true) {
    const flag = Boolean(enabled);
    try {
      localStorage.setItem(SNOW_STORAGE_KEY, flag ? "1" : "0");
    } catch (e) {}
    const chk = document.getElementById("d2uf-snow-toggle");
    if (chk && chk.checked !== flag) chk.checked = flag;
    if (flag) startSnow();
    else stopSnow();
    if (persistToServer) {
      const curTheme = document.documentElement.dataset.d2Theme || "empire";
      fetch("/api/ui_theme", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ theme: curTheme, snow: flag }),
      }).catch(() => {});
    }
  }

  window.setD2UnitForgeTheme = (k) => applyTheme(k, true);
  window.setD2UnitForgeSnow = (v) => setSnowEnabled(v);

  const initialTheme = (() => {
    try {
      return localStorage.getItem(STORAGE_KEY) || "empire";
    } catch (e) {
      return "empire";
    }
  })();

  applyTheme(initialTheme, false);

  async function syncPalettesFromEventsFf() {
    let targetKey = document.documentElement.dataset.d2Theme || initialTheme;
    try {
      const savedResp = await fetch("/api/ui_theme?t=" + Date.now());
      if (savedResp.ok) {
        const savedData = await savedResp.json();
        if (savedData && savedData.theme && THEMES[savedData.theme]) {
          targetKey = savedData.theme;
        }
        if (savedData && typeof savedData.snow === "boolean") {
          setSnowEnabled(savedData.snow, false);
        }
      }
    } catch (e) {}

    try {
      const resp = await fetch("/api/race_palettes?t=" + Date.now());
      if (resp.ok) {
        const fetched = await resp.json();
        if (fetched && typeof fetched === "object") {
          Object.keys(fetched).forEach((k) => {
            if (THEMES[k]) {
              THEMES[k] = { ...THEMES[k], ...fetched[k] };
            }
          });
          const sel = document.getElementById("d2uf-theme-select");
          if (sel) {
            Array.from(sel.options).forEach((opt) => {
              if (THEMES[opt.value]) opt.textContent = THEMES[opt.value].name;
            });
          }
        }
      }
    } catch (e) {}

    applyTheme(targetKey, false);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => {
      injectThemeSelectorIntoDrawer();
      syncPalettesFromEventsFf();
      if (isSnowEnabled()) startSnow();
    });
  } else {
    injectThemeSelectorIntoDrawer();
    syncPalettesFromEventsFf();
    if (isSnowEnabled()) startSnow();
  }
})();
