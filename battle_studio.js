(function () {
  let bsInitialized = false;
  let bs3DInitialized = false;

  function bsAlert(msg, title = "Battle Studio") {
    if (typeof window.uiAlert === "function") return window.uiAlert(msg, title);
    alert(msg);
    return Promise.resolve(true);
  }

  function bsConfirm(msg, title = "Battle Studio", isDanger = true) {
    if (typeof window.uiConfirm === "function") return window.uiConfirm(msg, title, isDanger);
    return Promise.resolve(confirm(msg));
  }

  function bsPrompt(msg, defVal = "", title = "Battle Studio", opts = {}) {
    if (typeof window.uiPrompt === "function") return window.uiPrompt(msg, defVal, title, opts);
    return Promise.resolve(prompt(msg, defVal));
  }

  function injectBattleStudioModal() {
    if (document.getElementById("battle-studio-modal")) return;

    const styleEl = document.createElement("style");
    styleEl.textContent = `
      #battle-studio-modal {
        position: fixed; inset: 0; background: #0e0e13; color: #e8e6e3;
        font-family: 'Segoe UI', sans-serif; display: none; height: 100vh; width: 100vw;
        overflow: hidden; z-index: 400;
      }
      #battle-studio-modal.open { display: flex; }
      #battle-studio-modal * { box-sizing: border-box; }
      #battle-studio-modal .bs-sidebar {
        width: 365px; min-width: 240px; max-width: 560px; flex-shrink: 0;
        background: #16161e; padding: 12px; overflow-y: auto; overflow-x: hidden;
        display: flex; flex-direction: column; gap: 10px;
      }
      #battle-studio-modal .bs-sidebar .bs-row {
        min-width: 0;
      }
      #battle-studio-modal .bs-sidebar .bs-row > label {
        min-width: 0 !important; flex-shrink: 1;
        overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
      }
      #battle-studio-modal .bs-sidebar input[type="file"] {
        flex: 1 1 90px !important; width: auto !important; min-width: 0 !important; max-width: 165px;
        font-size: 11px; padding: 3px 4px;
      }
      #battle-studio-modal .bs-sidebar input[type="range"] {
        min-width: 0; width: 100%;
      }
      #battle-studio-modal .bs-sidebar button {
        flex-shrink: 0;
      }
      #battle-studio-modal .bs-resizer {
        width: 5px; flex-shrink: 0; background: #262634; cursor: ew-resize;
        transition: background 0.15s; z-index: 20; position: relative;
      }
      #battle-studio-modal .bs-resizer:hover,
      #battle-studio-modal .bs-resizer.active {
        background: #00ffcc;
      }
      #battle-studio-modal .bs-main {
        flex: 1; min-width: 220px; display: flex; flex-direction: column; align-items: center;
        justify-content: center; background: #09090c; position: relative; gap: 8px; overflow: hidden; padding: 8px;
      }
      #battle-studio-modal .bs-stage-sizer {
        position: relative; width: 800px; height: 600px; flex-shrink: 0;
        display: flex; align-items: center; justify-content: center;
      }
      #battle-studio-modal .bs-stage-wrap {
        transform-origin: top left;
      }
      #battle-studio-modal .bs-right-panel {
        width: 430px; min-width: 260px; max-width: 600px; flex-shrink: 0;
        background: #14141c; padding: 10px; gap: 8px; overflow-y: auto;
        display: flex !important; flex-direction: column !important;
        justify-content: flex-start !important; align-items: stretch !important;
      }
      #battle-studio-modal .bs-right-panel {
        overflow-x: hidden;
      }
      #battle-studio-modal .bs-right-panel > .bs-card {
        flex: 0 0 auto !important; min-width: 0;
      }
      #battle-studio-modal h2 { margin: 0; font-size: 16px; color: #00ffcc; }
      #battle-studio-modal .bs-card {
        background: #1e1e29; border: 1px solid #323244; border-radius: 8px;
        padding: 9px 11px; display: flex; flex-direction: column; gap: 7px;
      }
      #battle-studio-modal .bs-row {
        display: flex; align-items: center; justify-content: space-between; gap: 6px; font-size: 12px;
      }
      #battle-studio-modal label { color: #b8b8c8; font-size: 12px; }
      #battle-studio-modal select,
      #battle-studio-modal input[type="number"],
      #battle-studio-modal input[type="text"],
      #battle-studio-modal button {
        background: #262635; color: #fff; border: 1px solid #3f3f55;
        border-radius: 5px; padding: 5px 8px; font-size: 12px;
      }
      #battle-studio-modal input[type="range"] { flex: 1; }
      #battle-studio-modal button { cursor: pointer; font-weight: 600; transition: 0.15s; }
      #battle-studio-modal button:hover { background: #343449; border-color: #f1c40f; }
      #battle-studio-modal button.bs-eye-active {
        border-color: #f1c40f !important;
        background: rgba(241, 196, 15, 0.24) !important;
        box-shadow: 0 0 8px rgba(241, 196, 15, 0.45);
      }
      #battle-studio-modal button.bs-eye-active-iso {
        border-color: #48c9b0 !important;
        background: rgba(72, 201, 176, 0.24) !important;
        box-shadow: 0 0 8px rgba(72, 201, 176, 0.45);
      }
      #battle-studio-modal button.bs-primary {
        background: linear-gradient(135deg, #d4ac0d, #f39c12); color: #111; border: none;
      }
      #battle-studio-modal .bs-stage-wrap {
        position: relative; width: 800px; height: 600px; overflow: hidden;
        border: 2px solid #f1c40f; box-shadow: 0 0 30px rgba(0,0,0,0.8);
        background-image:
          linear-gradient(45deg, #1b1b22 25%, transparent 25%),
          linear-gradient(-45deg, #1b1b22 25%, transparent 25%),
          linear-gradient(45deg, transparent 75%, #1b1b22 75%),
          linear-gradient(-45deg, transparent 75%, #1b1b22 75%);
        background-size: 20px 20px;
        background-position: 0 0, 0 10px, 10px -10px, -10px 0;
        cursor: grab; user-select: none;
      }
      #battle-studio-modal .bs-stage-wrap img:not(#bsCellMarkerGif) {
        position: absolute; left: 0; top: 0; width: 800px; height: 600px; pointer-events: none;
      }
      #bsCellMarkerGif {
        position: absolute; pointer-events: none; image-rendering: pixelated;
      }
      #bsCrosshair {
        position: absolute; width: 16px; height: 16px; margin-left: -8px; margin-top: -8px;
        border: 2px solid #00ffcc; border-radius: 50%; pointer-events: none; box-shadow: 0 0 6px #00ffcc;
      }
      #bsRawPreview {
        max-width: 100%; max-height: 110px; object-fit: contain;
        border: 1px solid #444; cursor: crosshair; background: #111; display: none;
      }
      #bsStatusTxt {
        font-size: 12px; color: #f1c40f; line-height: 1.35;
        flex-shrink: 0; height: auto; min-height: 20px;
        word-break: break-word; padding: 2px 0;
      }
      #battle-studio-modal .bs-folder-wrap {
        display: flex; flex-direction: column;
      }
      #battle-studio-modal .bs-folder-tabs {
        display: flex; align-items: flex-end; gap: 6px; padding: 0;
        position: relative; z-index: 2;
      }
      #battle-studio-modal .bs-folder-tab {
        flex: 1; padding: 6px 8px;
        background: #171720; color: #9a9ab0;
        border: 1px solid #323244; border-bottom: none;
        border-radius: 8px 8px 0 0;
        font-size: 12px; font-weight: 600;
        transition: all 0.15s ease;
      }
      #battle-studio-modal .bs-folder-tab:hover {
        background: #232330; color: #fff;
      }
      #battle-studio-modal .bs-folder-tab.active-2d {
        background: #1e1e29; color: #f39c12;
        border-color: #e67e22;
        padding-top: 9px; padding-bottom: 8px;
        margin-bottom: -1px; z-index: 3;
      }
      #battle-studio-modal .bs-folder-tab.active-3d {
        background: #1e1e29; color: #00ffcc;
        border-color: #00ffcc;
        padding-top: 9px; padding-bottom: 8px;
        margin-bottom: -1px; z-index: 3;
      }
      #battle-studio-modal .bs-folder-body {
        border-radius: 0 0 8px 8px !important;
        position: relative; z-index: 1;
      }
      #battle-studio-modal .bs-folder-body.tab-left-active {
        border-top-right-radius: 8px !important;
      }
      #battle-studio-modal .bs-folder-body.tab-right-active {
        border-top-left-radius: 8px !important;
      }
      #battle-studio-modal .bs-floating-panel {
        position: fixed !important;
        width: 360px;
        min-width: 250px;
        max-width: 92vw;
        min-height: 150px;
        max-height: 92vh;
        overflow: hidden !important;
        display: flex;
        flex-direction: column;
        z-index: 460;
        border-radius: 8px !important;
        box-shadow: 0 12px 36px rgba(0, 0, 0, 0.85);
      }
      #battle-studio-modal .bs-floating-panel .bs-dock-handle {
        display: none;
      }
      #battle-studio-modal .bs-float-body {
        flex: 1;
        min-height: 0;
        overflow-y: auto;
        overflow-x: hidden;
        display: flex;
        flex-direction: column;
        gap: 8px;
        padding-bottom: 10px;
      }
      #battle-studio-modal .bs-float-resizer {
        position: absolute;
        right: 2px;
        bottom: 2px;
        width: 16px;
        height: 16px;
        cursor: nwse-resize;
        z-index: 30;
        background: linear-gradient(135deg, transparent 50%, rgba(0, 255, 204, 0.65) 50%);
        border-bottom-right-radius: 6px;
      }
      #battle-studio-modal .bs-float-resizer:hover {
        background: linear-gradient(135deg, transparent 42%, #00ffcc 42%);
      }
      #battle-studio-modal .bs-float-header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 6px;
        background: #14141d;
        border-bottom: 1px solid #323244;
        margin: -9px -11px 4px -11px;
        padding: 6px 10px;
        border-radius: 8px 8px 0 0;
        cursor: move;
        user-select: none;
        position: sticky;
        top: -9px;
        z-index: 15;
      }
      #battle-studio-modal .bs-dock-handle {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 6px;
        padding: 3px 6px;
        margin: -4px -5px 2px -5px;
        border-radius: 5px;
        background: rgba(255, 255, 255, 0.03);
        border-bottom: 1px solid rgba(255, 255, 255, 0.06);
        cursor: grab;
        user-select: none;
        font-size: 11px;
        font-weight: 700;
      }
      #battle-studio-modal .bs-dock-handle:hover {
        background: rgba(0, 255, 204, 0.09);
      }
      #battle-studio-modal .bs-dock-drop-col {
        outline: 2px dashed #00ffcc !important;
        outline-offset: -4px;
        background: rgba(0, 255, 204, 0.05) !important;
      }
      #battle-studio-modal .bs-dock-drop-tab {
        outline: 2px solid #f39c12 !important;
        box-shadow: 0 0 14px rgba(243, 156, 18, 0.45) !important;
      }
      #battle-studio-modal .bs-dyn-tab-wrap {
        display: flex;
        flex-direction: column;
      }
      #battle-studio-modal .bs-dyn-tabs-bar {
        display: flex;
        align-items: flex-end;
        gap: 4px;
        position: relative;
        z-index: 2;
      }
      #battle-studio-modal .bs-dyn-tab-btn {
        flex: 1;
        min-width: 0;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
        padding: 5px 6px;
        background: #171720;
        color: #9a9ab0;
        border: 1px solid #323244;
        border-bottom: none;
        border-radius: 8px 8px 0 0;
        font-size: 11px;
        font-weight: 600;
        cursor: grab;
        user-select: none;
      }
      #battle-studio-modal .bs-dyn-tab-btn.active {
        background: #1e1e29;
        color: #00ffcc;
        border-color: #00ffcc;
        padding-top: 8px;
        padding-bottom: 7px;
        margin-bottom: -1px;
        z-index: 3;
      }
      #battle-studio-modal .bs-dyn-tab-body {
        border-radius: 0 0 8px 8px !important;
        position: relative;
        z-index: 1;
      }
      #battle-studio-modal .bs-slot-dropzone {
        transition: border-color 0.15s, background-color 0.15s, box-shadow 0.15s;
      }
      #battle-studio-modal .bs-slot-dropzone.bs-drag-valid {
        border-color: #00ffcc !important;
        background: rgba(0, 255, 204, 0.14) !important;
        box-shadow: 0 0 10px rgba(0, 255, 204, 0.35);
      }
      #battle-studio-modal .bs-slot-dropzone.bs-drag-invalid {
        border-color: #e74c3c !important;
        background: rgba(231, 76, 60, 0.18) !important;
        box-shadow: 0 0 10px rgba(231, 76, 60, 0.35);
      }
      #battle-studio-modal .bs-knob-card {
        display: flex;
        align-items: center;
        gap: 12px;
        background: #141a1c;
        border: 1px solid #2b4741;
        border-radius: 7px;
        padding: 6px 10px;
      }
      #battle-studio-modal .bs-iso-knob {
        position: relative;
        width: 78px;
        height: 78px;
        flex-shrink: 0;
        cursor: grab;
        user-select: none;
      }
      #battle-studio-modal .bs-iso-knob:active {
        cursor: grabbing;
      }
      #battle-studio-modal .bs-iso-knob svg {
        width: 100%;
        height: 100%;
        display: block;
        overflow: visible;
      }
    `;
    document.head.appendChild(styleEl);

    const modal = document.createElement("div");
    modal.id = "battle-studio-modal";
    modal.innerHTML = `
      <div class="bs-sidebar">
        <div style="position:sticky; top:-12px; z-index:40; background:#16161e; margin:-12px -12px 0 -12px; padding:12px 12px 8px 12px; border-bottom:1px solid #2c2c3a; display:flex; flex-direction:column; gap:8px;">
          <div class="bs-row" style="border-bottom:1px solid #2c2c3a; padding-bottom:8px;">
            <h2 style="min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">⚔️ Battle Studio</h2>
            <div style="display:flex; gap:4px; flex-shrink:0;">
              <button type="button" onclick="bsResetDockLayout()" style="padding:4px 7px; font-size:11px; border-color:#48c9b0; color:#a3e4d7;" title="Вернуть все блоки на стандартные места">↺ Сброс</button>
              <button type="button" onclick="closeBattleStudio()" style="border-color:#e74c3c; color:#ff7675; background:rgba(231,76,60,0.14);">✕ Закрыть</button>
            </div>
          </div>
          <div id="bsStatusTxt">Укажите ID юнита и выберите 3D (.fbx), 2D (.gif/.mp4), эффекты или звуки</div>
        </div>
        <div id="bsCardUnit" class="bs-card" style="border-color: #f1c40f;">
          <label style="color:#f1c40f; font-weight:bold;">🎯 1. Целевой юнит (BatUnits.ff):</label>
          <div style="display:flex; flex-direction:column; gap:4px; width:100%;">
            <input type="text" id="bsTargetUidSearch" placeholder="🔍 Поиск по имени или ID..." style="width:100%; font-size:11px; padding:4px 7px; background:#0d0d12; border-color:#555;" oninput="bsFilterUnitSelect('bsTargetUid', this.value)">
            <select id="bsTargetUid" style="width:100%; font-weight:bold; color:#f1c40f;" onchange="bsLoadTargetUnitPreview(); bsSyncUnitFlyShadowPreset(); if (typeof bsLoadUnitSounds === 'function') bsLoadUnitSounds();">
              <option value="G000UU9001">G000UU9001</option>
            </select>
          </div>
        </div>

        <input type="hidden" id="bsCellSize" value="1">
        <input type="hidden" id="bsFootX" value="405">
        <input type="hidden" id="bsFootY" value="510">

        <div class="bs-folder-wrap">
          <div class="bs-folder-tabs">
            <button type="button" id="bsTabBtn2D" class="bs-folder-tab active-2d" onclick="bsSwitchWorkTab('2d')">🎞️ 2D графика (.gif)</button>
            <button type="button" id="bsTabBtn3D" class="bs-folder-tab" onclick="bsSwitchWorkTab('3d')">🗺️ 3D графика (.fbx)</button>
          </div>

          <div id="bsPanel2D" class="bs-card bs-folder-body tab-left-active" style="border-color: #e67e22;">
          <label style="color:#f39c12; font-weight:bold;">🎞️ Боевые анимации 2D (.gif 800×600, 6 слотов)</label>
          <div class="bs-row">
            <button type="button" id="bsBtn2DSideA00" onclick="bsSet2DSide('A00')" style="flex:1; border-color:#f39c12; color:#f39c12;">⚔️ Сторона A00</button>
            <button type="button" id="bsBtn2DSideD00" onclick="bsSet2DSide('D00')" style="flex:1;">🛡️ Сторона D00</button>
          </div>
          <div id="bsBat2DSlotsBox" style="display:flex; flex-direction:column; gap:5px;"></div>
          <div class="bs-row" style="background:#162421; border:1px solid #2b4741; border-radius:5px; padding:4px 6px; flex-wrap:wrap;">
            <label style="font-size:11px; color:#a3e4d7;">🌑 Тень:</label>
            <button type="button" id="bsBtnBatShadAuto" onclick="bsSetBatCustomShadowMode(false)" style="padding:2px 6px; font-size:11px; border-color:#48c9b0; color:#48c9b0;" title="Автоматический расчёт тени из силуэта">Авто</button>
            <button type="button" id="bsBtnBatShadCustom" onclick="bsSetBatCustomShadowMode(true)" style="padding:2px 6px; font-size:11px;" title="Отключить авторендер и загрузить свои тени (.gif/.png)">Свои</button>
            <label style="font-size:11px; color:#a3e4d7;">dX:</label>
            <input type="number" id="bsBatShadowOffX" value="0" style="width:48px; padding:2px 3px; font-size:11px;" oninput="bsOnBatShadowOffsetChange()">
            <label style="font-size:11px; color:#a3e4d7;">dY:</label>
            <input type="number" id="bsBatShadowOffY" value="0" style="width:48px; padding:2px 3px; font-size:11px;" oninput="bsOnBatShadowOffsetChange()">
            <button type="button" style="padding:2px 6px; font-size:11px;" onclick="document.getElementById('bsBatShadowOffX').value=0; document.getElementById('bsBatShadowOffY').value=0; bsOnBatShadowOffsetChange();" title="Сбросить сдвиг тени">🎯</button>
          </div>
          <div id="bsSlots2DStatus" style="font-size:11px; color:#aaa;">Загружено боевых .gif (0/6): нет</div>
          <button type="button" class="bs-primary" onclick="bsApplyToGameUnit(this)">🚀 Вшить боевой 2D-набор (A00 + D00)</button>

          <hr style="border:none; border-top:1px solid #4a3520; margin:4px 0;">
          <label style="color:#48c9b0; font-weight:bold;">🗺️ Глобальная карта 2D (IsoUnit.ff, 16 слотов .gif)</label>
          <div class="bs-row">
            <button type="button" id="bsBtnIso2DTabSTOP" onclick="bsSetIso2DTab('STOP')" style="flex:1; border-color:#48c9b0; color:#48c9b0; background:rgba(72,201,176,0.14);">🧍 Покой (0..7)</button>
            <button type="button" id="bsBtnIso2DTabMOVE" onclick="bsSetIso2DTab('MOVE')" style="flex:1;">🏃 Движение (0..7)</button>
          </div>
          <div class="bs-knob-card">
            <div id="bsIsoKnob2D" class="bs-iso-knob" title="Крутите мышкой, колёсиком или кликните по риске направления (0..7)"></div>
            <div style="display:flex; flex-direction:column; gap:4px; min-width:0; flex:1;">
              <div style="font-size:11px; color:#a3e4d7; font-weight:700;">🧭 Направление ГК: <span id="bsIsoKnob2DLabel" style="color:#f39c12;">0: ↙ Левый низ</span></div>
              <button type="button" onclick="bsFillIsoStopFromMoveFirstFrame()" style="padding:4px 7px; font-size:11px; border-color:#48c9b0; color:#a3e4d7; background:#162421;" title="Взять 1-й кадр из каждого загруженного направления MOVE и заполнить STOP">📋 Покой из 1-го кадра MOVE</button>
            </div>
          </div>
          <div id="bsIso2DSlotsBox" style="display:flex; flex-direction:column; gap:5px;"></div>
          <div class="bs-row" style="background:#162421; border:1px solid #2b4741; border-radius:5px; padding:4px 6px; flex-wrap:wrap;">
            <label style="font-size:11px; color:#a3e4d7;">🌑 Тень ГК:</label>
            <button type="button" id="bsBtnIsoShadGround" onclick="bsSetIsoShadowMode('ground', 0)" style="padding:2px 6px; font-size:11px; border-color:#48c9b0; color:#48c9b0;">Вариант 1</button>
            <button type="button" id="bsBtnIsoShadFly" onclick="bsSetIsoShadowMode('fly', 0)" style="padding:2px 6px; font-size:11px;">Вариант 2</button>
            <button type="button" id="bsBtnIsoShadCustom" onclick="bsSetIsoShadowMode('custom', 0)" style="padding:2px 6px; font-size:11px;" title="Отключить авторендер и загрузить свои тени для ГК (.gif/.png)">Свои</button>
            <label style="font-size:11px; color:#a3e4d7;">dX:</label>
            <input type="number" id="bsIsoShadowOffX" value="0" style="width:44px; padding:2px 3px; font-size:11px;" title="Сдвиг тени ГК по X (px)" oninput="bsOnIsoShadowOffsetChange()">
            <label style="font-size:11px; color:#a3e4d7;">dY:</label>
            <input type="number" id="bsIsoShadowOffY" value="0" style="width:44px; padding:2px 3px; font-size:11px;" title="Сдвиг тени ГК по Y (px)" oninput="bsOnIsoShadowOffsetChange()">
          </div>
          <div id="bsIso2DStatus" style="font-size:11px; color:#aaa;">Загружено ГК .gif (0/16): Покой 0/8, Движение 0/8</div>
          <button type="button" class="bs-primary" onclick="bsApplyIso2DToGameUnit(this)">🗺️ Вшить 2D для ГК (Покой + Движение)</button>
        </div>

        <div id="bsPanel3D" class="bs-card bs-folder-body tab-right-active" style="border-color: #00ffcc; display:none;">
          <label style="color:#00ffcc; font-weight:bold;">📦 Боевая 3D-анимация (.fbx → BatUnits.ff)</label>
          <div class="bs-row">
            <label id="bsLbl3D_STIL" style="min-width:105px; font-size:11px; color:#b8b8c8;">🧍 Стойка (STIL):</label>
            <label id="bsBox3D_STIL" class="bs-slot-dropzone" style="flex:1; min-width:0; display:flex; align-items:center; gap:5px; background:#262635; border:1px solid #3f3f55; border-radius:4px; padding:3px 6px; cursor:pointer; font-size:11px; color:#999;" title="Не выбран (или перетащите 1 .fbx сюда)">
              <span style="background:#343449; color:#fff; padding:1px 5px; border-radius:3px; flex-shrink:0;">📁</span>
              <span id="bsName3D_STIL" style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">Не выбран</span>
              <input type="file" accept=".fbx" style="display:none;" onchange="bsLoadSlotFbx('STIL', this.files[0])">
            </label>
            <button type="button" id="bsEye3D_STIL" onclick="bsPreviewSlot('STIL')" title="Показать в 3D">👁️</button>
          </div>
          <div class="bs-row">
            <label id="bsLbl3D_ATKA" style="min-width:105px; font-size:11px; color:#b8b8c8;">⚔️ Атака (ATKA):</label>
            <label id="bsBox3D_ATKA" class="bs-slot-dropzone" style="flex:1; min-width:0; display:flex; align-items:center; gap:5px; background:#262635; border:1px solid #3f3f55; border-radius:4px; padding:3px 6px; cursor:pointer; font-size:11px; color:#999;" title="Не выбран (или перетащите 1 .fbx сюда)">
              <span style="background:#343449; color:#fff; padding:1px 5px; border-radius:3px; flex-shrink:0;">📁</span>
              <span id="bsName3D_ATKA" style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">Не выбран</span>
              <input type="file" accept=".fbx" style="display:none;" onchange="bsLoadSlotFbx('ATKA', this.files[0])">
            </label>
            <button type="button" id="bsEye3D_ATKA" onclick="bsPreviewSlot('ATKA')" title="Показать в 3D">👁️</button>
          </div>
          <div class="bs-row">
            <label id="bsLbl3D_HITA" style="min-width:105px; font-size:11px; color:#b8b8c8;">💥 Урон (HITA):</label>
            <label id="bsBox3D_HITA" class="bs-slot-dropzone" style="flex:1; min-width:0; display:flex; align-items:center; gap:5px; background:#262635; border:1px solid #3f3f55; border-radius:4px; padding:3px 6px; cursor:pointer; font-size:11px; color:#999;" title="Не выбран (или перетащите 1 .fbx сюда)">
              <span style="background:#343449; color:#fff; padding:1px 5px; border-radius:3px; flex-shrink:0;">📁</span>
              <span id="bsName3D_HITA" style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">Не выбран</span>
              <input type="file" accept=".fbx" style="display:none;" onchange="bsLoadSlotFbx('HITA', this.files[0])">
            </label>
            <button type="button" id="bsEye3D_HITA" onclick="bsPreviewSlot('HITA')" title="Показать в 3D">👁️</button>
          </div>
          <div class="bs-row">
            <button type="button" onclick="bsSetFbxPreset('A00')" style="flex:1;">⚔️ Вид A00</button>
            <button type="button" onclick="bsSetFbxPreset('D00')" style="flex:1;">🛡️ Вид D00 (Y - 180°)</button>
          </div>
          <div class="bs-row">
            <label style="font-size:11px;">Сдвиг боя dX:</label>
            <input type="number" id="bsModelOffX" value="0" style="width:54px; padding:2px 4px; font-size:11px;" oninput="bsRepositionOnly()" onchange="bsRepositionOnly()">
            <label style="font-size:11px;">dY:</label>
            <input type="number" id="bsModelOffY" value="0" style="width:54px; padding:2px 4px; font-size:11px;" oninput="bsRepositionOnly()" onchange="bsRepositionOnly()">
            <button type="button" style="padding:2px 6px; font-size:11px;" onclick="document.getElementById('bsModelOffX').value=0; document.getElementById('bsModelOffY').value=0; bsRepositionOnly();" title="Вернуть боевую модель в центр клетки">🎯</button>
          </div>
          <div class="bs-row">
            <label style="font-size:11px;">Масштаб боя: <span id="bsScaleVal">1.00</span>x</label>
            <input type="range" id="bsScaleRange" min="0.2" max="3.0" step="0.05" value="1.0" oninput="document.getElementById('bsScaleVal').textContent=Number(this.value).toFixed(2); if (typeof bsUpdateFbxTransform === 'function') bsUpdateFbxTransform();">
          </div>
          <div id="bs3DBatTimingBox" class="bs-card" style="padding:6px 8px; gap:5px; background:#141a1d; border-color:#264b46;">
            <div class="bs-row">
              <span style="font-size:11px; color:#00ffcc; font-weight:700;">⏱️ Тайминг боя: <span id="bs3DBatSlotTag">STIL</span></span>
              <label style="font-size:11px; display:flex; align-items:center; gap:4px; cursor:pointer;">
                <input type="checkbox" id="bs3DBatPingPong" onchange="bsSaveActive3DSlotTiming('battle')"> Пинг-понг
              </label>
            </div>
            <div class="bs-row">
              <label style="font-size:11px;">Растяжение: <span id="bs3DBatStretchVal">1.00</span>x → <b id="bs3DBatFramesOut" style="color:#f1c40f;">16</b> кадр.</label>
              <input type="range" id="bs3DBatStretch" min="0.10" max="6.0" step="0.05" value="1.0" oninput="bsSaveActive3DSlotTiming('battle')">
            </div>
            <div class="bs-row">
              <label style="font-size:11px;">Обрезка: <span id="bs3DBatTrimVal">0% – 100%</span></label>
              <input type="range" id="bs3DBatTrimStart" min="0" max="95" step="1" value="0" title="Начало отрезка (%)" oninput="bsSaveActive3DSlotTiming('battle')">
              <input type="range" id="bs3DBatTrimEnd" min="5" max="100" step="1" value="100" title="Конец отрезка (%)" oninput="bsSaveActive3DSlotTiming('battle')">
            </div>
            <input type="hidden" id="bsMaxFrames" min="4" max="48" value="16">
          </div>
          <div class="bs-row">
            <label>Угол A00 (Y): <span id="bsFbxRotVal">40</span>°</label>
            <input type="range" id="bsFbxRotY" min="-180" max="180" value="40" oninput="document.getElementById('bsFbxRotVal').textContent=this.value; bsUpdateFbxTransform();">
          </div>
          <div class="bs-row">
            <label>Свет: <span id="bsFbxLightVal">0.55</span></label>
            <input type="range" id="bsFbxLight" min="0.4" max="3.0" step="0.05" value="0.55" oninput="document.getElementById('bsFbxLightVal').textContent=this.value; bsUpdateFbxTransform();">
          </div>
          <button type="button" class="bs-primary" onclick="bsCaptureAndApplyAll3D()">🚀 Вшить боевой 3D-набор (A00 + D00)</button>
          <hr style="border:none; border-top:1px solid #2e4a44; margin:4px 0;">
          <label style="color:#48c9b0; font-weight:bold;">🗺️ Глобальная карта (IsoUnit.ff — 8 направлений 0..7)</label>
          <div class="bs-row">
            <label id="bsLbl3D_STOP" style="min-width:108px; font-size:11px; color:#b8b8c8;">🧍 Ожидание (STOP):</label>
            <label id="bsBox3D_STOP" class="bs-slot-dropzone" style="flex:1; min-width:0; display:flex; align-items:center; gap:5px; background:#262635; border:1px solid #3f3f55; border-radius:4px; padding:3px 6px; cursor:pointer; font-size:11px; color:#999;" title="Не выбран (или перетащите 1 .fbx сюда)">
              <span style="background:#343449; color:#fff; padding:1px 5px; border-radius:3px; flex-shrink:0;">📁</span>
              <span id="bsName3D_STOP" style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">Не выбран</span>
              <input type="file" accept=".fbx" style="display:none;" onchange="bsLoadIsoSlotFbx('STOP', this.files[0])">
            </label>
            <button type="button" id="bsEye3D_STOP" onclick="bsPreviewIsoSlot('STOP')" title="Показать STOP в 3D">👁️</button>
          </div>
          <div class="bs-row">
            <label id="bsLbl3D_MOVE" style="min-width:108px; font-size:11px; color:#b8b8c8;">🏃 Движение (MOVE):</label>
            <label id="bsBox3D_MOVE" class="bs-slot-dropzone" style="flex:1; min-width:0; display:flex; align-items:center; gap:5px; background:#262635; border:1px solid #3f3f55; border-radius:4px; padding:3px 6px; cursor:pointer; font-size:11px; color:#999;" title="Не выбран (или перетащите 1 .fbx сюда)">
              <span style="background:#343449; color:#fff; padding:1px 5px; border-radius:3px; flex-shrink:0;">📁</span>
              <span id="bsName3D_MOVE" style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">Не выбран</span>
              <input type="file" accept=".fbx" style="display:none;" onchange="bsLoadIsoSlotFbx('MOVE', this.files[0])">
            </label>
            <button type="button" id="bsEye3D_MOVE" onclick="bsPreviewIsoSlot('MOVE')" title="Показать MOVE в 3D">👁️</button>
          </div>
          <div class="bs-knob-card">
            <div id="bsIsoKnob3D" class="bs-iso-knob" title="Крутите мышкой, колёсиком или кликните по риске направления (0..7)"></div>
            <div style="display:flex; flex-direction:column; gap:3px; min-width:0; flex:1;">
              <div style="font-size:11px; color:#a3e4d7; font-weight:700;">🧭 Поворот на карте (0..7):</div>
              <div id="bsIsoKnob3DLabel" style="font-size:12px; color:#00ffcc; font-weight:700;">0: ↙ Левый низ (-45°)</div>
              <div style="font-size:10px; color:#7f9c96;">Клик по риске, перетаскивание или колесо мыши</div>
            </div>
            <input type="hidden" id="bsIsoDirSelect" value="0">
          </div>
          <div class="bs-row">
            <label style="font-size:11px;">Сдвиг ГК dX:</label>
            <input type="number" id="bsIsoModelOffX" value="0" style="width:54px; padding:2px 4px; font-size:11px;" oninput="bsRepositionOnly()" onchange="bsRepositionOnly()">
            <label style="font-size:11px;">dY:</label>
            <input type="number" id="bsIsoModelOffY" value="0" style="width:54px; padding:2px 4px; font-size:11px;" oninput="bsRepositionOnly()" onchange="bsRepositionOnly()">
            <button type="button" style="padding:2px 6px; font-size:11px;" onclick="document.getElementById('bsIsoModelOffX').value=0; document.getElementById('bsIsoModelOffY').value=0; bsRepositionOnly();" title="Вернуть модель ГК в центр клетки">🎯</button>
          </div>
          <div class="bs-row">
            <label>Изометрия X (карта): <span id="bsFbxTiltVal">35</span>°</label>
            <input type="range" id="bsFbxTiltX" min="0" max="60" value="35" oninput="document.getElementById('bsFbxTiltVal').textContent=this.value; if (window.bsHasActiveIso && window.bsHasActiveIso()) bsPreviewIsoSlot();">
          </div>
          <div class="bs-row">
            <label>Масштаб на карте: <span id="bsIsoScaleVal">0.42</span>x</label>
            <input type="range" id="bsIsoScale" min="0.15" max="1.20" step="0.02" value="0.42" oninput="document.getElementById('bsIsoScaleVal').textContent=Number(this.value).toFixed(2); if (window.bsHasActiveIso && window.bsHasActiveIso()) bsPreviewIsoSlot();">
          </div>
          <div id="bs3DIsoTimingBox" class="bs-card" style="padding:6px 8px; gap:5px; background:#141a1d; border-color:#264b46;">
            <div class="bs-row">
              <span style="font-size:11px; color:#48c9b0; font-weight:700;">⏱️ Тайминг ГК: <span id="bs3DIsoSlotTag">STOP</span></span>
              <label style="font-size:11px; display:flex; align-items:center; gap:4px; cursor:pointer;">
                <input type="checkbox" id="bs3DIsoPingPong" onchange="bsSaveActive3DSlotTiming('iso')"> Пинг-понг
              </label>
            </div>
            <div class="bs-row">
              <label style="font-size:11px;">Растяжение: <span id="bs3DIsoStretchVal">1.00</span>x → <b id="bs3DIsoFramesOut" style="color:#f1c40f;">10</b> кадр.</label>
              <input type="range" id="bs3DIsoStretch" min="0.10" max="6.0" step="0.05" value="1.0" oninput="bsSaveActive3DSlotTiming('iso')">
            </div>
            <div class="bs-row">
              <label style="font-size:11px;">Обрезка: <span id="bs3DIsoTrimVal">0% – 100%</span></label>
              <input type="range" id="bs3DIsoTrimStart" min="0" max="95" step="1" value="0" title="Начало отрезка (%)" oninput="bsSaveActive3DSlotTiming('iso')">
              <input type="range" id="bs3DIsoTrimEnd" min="5" max="100" step="1" value="100" title="Конец отрезка (%)" oninput="bsSaveActive3DSlotTiming('iso')">
            </div>
            <input type="hidden" id="bsIsoMaxFrames" min="8" max="32" value="10">
          </div>
          <button type="button" class="bs-primary" onclick="bsCaptureAndApplyIso3D()">🗺️ Вшить глобальные 3D (STOP0..7 + MOVE0..7)</button>
        </div>
        </div>

        <div id="bsCardSounds" class="bs-card" style="border-color:#2ecc71;">
          <div class="bs-row">
            <label style="color:#58d68d; font-weight:bold;">🔊 6. Звуки юнита (WDB / WDT)</label>
            <button type="button" onclick="bsLoadUnitSounds()" style="padding:3px 8px; font-size:11px;">🔄 Считать</button>
          </div>
          <datalist id="bsWdbSoundsList"></datalist>
          <div id="bsSoundSlotsBox" style="display:flex; flex-direction:column; gap:6px;"></div>
          <div class="bs-row" style="margin-top:2px;">
            <label style="font-size:11px;">Кадры атаки (beg/end):</label>
            <input type="number" id="bsSndBegAtk" value="1" style="width:46px; padding:3px;">
            <input type="number" id="bsSndEndAtk" value="2" style="width:46px; padding:3px;">
          </div>
          <div class="bs-row">
            <label style="font-size:11px;">Кадры удара (beg/end):</label>
            <input type="number" id="bsSndBegHit" value="1" style="width:46px; padding:3px;">
            <input type="number" id="bsSndEndHit" value="0" style="width:46px; padding:3px;">
          </div>
          <div style="border-top:1px solid #2e403a; margin-top:4px; padding-top:6px; display:flex; flex-direction:column; gap:5px;">
            <div class="bs-row">
              <span style="font-size:11px; color:#58d68d; font-weight:bold;">🗣️ Реплики лидера (Midgard.wdb)</span>
              <div style="display:flex; gap:3px;">
                <button type="button" style="padding:2px 6px; font-size:10px;" onclick="bsCloneMidgardVoicesFromDonor()" title="Скопировать все голосовые реплики с юнита-донора">📋 С донора</button>
                <label style="padding:2px 6px; font-size:10px; background:#262635; border:1px solid #3f3f55; border-radius:4px; cursor:pointer; color:#fff;" title="Добавить новую голосовую реплику лидера">
                  ➕ WAV <input type="file" accept=".wav,.ogg,.mp3" style="display:none;" onchange="bsAddNewMidgardVoice(this.files[0])">
                </label>
              </div>
            </div>
            <div id="bsMidgardVoicesBox" style="display:flex; flex-direction:column; gap:3px; max-height:150px; overflow-y:auto;"></div>
          </div>
          <audio id="bsWdbAudioPlayer" controls style="width:100%; height:28px; display:none;"></audio>
          <button type="button" class="bs-primary" onclick="bsSaveUnitSounds()">💾 Сохранить звуки в WDB / WDT</button>
        </div>
      </div>
      <div class="bs-resizer" id="bsResizerLeft" title="Потяните для изменения ширины левой панели (двойной клик — сброс)"></div>
      <div class="bs-main" id="bsMainCenter">
        <div class="bs-stage-sizer" id="bsStageSizer">
          <div class="bs-stage-wrap" id="bsStageWrap" title="Перетаскивайте мышкой для настройки позиции (или стрелками клавиатуры)">
            <div id="bsIsoBgLayer" style="position:absolute; left:220px; top:120px; width:360px; height:360px; background:#48b89f; pointer-events:none; z-index:0; display:none;"></div>
            <img id="bsCellMarkerGif" style="position:absolute; left:0; top:0; width:800px; height:600px; pointer-events:none; z-index:1; display:none;">
            <canvas id="bsCellMarkerCanvas" width="800" height="600" style="position:absolute; left:0; top:0; pointer-events:none; z-index:2;"></canvas>
            <canvas id="bsIsoShadowPreviewCanvas" width="800" height="600" style="position:absolute; left:0; top:0; pointer-events:none; display:none; z-index:2;"></canvas>
            <img id="bsAnimFrame" style="display:none; z-index:3;">
            <canvas id="bsFbxCanvas" width="800" height="600" style="position:absolute; left:0; top:0; pointer-events:none; display:none; z-index:3;"></canvas>
            <div id="bsCrosshair" style="left:405px; top:510px; z-index:5;"></div>
          </div>
        </div>
        <div style="font-size:12px; color:#888; text-align:center;" id="bsRectReadout">Холст 800×600 • Перетащите фигурку мышкой или стрелками (Shift + стрелки = шаг 10px)</div>
      </div>
      <div class="bs-resizer" id="bsResizerRight" title="Потяните для изменения ширины правой панели (двойной клик — сброс)"></div>
      <div class="bs-right-panel" id="bsRightPanel">
        <div id="bsCardPreview" class="bs-card" style="padding:8px; border-color:#f1c40f; flex-shrink:0;">
          <div class="bs-row">
            <label style="color:#f1c40f; font-weight:bold; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">👁️ Юнит в игре (<span id="bsTargetPreviewTitle">G000UU9001</span>)</label>
            <div style="display:flex; align-items:center; gap:4px; flex-shrink:0;">
              <button type="button" onclick="bsExportTargetUnitPack(this)" style="padding:3px 7px; font-size:11px; border-color:#58d68d; color:#58d68d; background:rgba(46,204,113,0.12);" title="Извлечь все исходные GIF текущей вкладки (800×600 для боя / 360×360 для ГК) в отдельную папку с ID юнита">📦 Извлечь пак</button>
              <button type="button" onclick="bsLoadTargetUnitPreview()" style="padding:3px 8px; font-size:11px;">🔄 Обновить</button>
            </div>
          </div>
          <div class="bs-row" style="gap:4px;">
            <button type="button" id="bsTargetModeBtnBattle" onclick="bsSwitchTargetPreviewDomain('battle')" style="flex:1; padding:3px 6px; font-size:11px; border-color:#f1c40f; color:#f1c40f; background:rgba(241,196,15,0.12);">⚔️ Бой</button>
            <button type="button" id="bsTargetModeBtnIso" onclick="bsSwitchTargetPreviewDomain('iso')" style="flex:1; padding:3px 6px; font-size:11px;">🗺️ Глобальная карта</button>
          </div>
          <div id="bsTargetAnimTabs" style="display:flex; flex-wrap:wrap; gap:4px; max-height:none; overflow:visible;"></div>
          <div id="bsTargetPreviewBox" style="position:relative; width:100%; height:240px; margin:0 auto; background:#0b0b10; border:1px solid #4a4020; border-radius:6px; overflow:hidden; display:flex; align-items:center; justify-content:center; flex-shrink:0;">
            <img id="bsTargetUnitPreviewImg" style="position:absolute; left:0; top:0; width:800px; height:600px; transform:scale(0.50); transform-origin:top left; pointer-events:none; display:none;">
            <div id="bsTargetUnitPlaceholder" style="font-size:12px; color:#777; text-align:center; padding:12px;">Нажмите «🔄 Обновить», чтобы загрузить анимации юнита из игры</div>
          </div>
          <div id="bsTargetScrubberBox" style="display:none; flex-direction:column; gap:4px; margin-top:2px; background:#181822; border:1px solid #3a3520; border-radius:5px; padding:4px 6px;">
            <div style="display:flex; flex-direction:row; align-items:center; gap:5px;">
              <button type="button" id="bsTargetPlayBtn" onclick="bsToggleTargetAnimPlay()" style="padding:1px 5px; font-size:11px;" title="Пауза / Воспроизведение">⏸️</button>
              <button type="button" onclick="bsStepTargetAnimFrame(-1)" style="padding:1px 5px; font-size:11px;" title="Предыдущий кадр">◀</button>
              <input type="range" id="bsTargetFrameRange" min="1" max="1" value="1" style="flex:1; min-width:0; height:14px;" oninput="bsScrubTargetAnimFrame(this.value)">
              <button type="button" onclick="bsStepTargetAnimFrame(1)" style="padding:1px 5px; font-size:11px;" title="Следующий кадр">▶</button>
              <span id="bsTargetFrameLabel" style="font-size:11px; color:#f1c40f; font-weight:600; min-width:56px; text-align:right;">Авто</span>
            </div>
            <div id="bsSoundKeysPanel" style="display:none; flex-direction:column; gap:4px; border-top:1px solid #2e2c22; padding-top:4px;">
              <div id="bsSoundKeysTrack" style="position:relative; height:24px; background:#101018; border:1px solid #333346; border-radius:4px; user-select:none;" title="Перетаскивайте ключи по кадрам (0 = выкл, 1..N = кадр анимации)"></div>
              <div style="display:flex; align-items:center; justify-content:space-between; gap:4px; font-size:10px; color:#ccc; flex-wrap:wrap;">
                <span id="bsSoundKeysReadout">Атака: 1..2 | Удар: 1..0</span>
                <button type="button" onclick="bsSaveSoundKeysOnly(this)" style="padding:2px 7px; font-size:10px; border-color:#2ecc71; color:#58d68d; background:rgba(46,204,113,0.12);" title="Записать эти 4 ключа в Battle.wdt">💾 Переписать ключи</button>
              </div>
            </div>
          </div>
        </div>

        <div id="bsCardEffects" class="bs-card" style="padding:8px; border-color:#9b59b6; flex-shrink:0;">
          <div class="bs-row" style="gap:4px; flex-wrap:wrap;">
            <label style="color:#d291ff; font-weight:bold; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">✨ Эффекты</label>
            <div style="display:flex; align-items:center; gap:3px;">
              <button type="button" id="bsEffDomainBtnBattle" onclick="bsSetEffectDomain('battle')" style="padding:2px 6px; font-size:10px; border-color:#d291ff; color:#d291ff; background:rgba(210,145,255,0.14);" title="Боевые эффекты (BatUnits.ff)">⚔️ Бой</button>
              <button type="button" id="bsEffDomainBtnIso" onclick="bsSetEffectDomain('iso')" style="padding:2px 6px; font-size:10px;" title="Эффекты на глобальной карте (IsoUnit.ff: STO20..7 / MOV20..7)">🗺️ ГК</button>
            </div>
            <div id="bsEffBattleSideControls" style="display:flex; align-items:center; gap:4px; flex-shrink:0;">
              <select id="bsEffBaseAnimSelect" onchange="bsSetEffectBaseAnim(this.value)" title="Выберите анимацию юнита для калибровки и трекинга эффекта" style="padding:2px 5px; font-size:11px; background:#1c1c28; color:#ffd54f; border:1px solid #4d3d66; border-radius:4px;">
                <option value="HMOVA1" selected>HMOVA1 (Атака)</option>
                <option value="STILA1">STILA1 (Стойка)</option>
                <option value="IDLEA1">IDLEA1 (Ожидание)</option>
                <option value="HHITA1">HHITA1 (Урон)</option>
              </select>
              <button type="button" id="bsEffSideBtnA00" onclick="bsSetEffectPreviewSide('A00')" style="padding:2px 7px; font-size:11px; border-color:#d291ff; color:#d291ff; background:rgba(210,145,255,0.14);" title="Показать сторону A00 целевого юнита под эффектами">⚔️ A00</button>
              <button type="button" id="bsEffSideBtnD00" onclick="bsSetEffectPreviewSide('D00')" style="padding:2px 7px; font-size:11px;" title="Показать сторону D00 целевого юнита под эффектами">🛡️ D00</button>
            </div>
          </div>
          <div id="bsEffIsoControls" class="bs-knob-card" style="display:none; padding:5px 8px;">
            <div id="bsIsoKnobEff" class="bs-iso-knob" style="width:66px; height:66px;" title="Выберите направление юнита на ГК (0..7) для настройки эффекта"></div>
            <div style="display:flex; flex-direction:column; gap:4px; min-width:0; flex:1;">
              <div style="font-size:11px; color:#a3e4d7; font-weight:700;">🧭 Направление ГК: <span id="bsIsoKnobEffLabel" style="color:#d291ff;">0: ↙ Левый низ</span></div>
              <div style="display:flex; gap:4px;">
                <button type="button" id="bsEffIsoActSTOP" onclick="bsSetEffectIsoAction('STOP')" style="flex:1; padding:2px 5px; font-size:10px; border-color:#d291ff; color:#d291ff; background:rgba(210,145,255,0.14);">🧍 Покой (STO2)</button>
                <button type="button" id="bsEffIsoActMOVE" onclick="bsSetEffectIsoAction('MOVE')" style="flex:1; padding:2px 5px; font-size:10px;">🏃 Движение (MOV2)</button>
              </div>
            </div>
          </div>
          <div style="display:flex; flex-direction:column; gap:4px; width:100%;">
            <input type="text" id="bsEffDonorUidSearch" placeholder="🔍 Поиск донора по имени или ID..." style="width:100%; font-size:11px; padding:4px 7px; background:#0d0d12; border-color:#555;" oninput="bsFilterUnitSelect('bsEffDonorUid', this.value)">
            <div class="bs-row" style="gap:5px;">
              <select id="bsEffDonorUid" style="flex:1; min-width:0; color:#e0d0ff;" onchange="bsScanDonorEffects()">
                <option value="G000UU0010">G000UU0010</option>
              </select>
              <button type="button" onclick="bsScanDonorEffects()" style="flex-shrink:0;">🔍 Считать слои</button>
            </div>
          </div>
          <div class="bs-row">
            <label style="min-width:68px;">Оттенок: <span id="bsEffHueVal">0</span>°</label>
            <input type="range" id="bsEffHue" min="-180" max="180" value="0" style="min-width:0;" oninput="document.getElementById('bsEffHueVal').textContent=this.value; bsRenderEffectOverlays();">
            <button type="button" style="padding:2px 6px;" onclick="document.getElementById('bsEffHue').value=0; document.getElementById('bsEffHueVal').textContent='0'; document.getElementById('bsEffSat').value=100; document.getElementById('bsEffSatVal').textContent='100'; bsRenderEffectOverlays();" title="Сбросить цвет">🎨</button>
          </div>
          <div class="bs-row">
            <label style="min-width:68px;">Насыщ.: <span id="bsEffSatVal">100</span>%</label>
            <input type="range" id="bsEffSat" min="0" max="250" value="100" style="min-width:0;" oninput="document.getElementById('bsEffSatVal').textContent=this.value; bsRenderEffectOverlays();">
          </div>
          <div id="bsEffTrackerToolbar" style="display:flex; flex-direction:column; gap:5px; background:#181824; border:1px solid #3c3050; border-radius:6px; padding:5px 7px; font-size:11px;">
            <div style="display:flex; align-items:center; gap:4px;">
              <button type="button" id="bsEffFramePrevBtn" onclick="bsEffStepFrame(-1)" style="padding:2px 6px;" title="Предыдущий кадр">◀</button>
              <button type="button" id="bsEffFramePlayBtn" onclick="bsEffTogglePlay()" style="padding:2px 7px;" title="Пауза / Воспроизведение">⏸</button>
              <button type="button" id="bsEffFrameNextBtn" onclick="bsEffStepFrame(1)" style="padding:2px 6px;" title="Следующий кадр">▶</button>
              <input type="range" id="bsEffFrameSlider" min="0" max="0" value="0" oninput="bsEffSeekFrame(this.value)" style="flex:1; min-width:50px; cursor:pointer;">
              <span id="bsEffFrameLabel" style="color:#d291ff; font-family:monospace; min-width:52px; text-align:right;">Кадр 1/1</span>
            </div>
            <div style="display:flex; align-items:center; gap:4px; flex-wrap:wrap;">
              <span style="color:#b8a0d8; font-weight:600; cursor:help;" title="Трекер привязывает эффект к движению оружия или части тела юнита по кадрам:&#10;• Выкл — эффект остаётся неподвижным.&#10;• 1 точка (ЛКМ) — эффект повторяет сдвиг точки (для аур, посохов, магии).&#10;• 2 точки A→B (ЛКМ — основание A, ПКМ — кончик B) — эффект движется, поворачивается и масштабируется вслед за клинком.&#10;Промежуточные кадры вычисляются плавно, или используйте «🤖 Автотрек».">🎯 Трекер:</span>
              <select id="bsEffTrackMode" onchange="bsEffSetTrackMode(this.value)" title="Привязка эффекта к движению оружия по кадрам:&#10;• Выкл — статично&#10;• 1 точка — сдвиг за точкой (ЛКМ)&#10;• 2 точки — сдвиг + поворот + масштаб за вектором A→B (ЛКМ = A, ПКМ = B)" style="padding:2px 5px; font-size:11px; background:#14141f; color:#ffd54f; border:1px solid #4d3d66; border-radius:4px;">
                <option value="off" title="Эффект остаётся статичным на всех кадрах">Выкл (статично)</option>
                <option value="1pt" title="Клик ЛКМ ставит точку — эффект повторяет её перемещение по кадрам">📍 1 точка (кончик)</option>
                <option value="2pt" title="ЛКМ — основание A, ПКМ — кончик B: эффект движется, вращается и масштабируется за оружием">🗡️ 2 точки (оружие A→B)</option>
              </select>
              <button type="button" id="bsEffAutoTrackBtn" onclick="bsEffRunAutoTrack()" style="display:none; padding:2px 6px; background:#2b4c7e; border-color:#4a7bc7; font-size:10px;" title="Автоматически отследить точки на следующих кадрах">🤖 Автотрек</button>
              <button type="button" id="bsEffClearTrackBtn" onclick="bsEffClearTrack()" style="display:none; padding:2px 6px; font-size:10px;" title="Очистить расставленные точки трекера">✖</button>
              <span id="bsEffTrackHint" style="color:#9a8eb0; font-size:10px; flex:1; text-align:right;"></span>
            </div>
          </div>
          <div id="bsEffPreviewBox" style="position:relative; width:100%; height:240px; margin:0 auto; background:#0b0b10; border:1px solid #443355; border-radius:6px; overflow:hidden; flex-shrink:0;">
            <div id="bsEffLayersContainer" style="position:absolute; left:0; top:0; width:800px; height:600px; transform:scale(0.50); transform-origin:top left; pointer-events:none;"></div>
            <svg id="bsEffTrackerSvg" viewBox="0 0 800 600" style="position:absolute; left:0; top:0; width:100%; height:100%; pointer-events:none; z-index:5;"></svg>
          </div>
          <div id="bsEffPreviewResizer" title="Потяните вверх/вниз, чтобы изменить высоту окна просмотра (двойной клик — сброс)" style="height:7px; margin:-2px 0; cursor:ns-resize; display:flex; align-items:center; justify-content:center; border-radius:4px; background:rgba(155,89,182,0.14); border:1px solid rgba(155,89,182,0.35); flex-shrink:0; user-select:none;">
            <div style="width:36px; height:2px; background:#b87ce0; border-radius:2px;"></div>
          </div>
          <div id="bsDonorLayersList" style="display:flex; flex-direction:column; gap:5px; overflow:visible;"></div>
          <div class="bs-row">
            <button type="button" class="bs-primary" onclick="bsTransferEffect(false)" style="flex:1;">✨ Вшить отмеченные</button>
            <button type="button" onclick="bsTransferEffect(true)" title="Удалить все эффекты целевого юнита">🧹 Очистить</button>
          </div>
        </div>
      </div>
    `;
    document.body.appendChild(modal);
  }

  function bsPopulateUnitSelect(selectId, queryStr, preferredVal) {
    const sel = document.getElementById(selectId);
    if (!sel) return;
    const curVal = (preferredVal !== undefined ? preferredVal : sel.value || "").trim().toUpperCase();
    const q = (queryStr || "").trim().toLowerCase();

    const unitsPool = (typeof allUnits !== "undefined" && Array.isArray(allUnits))
      ? [...allUnits].sort((a, b) => (a.name || "").localeCompare(b.name || "", "ru"))
      : [];

    const matched = unitsPool.filter(u => {
      const uidUp = String(u.id || "").trim().toUpperCase();
      if (!uidUp) return false;
      if (uidUp === curVal) return true;
      if (!q) return true;
      return (u.name || "").toLowerCase().includes(q) || uidUp.toLowerCase().includes(q);
    });

    let optsHtml = "";
    if (curVal && !matched.some(u => String(u.id || "").trim().toUpperCase() === curVal)) {
      optsHtml += `<option value="${curVal}" selected>${curVal}</option>`;
    }
    optsHtml += matched.map(u => {
      const uidUp = String(u.id || "").trim().toUpperCase();
      const selAttr = uidUp === curVal ? "selected" : "";
      return `<option value="${uidUp}" ${selAttr}>${u.name} (${uidUp})</option>`;
    }).join("");

    sel.innerHTML = optsHtml;
    if (curVal) sel.value = curVal;
  }

  window.bsFilterUnitSelect = function (selectId, queryStr) {
    const sel = document.getElementById(selectId);
    if (!sel) return;
    const prevVal = (sel.value || "").trim().toUpperCase();
    bsPopulateUnitSelect(selectId, queryStr, prevVal);
    if ((queryStr || "").trim() && sel.options.length === 2) {
      for (let i = 0; i < sel.options.length; i++) {
        if (sel.options[i].value !== prevVal) {
          sel.selectedIndex = i;
          sel.dispatchEvent(new Event("change"));
          break;
        }
      }
    }
  };

  window.openBattleStudio = function () {
    injectBattleStudioModal();
    if (!bsInitialized) {
      bsInitInteractions();
      bsInitialized = true;
    }
    if (!bs3DInitialized) {
      try {
        bsInit3DScene();
      } catch (e) {
        bsSetStatus("❌ Ошибка запуска 3D: " + e);
      }
      bs3DInitialized = true;
    }

    const initTargetUid = (typeof currentOpenedUnit !== "undefined" && currentOpenedUnit && currentOpenedUnit.id)
      ? String(currentOpenedUnit.id).trim().toUpperCase()
      : "G000UU9001";
    const tSearch = document.getElementById("bsTargetUidSearch");
    if (tSearch) tSearch.value = "";
    const dSearch = document.getElementById("bsEffDonorUidSearch");
    if (dSearch) dSearch.value = "";
    bsPopulateUnitSelect("bsTargetUid", "", initTargetUid);
    const curDonorVal = (document.getElementById("bsEffDonorUid")?.value || "G000UU0010").trim().toUpperCase();
    bsPopulateUnitSelect("bsEffDonorUid", "", curDonorVal || "G000UU0010");
    const cellSel = document.getElementById("bsCellSize");
    if (cellSel && typeof getCurrentEditingIsSmall === "function") {
      cellSel.value = getCurrentEditingIsSmall() ? "1" : "2";
    }

    const modal = document.getElementById("battle-studio-modal");
    modal.classList.add("open");
    if (typeof bsLoadDockState === "function" && typeof bsRenderDockLayout === "function") {
      bsDockState = bsLoadDockState();
      bsRenderDockLayout();
      if (typeof bsLoadDockStateFromServer === "function") bsLoadDockStateFromServer();
    }
    if (typeof bsFitCenterStage === "function") bsFitCenterStage();
    if (typeof bsRenderBat2DSlots === "function") bsRenderBat2DSlots();
    if (typeof bsRenderIso2DSlots === "function") bsRenderIso2DSlots();
    if (typeof bsRenderDonorLayersList === "function") bsRenderDonorLayersList();
    bsSwitchWorkTab(bsWorkMode);
    bsLoadTargetUnitPreview();
    if (typeof bsLoadUnitSounds === "function") bsLoadUnitSounds();
    if (typeof bsSyncUnitFlyShadowPreset === "function") bsSyncUnitFlyShadowPreset();
  };

  function bsResetAllWorkspaceState() {
    // 1. Останавливаем анимации теней и очищаем 2D-слоты боя и карты
    bsStopIsoShadowLoop();
    if (typeof bsStopBatShadowLoop === "function") bsStopBatShadowLoop();
    bsLastIsoPreviewUrl = "";
    bsLastIsoPreviewKey = "";
    bsIsoCompassTipPos = null;
    bsActive2DSlotKey = "";
    bsCurrent2DSide = "A00";
    bsCurrentIso2DTab = "STOP";
    bsPreviewSide = "A00";
    bsActiveStageEyeId = "";

    bsBatCustomShadowMode = false;
    Object.keys(bs2DSlotFrames).forEach(k => {
      bs2DSlotFrames[k] = "";
      bs2DSlotTransforms[k] = { dx: 0, dy: 0, scale: 1.0 };
    });
    Object.keys(bs2DShadowFrames).forEach(k => { bs2DShadowFrames[k] = ""; });
    Object.keys(bs2DShadowNames).forEach(k => { delete bs2DShadowNames[k]; });
    Object.keys(bsIso2DSlotFrames).forEach(k => {
      bsIso2DSlotFrames[k] = "";
      delete bsIso2DSlotTransforms[k];
    });
    Object.keys(bsIso2DSlotNames).forEach(k => { delete bsIso2DSlotNames[k]; });
    Object.keys(bsIso2DShadowFrames).forEach(k => { bsIso2DShadowFrames[k] = ""; });
    Object.keys(bsIso2DShadowNames).forEach(k => { delete bsIso2DShadowNames[k]; });
    bsUpdate2DSlotsStatus();
    bsUpdateIso2DStatus();

    // 2. Очищаем 3D-модели и сцену
    if (typeof window.bsDisposeAll3DModels === "function") {
      window.bsDisposeAll3DModels();
    }

    // 3. Очищаем слои эффектов и звуковые буферы
    bsScannedDonorLayers = [];
    bsEffVisible = false;
    const effBox = document.getElementById("bsEffLayersContainer");
    if (effBox) effBox.innerHTML = "";
    if (typeof bsRenderDonorLayersList === "function") bsRenderDonorLayersList();

    Object.keys(bsUploadedWavs).forEach(k => delete bsUploadedWavs[k]);
    Object.keys(bsLstEdits).forEach(k => delete bsLstEdits[k]);
    Object.keys(bsMidgardUploads).forEach(k => delete bsMidgardUploads[k]);
    bsMidgardDeleted.clear();
    bsMidgardVoicesList = [];
    const plr = document.getElementById("bsWdbAudioPlayer");
    if (plr) {
      plr.pause();
      plr.removeAttribute("src");
      plr.style.display = "none";
    }

    // 4. Сбрасываем превью юнита справа и все <input type="file">
    bsTargetUnitAnims = [];
    bsTargetIsoAnims = [];
    bsSelectedTargetSeq = "";
    bsActiveTargetItem = null;
    const tabsEl = document.getElementById("bsTargetAnimTabs");
    if (tabsEl) tabsEl.innerHTML = "";
    const prevImg = document.getElementById("bsTargetUnitPreviewImg");
    if (prevImg) {
      prevImg.removeAttribute("src");
      prevImg.style.display = "none";
    }
    const scrubBox = document.getElementById("bsTargetScrubberBox");
    if (scrubBox) scrubBox.style.display = "none";
    const phEl = document.getElementById("bsTargetUnitPlaceholder");
    if (phEl) {
      phEl.style.display = "block";
      phEl.textContent = "Нажмите «🔄 Обновить», чтобы загрузить анимации юнита из игры";
    }

    const animImg = document.getElementById("bsAnimFrame");
    if (animImg) {
      animImg.removeAttribute("src");
      animImg.style.display = "none";
    }
    const shCvs = document.getElementById("bsIsoShadowPreviewCanvas");
    if (shCvs) shCvs.style.display = "none";
    const bgLayer = document.getElementById("bsIsoBgLayer");
    if (bgLayer) bgLayer.style.display = "none";

    document.querySelectorAll("#battle-studio-modal input[type='file']").forEach(inp => {
      inp.value = "";
    });
    document.querySelectorAll("#battle-studio-modal button.bs-eye-active, #battle-studio-modal button.bs-eye-active-iso").forEach(b => {
      b.classList.remove("bs-eye-active", "bs-eye-active-iso");
    });

    ["bsModelOffX", "bsModelOffY", "bsIsoModelOffX", "bsIsoModelOffY", "bsIsoShadowOffX", "bsIsoShadowOffY", "bsBatShadowOffX", "bsBatShadowOffY"].forEach(id => {
      const el = document.getElementById(id);
      if (el) el.value = 0;
    });
    bsIsoShadowType = "ground";
    bsWorkMode = "2d";
    if (typeof bsRenderDockLayout === "function" && bsDockState) {
      bsRenderDockLayout();
    }
  }

  window.closeBattleStudio = async function () {
    const hasLoadedMedia =
      Object.values(bs2DSlotFrames).some(Boolean) ||
      Object.values(bsIso2DSlotFrames).some(Boolean) ||
      Object.keys(bsUploadedWavs).length > 0 ||
      Object.keys(bsMidgardUploads).length > 0;
    if (hasLoadedMedia && !(await bsConfirm("Закрыть Battle Studio? Загруженные в слоты файлы (2D/аудио) будут очищены.", "Закрытие Battle Studio", true))) {
      return;
    }
    if (typeof bsSaveDockState === "function") bsSaveDockState();
    const modal = document.getElementById("battle-studio-modal");
    if (modal) modal.classList.remove("open");
    bsResetAllWorkspaceState();
    if (typeof reloadCatalogData === "function") {
      await reloadCatalogData();
      if (typeof currentOpenedUnit !== "undefined" && currentOpenedUnit && typeof allUnits !== "undefined") {
        const fresh = allUnits.find(u => u.id === currentOpenedUnit.id);
        if (fresh) {
          const animImg = document.getElementById("det-anim");
          const animCont = document.getElementById("det-anim-container");
          if (animImg && fresh.battle_anim) {
            animImg.src = `${fresh.battle_anim}?t=${Date.now()}`;
            if (animCont) animCont.style.display = "block";
          }
          if (typeof currentVoiceData !== "undefined" && fresh.voice) {
            currentVoiceData = `${fresh.voice}?t=${Date.now()}`;
          }
        }
      }
    }
  };
  let bsScannedDonorLayers = [];
  let bsEffVisible = false;
  let bsPreviewSide = "A00";
  let bsEffUnitSide = "A00";
  let bsEffShowUnit = true;

  function bsSetStatus(msg) {
    const el = document.getElementById("bsStatusTxt");
    if (el) el.textContent = msg;
  }

  window.bsSetEffectPreviewSide = function (side) {
    const targetSide = side === "D00" ? "D00" : "A00";
    if (bsEffShowUnit && bsEffUnitSide === targetSide) {
      bsEffShowUnit = false;
    } else {
      bsEffUnitSide = targetSide;
      bsEffShowUnit = true;
    }
    const btnA = document.getElementById("bsEffSideBtnA00");
    const btnD = document.getElementById("bsEffSideBtnD00");
    if (btnA) {
      const act = bsEffShowUnit && bsEffUnitSide === "A00";
      btnA.style.borderColor = act ? "#d291ff" : "#3f3f55";
      btnA.style.color = act ? "#d291ff" : "#fff";
      btnA.style.background = act ? "rgba(210,145,255,0.14)" : "#262635";
    }
    if (btnD) {
      const act = bsEffShowUnit && bsEffUnitSide === "D00";
      btnD.style.borderColor = act ? "#d291ff" : "#3f3f55";
      btnD.style.color = act ? "#d291ff" : "#fff";
      btnD.style.background = act ? "rgba(210,145,255,0.14)" : "#262635";
    }
    if (typeof bsRenderDonorLayersList === "function") bsRenderDonorLayersList();
    bsRenderEffectOverlays();
  };

  let bsEffBaseAnimPrefix = "HMOVA1";
  let bsEffDomain = "battle"; // "battle" | "iso"
  let bsEffIsoAction = "STOP"; // "STOP" | "MOVE"
  let bsEffIsoDir = 0;

  window.bsSetEffectDomain = function (dom) {
    bsEffDomain = dom === "iso" ? "iso" : "battle";
    const isIso = bsEffDomain === "iso";
    const bBat = document.getElementById("bsEffDomainBtnBattle");
    const bIso = document.getElementById("bsEffDomainBtnIso");
    if (bBat) {
      bBat.style.borderColor = !isIso ? "#d291ff" : "#3f3f55";
      bBat.style.color = !isIso ? "#d291ff" : "#fff";
      bBat.style.background = !isIso ? "rgba(210,145,255,0.14)" : "#262635";
    }
    if (bIso) {
      bIso.style.borderColor = isIso ? "#48c9b0" : "#3f3f55";
      bIso.style.color = isIso ? "#48c9b0" : "#fff";
      bIso.style.background = isIso ? "rgba(72,201,176,0.14)" : "#262635";
    }
    const batSide = document.getElementById("bsEffBattleSideControls");
    const isoCtrl = document.getElementById("bsEffIsoControls");
    if (batSide) batSide.style.display = isIso ? "none" : "flex";
    if (isoCtrl) isoCtrl.style.display = isIso ? "flex" : "none";

    bsScannedDonorLayers = [];
    bsEffTrackerState.frameIdx = 0;
    bsEffTrackerState.pendingPointB = false;
    bsRenderDonorLayersList();
    bsRenderEffectOverlays();
  };

  window.bsSetEffectIsoAction = function (act) {
    bsEffIsoAction = act === "MOVE" ? "MOVE" : "STOP";
    const bS = document.getElementById("bsEffIsoActSTOP");
    const bM = document.getElementById("bsEffIsoActMOVE");
    if (bS) {
      const on = bsEffIsoAction === "STOP";
      bS.style.borderColor = on ? "#d291ff" : "#3f3f55";
      bS.style.color = on ? "#d291ff" : "#fff";
      bS.style.background = on ? "rgba(210,145,255,0.14)" : "#262635";
    }
    if (bM) {
      const on = bsEffIsoAction === "MOVE";
      bM.style.borderColor = on ? "#d291ff" : "#3f3f55";
      bM.style.color = on ? "#d291ff" : "#fff";
      bM.style.background = on ? "rgba(210,145,255,0.14)" : "#262635";
    }
    bsEffTrackerState.frameIdx = 0;
    bsRenderDonorLayersList();
    bsRenderEffectOverlays();
  };

  window.bsSetEffectBaseAnim = function (prefix) {
    bsEffBaseAnimPrefix = String(prefix || "HMOVA1").trim().toUpperCase();
    bsEffShowUnit = false;
    bsEffTrackerState.frameIdx = 0;
    bsEffTrackerState.pendingPointB = false;
    bsSetEffectPreviewSide(bsEffUnitSide || "A00");
  };

  const bsEffTrackerState = {
    mode: "off",        // "off" | "1pt" | "2pt"
    playing: true,
    frameIdx: 0,
    timerId: null,
    pendingPointB: false,
    pointsBySeq: {},    // { [seqName]: { [frameIdx]: { x1, y1, x2?, y2? } } }
  };

  function bsGetCurrentEffUnitAnim() {
    if (bsEffDomain === "iso") {
      const isoPool = Array.isArray(bsTargetIsoAnims) ? bsTargetIsoAnims : [];
      const wanted = `${bsEffIsoAction}${bsEffIsoDir}`;
      return isoPool.find(a => (a.suffix || "").toUpperCase() === wanted)
          || isoPool.find(a => (a.suffix || "").toUpperCase() === `STOP${bsEffIsoDir}`)
          || isoPool[0]
          || null;
    }
    const side = bsEffUnitSide || "A00";
    const pref = bsEffBaseAnimPrefix || "HMOVA1";
    const act4 = pref.slice(0, 4);
    const pool = Array.isArray(bsTargetUnitAnims) ? bsTargetUnitAnims : [];
    return pool.find(a => (a.suffix || "").toUpperCase() === `${pref}${side}`)
        || pool.find(a => new RegExp(`^${act4}A1${side}$`, "i").test(a.suffix || ""))
        || pool.find(a => (a.suffix || "").toUpperCase() === `STILA1${side}`)
        || pool.find(a => (a.suffix || "").toUpperCase() === `HMOVA1${side}`)
        || pool.find(a => new RegExp(`A1${side}$`, "i").test(a.suffix || ""))
        || pool[0]
        || null;
  }

  function bsEnsureEffPlaybackLoop() {
    if (bsEffTrackerState.timerId) return;
    bsEffTrackerState.timerId = setInterval(() => {
      if (!bsEffTrackerState.playing) return;
      const anim = bsGetCurrentEffUnitAnim();
      const total = (anim && Array.isArray(anim.frame_urls) && anim.frame_urls.length) || 1;
      if (total <= 1) return;
      bsEffTrackerState.frameIdx = (bsEffTrackerState.frameIdx + 1) % total;
      bsRenderEffectOverlays();
    }, 95);
  }

  window.bsEffTogglePlay = function () {
    bsEffTrackerState.playing = !bsEffTrackerState.playing;
    const btn = document.getElementById("bsEffFramePlayBtn");
    if (btn) btn.textContent = bsEffTrackerState.playing ? "⏸" : "▶";
    bsRenderEffectOverlays();
  };

  window.bsEffStepFrame = function (delta) {
    bsEffTrackerState.playing = false;
    const btn = document.getElementById("bsEffFramePlayBtn");
    if (btn) btn.textContent = "▶";
    const anim = bsGetCurrentEffUnitAnim();
    const total = (anim && Array.isArray(anim.frame_urls) && anim.frame_urls.length) || 1;
    bsEffTrackerState.frameIdx = (bsEffTrackerState.frameIdx + delta + total) % total;
    bsRenderEffectOverlays();
  };

  window.bsEffSeekFrame = function (val) {
    bsEffTrackerState.playing = false;
    const btn = document.getElementById("bsEffFramePlayBtn");
    if (btn) btn.textContent = "▶";
    const anim = bsGetCurrentEffUnitAnim();
    const total = (anim && Array.isArray(anim.frame_urls) && anim.frame_urls.length) || 1;
    bsEffTrackerState.frameIdx = Math.max(0, Math.min(total - 1, Number(val) || 0));
    bsRenderEffectOverlays();
  };

  window.bsEffSetTrackMode = function (mode) {
    bsEffTrackerState.mode = mode || "off";
    bsEffTrackerState.pendingPointB = false;
    const isOn = bsEffTrackerState.mode !== "off";
    const autoBtn = document.getElementById("bsEffAutoTrackBtn");
    const clrBtn = document.getElementById("bsEffClearTrackBtn");
    if (autoBtn) autoBtn.style.display = isOn ? "inline-block" : "none";
    if (clrBtn) clrBtn.style.display = isOn ? "inline-block" : "none";
    if (isOn && bsEffTrackerState.playing) bsEffTogglePlay();
    bsRenderEffectOverlays();
  };

  window.bsEffClearTrack = function () {
    const anim = bsGetCurrentEffUnitAnim();
    if (anim && anim.seq_name) delete bsEffTrackerState.pointsBySeq[anim.seq_name];
    bsEffTrackerState.pendingPointB = false;
    bsRenderEffectOverlays();
    bsSetStatus("🎯 Точки трекера для текущей анимации очищены.");
  };

  function bsGetInterpolatedTrackForAnim(anim) {
    if (!anim || !anim.seq_name || bsEffTrackerState.mode === "off") return null;
    const total = (anim.frame_urls && anim.frame_urls.length) || 1;
    const rawMap = bsEffTrackerState.pointsBySeq[anim.seq_name] || {};
    const keys = Object.keys(rawMap)
      .map(Number)
      .filter(k => k >= 0 && k < total && rawMap[k] && typeof rawMap[k].x1 === "number")
      .sort((a, b) => a - b);
    if (!keys.length) return null;

    const result = new Array(total);
    for (let i = 0; i < total; i++) {
      if (rawMap[i] && typeof rawMap[i].x1 === "number") {
        result[i] = { ...rawMap[i], isKey: true };
        continue;
      }
      let prevK = null;
      let nextK = null;
      for (const k of keys) {
        if (k < i) prevK = k;
        if (k > i && nextK === null) nextK = k;
      }
      if (prevK !== null && nextK !== null) {
        const t = (i - prevK) / (nextK - prevK);
        const pA = rawMap[prevK];
        const pB = rawMap[nextK];
        const item = {
          x1: pA.x1 + (pB.x1 - pA.x1) * t,
          y1: pA.y1 + (pB.y1 - pA.y1) * t,
          isKey: false,
        };
        if (typeof pA.x2 === "number" && typeof pB.x2 === "number") {
          item.x2 = pA.x2 + (pB.x2 - pA.x2) * t;
          item.y2 = pA.y2 + (pB.y2 - pA.y2) * t;
        }
        result[i] = item;
      } else {
        const refK = prevK !== null ? prevK : nextK;
        result[i] = { ...rawMap[refK], isKey: false };
      }
    }
    return result;
  }

  function bsComputeLayerFrameTransform(lyr, anim, frameIdx) {
    const isD00 = String(lyr.side || "").toUpperCase() === "D00";
    const baseDx = isD00 ? -lyr.dx : lyr.dx;
    const baseDy = lyr.dy;
    const baseScale = Number(lyr.scale) || 1;
    const rawRot = Number(lyr.rot) || 0;
    const baseRot = isD00 ? -rawRot : rawRot;

    const track = bsGetInterpolatedTrackForAnim(anim);
    if (!track || !track[frameIdx]) {
      return { dx: baseDx, dy: baseDy, rot: baseRot, scale: baseScale };
    }

    const pt0 = track[0];
    const ptCur = track[frameIdx];

    if (bsEffTrackerState.mode === "2pt" && typeof pt0.x2 === "number" && typeof ptCur.x2 === "number") {
      const mid0x = (pt0.x1 + pt0.x2) * 0.5;
      const mid0y = (pt0.y1 + pt0.y2) * 0.5;
      const midCx = (ptCur.x1 + ptCur.x2) * 0.5;
      const midCy = (ptCur.y1 + ptCur.y2) * 0.5;

      const ang0 = Math.atan2(pt0.y2 - pt0.y1, pt0.x2 - pt0.x1) * 180 / Math.PI;
      const angC = Math.atan2(ptCur.y2 - ptCur.y1, ptCur.x2 - ptCur.x1) * 180 / Math.PI;
      const dAng = angC - ang0;

      const len0 = Math.hypot(pt0.x2 - pt0.x1, pt0.y2 - pt0.y1);
      const lenC = Math.hypot(ptCur.x2 - ptCur.x1, ptCur.y2 - ptCur.y1);
      const lenRatio = len0 > 6 ? Math.max(0.35, Math.min(2.5, lenC / len0)) : 1.0;

      const effCenter0x = 400 + baseDx;
      const effCenter0y = 300 + baseDy;
      const relX = (effCenter0x - mid0x) * lenRatio;
      const relY = (effCenter0y - mid0y) * lenRatio;
      const rad = dAng * Math.PI / 180;
      const rotRelX = relX * Math.cos(rad) - relY * Math.sin(rad);
      const rotRelY = relX * Math.sin(rad) + relY * Math.cos(rad);

      return {
        dx: Math.round((midCx + rotRelX) - 400),
        dy: Math.round((midCy + rotRelY) - 300),
        rot: Number((baseRot + dAng).toFixed(1)),
        scale: Number((baseScale * lenRatio).toFixed(3)),
      };
    }

    return {
      dx: Math.round(baseDx + (ptCur.x1 - pt0.x1)),
      dy: Math.round(baseDy + (ptCur.y1 - pt0.y1)),
      rot: baseRot,
      scale: baseScale,
    };
  }

      window.bsEffRunAutoTrack = async function () {
    const anim = bsGetCurrentEffUnitAnim();
    if (!anim || !anim.frame_urls || anim.frame_urls.length < 2) {
      bsSetStatus("⚠️ Для автотрекинга нужна анимация с 2 и более кадрами.");
      return;
    }
    const seqMap = bsEffTrackerState.pointsBySeq[anim.seq_name] || {};
    const startIdx = bsEffTrackerState.frameIdx;
    const startPt = seqMap[startIdx];
    if (!startPt || typeof startPt.x1 !== "number") {
      bsSetStatus("⚠️ Сначала кликните на холсте, чтобы поставить стартовую точку на текущем кадре!");
      return;
    }

    bsSetStatus(`🤖 Автотрекинг от кадра ${startIdx + 1} до ${anim.frame_urls.length}...`);

    const loadImgData = (url) => new Promise((resolve) => {
      const im = new Image();
      im.onload = () => {
        const c = document.createElement("canvas");
        c.width = 800;
        c.height = 600;
        const ctx = c.getContext("2d");
        ctx.drawImage(im, 0, 0, 800, 600);
        resolve(ctx.getImageData(0, 0, 800, 600).data);
      };
      im.src = url;
    });

    const trackSinglePoint = (prevData, nextData, px, py) => {
      const patchR = 11;
      const searchR = 48;
      let bestX = px;
      let bestY = py;
      let bestErr = Infinity;
      const x0 = Math.max(patchR, Math.round(px));
      const y0 = Math.max(patchR, Math.round(py));

      for (let sy = Math.max(patchR, y0 - searchR); sy <= Math.min(599 - patchR, y0 + searchR); sy += 2) {
        for (let sx = Math.max(patchR, x0 - searchR); sx <= Math.min(799 - patchR, x0 + searchR); sx += 2) {
          let err = 0;
          let activeSamples = 0;
          for (let dy = -patchR; dy <= patchR; dy += 2) {
            for (let dx = -patchR; dx <= patchR; dx += 2) {
              const i1 = ((y0 + dy) * 800 + (x0 + dx)) * 4;
              const i2 = ((sy + dy) * 800 + (sx + dx)) * 4;
              const a1 = prevData[i1 + 3];
              const a2 = nextData[i2 + 3];
              if (a1 > 40 || a2 > 40) activeSamples++;
              const dr = prevData[i1] - nextData[i2];
              const dg = prevData[i1 + 1] - nextData[i2 + 1];
              const db = prevData[i1 + 2] - nextData[i2 + 2];
              const da = (a1 - a2) * 1.4;
              err += dr * dr + dg * dg + db * db + da * da;
            }
          }
          if (activeSamples < 4) err += 1e7;
          err += ((sx - x0) ** 2 + (sy - y0) ** 2) * 18;
          if (err < bestErr) {
            bestErr = err;
            bestX = sx;
            bestY = sy;
          }
        }
      }
      return { x: bestX, y: bestY };
    };

    const framesData = await Promise.all(anim.frame_urls.map(loadImgData));
    let cur = { ...startPt };
    for (let f = startIdx + 1; f < framesData.length; f++) {
      const p1 = trackSinglePoint(framesData[f - 1], framesData[f], cur.x1, cur.y1);
      const nextEntry = { x1: p1.x, y1: p1.y };
      if (bsEffTrackerState.mode === "2pt" && typeof cur.x2 === "number") {
        const p2 = trackSinglePoint(framesData[f - 1], framesData[f], cur.x2, cur.y2);
        nextEntry.x2 = p2.x;
        nextEntry.y2 = p2.y;
      }
      seqMap[f] = nextEntry;
      cur = nextEntry;
    }

    bsEffTrackerState.pointsBySeq[anim.seq_name] = seqMap;
    bsRenderEffectOverlays();
    bsSetStatus(`✅ Автотрекинг завершён (${framesData.length - startIdx} кадр.)! Проверьте ключи стрелками ◀ / ▶.`);
  };

  function bsRenderTrackerOverlaySvg(anim, frameIdx) {
    const svg = document.getElementById("bsEffTrackerSvg");
    const hintEl = document.getElementById("bsEffTrackHint");
    if (!svg) return;
    svg.innerHTML = "";

    const st = bsZoomStates.effects || { z: 1, px: 0, py: 0 };
    const effBox = document.getElementById("bsEffPreviewBox");
    const baseScale = Number(effBox?.dataset.baseScale) || 0.5;
    const totalScale = Math.max(0.05, baseScale * st.z);
    svg.style.transformOrigin = "top left";
    svg.style.width = "800px";
    svg.style.height = "600px";
    svg.style.transform = `translate(${st.px.toFixed(1)}px, ${st.py.toFixed(1)}px) scale(${totalScale.toFixed(4)})`;

    if (bsEffTrackerState.mode === "off") {
      if (hintEl) hintEl.textContent = "";
      return;
    }
    if (hintEl) {
      hintEl.textContent = bsEffTrackerState.mode === "1pt"
        ? "ЛКМ: поставить точку"
        : "ЛКМ: точка A (основание) • ПКМ: точка B (кончик)";
    }

    const track = bsGetInterpolatedTrackForAnim(anim);
    if (!track || !track[frameIdx]) return;
    const pt = track[frameIdx];
    const strokeCol = pt.isKey ? "#00ff88" : "#ffd54f";

    // Компенсируем масштаб просмотра, чтобы точки и линии оставались тонкими при зуме
    const inv = 1 / totalScale;
    const rOuter = (4.2 * inv).toFixed(2);
    const rCore = (1.3 * inv).toFixed(2);
    const swLine = (1.8 * inv).toFixed(2);
    const swRing = (1.2 * inv).toFixed(2);
    const dashLen = (4 * inv).toFixed(1);
    const fSize = (11 * inv).toFixed(1);
    const txtOffX = (6 * inv).toFixed(1);
    const txtOffY = (3.5 * inv).toFixed(1);

    let html = "";
    if (bsEffTrackerState.mode === "2pt" && typeof pt.x2 === "number") {
      html += `<line x1="${pt.x1}" y1="${pt.y1}" x2="${pt.x2}" y2="${pt.y2}" stroke="${strokeCol}" stroke-width="${swLine}" stroke-dasharray="${pt.isKey ? "none" : `${dashLen},${dashLen}`}"/>`;
      html += `<circle cx="${pt.x2}" cy="${pt.y2}" r="${rOuter}" fill="rgba(255,82,82,0.55)" stroke="#fff" stroke-width="${swRing}"/>`;
      html += `<circle cx="${pt.x2}" cy="${pt.y2}" r="${rCore}" fill="#fff"/>`;
      html += `<text x="${pt.x2 + Number(txtOffX)}" y="${pt.y2 + Number(txtOffY)}" fill="#ff8a80" stroke="#000" stroke-width="${(0.6 * inv).toFixed(2)}" paint-order="stroke" font-size="${fSize}" font-weight="bold">B</text>`;
    }
    html += `<circle cx="${pt.x1}" cy="${pt.y1}" r="${rOuter}" fill="rgba(0,230,118,0.55)" stroke="#fff" stroke-width="${swRing}"/>`;
    html += `<circle cx="${pt.x1}" cy="${pt.y1}" r="${rCore}" fill="#fff"/>`;
    html += `<text x="${pt.x1 + Number(txtOffX)}" y="${pt.y1 + Number(txtOffY)}" fill="#69f0ae" stroke="#000" stroke-width="${(0.6 * inv).toFixed(2)}" paint-order="stroke" font-size="${fSize}" font-weight="bold">${bsEffTrackerState.mode === "2pt" ? "A" : "●"}</text>`;
    svg.innerHTML = html;
  }

  window.bsRenderEffectOverlays = function () {
    bsEnsureEffPlaybackLoop();
    const box = document.getElementById("bsEffLayersContainer");
    const sliderEl = document.getElementById("bsEffFrameSlider");
    const labelEl = document.getElementById("bsEffFrameLabel");
    if (!box) return;
    box.innerHTML = "";

    const side = bsEffUnitSide || "A00";
    const baseAnim = bsGetCurrentEffUnitAnim();
    const frameUrls = (baseAnim && Array.isArray(baseAnim.frame_urls) && baseAnim.frame_urls.length) ? baseAnim.frame_urls : [];
    const totalFrames = Math.max(1, frameUrls.length);
    if (bsEffTrackerState.frameIdx >= totalFrames) bsEffTrackerState.frameIdx = 0;
    const fIdx = bsEffTrackerState.frameIdx;

    if (sliderEl) {
      sliderEl.max = String(totalFrames - 1);
      sliderEl.value = String(fIdx);
    }
    if (labelEl) labelEl.textContent = `Кадр ${fIdx + 1}/${totalFrames}`;

    // 1. Подкладываем текущий кадр модельки целевого юнита под эффекты
    const unitFrameSrc = (baseAnim && (frameUrls[fIdx] || baseAnim.data_url)) || "";
    if ((bsEffShowUnit || bsEffDomain === "iso") && unitFrameSrc) {
      const unitImg = document.createElement("img");
      unitImg.src = unitFrameSrc;
      if (bsEffDomain === "iso") {
        unitImg.style.cssText = "position:absolute; left:220px; top:120px; width:360px; height:360px; pointer-events:none; z-index:1;";
      } else {
        unitImg.style.cssText = "position:absolute; left:0; top:0; width:800px; height:600px; pointer-events:none; z-index:1;";
      }
      box.appendChild(unitImg);
    }

    bsRenderTrackerOverlaySvg(baseAnim, fIdx);

    // 2. Поверх накладываем видимые слои эффектов (синхронизируем кадр эффекта с fIdx!)
    const visibleLayers = bsScannedDonorLayers.filter(l => {
      if (!l.visible || !l.data_url) return false;
      if (bsEffDomain === "iso") {
        const tSfx = String(l.target_suffix || l.suffix || "").toUpperCase();
        return !tSfx || tSfx.endsWith(String(bsEffIsoDir));
      }
      if (!bsEffShowUnit) return true;
      const lSide = (l.side || "").toUpperCase();
      return !lSide || lSide === side || lSide === "B00";
    });

    visibleLayers.forEach((lyr) => {
      const effFrames = Array.isArray(lyr.frame_urls) && lyr.frame_urls.length ? lyr.frame_urls : null;
      const effSrc = effFrames ? effFrames[fIdx % effFrames.length] : lyr.data_url;
      const hue = Number(document.getElementById("bsEffHue")?.value) || 0;
      const sat = Number(document.getElementById("bsEffSat")?.value ?? 100);

      const tf = (!bsIsHitEffectLayer(lyr))
        ? bsComputeLayerFrameTransform(lyr, baseAnim, fIdx)
        : {
            dx: (String(lyr.side || "").toUpperCase() === "D00" ? -lyr.dx : lyr.dx),
            dy: lyr.dy,
            rot: (String(lyr.side || "").toUpperCase() === "D00" ? -(Number(lyr.rot) || 0) : (Number(lyr.rot) || 0)),
            scale: Number(lyr.scale) || 1,
          };

      if (lyr.layer_mode === "aura" && unitFrameSrc) {
        const cvs = document.createElement("canvas");
        cvs.width = 800;
        cvs.height = 600;
        cvs.style.cssText = "position:absolute; left:0; top:0; width:800px; height:600px; pointer-events:none; mix-blend-mode:screen; z-index:2;";
        box.appendChild(cvs);

        const effIm = new Image();
        const unitIm = new Image();
        let loaded = 0;
        const drawAuraMask = () => {
          loaded++;
          if (loaded < 2 || !cvs.isConnected) return;
          const ctx = cvs.getContext("2d");
          ctx.clearRect(0, 0, 800, 600);
          ctx.fillStyle = "#000000";
          ctx.fillRect(0, 0, 800, 600);
          ctx.save();
          ctx.filter = `hue-rotate(${hue}deg) saturate(${sat}%)`;
          ctx.translate(400 + tf.dx, 300 + tf.dy);
          ctx.rotate((tf.rot * Math.PI) / 180);
          ctx.scale(tf.scale, tf.scale);
          ctx.drawImage(effIm, -400, -300, 800, 600);
          ctx.restore();
          // Затираем силуэт модельки юнита сплошным чёрным (в режиме screen он полностью невидим)
          ctx.globalCompositeOperation = "destination-out";
          ctx.drawImage(unitIm, 0, 0, 800, 600);
          ctx.globalCompositeOperation = "destination-over";
          ctx.fillStyle = "#000000";
          ctx.fillRect(0, 0, 800, 600);
          ctx.globalCompositeOperation = "source-over";
        };
        effIm.onload = drawAuraMask;
        unitIm.onload = drawAuraMask;
        effIm.src = effSrc;
        unitIm.src = unitFrameSrc;
      } else {
        const img = document.createElement("img");
        img.src = effSrc;
        if (bsEffDomain === "iso") {
          img.style.cssText = "position:absolute; left:220px; top:120px; width:360px; height:360px; pointer-events:none; mix-blend-mode:screen; z-index:2; transform-origin:180px 180px;";
        } else {
          img.style.cssText = "position:absolute; left:0; top:0; width:800px; height:600px; pointer-events:none; mix-blend-mode:screen; z-index:2; transform-origin:400px 300px;";
        }
        img.style.filter = `hue-rotate(${hue}deg) saturate(${sat}%)`;
        img.style.transform = `translate(${tf.dx}px, ${tf.dy}px) rotate(${tf.rot}deg) scale(${tf.scale.toFixed(4)})`;
        box.appendChild(img);
      }
    });
  };

  window.bsSetLayerEnabled = function (idx, val) {
    if (bsScannedDonorLayers[idx]) bsScannedDonorLayers[idx].enabled = val;
  };
  function bsIsHitEffectLayer(lyr) {
    const sfx = (lyr && (lyr.target_suffix || lyr.suffix)) || "";
    return /^(HEFFA|TUCHA|HEFF|TUCH)/i.test(sfx);
  }

  window.bsToggleLayerVisible = function (idx) {
    const target = bsScannedDonorLayers[idx];
    if (!target) return;
    const willShow = !target.visible;
    const isHit = bsIsHitEffectLayer(target);
    const tSide = String(target.side || "").toUpperCase();

    if (willShow) {
      // В каждой группе (атака / попадание) для текущей стороны оставляем активным только 1 выбранный слой (он же идёт на вшивание)
      bsScannedDonorLayers.forEach((lyr, i) => {
        if (bsIsHitEffectLayer(lyr) === isHit) {
          const lSide = String(lyr.side || "").toUpperCase();
          if (!tSide || !lSide || lSide === tSide || lSide === "B00" || tSide === "B00") {
            const active = (i === idx);
            lyr.visible = active;
            lyr.enabled = active;
          }
        }
      });
    } else {
      target.visible = false;
      target.enabled = false;
    }

    bsRenderDonorLayersList();
    bsRenderEffectOverlays();
  };
  window.bsSetLayerOffset = function (idx, axis, val) {
    if (bsScannedDonorLayers[idx]) {
      bsScannedDonorLayers[idx][axis] = Number(val) || 0;
      bsRenderEffectOverlays();
    }
  };

  window.bsAddCustomEffectFile = async function (fileObj) {
    if (!fileObj) return;
    const isIso = (bsEffDomain === "iso");
    const side = isIso ? String(bsEffIsoDir) : (bsEffUnitSide || "A00");
    const defaultTarget = isIso
      ? `${bsEffIsoAction === "MOVE" ? "MOV" : "STO"}2${bsEffIsoDir}`
      : `HMOVA2${side}`;
    const rawStem = (fileObj.name || "CUSTOM").replace(/\.[^.]+$/, "").toUpperCase().replace(/[^A-Z0-9_]/g, "").slice(0, 10) || "CUSTOM";

    const dataUrl = await new Promise((res) => {
      const r = new FileReader();
      r.onload = () => res(r.result);
      r.readAsDataURL(fileObj);
    });

    // Снимаем активность с других эффектов атаки на этой стороне
    bsScannedDonorLayers.forEach(lyr => {
      if (!bsIsHitEffectLayer(lyr)) {
        const lSide = String(lyr.side || "").toUpperCase();
        if (!lSide || lSide === side || lSide === "B00") {
          lyr.visible = false;
          lyr.enabled = false;
        }
      }
    });

    const newLayer = {
      suffix: `FILE:${rawStem}`,
      seq_name: fileObj.name || rawStem,
      side: side,
      frames: 1,
      data_url: dataUrl,
      custom_data_url: dataUrl,
      target_suffix: defaultTarget,
      layer_mode: "cover",
      enabled: true,
      visible: true,
      dx: 0,
      dy: 0,
      scale: 1.0,
      rot: 0,
      frame_urls: null,
    };

    // Нарезаем кадры GIF, если файл анимированный
    if (typeof window.ImageDecoder !== "undefined" && dataUrl.startsWith("data:image/gif")) {
      try {
        const r = await fetch(dataUrl);
        const buf = await r.arrayBuffer();
        const dec = new ImageDecoder({ data: buf, type: "image/gif" });
        await dec.tracks.ready;
        const cnt = dec.tracks.selectedTrack.frameCount || 1;
        newLayer.frames = cnt;
        if (cnt > 1) {
          const cw = dec.tracks.selectedTrack.codedWidth || (isIso ? 360 : 800);
          const ch = dec.tracks.selectedTrack.codedHeight || (isIso ? 360 : 600);
          const cvs = document.createElement("canvas");
          cvs.width = cw;
          cvs.height = ch;
          const ctx = cvs.getContext("2d");
          const urls = [];
          for (let fi = 0; fi < cnt; fi++) {
            const res = await dec.decode({ frameIndex: fi });
            ctx.clearRect(0, 0, cw, ch);
            ctx.drawImage(res.image, 0, 0, cw, ch);
            res.image.close();
            urls.push(cvs.toDataURL("image/png"));
          }
          newLayer.frame_urls = urls;
        }
      } catch (e) {}
    }

    bsScannedDonorLayers.unshift(newLayer);
    bsEffVisible = true;
    bsRenderDonorLayersList();
    bsRenderEffectOverlays();
    bsSetStatus(`✅ Свой эффект «${fileObj.name}» добавлен для стороны ${side} (${newLayer.frames} к.). Настройте позицию/трекер и нажмите «✨ Вшить отмеченные».`);
  };

  function bsRenderDonorLayersList() {
    const listEl = document.getElementById("bsDonorLayersList");
    if (!listEl) return;
    listEl.innerHTML = "";

    const isIso = (bsEffDomain === "iso");
    const side = isIso ? `Напр. ${bsEffIsoDir}` : (bsEffUnitSide || "A00");

    // Верхняя плашка добавления своего эффекта (.gif / .png) с диска
    const addBar = document.createElement("div");
    addBar.style.cssText = "display:flex; align-items:center; justify-content:space-between; gap:6px; background:#1c1929; border:1px dashed #8e44ad; border-radius:5px; padding:5px 7px; font-size:11px;";
    addBar.innerHTML = `
      <span style="color:#d291ff; font-weight:600;">➕ Свой эффект (${side}):</span>
      <label class="bs-slot-dropzone" style="padding:3px 8px; background:#2e2442; border:1px solid #9b59b6; border-radius:4px; cursor:pointer; color:#f3e5ff; font-weight:600; font-size:11px;" title="Загрузить свой .gif или .png эффект с диска">
        📁 Выбрать .gif / .png
        <input type="file" accept=".gif,.png" style="display:none;" onchange="bsAddCustomEffectFile(this.files[0])">
      </label>
    `;
    listEl.appendChild(addBar);

    if (!bsScannedDonorLayers.length) return;

    const itemsToShow = bsScannedDonorLayers
      .map((lyr, idx) => ({ lyr, idx }))
      .filter(({ lyr }) => {
        if (isIso) {
          const sfxCheck = String(lyr.target_suffix || lyr.suffix || "").toUpperCase();
          return !sfxCheck || sfxCheck.endsWith(String(bsEffIsoDir));
        }
        if (!bsEffShowUnit) return true;
        const lSide = (lyr.side || "").toUpperCase();
        return !lSide || lSide === side || lSide === "B00";
      });

    if (!itemsToShow.length) {
      const emptyMsg = document.createElement("div");
      emptyMsg.style.cssText = "font-size:11px; color:#888; padding:4px;";
      emptyMsg.textContent = `Для стороны ${side} слоёв эффектов нет (загрузите .gif/.png выше или выберите другого донора).`;
      listEl.appendChild(emptyMsg);
      return;
    }

    const atkItems = itemsToShow.filter(({ lyr }) => !bsIsHitEffectLayer(lyr));
    const hitItems = itemsToShow.filter(({ lyr }) => bsIsHitEffectLayer(lyr));

    const appendGroup = (titleText, accentColor, groupItems) => {
      if (!groupItems.length) return;
      const hdr = document.createElement("div");
      hdr.style.cssText = `font-size:10px; font-weight:700; color:${accentColor}; padding:3px 2px 1px 2px; border-bottom:1px solid rgba(255,255,255,0.08); margin-top:2px;`;
      hdr.textContent = titleText;
      listEl.appendChild(hdr);

      groupItems.forEach(({ lyr, idx }) => {
        const scPct = Math.round((Number(lyr.scale) || 1) * 100);
        const rotDeg = Math.round(Number(lyr.rot) || 0);
        const origSfx = String(lyr.suffix || "").toUpperCase();
        const isCustomFile = Boolean(lyr.custom_data_url) || origSfx.startsWith("FILE:");
        const lyrSideUp = String(lyr.side || "").toUpperCase();
        const sideTail = origSfx.endsWith("D00") || lyrSideUp === "D00"
          ? "D00"
          : (origSfx.endsWith("A00") || lyrSideUp === "A00" ? "A00" : "B00");

        // Формируем список всех стандартных слотов эффектов для этой стороны/направления
        const baseSlots = isIso
          ? [`STO2${bsEffIsoDir}`, `MOV2${bsEffIsoDir}`]
          : [
              `HMOVA2${sideTail}`,
              `HHITA2${sideTail}`,
              `STILA2${sideTail}`,
              `IDLEA2${sideTail}`,
              `TUCHA1${sideTail}`,
              `HEFFA1${sideTail}`,
              "TUCHA1B00",
              "HEFFA1B00",
            ];
        if (!isCustomFile && origSfx) {
          baseSlots.push(origSfx);
        }
        const uniqueSlots = Array.from(new Set(baseSlots));
        const defaultSlot = isIso
          ? `${bsEffIsoAction === "MOVE" ? "MOV" : "STO"}2${bsEffIsoDir}`
          : `HMOVA2${sideTail === "B00" ? "A00" : sideTail}`;
        const rawTarget = String(lyr.target_suffix || "").toUpperCase();
        const curTarget = (!rawTarget || rawTarget.startsWith("FILE:")) ? defaultSlot : rawTarget;
        if (!uniqueSlots.includes(curTarget)) uniqueSlots.unshift(curTarget);

        const optsHtml = uniqueSlots.map(sOpt => {
          const isOrig = !isCustomFile && (sOpt === origSfx);
          const label = isOrig ? `${sOpt} (родной)` : sOpt;
          return `<option value="${sOpt}" ${sOpt === curTarget ? "selected" : ""}>${label}</option>`;
        }).join("");

        const curLayerMode = lyr.layer_mode === "aura" ? "aura" : "cover";
        const row = document.createElement("div");
        row.style.cssText = `display:flex; flex-direction:column; gap:3px; background:${lyr.visible ? "#2d263d" : "#252534"}; border:1px solid ${lyr.visible ? accentColor : "transparent"}; padding:4px 6px; border-radius:4px; font-size:11px;`;
        row.innerHTML = `
          <div style="display:flex; align-items:center; gap:4px;">
            <button type="button" style="padding:2px 5px; font-size:11px; opacity:${lyr.visible ? "1" : "0.4"}; border-color:${lyr.visible ? accentColor : "#3f3f55"};" onclick="bsToggleLayerVisible(${idx})" title="Выбрать для показа и вшивания (макс. 1 в группе)">👁️</button>
            <span style="color:#e0d0ff; font-weight:600; white-space:nowrap;" title="Исходный слой донора: ${lyr.seq_name}">${origSfx} (${lyr.frames}к)</span>
            <span style="color:#888;">→</span>
            <select onchange="bsSetLayerTargetSuffix(${idx}, this.value)" title="В какой слот целевого юнита записать этот эффект" style="flex:1; min-width:88px; padding:1px 3px; font-size:10px; background:#1c1c28; color:#9be7ff; border:1px solid #3f3f55; border-radius:3px;">
              ${optsHtml}
            </select>
          </div>
          <div style="display:flex; align-items:center; justify-content:space-between; gap:4px;">
            <div style="display:inline-flex; border:1px solid #3f3f55; border-radius:4px; overflow:hidden; flex-shrink:0;" title="Слой эффекта:&#10;• Покрытие — стандартно поверх юнита&#10;• Аура — вырезает модельку юнита чёрным фоном, оставляя свечение только за её пределами">
              <button type="button" onclick="bsSetLayerMode(${idx}, 'cover')" style="padding:1px 6px; font-size:10px; border:none; border-radius:0; background:${curLayerMode === "cover" ? "#4a3b69" : "#1c1c28"}; color:${curLayerMode === "cover" ? "#fff" : "#888"};">Покрытие</button>
              <button type="button" onclick="bsSetLayerMode(${idx}, 'aura')" style="padding:1px 6px; font-size:10px; border:none; border-left:1px solid #3f3f55; border-radius:0; background:${curLayerMode === "aura" ? "#1e5e4e" : "#1c1c28"}; color:${curLayerMode === "aura" ? "#58d68d" : "#888"};">Аура</button>
            </div>
            <div style="display:flex; align-items:center; gap:4px;">
              <span id="bsEffRotTag_${idx}" style="font-size:10px; color:#58d68d; min-width:30px; text-align:right;" title="Угол наклона (Alt + ПКМ и тянуть на экране просмотра)">${rotDeg}°</span>
              <span id="bsEffScaleTag_${idx}" style="font-size:10px; color:#f1c40f; min-width:32px; text-align:right;" title="Масштаб слоя (Alt + колесо мыши на экране просмотра)">${scPct}%</span>
              <input type="number" id="bsEffDxInp_${idx}" value="${lyr.dx || 0}" style="width:44px; padding:1px 2px; text-align:center; font-size:11px;" title="dX" oninput="bsSetLayerOffset(${idx}, 'dx', this.value)">
              <input type="number" id="bsEffDyInp_${idx}" value="${lyr.dy || 0}" style="width:44px; padding:1px 2px; text-align:center; font-size:11px;" title="dY" oninput="bsSetLayerOffset(${idx}, 'dy', this.value)">
              <button type="button" style="padding:1px 4px; font-size:10px;" onclick="bsResetEffectLayerTransform(${idx})" title="Сбросить позицию, поворот и размер слоя (0, 0, 0°, 100%)">↺</button>
            </div>
          </div>
        `;
        listEl.appendChild(row);
      });
    };

    appendGroup("⚔️ Эффекты юнита (глаз = показ и вшивание, 1 на выбор)", "#d291ff", atkItems);
    appendGroup("💥 Эффекты попадания — HEFFA / TUCHA (глаз = показ и вшивание, 1 на выбор)", "#f39c12", hitItems);
  }

  window.bsSetLayerMode = function (idx, mode) {
    if (!bsScannedDonorLayers[idx]) return;
    bsScannedDonorLayers[idx].layer_mode = mode === "aura" ? "aura" : "cover";
    bsRenderDonorLayersList();
    bsRenderEffectOverlays();
  };

  window.bsSetLayerTargetSuffix = function (idx, val) {
    if (bsScannedDonorLayers[idx]) {
      bsScannedDonorLayers[idx].target_suffix = String(val || "").trim().toUpperCase();
      bsRenderDonorLayersList();
      bsRenderEffectOverlays();
    }
  };

  window.bsScanDonorEffects = async function () {
    const donor = (document.getElementById("bsEffDonorUid")?.value || "").trim().toUpperCase();
    if (!donor) { await bsAlert("Введите ID юнита-донора!"); return; }
    const isIsoEff = (bsEffDomain === "iso");
    bsSetStatus(`⏳ Сканируем слои эффектов ${isIsoEff ? "ГК (IsoUnit.ff)" : "боя"} у ${donor}...`);
    const resp = await fetch(isIsoEff ? `/api/scan_iso_donor/${donor}` : `/api/scan_donor/${donor}`);
    const data = await resp.json();
    if (!data.ok) { bsSetStatus(data.message || "Ошибка сканирования"); return; }

    // По умолчанию предпросмотр и вшивание всех слоёв (A00 и D00) выключены — пользователь включает нужный слой глазом
    bsScannedDonorLayers = (data.layers || []).map(l => {
      const sfxUp = String(l.suffix || "").toUpperCase();
      return { ...l, target_suffix: sfxUp, layer_mode: "cover", enabled: false, visible: false, dx: 0, dy: 0, scale: 1.0, rot: 0, frame_urls: null };
    });
    bsEffVisible = true;

    // Асинхронно нарезаем покадровые PNG из GIF/WEBP слоёв эффектов для синхронного рендера и режима «Аура»
    (async () => {
      if (typeof window.ImageDecoder === "undefined") return;
      for (const lyr of bsScannedDonorLayers) {
        if (!lyr.data_url) continue;
        const mMime = lyr.data_url.match(/^data:(image\/(?:gif|webp));base64,/i);
        if (!mMime) continue;
        try {
          const r = await fetch(lyr.data_url);
          const buf = await r.arrayBuffer();
          const dec = new ImageDecoder({ data: buf, type: mMime[1].toLowerCase() });
          await dec.tracks.ready;
          const cnt = dec.tracks.selectedTrack.frameCount || 1;
          if (cnt <= 1) continue;
          const cw = dec.tracks.selectedTrack.codedWidth || 800;
          const ch = dec.tracks.selectedTrack.codedHeight || 600;
          const cvs = document.createElement("canvas");
          cvs.width = cw;
          cvs.height = ch;
          const ctx = cvs.getContext("2d");
          const urls = [];
          for (let fi = 0; fi < cnt; fi++) {
            const res = await dec.decode({ frameIndex: fi });
            ctx.clearRect(0, 0, cw, ch);
            ctx.drawImage(res.image, 0, 0, cw, ch);
            res.image.close();
            urls.push(cvs.toDataURL("image/png"));
          }
          lyr.frame_urls = urls;
        } catch (e) {}
      }
      bsRenderEffectOverlays();
    })();

    const listEl = document.getElementById("bsDonorLayersList");
    if (!bsScannedDonorLayers.length) {
      bsRenderDonorLayersList();
      if (listEl) {
        const noNote = document.createElement("div");
        noNote.style.cssText = "font-size:12px; color:#888;";
        noNote.textContent = `У ${donor} нет слоёв эффектов (только тело и тень).`;
        listEl.appendChild(noNote);
      }
      bsRenderEffectOverlays();
      bsSetStatus(`У ${donor} не найдено слоёв эффектов.`);
      return;
    }

    bsRenderDonorLayersList();
    bsRenderEffectOverlays();
    bsSetStatus(`✅ Найдено слоёв эффектов у ${donor}: ${bsScannedDonorLayers.length}. Отметьте нужные и подгоните dX/dY!`);
  };

  window.bsTransferEffect = async function (clearOnly) {
    const uid = (document.getElementById("bsTargetUid")?.value || "G000UU9001").trim().toUpperCase();
    const donor = clearOnly ? "" : (document.getElementById("bsEffDonorUid")?.value || "").trim().toUpperCase();
    const activeLayers = clearOnly ? [] : bsScannedDonorLayers.filter(l => Boolean(l.visible));
    if (!clearOnly && !activeLayers.length) {
      await bsAlert("Включите значок глаза (👁️) у нужного эффекта атаки и/или попадания перед вшиванием!");
      return;
    }
    const isIsoEff = (bsEffDomain === "iso");
    if (isIsoEff && !clearOnly) {
      try {
        const chkResp = await fetch("/api/check_iso_exe_patch");
        const chkData = await chkResp.json();
        if (!chkData || !chkData.ok || chkData.status === "unknown_exe") {
          const unsupMsg = (chkData && chkData.message) || "Версия Discipl2.exe не поддерживается для автоматического патча эффектов глобальной карты.";
          bsSetStatus("❌ " + unsupMsg);
          await bsAlert("❌ " + unsupMsg);
          return;
        }
        if (chkData.status === "needs_patch") {
          const confirmed = await bsConfirm(
            "Обнаружена не модифицированная версия игры.\n\n" +
            "Эффекты глобальной карты не работают у всех юнитов на стандартной версии, " +
            "за исключением разрешённого списка юнитов.\n\n" +
            "Будет предпринята попытка установить патч для Discipl2.exe (оригинал сохранится в нестираемом нулевом бэкапе).\n\n" +
            "Продолжить?",
            "Патч эффектов глобальной карты",
            false
          );
          if (!confirmed) {
            bsSetStatus("Отменено пользователем: патч Discipl2.exe и вшивание эффектов ГК не выполнены.");
            return;
          }
          bsSetStatus("⏳ Создаём нулевой бэкап и устанавливаем патч для Discipl2.exe...");
          const patchResp = await fetch("/api/apply_iso_exe_patch", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: "{}"
          });
          const patchData = await patchResp.json();
          if (!patchResp.ok || !patchData.ok) {
            const errMsg = patchData.message || "Не удалось применить патч к Discipl2.exe.";
            bsSetStatus("❌ " + errMsg);
            await bsAlert("❌ " + errMsg);
            return;
          }
        }
      } catch (e) {
        const errMsg = "Ошибка проверки/патча Discipl2.exe: " + (e?.message || e);
        bsSetStatus("❌ " + errMsg);
        await bsAlert("❌ " + errMsg);
        return;
      }
    }
    bsSetStatus(clearOnly ? "⏳ Очищаем эффекты..." : `⏳ Вшиваем выбранные слои ${isIsoEff ? "ГК (IsoUnit.ff)" : ""} в ${uid}...`);
    const resp = await fetch(isIsoEff ? "/api/transfer_iso_effect" : "/api/transfer_effect", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        target_uid: uid,
        donor_uid: donor,
        effect_placement: "donor",
        hue_deg: Number(document.getElementById("bsEffHue")?.value) || 0,
        sat_pct: Number(document.getElementById("bsEffSat")?.value ?? 100),
        layers: activeLayers.map(lyr => ({ ...lyr, enabled: true })).map(lyr => {
          const isD00 = String(lyr.side || "").toUpperCase() === "D00";
          const anim = bsGetCurrentEffUnitAnim();
          if (!bsIsHitEffectLayer(lyr) && bsEffTrackerState.mode !== "off" && anim) {
            const total = (anim.frame_urls && anim.frame_urls.length) || 1;
            const track = bsGetInterpolatedTrackForAnim(anim);
            if (track && total > 0) {
              const keyframes = [];
              for (let f = 0; f < total; f++) {
                const tf = bsComputeLayerFrameTransform(lyr, anim, f);
                keyframes.push({
                  dx: isD00 ? -tf.dx : tf.dx,
                  dy: tf.dy,
                  rot: isD00 ? -tf.rot : tf.rot,
                  scale: tf.scale,
                });
              }
              return { ...lyr, keyframes };
            }
          }
          return lyr;
        }),
      })
    });
    const data = await resp.json();
    bsSetStatus(data.message);
    await bsAlert(data.message);
    bsLoadTargetUnitPreview();
  };
  let bsTargetUnitAnims = [];
  let bsTargetIsoAnims = [];
  let bsTargetPreviewDomain = "battle";
  let bsSelectedTargetSeq = "";
  let bsActiveTargetItem = null;
  let bsTargetIsPlaying = true;

  window.bsSwitchTargetPreviewDomain = function (domain) {
    bsTargetPreviewDomain = domain === "iso" ? "iso" : "battle";
    const btnB = document.getElementById("bsTargetModeBtnBattle");
    const btnI = document.getElementById("bsTargetModeBtnIso");
    if (btnB) {
      const act = bsTargetPreviewDomain === "battle";
      btnB.style.borderColor = act ? "#f1c40f" : "#3f3f55";
      btnB.style.color = act ? "#f1c40f" : "#fff";
      btnB.style.background = act ? "rgba(241,196,15,0.12)" : "#262635";
    }
    if (btnI) {
      const act = bsTargetPreviewDomain === "iso";
      btnI.style.borderColor = act ? "#48c9b0" : "#3f3f55";
      btnI.style.color = act ? "#48c9b0" : "#fff";
      btnI.style.background = act ? "rgba(72,201,176,0.14)" : "#262635";
    }
    bsRenderTargetPreviewDomain();
  };

  function bsRenderTargetPreviewDomain() {
    const tabsEl = document.getElementById("bsTargetAnimTabs");
    const imgEl = document.getElementById("bsTargetUnitPreviewImg");
    const phEl = document.getElementById("bsTargetUnitPlaceholder");
    const scrubBox = document.getElementById("bsTargetScrubberBox");
    if (!tabsEl || !imgEl || !phEl) return;

    tabsEl.innerHTML = "";
    const list = bsTargetPreviewDomain === "iso" ? bsTargetIsoAnims : bsTargetUnitAnims;
    if (!list.length) {
      imgEl.style.display = "none";
      if (scrubBox) scrubBox.style.display = "none";
      phEl.style.display = "block";
      phEl.textContent = bsTargetPreviewDomain === "iso"
        ? "В IsoUnit.ff нет анимаций глобальной карты для этого юнита"
        : "В BatUnits.ff нет боевых анимаций для этого юнита";
      return;
    }

    list.forEach(a => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.dataset.seq = a.seq_name;
      btn.style.cssText = "padding:2px 5px; font-size:10px; display:inline-flex; align-items:center; gap:4px;";
      btn.onclick = () => bsSelectTargetUnitAnim(a.seq_name);

      const sfx = String(a.suffix || "").toUpperCase();
      const actNames = { STIL: "Стойка", IDLE: "Ожидание", HMOV: "Атака", HHIT: "Урон", TUCH: "Попадание (цель)", HEFF: "Попадание (область)", STOP: "Покой (ГК)", MOVE: "Движение (ГК)", SSTO: "Тень покоя (ГК)", SMOV: "Тень движения (ГК)" };
      const sideNames = { A00: "сторона атаки", D00: "сторона защиты", B00: "обе стороны" };
      const actPart = actNames[sfx.slice(0, 4)] || sfx.slice(0, 4);
      const kindPart = sfx[4] === "S" ? "тень" : (sfx[5] === "2" || /^(TUCH|HEFF)/.test(sfx) ? "эффект слой " + (sfx[5] || "1") : "основная модель");
      const sidePart = sideNames[sfx.slice(6, 9)] || "";
      btn.title = `${sfx}: ${actPart} — ${kindPart}${sidePart ? ` (${sidePart})` : ""}`;

      const lblSpan = document.createElement("span");
      lblSpan.textContent = `${a.suffix} (${a.frames})`;

      const delSpan = document.createElement("span");
      delSpan.textContent = "×";
      delSpan.title = `Удалить анимацию ${a.suffix}`;
      delSpan.style.cssText = "color:#ff7675; font-weight:700; font-size:12px; line-height:1; padding:0 2px; border-radius:3px;";
      delSpan.onmouseenter = () => { delSpan.style.background = "rgba(231,76,60,0.28)"; };
      delSpan.onmouseleave = () => { delSpan.style.background = "transparent"; };
      delSpan.onclick = (e) => {
        e.stopPropagation();
        bsDeleteTargetUnitAnim(a.seq_name, a.suffix);
      };

      btn.appendChild(lblSpan);
      btn.appendChild(delSpan);
      tabsEl.appendChild(btn);
    });

    const pref = list.find(a => a.seq_name === bsSelectedTargetSeq)
      || list.find(a => a.suffix === "STILA1A00" || a.suffix === "STOP0")
      || list[0];
    if (pref) bsSelectTargetUnitAnim(pref.seq_name);
  }

  window.bsScrubTargetAnimFrame = function (val) {
    if (!bsActiveTargetItem || !bsActiveTargetItem.frame_urls || !bsActiveTargetItem.frame_urls.length) return;
    const total = bsActiveTargetItem.frame_urls.length;
    const idx = Math.max(1, Math.min(total, Number(val) || 1));
    bsTargetIsPlaying = false;
    const imgEl = document.getElementById("bsTargetUnitPreviewImg");
    const rng = document.getElementById("bsTargetFrameRange");
    const lbl = document.getElementById("bsTargetFrameLabel");
    const playBtn = document.getElementById("bsTargetPlayBtn");
    if (imgEl) imgEl.src = bsActiveTargetItem.frame_urls[idx - 1];
    if (rng) rng.value = idx;
    if (lbl) lbl.textContent = `${idx} / ${total}`;
    if (playBtn) playBtn.textContent = "▶️";
  };

  window.bsStepTargetAnimFrame = function (delta) {
    if (!bsActiveTargetItem || !bsActiveTargetItem.frame_urls || !bsActiveTargetItem.frame_urls.length) return;
    const total = bsActiveTargetItem.frame_urls.length;
    const rng = document.getElementById("bsTargetFrameRange");
    const cur = bsTargetIsPlaying ? 1 : (Number(rng?.value) || 1);
    let next = cur + delta;
    if (next < 1) next = total;
    if (next > total) next = 1;
    bsScrubTargetAnimFrame(next);
  };

  window.bsToggleTargetAnimPlay = function () {
    if (!bsActiveTargetItem) return;
    const imgEl = document.getElementById("bsTargetUnitPreviewImg");
    const lbl = document.getElementById("bsTargetFrameLabel");
    const playBtn = document.getElementById("bsTargetPlayBtn");
    if (bsTargetIsPlaying) {
      bsScrubTargetAnimFrame(document.getElementById("bsTargetFrameRange")?.value || 1);
    } else {
      bsTargetIsPlaying = true;
      if (imgEl) imgEl.src = bsActiveTargetItem.data_url;
      if (lbl) lbl.textContent = `Авто (${(bsActiveTargetItem.frame_urls || []).length})`;
      if (playBtn) playBtn.textContent = "⏸️";
    }
  };

  window.bsDeleteTargetUnitAnim = async function (seqName, suffix) {
    const uid = (document.getElementById("bsTargetUid")?.value || "G000UU9001").trim().toUpperCase();
    const areaName = bsTargetPreviewDomain === "iso" ? "глобальной карты (IsoUnit.ff)" : "боя (BatUnits.ff)";
    if (!(await bsConfirm(`Удалить анимацию «${suffix}» (${seqName}) у юнита ${uid} из ${areaName}?`, "Удаление анимации", true))) {
      return;
    }
    bsSetStatus(`⏳ Удаляем анимацию ${suffix} у ${uid}...`);
    try {
      const resp = await fetch("/api/delete_unit_anim", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          target_uid: uid,
          seq_name: seqName,
          domain: bsTargetPreviewDomain,
        })
      });
      const data = await resp.json();
      if (!resp.ok || !data.ok) {
        throw new Error(data.message || `Ошибка сервера HTTP ${resp.status}`);
      }
      bsSetStatus(`✅ ${data.message}`);
      await bsLoadTargetUnitPreview();
    } catch (err) {
      const msg = "❌ Ошибка удаления анимации: " + (err?.message || err);
      bsSetStatus(msg);
      await bsAlert(msg);
    }
  };

  window.bsSelectTargetUnitAnim = function (seqName) {
    bsSelectedTargetSeq = seqName;
    const list = bsTargetPreviewDomain === "iso" ? bsTargetIsoAnims : bsTargetUnitAnims;
    const item = list.find(a => a.seq_name === seqName) || list[0];
    const imgEl = document.getElementById("bsTargetUnitPreviewImg");
    const phEl = document.getElementById("bsTargetUnitPlaceholder");
    const scrubBox = document.getElementById("bsTargetScrubberBox");
    const rng = document.getElementById("bsTargetFrameRange");
    const lbl = document.getElementById("bsTargetFrameLabel");
    const playBtn = document.getElementById("bsTargetPlayBtn");
    if (!item || !imgEl) return;

    bsActiveTargetItem = item;
    bsTargetIsPlaying = true;
    if (item.is_iso) {
      imgEl.style.width = "100%";
      imgEl.style.height = "100%";
      imgEl.style.objectFit = "contain";
      if (typeof bsFitCenterStage === "function") bsFitCenterStage();
    } else {
      imgEl.style.width = "800px";
      imgEl.style.height = "600px";
      imgEl.style.objectFit = "fill";
      if (typeof bsFitCenterStage === "function") bsFitCenterStage();
    }
    imgEl.src = item.data_url;
    imgEl.style.display = "block";
    if (phEl) phEl.style.display = "none";

    const fUrls = item.frame_urls || [];
    if (scrubBox && rng && lbl) {
      if (fUrls.length > 1) {
        scrubBox.style.display = "flex";
        rng.min = 1;
        rng.max = fUrls.length;
        rng.value = 1;
        lbl.textContent = `Авто (${fUrls.length})`;
        if (playBtn) playBtn.textContent = "⏸️";
      } else {
        scrubBox.style.display = "none";
      }
    }

    bsRenderSoundKeysTrack();

    document.querySelectorAll("#bsTargetAnimTabs button").forEach(b => {
      const active = b.dataset.seq === item.seq_name;
      b.style.borderColor = active ? "#f1c40f" : "#3f3f55";
      b.style.color = active ? "#f1c40f" : "#fff";
    });
  };

  let bsSoundKeysState = { begin_atk: 1, end_atk: 2, begin_hit: 1, end_hit: 0 };
  const BS_KEY_DEFS = [
    { field: "begin_atk", short: "А1", title: "Атака ключ-1 (begin_atk)", color: "#f39c12", inputId: "bsSndBegAtk" },
    { field: "end_atk",   short: "А2", title: "Атака ключ-2 (end_atk)",   color: "#e67e22", inputId: "bsSndEndAtk" },
    { field: "begin_hit", short: "У1", title: "Удар ключ-1 (begin_hit)",  color: "#e74c3c", inputId: "bsSndBegHit" },
    { field: "end_hit",   short: "У2", title: "Удар ключ-2 (end_hit)",    color: "#9b59b6", inputId: "bsSndEndHit" },
  ];

  function bsSyncSoundKeysToInputs() {
    BS_KEY_DEFS.forEach(kd => {
      const inp = document.getElementById(kd.inputId);
      if (inp) inp.value = bsSoundKeysState[kd.field];
    });
    const rEl = document.getElementById("bsSoundKeysReadout");
    if (rEl) {
      rEl.innerHTML =
        `<span style="color:#f39c12;">А1:${bsSoundKeysState.begin_atk}</span> ` +
        `<span style="color:#e67e22;">А2:${bsSoundKeysState.end_atk}</span> | ` +
        `<span style="color:#e74c3c;">У1:${bsSoundKeysState.begin_hit}</span> ` +
        `<span style="color:#c39bd3;">У2:${bsSoundKeysState.end_hit}</span>`;
    }
  }

  window.bsRenderSoundKeysTrack = function () {
    const panel = document.getElementById("bsSoundKeysPanel");
    const track = document.getElementById("bsSoundKeysTrack");
    if (!panel || !track) return;

    const item = bsActiveTargetItem;
    const fUrls = (item && item.frame_urls) || [];
    const sfx = (item && item.suffix) || "";
    const isHitEff = /^(HEFF|TUCH)/i.test(sfx);
    const isKeyable = !item?.is_iso && fUrls.length > 1 && (/^(HMOV|ATTA|MAGA)/i.test(sfx) || isHitEff);
    if (!isKeyable) {
      panel.style.display = "none";
      return;
    }

    const activeDefs = isHitEff
      ? BS_KEY_DEFS.filter(k => k.field === "begin_hit" || k.field === "end_hit")
      : BS_KEY_DEFS;

    panel.style.display = "flex";
    track.style.height = isHitEff ? "30px" : "54px";
    const total = fUrls.length;
    track.innerHTML = "";

    // Горизонтальные разделители дорожек ключей
    const sepYs = [];
    if (isHitEff) {
      sepYs.push(14);
    } else {
      sepYs.push(13, 27, 40);
    }
    sepYs.forEach(yPos => {
      const hLine = document.createElement("div");
      hLine.style.cssText = `position:absolute; left:0; right:0; top:${yPos}px; height:1px; background:#1c1c28; pointer-events:none;`;
      track.appendChild(hLine);
    });

    // Деления кадров 0..total (0 слева = ключ отключён)
    for (let f = 0; f <= total; f++) {
      const pct = (f / total) * 100;
      const tick = document.createElement("div");
      tick.style.cssText = `position:absolute; left:${pct}%; top:0; bottom:0; width:1px; background:${f === 0 ? "#555" : "#252534"}; pointer-events:none;`;
      track.appendChild(tick);
    }

    activeDefs.forEach((kd, idx) => {
      const rawVal = Number(bsSoundKeysState[kd.field]) || 0;
      const clamped = Math.max(0, Math.min(total, rawVal));
      const pct = (clamped / total) * 100;
      const rowTop = isHitEff ? (2 + idx * 14) : (1 + idx * 13);

      const guide = document.createElement("div");
      guide.style.cssText = `position:absolute; left:${pct}%; top:0; bottom:0; width:1px; background:${kd.color}; opacity:0.45; pointer-events:none; z-index:${5 + idx};`;
      track.appendChild(guide);

      const pin = document.createElement("div");
      pin.textContent = kd.short;
      pin.title = `${kd.title}: кадр ${rawVal} (тяните влево/вправо)`;
      pin.style.cssText =
        `position:absolute; left:${pct}%; top:${rowTop}px; transform:translateX(-50%);` +
        `padding:0 4px; height:11px; line-height:10px; font-size:9px; font-weight:700; color:#fff;` +
        `background:${kd.color}; border:1px solid #111; border-radius:3px; cursor:ew-resize; z-index:${10 + idx};`;

      pin.addEventListener("mousedown", (e) => {
        e.preventDefault();
        e.stopPropagation();
        document.body.style.cursor = "ew-resize";

        const onMove = (mv) => {
          const rect = track.getBoundingClientRect();
          if (!rect.width) return;
          const ratio = Math.max(0, Math.min(1, (mv.clientX - rect.left) / rect.width));
          const frameNum = Math.round(ratio * total);
          bsSoundKeysState[kd.field] = frameNum;
          const nextPct = `${(frameNum / total) * 100}%`;
          pin.style.left = nextPct;
          guide.style.left = nextPct;
          pin.title = `${kd.title}: кадр ${frameNum}`;
          bsSyncSoundKeysToInputs();
          if (frameNum >= 1) {
            bsScrubTargetAnimFrame(frameNum);
          }
        };

        const onUp = () => {
          document.body.style.cursor = "";
          window.removeEventListener("mousemove", onMove);
          window.removeEventListener("mouseup", onUp);
          bsRenderSoundKeysTrack();
        };

        window.addEventListener("mousemove", onMove);
        window.addEventListener("mouseup", onUp);
      });

      track.appendChild(pin);
    });

    bsSyncSoundKeysToInputs();
  };

  window.bsSaveSoundKeysOnly = async function (btnEl) {
    const uid = (document.getElementById("bsTargetUid")?.value || "G000UU9001").trim().toUpperCase();
    const origTxt = btnEl ? btnEl.textContent : "";
    if (btnEl) {
      btnEl.disabled = true;
      btnEl.textContent = "⏳...";
    }
    try {
      const resp = await fetch("/api/save_unit_sounds", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          target_uid: uid,
          entry: {
            begin_atk: Number(bsSoundKeysState.begin_atk) || 0,
            end_atk: Number(bsSoundKeysState.end_atk) || 0,
            begin_hit: Number(bsSoundKeysState.begin_hit) || 0,
            end_hit: Number(bsSoundKeysState.end_hit) || 0,
          }
        })
      });
      const data = await resp.json();
      bsSetStatus(data.message || `Ключи звуков для ${uid} перезаписаны в Battle.wdt!`);
      await bsAlert(data.message || `Ключи звуков для ${uid} перезаписаны в Battle.wdt!`);
    } catch (err) {
      await bsAlert("Ошибка сохранения ключей: " + (err?.message || err));
    } finally {
      if (btnEl) {
        btnEl.disabled = false;
        btnEl.textContent = origTxt;
      }
    }
  };

  window.bsLoadTargetUnitPreview = async function () {
    const uid = (document.getElementById("bsTargetUid")?.value || "G000UU9001").trim().toUpperCase();
    const titleEl = document.getElementById("bsTargetPreviewTitle");
    if (titleEl) titleEl.textContent = uid;
    const tabsEl = document.getElementById("bsTargetAnimTabs");
    const imgEl = document.getElementById("bsTargetUnitPreviewImg");
    const phEl = document.getElementById("bsTargetUnitPlaceholder");
    if (!tabsEl || !imgEl || !phEl) return;
    tabsEl.innerHTML = "";
    imgEl.style.display = "none";
    phEl.style.display = "block";
    phEl.textContent = `⏳ Загружаем анимации ${uid} из игры...`;

    try {
      const sResp = await fetch(`/api/unit_sounds/${uid}`);
      const sData = await sResp.json();
      if (sData && sData.ok && sData.entry) {
        bsSoundKeysState = {
          begin_atk: Number(sData.entry.begin_atk ?? 1),
          end_atk: Number(sData.entry.end_atk ?? 2),
          begin_hit: Number(sData.entry.begin_hit ?? 1),
          end_hit: Number(sData.entry.end_hit ?? 0),
        };
        bsSyncSoundKeysToInputs();
      }
    } catch (e) {}

    const resp = await fetch(`/api/unit_preview/${uid}`);
    const data = await resp.json();
    if (!data.ok) {
      phEl.textContent = `Ошибка загрузки анимаций для ${uid}`;
      return;
    }
    bsTargetUnitAnims = data.anims || [];
    bsTargetIsoAnims = data.iso_anims || [];
    bsRenderTargetPreviewDomain();
    if (typeof bsRenderEffectOverlays === "function") bsRenderEffectOverlays();
  };

  window.bsExportTargetUnitPack = async function (btnEl) {
    const uid = (document.getElementById("bsTargetUid")?.value || "G000UU9001").trim().toUpperCase();
    const dom = bsTargetPreviewDomain === "iso" ? "iso" : "battle";
    const sizeLabel = dom === "iso" ? "360×360 (Глобальная карта)" : "800×600 (Бой)";
    const origTxt = btnEl ? btnEl.textContent : "";

    if (btnEl) {
      btnEl.disabled = true;
      btnEl.textContent = "⏳ Извлечение...";
    }
    bsSetStatus(`⏳ Извлекаем пак GIF ${sizeLabel} для ${uid}...`);
    try {
      const resp = await fetch(`/api/export_unit_pack/${dom}/${encodeURIComponent(uid)}`);
      const data = await resp.json();
      if (!resp.ok || !data.ok) {
        throw new Error(data.message || `Ошибка сервера HTTP ${resp.status}`);
      }
      if (!data.count) {
        const emptyMsg = `У юнита ${uid} не найдено анимаций в разделе «${sizeLabel}».`;
        bsSetStatus(emptyMsg);
        await bsAlert(emptyMsg);
        return;
      }
      const okMsg =
        `✅ Извлечено GIF-анимаций: ${data.count} шт. (${sizeLabel})\n` +
        `Папка: ${data.folder}`;
      bsSetStatus(`✅ Извлечено ${data.count} GIF (${sizeLabel}) в ${data.folder}`);
      await bsAlert(okMsg);
    } catch (err) {
      const errMsg = "❌ Ошибка извлечения пака: " + (err?.message || err);
      bsSetStatus(errMsg);
      await bsAlert(errMsg);
    } finally {
      if (btnEl) {
        btnEl.disabled = false;
        btnEl.textContent = origTxt;
      }
    }
  };

  let bsCurrent2DSide = "A00";
  let bsActive2DSlotKey = "";
  let bsBatCustomShadowMode = false;
  const bs2DSlotFrames = {
    STIL_A00: "", ATKA_A00: "", HITA_A00: "",
    STIL_D00: "", ATKA_D00: "", HITA_D00: "",
  };
  const bs2DSlotNames = {};
  const bs2DShadowFrames = {
    STIL_A00: "", ATKA_A00: "", HITA_A00: "",
    STIL_D00: "", ATKA_D00: "", HITA_D00: "",
  };
  const bs2DShadowNames = {};

  window.bsSetBatCustomShadowMode = function (isCustom) {
    bsBatCustomShadowMode = Boolean(isCustom);
    const bA = document.getElementById("bsBtnBatShadAuto");
    const bC = document.getElementById("bsBtnBatShadCustom");
    if (bA) {
      bA.style.borderColor = !bsBatCustomShadowMode ? "#48c9b0" : "#3f3f55";
      bA.style.color = !bsBatCustomShadowMode ? "#48c9b0" : "#fff";
    }
    if (bC) {
      bC.style.borderColor = bsBatCustomShadowMode ? "#48c9b0" : "#3f3f55";
      bC.style.color = bsBatCustomShadowMode ? "#48c9b0" : "#fff";
    }
    bsRenderBat2DSlots();
    bsOnBatShadowOffsetChange();
  };

  window.bsLoad2DShadowSlot = async function (slotBase, fileObj) {
    if (!fileObj) return;
    const key = `${slotBase}_${bsCurrent2DSide}`;
    const b64 = await new Promise((res) => {
      const r = new FileReader();
      r.onload = () => res(r.result);
      r.readAsDataURL(fileObj);
    });
    bs2DShadowFrames[key] = b64;
    bs2DShadowNames[key] = fileObj.name || `${key}_SHAD.gif`;
    bsRenderBat2DSlots();
    if (bsActive2DSlotKey === key && bs2DSlotFrames[key]) {
      bsShow2DDataUrl(key, bs2DSlotFrames[key], "");
    }
    bsSetStatus(`🌑 Загружена своя тень для ${key}: ${fileObj.name}`);
  };
  const bs2DSlotTransforms = {
    STIL_A00: { dx: 0, dy: 0, scale: 1.0 },
    ATKA_A00: { dx: 0, dy: 0, scale: 1.0 },
    HITA_A00: { dx: 0, dy: 0, scale: 1.0 },
    STIL_D00: { dx: 0, dy: 0, scale: 1.0 },
    ATKA_D00: { dx: 0, dy: 0, scale: 1.0 },
    HITA_D00: { dx: 0, dy: 0, scale: 1.0 },
  };
  const bsIso2DSlotTransforms = {};
  const BS_BAT_2D_DEFS = [
    { code: "STIL", label: "🧍 Стойка (STIL)", title: "Примерить стойку" },
    { code: "ATKA", label: "⚔️ Атака (ATKA)", title: "Примерить атаку" },
    { code: "HITA", label: "💥 Урон (HITA)",   title: "Примерить урон" },
  ];

  function bsRenderBat2DSlots() {
    const box = document.getElementById("bsBat2DSlotsBox");
    if (!box) return;
    box.innerHTML = "";
    BS_BAT_2D_DEFS.forEach(item => {
      const key = `${item.code}_${bsCurrent2DSide}`;
      const isLoaded = Boolean(bs2DSlotFrames[key]);
      const fname = bs2DSlotNames[key] || (isLoaded ? `${key}.gif` : "Не выбран");
      const eyeId = `bsEye2D_${item.code}`;
      const isEyeActive = (bsActiveStageEyeId === eyeId);
      const row = document.createElement("div");
      row.className = "bs-row";
      row.innerHTML = `
        <label style="min-width:105px; font-size:11px; color:${isLoaded ? "#f1c40f" : "#b8b8c8"};">${isLoaded ? "✅ " : ""}${item.label}:</label>
        <label class="bs-slot-dropzone" style="flex:1; min-width:0; display:flex; align-items:center; gap:5px; background:#262635; border:1px solid ${isLoaded ? "#b7950b" : "#3f3f55"}; border-radius:4px; padding:3px 6px; cursor:pointer; font-size:11px; color:${isLoaded ? "#f9e79f" : "#999"};" title="${fname} (или перетащите 1 файл сюда)">
          <span style="background:#343449; color:#fff; padding:1px 5px; border-radius:3px; flex-shrink:0;">📁</span>
          <span style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${fname}</span>
          <input type="file" id="bsIn2D_${item.code}" accept=".gif,.png" style="display:none;" onchange="bsLoadAndProcess2DSlot('${item.code}', this.files[0])">
        </label>
        <button type="button" id="${eyeId}" class="${isEyeActive ? "bs-eye-active" : ""}" onclick="bsPreview2DSlot('${item.code}')" title="${item.title}">👁️</button>
      `;
      box.appendChild(row);
      if (bsBatCustomShadowMode) {
        const shLoaded = Boolean(bs2DShadowFrames[key]);
        const shName = bs2DShadowNames[key] || (shLoaded ? `${key}_SHAD.gif` : "Не выбран (авто)");
        const shRow = document.createElement("div");
        shRow.className = "bs-row";
        shRow.style.paddingLeft = "14px";
        shRow.innerHTML = `
          <label style="min-width:91px; font-size:10px; color:${shLoaded ? "#58d68d" : "#7f9c96"};">${shLoaded ? "✅ " : "↳ "}🌑 Тень:</label>
          <label class="bs-slot-dropzone" style="flex:1; min-width:0; display:flex; align-items:center; gap:5px; background:#1b2421; border:1px solid ${shLoaded ? "#3c6e63" : "#2e3d39"}; border-radius:4px; padding:2px 6px; cursor:pointer; font-size:10px; color:${shLoaded ? "#a3e4d7" : "#7f9c96"};" title="${shName} (перетащите .gif/.png тени)">
            <span style="background:#2b3d37; color:#fff; padding:1px 4px; border-radius:3px; flex-shrink:0;">📁</span>
            <span style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${shName}</span>
            <input type="file" accept=".gif,.png" style="display:none;" onchange="bsLoad2DShadowSlot('${item.code}', this.files[0])">
          </label>
          ${shLoaded ? `<button type="button" style="padding:1px 5px; font-size:10px; color:#ff7675;" onclick="bs2DShadowFrames['${key}']=''; delete bs2DShadowNames['${key}']; bsRenderBat2DSlots(); bsOnBatShadowOffsetChange();" title="Очистить свою тень">×</button>` : ""}
        `;
        box.appendChild(shRow);
      }
    });
  }

  function bsUpdate2DSlotsStatus() {
    const loaded = Object.keys(bs2DSlotFrames).filter(k => Boolean(bs2DSlotFrames[k]));
    const el = document.getElementById("bsSlots2DStatus");
    if (el) el.textContent = `Загружено .gif слотов (${loaded.length}/6): ${loaded.join(", ") || "нет"}`;
  }

  window.bsSet2DSide = function (side) {
    bsCurrent2DSide = side;
    bsPreviewSide = side;
    bsRenderEffectOverlays();
    const btnA = document.getElementById("bsBtn2DSideA00");
    const btnD = document.getElementById("bsBtn2DSideD00");
    if (btnA) {
      btnA.style.borderColor = side === "A00" ? "#f39c12" : "#3f3f55";
      btnA.style.color = side === "A00" ? "#f39c12" : "#fff";
    }
    if (btnD) {
      btnD.style.borderColor = side === "D00" ? "#f39c12" : "#3f3f55";
      btnD.style.color = side === "D00" ? "#f39c12" : "#fff";
    }
    bsRenderBat2DSlots();
    bsDrawCellMarker();
    const baseSc = bsActive2DSlotKey ? bsActive2DSlotKey.split("_")[0] : "STIL";
    if (bs2DSlotFrames[`${baseSc}_${side}`]) {
      bsPreview2DSlot(baseSc);
    } else {
      bsSetStatus(`Выбрана сторона ${side}. Загрузите .gif для STIL, ATKA и HITA (${side}).`);
    }
  };

  window.bsLoadAndProcess2DSlot = async function (slotBase, fileObj) {
    if (!fileObj) return;
    const key = `${slotBase}_${bsCurrent2DSide}`;
    bsActive2DSlotKey = key;
    const b64 = await new Promise((res) => {
      const r = new FileReader();
      r.onload = () => res(r.result);
      r.readAsDataURL(fileObj);
    });
    bs2DSlotFrames[key] = b64;
    bs2DSlotNames[key] = fileObj.name || `${key}.gif`;
    bsRenderBat2DSlots();
    bsUpdate2DSlotsStatus();
    bsShow2DDataUrl(key, b64, fileObj.name);
  };

  let bsLastIsoPreviewUrl = "";
  let bsLastIsoPreviewKey = "";
  let bsIsoShadowAnimToken = 0;
  let bsIsoShadowAnimTimer = null;
  let bsIsoCompassTipPos = null; // { x, y, cx, cy } на холсте 800x600

  function bsStopIsoShadowLoop() {
    bsIsoShadowAnimToken++;
    if (bsIsoShadowAnimTimer) {
      clearTimeout(bsIsoShadowAnimTimer);
      bsIsoShadowAnimTimer = null;
    }
  }

  window.bsHideIsoShadowPreview = function () {
    bsStopIsoShadowLoop();
    if (typeof bsStopBatShadowLoop === "function") bsStopBatShadowLoop();
    const shCvs = document.getElementById("bsIsoShadowPreviewCanvas");
    const animImg = document.getElementById("bsAnimFrame");
    const bgLayer = document.getElementById("bsIsoBgLayer");
    bsLastIsoPreviewUrl = "";
    bsIsoCompassTipPos = null;
    if (bgLayer) bgLayer.style.display = "none";
    if (shCvs) shCvs.style.display = "none";
    if (animImg) {
      animImg.style.left = "0px";
      animImg.style.top = "0px";
      animImg.style.width = "800px";
      animImg.style.height = "600px";
    }
    bsDrawCellMarker();
  };

  function bsBuildIsoShadowCanvasFromImageData(d, cw, ch, isFlyMode, userShadOffY, unionBox, userShadOffX = 0) {
    let minX = cw, minY = ch, maxX = -1, maxY = -1;
    if (unionBox) {
      ({ minX, minY, maxX, maxY } = unionBox);
    } else {
      for (let y = 0; y < ch; y++) {
        for (let x = 0; x < cw; x++) {
          const idx = (y * cw + x) * 4;
          const r = d[idx], g = d[idx + 1], b = d[idx + 2], a = d[idx + 3];
          const isKey = (a < 140) || (r > 235 && b > 235 && g < 25) || (g > 235 && r < 25 && b < 25);
          if (!isKey) {
            if (x < minX) minX = x;
            if (y < minY) minY = y;
            if (x > maxX) maxX = x;
            if (y > maxY) maxY = y;
          }
        }
      }
    }
    if (maxX < minX || maxY < minY) return null;

    const nw = maxX - minX + 1;
    const nh = maxY - minY + 1;
    const fixedGx = Math.floor(cw / 2);
    const fixedGy = Math.floor(ch / 2);

    if (!isFlyMode) {
      const squashY = 0.28;
      const shearX = 0.34;
      const padLeft = 8;
      const padRight = Math.round(nh * shearX) + 8;
      const sw = nw + padLeft + padRight;
      const outH = Math.max(12, Math.round(nh * squashY) + 14);
      const shTmp = document.createElement("canvas");
      shTmp.width = sw;
      shTmp.height = outH;
      const sctx = shTmp.getContext("2d");
      const shBuf = sctx.createImageData(sw, outH);
      const sd = shBuf.data;

      const baseCx = padLeft + Math.floor(nw / 2);
      const baseCy = 7;
      const footTop = Math.floor(nh * 0.72);
      const footDenom = Math.max(1, nh - footTop);

      for (let x = 0; x < nw; x++) {
        for (let y = footTop; y < nh; y++) {
          const sIdx = ((minY + y) * cw + (minX + x)) * 4;
          const r = d[sIdx], g = d[sIdx + 1], b = d[sIdx + 2], a = d[sIdx + 3];
          const isKey = (a < 140) || (r > 235 && b > 235 && g < 25) || (g > 235 && r < 25 && b < 25);
          if (!isKey) {
            const relY = (y - footTop) / footDenom;
            const ex = padLeft + x;
            const ey = Math.round(baseCy - 3 + relY * 6);
            for (let oy = -1; oy <= 1; oy++) {
              for (let ox = -1; ox <= 1; ox++) {
                const tx = ex + ox, ty = ey + oy;
                if (tx >= 0 && tx < sw && ty >= 0 && ty < outH) {
                  if (((tx - baseCx) / 15) ** 2 + ((ty - baseCy) / 7.5) ** 2 <= 1.0) {
                    const oIdx = (ty * sw + tx) * 4;
                    sd[oIdx] = 10;
                    sd[oIdx + 1] = 12;
                    sd[oIdx + 2] = 18;
                    sd[oIdx + 3] = 145;
                  }
                }
              }
            }
          }
        }
      }

      const anchorLine = Math.floor(nh * 0.82);
      for (let x = 0; x < nw; x++) {
        for (let y = 0; y < nh; y++) {
          const sIdx = ((minY + y) * cw + (minX + x)) * 4;
          const r = d[sIdx], g = d[sIdx + 1], b = d[sIdx + 2], a = d[sIdx + 3];
          const isKey = (a < 140) || (r > 235 && b > 235 && g < 25) || (g > 235 && r < 25 && b < 25);
          if (!isKey) {
            const hUp = Math.max(0, anchorLine - y);
            const sx = Math.round(padLeft + x + hUp * shearX);
            const sy = Math.round(baseCy + hUp * squashY);
            if (sx >= 0 && sx < sw && sy >= 0 && sy < outH) {
              const oIdx = (sy * sw + sx) * 4;
              sd[oIdx] = 10;
              sd[oIdx + 1] = 12;
              sd[oIdx + 2] = 18;
              sd[oIdx + 3] = 145;
            }
            if (sx + 1 >= 0 && sx + 1 < sw && sy >= 0 && sy < outH) {
              const oIdx2 = (sy * sw + (sx + 1)) * 4;
              sd[oIdx2] = 10;
              sd[oIdx2 + 1] = 12;
              sd[oIdx2 + 2] = 18;
              sd[oIdx2 + 3] = 145;
            }
          }
        }
      }

      // Зашиваем внутренние 1px прогалы (прямые и диагональные мостики), сохраняя внешний контур
      for (let pass = 0; pass < 3; pass++) {
        const bridges = [];
        for (let by = 1; by < outH - 1; by++) {
          for (let bx = 1; bx < sw - 1; bx++) {
            const idx = (by * sw + bx) * 4;
            if (sd[idx + 3] === 0) {
              const vB = sd[((by - 1) * sw + bx) * 4 + 3] > 0 && sd[((by + 1) * sw + bx) * 4 + 3] > 0;
              const hB = sd[(by * sw + (bx - 1)) * 4 + 3] > 0 && sd[(by * sw + (bx + 1)) * 4 + 3] > 0;
              const d1B = sd[((by - 1) * sw + (bx - 1)) * 4 + 3] > 0 && sd[((by + 1) * sw + (bx + 1)) * 4 + 3] > 0;
              const d2B = sd[((by - 1) * sw + (bx + 1)) * 4 + 3] > 0 && sd[((by + 1) * sw + (bx - 1)) * 4 + 3] > 0;
              if (vB || hB || d1B || d2B) bridges.push(idx);
            }
          }
        }
        if (!bridges.length) break;
        for (let k = 0; k < bridges.length; k++) {
          const oIdx = bridges[k];
          sd[oIdx] = 10;
          sd[oIdx + 1] = 12;
          sd[oIdx + 2] = 18;
          sd[oIdx + 3] = 145;
        }
      }

      sctx.putImageData(shBuf, 0, 0);
      const sdx = Math.max(0, Math.min(cw - sw, fixedGx - baseCx + userShadOffX));
      const sdy = Math.max(0, Math.min(ch - outH, fixedGy - baseCy + userShadOffY));
      return { canvas: shTmp, sdx, sdy };
    } else {
      const squashY = 0.38;
      const sw = Math.max(4, nw - 4);
      const outH = Math.max(4, Math.round(nh * squashY));
      const shTmp = document.createElement("canvas");
      shTmp.width = sw;
      shTmp.height = outH;
      const sctx = shTmp.getContext("2d");
      const shBuf = sctx.createImageData(sw, outH);
      const sd = shBuf.data;
      const scaleX = sw / Math.max(1, nw);

      for (let x = 0; x < nw; x++) {
        for (let y = 0; y < nh; y++) {
          const sIdx = ((minY + y) * cw + (minX + x)) * 4;
          const r = d[sIdx], g = d[sIdx + 1], b = d[sIdx + 2], a = d[sIdx + 3];
          const isKey = (a < 140) || (r > 235 && b > 235 && g < 25) || (g > 235 && r < 25 && b < 25);
          if (!isKey) {
            const sx = Math.min(sw - 1, Math.round(x * scaleX));
            const sy = Math.round(y * squashY);
            if (sx >= 0 && sx < sw && sy >= 0 && sy < outH) {
              const oIdx = (sy * sw + sx) * 4;
              sd[oIdx] = 10;
              sd[oIdx + 1] = 12;
              sd[oIdx + 2] = 18;
              sd[oIdx + 3] = 145;
            }
          }
        }
      }

      sctx.putImageData(shBuf, 0, 0);
      const sdx = Math.max(0, Math.min(cw - sw, minX + 2 + userShadOffX));
      const sdy = Math.max(0, Math.min(ch - outH, fixedGy - Math.floor(outH / 2) - 1 + userShadOffY));
      return { canvas: shTmp, sdx, sdy };
    }
  }

  function bsDrawIsoCompassOverlay(ctx, baseLeft, baseTop, cw, ch) {
    bsIsoCompassTipPos = null;
    ctx.strokeStyle = "rgba(0, 255, 204, 0.55)";
    ctx.lineWidth = 1.5;
    ctx.strokeRect(baseLeft, baseTop, cw, ch);
  }

  window.bsRenderIsoShadowPreview = async function (dataUrl, slotKey) {
    const shCvs = document.getElementById("bsIsoShadowPreviewCanvas");
    const animImg = document.getElementById("bsAnimFrame");
    const fbxCvs = document.getElementById("bsFbxCanvas");
    const readEl = document.getElementById("bsRectReadout");
    if (!shCvs || !animImg) return;

    bsStopIsoShadowLoop();
    if (typeof bsStopBatShadowLoop === "function") bsStopBatShadowLoop();
    const myToken = bsIsoShadowAnimToken;

    bsLastIsoPreviewUrl = dataUrl;
    bsLastIsoPreviewKey = slotKey || bsLastIsoPreviewKey;
    const mDirSync = String(bsLastIsoPreviewKey || "").match(/_([0-7])$/);
    if (mDirSync && typeof window.bsSyncIsoDirectionKnobs === "function") {
      window.bsSyncIsoDirectionKnobs(Number(mDirSync[1]), false);
    }
    if (bsLastIsoPreviewKey) bsHighlightStageEyeBtn(`bsEyeIso2D_${bsLastIsoPreviewKey}`, true);
    if (fbxCvs) fbxCvs.style.display = "none";
    bsDrawCellMarker();

    const userShadOffX = Number(document.getElementById("bsIsoShadowOffX")?.value) || 0;
    const userShadOffY = Number(document.getElementById("bsIsoShadowOffY")?.value) || 0;
    const isFlyMode = (bsIsoShadowType === "fly");
    const isoTf = bsIso2DSlotTransforms[bsLastIsoPreviewKey] || { dx: 0, dy: 0, scale: 1.0 };
    const isoSc = Number(isoTf.scale) || 1.0;

    let decodedFrames = [];
    if (typeof window.ImageDecoder !== "undefined" && dataUrl.startsWith("data:image/gif")) {
      try {
        const resp = await fetch(dataUrl);
        const buf = await resp.arrayBuffer();
        const decoder = new ImageDecoder({ data: buf, type: "image/gif" });
        await decoder.tracks.ready;
        const frameCount = decoder.tracks.selectedTrack.frameCount || 1;
        const cw = decoder.tracks.selectedTrack.codedWidth || 360;
        const ch = decoder.tracks.selectedTrack.codedHeight || 360;
        const dw = Math.round(cw * isoSc);
        const dh = Math.round(ch * isoSc);
        const dx = Math.round((cw - dw) / 2 + (Number(isoTf.dx) || 0));
        const dy = Math.round((ch - dh) / 2 + (Number(isoTf.dy) || 0));

        const tmp = document.createElement("canvas");
        tmp.width = cw;
        tmp.height = ch;
        const tctx = tmp.getContext("2d");
        tctx.imageSmoothingEnabled = false;

        let uMinX = cw, uMinY = ch, uMaxX = -1, uMaxY = -1;
        const rawImgDatas = [];
        const durations = [];
        const frameUrls = [];

        for (let i = 0; i < frameCount; i++) {
          const res = await decoder.decode({ frameIndex: i });
          tctx.clearRect(0, 0, cw, ch);
          tctx.drawImage(res.image, dx, dy, dw, dh);
          const durMs = Math.max(40, Math.round((res.image.duration || 100000) / 1000));
          res.image.close();

          const idata = tctx.getImageData(0, 0, cw, ch);
          const d = idata.data;
          for (let y = 0; y < ch; y++) {
            for (let x = 0; x < cw; x++) {
              const idx = (y * cw + x) * 4;
              const r = d[idx], g = d[idx + 1], b = d[idx + 2], a = d[idx + 3];
              const isKey = (a < 140) || (r > 235 && b > 235 && g < 25) || (g > 235 && r < 25 && b < 25);
              if (!isKey) {
                if (x < uMinX) uMinX = x;
                if (y < uMinY) uMinY = y;
                if (x > uMaxX) uMaxX = x;
                if (y > uMaxY) uMaxY = y;
              }
            }
          }
          rawImgDatas.push(idata);
          durations.push(durMs);
          frameUrls.push(tmp.toDataURL("image/png"));
        }

        const customIsoShUrl = (bsIsoShadowType === "custom" && bsIso2DShadowFrames[bsLastIsoPreviewKey]) ? bsIso2DShadowFrames[bsLastIsoPreviewKey] : "";
        const customIsoShList = customIsoShUrl ? await bsDecodeCustomShadowFrames(customIsoShUrl, cw, ch, userShadOffX, userShadOffY) : [];
        const unionBox = (uMaxX >= uMinX && uMaxY >= uMinY) ? { minX: uMinX, minY: uMinY, maxX: uMaxX, maxY: uMaxY } : null;
        for (let i = 0; i < rawImgDatas.length; i++) {
          const shObj = customIsoShList.length
            ? { canvas: customIsoShList[i % customIsoShList.length], sdx: 0, sdy: 0 }
            : bsBuildIsoShadowCanvasFromImageData(rawImgDatas[i].data, cw, ch, isFlyMode, userShadOffY, unionBox, userShadOffX);
          decodedFrames.push({ cw, ch, url: frameUrls[i], shadow: shObj, duration: durations[i] });
        }
      } catch (e) {
        decodedFrames = [];
      }
    }

    if (myToken !== bsIsoShadowAnimToken) return;

    if (decodedFrames.length > 0) {
      const { cw, ch } = decodedFrames[0];
      const baseLeft = Math.round((480 - cw) / 2);
      const baseTop = Math.round((480 - ch) / 2);

      animImg.style.left = baseLeft + "px";
      animImg.style.top = baseTop + "px";
      animImg.style.width = cw + "px";
      animImg.style.height = ch + "px";
      animImg.style.display = "block";

      const bgLayer = document.getElementById("bsIsoBgLayer");
      if (bgLayer) {
        bgLayer.style.left = "0px";
        bgLayer.style.top = "0px";
        bgLayer.style.width = "480px";
        bgLayer.style.height = "480px";
        bgLayer.style.display = "block";
      }

      const ctx = shCvs.getContext("2d");
      shCvs.style.display = "block";

      let fIdx = 0;
      const stepFrame = () => {
        if (myToken !== bsIsoShadowAnimToken) return;
        const fr = decodedFrames[fIdx % decodedFrames.length];
        animImg.src = fr.url;
        ctx.clearRect(0, 0, 480, 480);
        bsDrawIsoCompassOverlay(ctx, baseLeft, baseTop, cw, ch);
        if (fr.shadow) {
          ctx.drawImage(fr.shadow.canvas, baseLeft + fr.shadow.sdx, baseTop + fr.shadow.sdy);
        }
        fIdx++;
        if (decodedFrames.length > 1) {
          bsIsoShadowAnimTimer = setTimeout(stepFrame, fr.duration);
        }
      };
      stepFrame();

      if (readEl) {
        readEl.textContent = `ГК ${bsLastIsoPreviewKey}: модель dX=${isoTf.dx || 0}, dY=${isoTf.dy || 0}, размер=${Math.round(isoSc * 100)}% • тень dX=${userShadOffX}, dY=${userShadOffY} | Ctrl+ЛКМ: модель • Ctrl+ПКМ: тень • Alt+колесо: размер`;
      }
      return;
    }

    animImg.src = dataUrl;
    animImg.style.left = "60px";
    animImg.style.top = "60px";
    animImg.style.width = "360px";
    animImg.style.height = "360px";
    animImg.style.display = "block";

    const probe = new Image();
    probe.onload = function () {
      if (myToken !== bsIsoShadowAnimToken) return;
      const cw = probe.naturalWidth || 360;
      const ch = probe.naturalHeight || 360;
      const baseLeft = Math.round((480 - cw) / 2);
      const baseTop = Math.round((480 - ch) / 2);
      animImg.style.left = baseLeft + "px";
      animImg.style.top = baseTop + "px";
      animImg.style.width = cw + "px";
      animImg.style.height = ch + "px";

      const bgLayer = document.getElementById("bsIsoBgLayer");
      if (bgLayer) {
        bgLayer.style.left = "0px";
        bgLayer.style.top = "0px";
        bgLayer.style.width = "480px";
        bgLayer.style.height = "480px";
        bgLayer.style.display = "block";
      }

      const ctx = shCvs.getContext("2d");
      ctx.clearRect(0, 0, 480, 480);
      shCvs.style.display = "block";
      bsDrawIsoCompassOverlay(ctx, baseLeft, baseTop, cw, ch);

      const tmp = document.createElement("canvas");
      tmp.width = cw;
      tmp.height = ch;
      const tctx = tmp.getContext("2d");
      tctx.drawImage(probe, 0, 0);
      const imgData = tctx.getImageData(0, 0, cw, ch);
      const shObj = bsBuildIsoShadowCanvasFromImageData(imgData.data, cw, ch, isFlyMode, userShadOffY, null, userShadOffX);
      if (shObj) {
        ctx.drawImage(shObj.canvas, baseLeft + shObj.sdx, baseTop + shObj.sdy);
      }

      if (readEl) {
        readEl.textContent = `ГК ${bsLastIsoPreviewKey}: модель dX=${isoTf.dx || 0}, dY=${isoTf.dy || 0}, размер=${Math.round(isoSc * 100)}% • тень dX=${userShadOffX}, dY=${userShadOffY} | Ctrl+ЛКМ: модель • Ctrl+ПКМ: тень • Alt+колесо: размер`;
      }
    };
    probe.src = dataUrl;
  };

  let bsIsoShadowType = "ground";

  window.bsSetIsoShadowMode = function (mode, offsetVal = 0) {
    bsIsoShadowType = (mode === "fly" || mode === "custom") ? mode : "ground";
    const inpX = document.getElementById("bsIsoShadowOffX");
    const inpY = document.getElementById("bsIsoShadowOffY");
    if (inpX) inpX.value = 0;
    if (inpY) inpY.value = offsetVal;
    bsOnIsoShadowOffsetChange();
  };

  let bsIsoShadDebounce = null;
  window.bsOnIsoShadowOffsetChange = function () {
    const isFly = (bsIsoShadowType === "fly");
    const isCustom = (bsIsoShadowType === "custom");
    const bG = document.getElementById("bsBtnIsoShadGround");
    const bF = document.getElementById("bsBtnIsoShadFly");
    const bC = document.getElementById("bsBtnIsoShadCustom");
    if (bG) {
      bG.style.borderColor = (!isFly && !isCustom) ? "#48c9b0" : "#3f3f55";
      bG.style.color = (!isFly && !isCustom) ? "#48c9b0" : "#fff";
    }
    if (bF) {
      bF.style.borderColor = isFly ? "#48c9b0" : "#3f3f55";
      bF.style.color = isFly ? "#48c9b0" : "#fff";
    }
    if (bC) {
      bC.style.borderColor = isCustom ? "#48c9b0" : "#3f3f55";
      bC.style.color = isCustom ? "#48c9b0" : "#fff";
    }
    if (typeof bsRenderIso2DSlots === "function") bsRenderIso2DSlots();
    if (bsLastIsoPreviewUrl && bsWorkMode === "2d") {
      clearTimeout(bsIsoShadDebounce);
      bsIsoShadDebounce = setTimeout(() => {
        bsRenderIsoShadowPreview(bsLastIsoPreviewUrl, bsLastIsoPreviewKey);
      }, 120);
    }
  };

  window.bsSyncUnitFlyShadowPreset = async function () {
    const uid = (document.getElementById("bsTargetUid")?.value || "").trim().toUpperCase();
    if (!uid) return;

    if (typeof allUnits !== "undefined" && Array.isArray(allUnits)) {
      const uObj = allUnits.find(u => String(u.id || "").trim().toUpperCase() === uid);
      const cellSel = document.getElementById("bsCellSize");
      if (uObj && cellSel && "size_small" in uObj) {
        cellSel.value = uObj.size_small ? "1" : "2";
        bsRepositionOnly();
      }
    }
  };

  let bsActiveStageEyeId = "";

  function bsHighlightStageEyeBtn(btnId, isIso = false) {
    bsActiveStageEyeId = btnId || "";
    document.querySelectorAll("#battle-studio-modal button.bs-eye-active, #battle-studio-modal button.bs-eye-active-iso").forEach(b => {
      b.classList.remove("bs-eye-active", "bs-eye-active-iso");
    });
    if (btnId) {
      const targetBtn = document.getElementById(btnId);
      if (targetBtn) {
        targetBtn.classList.add(isIso ? "bs-eye-active-iso" : "bs-eye-active");
      }
    }
  }

  let bsBatShadowAnimToken = 0;
  let bsBatShadowAnimTimer = null;

  function bsStopBatShadowLoop() {
    bsBatShadowAnimToken++;
    if (bsBatShadowAnimTimer) {
      clearTimeout(bsBatShadowAnimTimer);
      bsBatShadowAnimTimer = null;
    }
  }

  function bsBuildBattleShadowCanvasFromSource(srcImgOrCanvas, shOffX, shOffY) {
    // 1. Маска 800x600 в текущей позе
    const mCvs = document.createElement("canvas");
    mCvs.width = 800;
    mCvs.height = 600;
    const mCtx = mCvs.getContext("2d");
    mCtx.drawImage(srcImgOrCanvas, 0, 0, 800, 600);
    const idata = mCtx.getImageData(0, 0, 800, 600);
    const d = idata.data;
    for (let i = 0; i < d.length; i += 4) {
      const r = d[i], g = d[i + 1], b = d[i + 2], a = d[i + 3];
      const isKey = (a < 140) || (r > 235 && b > 235 && g < 25) || (g > 235 && r < 25 && b < 25);
      if (isKey) {
        d[i + 3] = 0;
      } else {
        d[i] = 10;
        d[i + 1] = 12;
        d[i + 2] = 18;
        d[i + 3] = 155;
      }
    }
    mCtx.putImageData(idata, 0, 0);

    // 2. Вертикальное отражение (flip)
    const flipCvs = document.createElement("canvas");
    flipCvs.width = 800;
    flipCvs.height = 600;
    const fCtx = flipCvs.getContext("2d");
    fCtx.translate(0, 600);
    fCtx.scale(1, -1);
    fCtx.drawImage(mCvs, 0, 0);

    // 3. Сжатие до 800x221
    const sqCvs = document.createElement("canvas");
    sqCvs.width = 800;
    sqCvs.height = 221;
    const sqCtx = sqCvs.getContext("2d");
    sqCtx.drawImage(flipCvs, 0, 0, 800, 221);

    // 4. Сдвиг (-15 + shOffX, 450 + shOffY) и наклон на -15° по часовой стрелке вокруг центра слоя (385 + shOffX, 560 + shOffY)
    const outCvs = document.createElement("canvas");
    outCvs.width = 800;
    outCvs.height = 600;
    const oCtx = outCvs.getContext("2d");
    const cx = 385 + shOffX;
    const cy = 560 + shOffY;
    oCtx.save();
    oCtx.translate(cx, cy);
    oCtx.rotate((15.0 * Math.PI) / 180.0);
    oCtx.translate(-cx, -cy);
    oCtx.drawImage(sqCvs, -15 + shOffX, 450 + shOffY);
    oCtx.restore();
    return outCvs;
  }

  let bsBatShadDebounce = null;
  window.bsOnBatShadowOffsetChange = function () {
    if (bsWorkMode === "2d" && !bsLastIsoPreviewUrl && bsActive2DSlotKey && bs2DSlotFrames[bsActive2DSlotKey]) {
      clearTimeout(bsBatShadDebounce);
      bsBatShadDebounce = setTimeout(() => {
        bsShow2DDataUrl(bsActive2DSlotKey, bs2DSlotFrames[bsActive2DSlotKey], "");
      }, 120);
    }
  };

  async function bsDecodeCustomShadowFrames(shDataUrl, cw, ch, shOffX, shOffY) {
    const paintShadowCanvas = (srcImg, w, h) => {
      const c = document.createElement("canvas");
      c.width = cw;
      c.height = ch;
      const cx = c.getContext("2d");
      cx.imageSmoothingEnabled = false;
      cx.drawImage(srcImg, shOffX, shOffY, w, h);
      const idata = cx.getImageData(0, 0, cw, ch);
      const d = idata.data;
      for (let i = 0; i < d.length; i += 4) {
        const r = d[i], g = d[i + 1], b = d[i + 2], a = d[i + 3];
        const isKey = (a < 64) || (r > 230 && b > 230 && g < 30);
        if (isKey) {
          d[i + 3] = 0;
        } else {
          d[i] = 10;
          d[i + 1] = 12;
          d[i + 2] = 18;
          d[i + 3] = 155;
        }
      }
      cx.putImageData(idata, 0, 0);
      return c;
    };

    if (typeof window.ImageDecoder !== "undefined" && shDataUrl.startsWith("data:image/gif")) {
      try {
        const resp = await fetch(shDataUrl);
        const buf = await resp.arrayBuffer();
        const dec = new ImageDecoder({ data: buf, type: "image/gif" });
        await dec.tracks.ready;
        const cnt = dec.tracks.selectedTrack.frameCount || 1;
        const out = [];
        for (let i = 0; i < cnt; i++) {
          const res = await dec.decode({ frameIndex: i });
          out.push(paintShadowCanvas(res.image, res.image.displayWidth || cw, res.image.displayHeight || ch));
          res.image.close();
        }
        if (out.length) return out;
      } catch (e) {}
    }
    return await new Promise((resolve) => {
      const im = new Image();
      im.onload = () => resolve([paintShadowCanvas(im, im.naturalWidth || cw, im.naturalHeight || ch)]);
      im.onerror = () => resolve([]);
      im.src = shDataUrl;
    });
  }

  async function bsShow2DDataUrl(key, dataUrl, fileName) {
    if (typeof window.bsClearActive3D === "function") window.bsClearActive3D();
    bsStopIsoShadowLoop();
    bsStopBatShadowLoop();
    const myToken = bsBatShadowAnimToken;
    bsLastIsoPreviewUrl = "";
    bsRepositionOnly();

    const fbxCvs = document.getElementById("bsFbxCanvas");
    const animImg = document.getElementById("bsAnimFrame");
    const shCvs = document.getElementById("bsIsoShadowPreviewCanvas");
    const bgLayer = document.getElementById("bsIsoBgLayer");
    const readEl = document.getElementById("bsRectReadout");

    if (fbxCvs) fbxCvs.style.display = "none";
    if (bgLayer) {
      bgLayer.style.left = "0px";
      bgLayer.style.top = "0px";
      bgLayer.style.width = "800px";
      bgLayer.style.height = "600px";
      bgLayer.style.display = "block";
    }

    const baseSc = String(key || "").split("_")[0];
    if (baseSc) bsHighlightStageEyeBtn(`bsEye2D_${baseSc}`, false);

    const shOffX = Number(document.getElementById("bsBatShadowOffX")?.value) || 0;
    const shOffY = Number(document.getElementById("bsBatShadowOffY")?.value) || 0;
    const tf = bs2DSlotTransforms[key] || { dx: 0, dy: 0, scale: 1.0 };
    const sc = Number(tf.scale) || 1.0;
    const drawW = Math.round(800 * sc);
    const drawH = Math.round(600 * sc);
    const drawX = Math.round(400 - drawW / 2 + (Number(tf.dx) || 0));
    const drawY = Math.round(510 - 510 * sc + (Number(tf.dy) || 0));

    if (animImg) {
      animImg.style.left = "0px";
      animImg.style.top = "0px";
      animImg.style.width = "800px";
      animImg.style.height = "600px";
      animImg.style.display = "block";
    }

    if (shCvs) {
      shCvs.width = 800;
      shCvs.height = 600;
      shCvs.style.display = "block";
      const sctx = shCvs.getContext("2d");
      sctx.clearRect(0, 0, 800, 600);

      const customShUrl = (bsBatCustomShadowMode && bs2DShadowFrames[key]) ? bs2DShadowFrames[key] : "";
      const customShCanvases = customShUrl ? await bsDecodeCustomShadowFrames(customShUrl, 800, 600, shOffX, shOffY) : [];

      let decoded = [];
      if (typeof window.ImageDecoder !== "undefined" && dataUrl.startsWith("data:image/gif")) {
        try {
          const resp = await fetch(dataUrl);
          const buf = await resp.arrayBuffer();
          const decoder = new ImageDecoder({ data: buf, type: "image/gif" });
          await decoder.tracks.ready;
          const fCnt = decoder.tracks.selectedTrack.frameCount || 1;
          const tmp = document.createElement("canvas");
          tmp.width = 800;
          tmp.height = 600;
          const tctx = tmp.getContext("2d");
          tctx.imageSmoothingEnabled = false;
          for (let i = 0; i < fCnt; i++) {
            const res = await decoder.decode({ frameIndex: i });
            tctx.clearRect(0, 0, 800, 600);
            tctx.drawImage(res.image, drawX, drawY, drawW, drawH);
            const durMs = Math.max(40, Math.round((res.image.duration || 90000) / 1000));
            res.image.close();
            const curSh = customShCanvases.length
              ? customShCanvases[i % customShCanvases.length]
              : bsBuildBattleShadowCanvasFromSource(tmp, shOffX, shOffY);
            decoded.push({
              url: tmp.toDataURL("image/png"),
              shCvs: curSh,
              duration: durMs,
            });
          }
        } catch (e) {
          decoded = [];
        }
      }

      if (myToken !== bsBatShadowAnimToken) return;

      if (decoded.length > 0) {
        let fIdx = 0;
        const stepBat = () => {
          if (myToken !== bsBatShadowAnimToken) return;
          const fr = decoded[fIdx % decoded.length];
          if (animImg) animImg.src = fr.url;
          sctx.clearRect(0, 0, 800, 600);
          sctx.drawImage(fr.shCvs, 0, 0);
          fIdx++;
          if (decoded.length > 1) {
            bsBatShadowAnimTimer = setTimeout(stepBat, fr.duration);
          }
        };
        stepBat();
      } else {
        const probe = new Image();
        probe.onload = () => {
          if (myToken !== bsBatShadowAnimToken) return;
          const tmp = document.createElement("canvas");
          tmp.width = 800;
          tmp.height = 600;
          const tctx = tmp.getContext("2d");
          tctx.imageSmoothingEnabled = false;
          tctx.drawImage(probe, drawX, drawY, drawW, drawH);
          if (animImg) animImg.src = tmp.toDataURL("image/png");
          const oneSh = customShCanvases.length ? customShCanvases[0] : bsBuildBattleShadowCanvasFromSource(tmp, shOffX, shOffY);
          sctx.clearRect(0, 0, 800, 600);
          sctx.drawImage(oneSh, 0, 0);
        };
        probe.src = dataUrl;
      }
    }

    if (readEl) {
      readEl.textContent = `2D ${key}: модель dX=${tf.dx || 0}, dY=${tf.dy || 0}, размер=${Math.round(sc * 100)}% • тень dX=${shOffX}, dY=${shOffY} | Ctrl+ЛКМ: модель • Ctrl+ПКМ: тень • Alt+колесо: размер`;
    }
    bsSetStatus(`✅ Загружен ${key}. Откалибруйте тень (dX/dY) при необходимости и вшейте 2D-набор.`);
  }

  window.bsPreview2DSlot = function (slotBase) {
    const key = `${slotBase}_${bsCurrent2DSide}`;
    if (!bs2DSlotFrames[key]) { bsAlert(`Слот ${key} ещё не загружен!`); return; }
    bsActive2DSlotKey = key;
    bsShow2DDataUrl(key, bs2DSlotFrames[key], "");
    bsSetStatus(`👁️ Предпросмотр .gif слота ${key}`);
  };

  window.bsApplyToGameUnit = async function (btnEl) {
    const uid = (document.getElementById("bsTargetUid")?.value || "G000UU9001").trim().toUpperCase();
    const reqKeys = ["STIL_A00", "ATKA_A00", "HITA_A00", "STIL_D00", "ATKA_D00", "HITA_D00"];
    const missing = reqKeys.filter(k => !bs2DSlotFrames[k]);
    if (missing.length > 0) {
      await bsAlert(`Ошибка: для 2D-набора нужно загрузить все 6 .gif анимаций (A00 и D00)! Не хватает: ${missing.join(", ")}`);
      return;
    }

    const origText = btnEl ? btnEl.textContent : "";
    if (btnEl) {
      btnEl.disabled = true;
      btnEl.textContent = "⏳ Упаковка в BatUnits.ff...";
    }
    if (typeof showBusyOverlay === "function") showBusyOverlay(`Упаковка боевого 2D-набора в ${uid}...`);
    bsSetStatus(`⏳ Разбираем .gif и вшиваем все 6 слотов в ${uid} (BatUnits.ff)...`);
    try {
      const resp = await fetch("/api/apply_to_unit", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          target_uid: uid,
          slots_2d: bs2DSlotFrames,
          custom_shadows_2d: bsBatCustomShadowMode ? bs2DShadowFrames : {},
          transforms_2d: bs2DSlotTransforms,
          shadow_off_x: Number(document.getElementById("bsBatShadowOffX")?.value) || 0,
          shadow_off_y: Number(document.getElementById("bsBatShadowOffY")?.value) || 0,
        })
      });
      const rawTxt = await resp.text();
      let data = null;
      try {
        data = JSON.parse(rawTxt);
      } catch (e) {
        throw new Error(`HTTP ${resp.status}: ${rawTxt.slice(0, 300)}`);
      }
      if (!resp.ok || !data.ok) {
        throw new Error(data.message || `Ошибка сервера HTTP ${resp.status}`);
      }
      if (typeof hideBusyOverlay === "function") hideBusyOverlay();
      bsSetStatus(data.message);
      await bsAlert(data.message);
      bsLoadTargetUnitPreview();
    } catch (err) {
      if (typeof hideBusyOverlay === "function") hideBusyOverlay();
      const msg = "❌ Ошибка вшивания 2D: " + (err?.message || err);
      bsSetStatus(msg);
      await bsAlert(msg);
    } finally {
      if (typeof hideBusyOverlay === "function") hideBusyOverlay();
      if (btnEl) {
        btnEl.disabled = false;
        btnEl.textContent = origText;
      }
    }
  };

  const BS_ISO_DIR_LABELS = [
    "0: ↙ Левый низ",
    "1: ← Влево",
    "2: ↖ Левый верх",
    "3: ↑ Вверх",
    "4: ↗ Правый верх",
    "5: → Вправо",
    "6: ↘ Правый низ",
    "7: ↓ Вниз",
  ];
  let bsCurrentIso2DTab = "STOP";
  const bsIso2DSlotFrames = {
    STOP_0: "", STOP_1: "", STOP_2: "", STOP_3: "", STOP_4: "", STOP_5: "", STOP_6: "", STOP_7: "",
    MOVE_0: "", MOVE_1: "", MOVE_2: "", MOVE_3: "", MOVE_4: "", MOVE_5: "", MOVE_6: "", MOVE_7: "",
  };
  const bsIso2DSlotNames = {};
  const bsIso2DShadowFrames = {
    STOP_0: "", STOP_1: "", STOP_2: "", STOP_3: "", STOP_4: "", STOP_5: "", STOP_6: "", STOP_7: "",
    MOVE_0: "", MOVE_1: "", MOVE_2: "", MOVE_3: "", MOVE_4: "", MOVE_5: "", MOVE_6: "", MOVE_7: "",
  };
  const bsIso2DShadowNames = {};

  window.bsLoadIso2DShadowSlot = async function (act, dirIdx, fileObj) {
    if (!fileObj) return;
    const key = `${act}_${dirIdx}`;
    const b64 = await new Promise((res) => {
      const r = new FileReader();
      r.onload = () => res(r.result);
      r.readAsDataURL(fileObj);
    });
    bsIso2DShadowFrames[key] = b64;
    bsIso2DShadowNames[key] = fileObj.name || `${key}_SHAD.gif`;
    bsRenderIso2DSlots();
    if (bsIso2DSlotFrames[key]) {
      bsRenderIsoShadowPreview(bsIso2DSlotFrames[key], key);
    }
    bsSetStatus(`🌑 Загружена своя тень ГК для ${key}: ${fileObj.name}`);
  };

  function bsUpdateIso2DStatus() {
    const stopCnt = [0, 1, 2, 3, 4, 5, 6, 7].filter(d => Boolean(bsIso2DSlotFrames[`STOP_${d}`])).length;
    const moveCnt = [0, 1, 2, 3, 4, 5, 6, 7].filter(d => Boolean(bsIso2DSlotFrames[`MOVE_${d}`])).length;
    const total = stopCnt + moveCnt;
    const el = document.getElementById("bsIso2DStatus");
    if (el) {
      el.textContent = `Загружено ГК .gif (${total}/16): Покой ${stopCnt}/8, Движение ${moveCnt}/8`;
      el.style.color = total === 16 ? "#58d68d" : "#aaa";
    }
  }

  function bsRenderIso2DSlots() {
    const box = document.getElementById("bsIso2DSlotsBox");
    if (!box) return;
    box.innerHTML = "";
    for (let d = 0; d < 8; d++) {
      const key = `${bsCurrentIso2DTab}_${d}`;
      const isLoaded = Boolean(bsIso2DSlotFrames[key]);
      const fname = bsIso2DSlotNames[key] || (isLoaded ? `${key}.gif` : "Не выбран");
      const row = document.createElement("div");
      row.className = "bs-row";
      const eyeId = `bsEyeIso2D_${key}`;
      const isEyeActive = (bsActiveStageEyeId === eyeId);
      row.innerHTML = `
        <label style="min-width:108px; font-size:11px; color:${isLoaded ? "#58d68d" : "#b8b8c8"};">${isLoaded ? "✅ " : ""}${BS_ISO_DIR_LABELS[d]}:</label>
        <label class="bs-slot-dropzone" style="flex:1; min-width:0; display:flex; align-items:center; gap:5px; background:#262635; border:1px solid ${isLoaded ? "#3c6e63" : "#3f3f55"}; border-radius:4px; padding:3px 6px; cursor:pointer; font-size:11px; color:${isLoaded ? "#a3e4d7" : "#999"};" title="${fname} (или перетащите 1 файл сюда)">
          <span style="background:#343449; color:#fff; padding:1px 5px; border-radius:3px; flex-shrink:0;">📁</span>
          <span style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${fname}</span>
          <input type="file" accept=".gif,.png" style="display:none;" onchange="bsLoadIso2DSlot('${bsCurrentIso2DTab}', ${d}, this.files[0])">
        </label>
        <button type="button" id="${eyeId}" class="${isEyeActive ? "bs-eye-active-iso" : ""}" onclick="bsPreviewIso2DSlot('${bsCurrentIso2DTab}', ${d})" title="Показать на холсте">👁️</button>
      `;
      box.appendChild(row);
      if (bsIsoShadowType === "custom") {
        const shLoaded = Boolean(bsIso2DShadowFrames[key]);
        const shName = bsIso2DShadowNames[key] || (shLoaded ? `${key}_SHAD.gif` : "Не выбран (авто)");
        const shRow = document.createElement("div");
        shRow.className = "bs-row";
        shRow.style.paddingLeft = "14px";
        shRow.innerHTML = `
          <label style="min-width:94px; font-size:10px; color:${shLoaded ? "#58d68d" : "#7f9c96"};">${shLoaded ? "✅ " : "↳ "}🌑 Тень:</label>
          <label class="bs-slot-dropzone" style="flex:1; min-width:0; display:flex; align-items:center; gap:5px; background:#1b2421; border:1px solid ${shLoaded ? "#3c6e63" : "#2e3d39"}; border-radius:4px; padding:2px 6px; cursor:pointer; font-size:10px; color:${shLoaded ? "#a3e4d7" : "#7f9c96"};" title="${shName} (перетащите .gif/.png тени)">
            <span style="background:#2b3d37; color:#fff; padding:1px 4px; border-radius:3px; flex-shrink:0;">📁</span>
            <span style="overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${shName}</span>
            <input type="file" accept=".gif,.png" style="display:none;" onchange="bsLoadIso2DShadowSlot('${bsCurrentIso2DTab}', ${d}, this.files[0])">
          </label>
          ${shLoaded ? `<button type="button" style="padding:1px 5px; font-size:10px; color:#ff7675;" onclick="bsIso2DShadowFrames['${key}']=''; delete bsIso2DShadowNames['${key}']; bsRenderIso2DSlots(); bsOnIsoShadowOffsetChange();" title="Очистить свою тень">×</button>` : ""}
        `;
        box.appendChild(shRow);
      }
    }
  }

  window.bsSetIso2DTab = function (tab) {
    bsCurrentIso2DTab = tab === "MOVE" ? "MOVE" : "STOP";
    const btnS = document.getElementById("bsBtnIso2DTabSTOP");
    const btnM = document.getElementById("bsBtnIso2DTabMOVE");
    if (btnS) {
      const act = bsCurrentIso2DTab === "STOP";
      btnS.style.borderColor = act ? "#48c9b0" : "#3f3f55";
      btnS.style.color = act ? "#48c9b0" : "#fff";
      btnS.style.background = act ? "rgba(72,201,176,0.14)" : "#262635";
    }
    if (btnM) {
      const act = bsCurrentIso2DTab === "MOVE";
      btnM.style.borderColor = act ? "#48c9b0" : "#3f3f55";
      btnM.style.color = act ? "#48c9b0" : "#fff";
      btnM.style.background = act ? "rgba(72,201,176,0.14)" : "#262635";
    }
    bsRenderIso2DSlots();
    bsSetStatus(`🗺️ Вкладка ГК 2D: ${bsCurrentIso2DTab === "STOP" ? "Покой (STOP0..7)" : "Движение (MOVE0..7)"}.`);
  };

  window.bsLoadIso2DSlot = async function (act, dirIdx, fileObj) {
    if (!fileObj) return;
    const key = `${act}_${dirIdx}`;
    const b64 = await new Promise((res) => {
      const r = new FileReader();
      r.onload = () => res(r.result);
      r.readAsDataURL(fileObj);
    });
    bsIso2DSlotFrames[key] = b64;
    bsIso2DSlotNames[key] = fileObj.name || `${key}.gif`;
    bsRenderIso2DSlots();
    bsUpdateIso2DStatus();
    bsRenderIsoShadowPreview(b64, key);
    bsSetStatus(`✅ Загружен слот ГК ${key}. Проверьте положение тени на ярком холсте справа!`);
  };

  window.bsPreviewIso2DSlot = function (act, dirIdx) {
    const key = `${act}_${dirIdx}`;
    if (!bsIso2DSlotFrames[key]) {
      bsAlert(`Слот глобальной карты ${key} (${BS_ISO_DIR_LABELS[dirIdx]}) ещё не загружен!`);
      return;
    }
    bsRenderIsoShadowPreview(bsIso2DSlotFrames[key], key);
    bsSetStatus(`👁️ Предпросмотр ГК 2D + тень: ${key} (${BS_ISO_DIR_LABELS[dirIdx]})`);
  };

  window.bsFillIsoStopFromMoveFirstFrame = async function () {
    const availableDirs = [0, 1, 2, 3, 4, 5, 6, 7].filter(d => Boolean(bsIso2DSlotFrames[`MOVE_${d}`]));
    if (!availableDirs.length) {
      await bsAlert("Сначала загрузите хотя бы одно направление во вкладке «🏃 Движение (0..7)»!");
      return;
    }

    bsSetStatus("⏳ Извлекаем 1-й кадр из направлений движения для покоя...");
    let filledCount = 0;

    for (const d of availableDirs) {
      const moveUrl = bsIso2DSlotFrames[`MOVE_${d}`];
      const firstFramePng = await new Promise((resolve) => {
        const img = new Image();
        img.onload = () => {
          const w = img.naturalWidth || 360;
          const h = img.naturalHeight || 360;
          const cvs = document.createElement("canvas");
          cvs.width = w;
          cvs.height = h;
          const ctx = cvs.getContext("2d");
          ctx.drawImage(img, 0, 0, w, h);
          resolve(cvs.toDataURL("image/png"));
        };
        img.onerror = () => resolve("");
        img.src = moveUrl;
      });

      if (firstFramePng) {
        bsIso2DSlotFrames[`STOP_${d}`] = firstFramePng;
        bsIso2DSlotNames[`STOP_${d}`] = `1-й кадр (${bsIso2DSlotNames[`MOVE_${d}`] || `MOVE_${d}`})`;
        filledCount++;
      }
    }

    bsSetIso2DTab("STOP");
    bsUpdateIso2DStatus();
    if (availableDirs.length > 0 && bsIso2DSlotFrames[`STOP_${availableDirs[0]}`]) {
      bsRenderIsoShadowPreview(bsIso2DSlotFrames[`STOP_${availableDirs[0]}`], `STOP_${availableDirs[0]}`);
    }
    bsSetStatus(`✅ Заполнено направлений покоя из 1-го кадра движения: ${filledCount} из 8.`);
  };

  window.bsApplyIso2DToGameUnit = async function (btnEl) {
    const uid = (document.getElementById("bsTargetUid")?.value || "G000UU9001").trim().toUpperCase();
    const missingStop = [0, 1, 2, 3, 4, 5, 6, 7].filter(d => !bsIso2DSlotFrames[`STOP_${d}`]).map(d => `Покой ${d}`);
    const missingMove = [0, 1, 2, 3, 4, 5, 6, 7].filter(d => !bsIso2DSlotFrames[`MOVE_${d}`]).map(d => `Движение ${d}`);
    const missingAll = [...missingStop, ...missingMove];

    if (missingAll.length > 0) {
      await bsAlert(
        `Ошибка (Глобальная карта 2D): не загружены все 16 анимаций (8 Покой + 8 Движение)!\n\n` +
        `Не хватает (${missingAll.length} шт.):\n${missingAll.join(", ")}`
      );
      return;
    }

    const origText = btnEl ? btnEl.textContent : "";
    if (btnEl) {
      btnEl.disabled = true;
      btnEl.textContent = "⏳ Упаковка в IsoUnit.ff...";
    }
    if (typeof showBusyOverlay === "function") showBusyOverlay(`Упаковка 2D-набора глобальной карты в ${uid}...`);
    bsSetStatus(`⏳ Разбираем 16 .gif и вшиваем в IsoUnit.ff для ${uid}...`);
    try {
      const resp = await fetch("/api/apply_iso_2d", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          target_uid: uid,
          iso_2d: bsIso2DSlotFrames,
          custom_iso_shadows_2d: bsIsoShadowType === "custom" ? bsIso2DShadowFrames : {},
          iso_transforms_2d: bsIso2DSlotTransforms,
          shadow_type: bsIsoShadowType,
          shadow_offset_x: Number(document.getElementById("bsIsoShadowOffX")?.value) || 0,
          shadow_offset_y: Number(document.getElementById("bsIsoShadowOffY")?.value) || 0,
        })
      });
      const rawTxt = await resp.text();
      let data = null;
      try {
        data = JSON.parse(rawTxt);
      } catch (e) {
        throw new Error(`HTTP ${resp.status}: ${rawTxt.slice(0, 300)}`);
      }
      if (!resp.ok || !data.ok) {
        throw new Error(data.message || `Ошибка сервера HTTP ${resp.status}`);
      }
      if (typeof hideBusyOverlay === "function") hideBusyOverlay();
      bsSetStatus(data.message);
      await bsAlert(data.message);
      bsTargetPreviewDomain = "iso";
      bsSwitchTargetPreviewDomain("iso");
      bsLoadTargetUnitPreview();
    } catch (err) {
      if (typeof hideBusyOverlay === "function") hideBusyOverlay();
      const msg = "❌ Ошибка вшивания ГК 2D: " + (err?.message || err);
      bsSetStatus(msg);
      await bsAlert(msg);
    } finally {
      if (typeof hideBusyOverlay === "function") hideBusyOverlay();
      if (btnEl) {
        btnEl.disabled = false;
        btnEl.textContent = origText;
      }
    }
  };

  let bsWorkMode = "2d";
  const bsDetachedTabs = { "2d": false, "3d": false };

  function bsSyncFolderTabsLayout() {
    const anyDetached = bsDetachedTabs["2d"] || bsDetachedTabs["3d"];
    const tabsBar = document.querySelector("#battle-studio-modal .bs-folder-tabs");
    if (tabsBar) {
      tabsBar.style.display = anyDetached ? "none" : "flex";
    }
    const is2D = (bsWorkMode === "2d");
    const tab2D = document.getElementById("bsTabBtn2D");
    const tab3D = document.getElementById("bsTabBtn3D");
    if (tab2D) tab2D.classList.toggle("active-2d", is2D);
    if (tab3D) tab3D.classList.toggle("active-3d", !is2D);

    const panel2D = document.getElementById("bsPanel2D");
    const panel3D = document.getElementById("bsPanel3D");
    if (panel2D) {
      if (bsDetachedTabs["2d"]) {
        panel2D.style.display = "flex";
      } else {
        const show2D = bsDetachedTabs["3d"] ? true : is2D;
        panel2D.style.display = show2D ? "flex" : "none";
        panel2D.classList.toggle("bs-folder-body", !anyDetached);
        panel2D.classList.toggle("tab-left-active", !anyDetached && show2D);
      }
    }
    if (panel3D) {
      if (bsDetachedTabs["3d"]) {
        panel3D.style.display = "flex";
      } else {
        const show3D = bsDetachedTabs["2d"] ? true : !is2D;
        panel3D.style.display = show3D ? "flex" : "none";
        panel3D.classList.toggle("bs-folder-body", !anyDetached);
        panel3D.classList.toggle("tab-right-active", !anyDetached && show3D);
      }
    }
  }

  window.bsSwitchWorkTab = function (mode) {
    if (window.__bsSuppressTabClick) {
      window.__bsSuppressTabClick = false;
      return;
    }
    bsWorkMode = mode === "3d" ? "3d" : "2d";
    const is2D = bsWorkMode === "2d";
    if (!bsDockState) {
      bsSyncFolderTabsLayout();
    }

    const fbxCvs = document.getElementById("bsFbxCanvas");
    const animImg = document.getElementById("bsAnimFrame");
    const stage = document.getElementById("bsStageWrap");
    const readout = document.getElementById("bsRectReadout");

    if (is2D) {
      if (typeof window.bsClearActive3D === "function") window.bsClearActive3D();
      if (fbxCvs) fbxCvs.style.display = "none";
      if (stage) {
        stage.style.cursor = "default";
        stage.title = "Ctrl + ЛКМ: сдвиг модели • Ctrl + ПКМ: сдвиг тени • Alt + колесо: масштаб • Двойной клик (с Ctrl): сброс";
      }
      if (bsActive2DSlotKey && bs2DSlotFrames[bsActive2DSlotKey]) {
        bsShow2DDataUrl(bsActive2DSlotKey, bs2DSlotFrames[bsActive2DSlotKey], "");
      } else {
        if (animImg) animImg.style.display = "none";
        if (readout) readout.textContent = "Режим 2D • Ctrl + ЛКМ: сдвиг модели • Ctrl + ПКМ: сдвиг тени • Alt + колесо: размер модели";
      }
      bsDrawCellMarker();
    } else {
      if (typeof bsHideIsoShadowPreview === "function") bsHideIsoShadowPreview();
      if (animImg) animImg.style.display = "none";
      if (fbxCvs) fbxCvs.style.display = "block";
      if (stage) {
        stage.style.cursor = "grab";
        stage.title = "Перетаскивайте мышкой для настройки позиции (или стрелками клавиатуры)";
      }
      if (readout) readout.textContent = "Холст 800×600 • Режим 3D: загрузите .fbx для боя (STIL/ATKA/HITA) или карты (STOP/MOVE)";
      if (typeof window.bsRestoreLast3D === "function") window.bsRestoreLast3D();
      bsRepositionOnly();
    }
  };

  window.bsRepositionOnly = function () {
    const base = bsGetCellBase();
    const isIso = (typeof window.bsHasActiveIso === "function") && window.bsHasActiveIso();
    const ox = Number(document.getElementById(isIso ? "bsIsoModelOffX" : "bsModelOffX")?.value) || 0;
    const oy = Number(document.getElementById(isIso ? "bsIsoModelOffY" : "bsModelOffY")?.value) || 0;
    const fx = base.x + (Number(document.getElementById("bsModelOffX")?.value) || 0);
    const fy = base.y + (Number(document.getElementById("bsModelOffY")?.value) || 0);
    const footXEl = document.getElementById("bsFootX");
    const footYEl = document.getElementById("bsFootY");
    if (footXEl) footXEl.value = fx;
    if (footYEl) footYEl.value = fy;

    const ch = document.getElementById("bsCrosshair");
    if (ch) {
      if (bsWorkMode === "2d") {
        ch.style.display = "none";
      } else {
        ch.style.display = "block";
        ch.style.left = (isIso ? (240 + ox) : fx) + "px";
        ch.style.top = (isIso ? (240 + oy) : (fy - 45)) + "px";
      }
    }
    bsDrawCellMarker();
    if (bsWorkMode === "3d" && typeof bsUpdateFbxTransform === "function") bsUpdateFbxTransform();
  };

  function bsGetCellBase() {
    const sz = document.getElementById("bsCellSize")?.value || "1";
    const isD00 = (bsPreviewSide === "D00");
    if (sz === "2") return { x: isD00 ? 390 : 410, y: 520 };
    return { x: isD00 ? 395 : 405, y: 510 };
  }

  let bsLoadedMarkerKind = "";

  function bsDrawCellMarker() {
    bsFitCenterStage();
    const cvs = document.getElementById("bsCellMarkerCanvas");
    const markerImg = document.getElementById("bsCellMarkerGif");
    if (!cvs) return;
    const stSize = bsGetCurrentStageSize();
    const ctx = cvs.getContext("2d");
    ctx.clearRect(0, 0, stSize.w, stSize.h);
    const ch = document.getElementById("bsCrosshair");

    const isIso = (typeof window.bsHasActiveIso === "function") && window.bsHasActiveIso();
    const isIso2D = (bsWorkMode === "2d" && Boolean(bsLastIsoPreviewUrl));

    const placeBattleMarker1to1 = () => {
      if (!markerImg) return;
      const sz = document.getElementById("bsCellSize")?.value || "1";
      const kind = sz === "2" ? "large" : "small";
      const cx = 400;
      const cy = 300 + 190;

      const applyNaturalPos = () => {
        const mw = markerImg.naturalWidth || 120;
        const mh = markerImg.naturalHeight || 70;
        markerImg.style.width = mw + "px";
        markerImg.style.height = mh + "px";
        markerImg.style.left = Math.round(cx - mw / 2) + "px";
        markerImg.style.top = Math.round(cy - mh / 2) + "px";
        markerImg.style.display = "block";
      };

      if (bsLoadedMarkerKind !== kind) {
        bsLoadedMarkerKind = kind;
        markerImg.onload = applyNaturalPos;
        markerImg.src = `/api/cell_marker/${kind}`;
      } else {
        applyNaturalPos();
      }
    };

    if (bsWorkMode === "2d" && !isIso2D) {
      if (ch) ch.style.display = "none";
      placeBattleMarker1to1();
      return;
    }

    if (ch) ch.style.display = isIso2D ? "none" : "block";

    if (isIso || isIso2D) {
      if (markerImg) {
        const applyIsoPos = () => {
          markerImg.style.display = "block";
          markerImg.style.left = "0px";
          markerImg.style.top = "0px";
          markerImg.style.width = "480px";
          markerImg.style.height = "480px";
        };
        markerImg.onload = applyIsoPos;
        applyIsoPos();
        if (bsLoadedMarkerKind !== "iso") {
          bsLoadedMarkerKind = "iso";
          markerImg.src = "/api/cell_marker/iso";
        }
      }
      if (!isIso2D) {
        const ox = Number(document.getElementById("bsIsoModelOffX")?.value) || 0;
        const oy = Number(document.getElementById("bsIsoModelOffY")?.value) || 0;
        ctx.save();
        ctx.fillStyle = "#48c9b0";
        ctx.font = "bold 12px Segoe UI";
        ctx.fillText(`Эталон ГК 480×480 (кадр 360×360 по центру): dX=${ox}, dY=${oy}`, 65, 464);
        ctx.restore();
      }
    } else {
      placeBattleMarker1to1();
      const sz = document.getElementById("bsCellSize")?.value || "1";
      const base = bsGetCellBase();
      ctx.save();
      ctx.fillStyle = "#00ffcc";
      ctx.font = "bold 12px Segoe UI";
      ctx.fillText(`Эталон игры (${sz === "2" ? "MRKLARGE" : "MRKSMALL"} 800×600)`, base.x - 105, base.y + 18);
      ctx.restore();
    }
    bsFitCenterStage();
  }

  window.bsUpdateCellMarker = function () {
    bsRepositionOnly();
  };

  function bsGetCurrentStageSize() {
    const isIso3D = (typeof window.bsHasActiveIso === "function") && window.bsHasActiveIso();
    const isIso2D = (bsWorkMode === "2d" && Boolean(bsLastIsoPreviewUrl));
    return (isIso3D || isIso2D) ? { w: 480, h: 480 } : { w: 800, h: 600 };
  }

  window.bsFitCenterStage = function () {
    const mainEl = document.getElementById("bsMainCenter");
    const sizerEl = document.getElementById("bsStageSizer");
    const stageEl = document.getElementById("bsStageWrap");
    const stSize = bsGetCurrentStageSize();
    if (mainEl && sizerEl && stageEl) {
      stageEl.style.width = stSize.w + "px";
      stageEl.style.height = stSize.h + "px";

      const mCvs = document.getElementById("bsCellMarkerCanvas");
      const shCvs = document.getElementById("bsIsoShadowPreviewCanvas");
      if (mCvs && (mCvs.width !== stSize.w || mCvs.height !== stSize.h)) {
        mCvs.width = stSize.w;
        mCvs.height = stSize.h;
      }
      if (shCvs && (shCvs.width !== stSize.w || shCvs.height !== stSize.h)) {
        shCvs.width = stSize.w;
        shCvs.height = stSize.h;
      }

      const availW = Math.max(200, mainEl.clientWidth - 20);
      const availH = Math.max(150, mainEl.clientHeight - 44);
      const scale = Math.min(1, availW / stSize.w, availH / stSize.h);

      sizerEl.style.width = Math.round(stSize.w * scale) + "px";
      sizerEl.style.height = Math.round(stSize.h * scale) + "px";
      sizerEl.style.overflow = "hidden";
      stageEl.dataset.baseScale = String(scale);
      stageEl.style.position = "absolute";
      stageEl.style.left = "0px";
      stageEl.style.top = "0px";
      stageEl.style.transform = bsGetZoomTransform("stage", scale);
    }

    const getSiblingsHeight = (container, targetBox) => {
      if (!container) return 0;
      let total = 0;
      for (const ch of container.children) {
        if (ch === targetBox || ch.contains(targetBox)) continue;
        if (ch.offsetParent === null) continue;
        total += ch.offsetHeight + 8;
      }
      return total;
    };

    const effCard = document.getElementById("bsCardEffects");
    const effBox = document.getElementById("bsEffPreviewBox");
    const effCnt = document.getElementById("bsEffLayersContainer");
    if (effCard && effBox && effCnt) {
      const isFloat = effCard.classList.contains("bs-floating-panel");
      const fBody = isFloat ? effCard.querySelector(".bs-float-body") : null;
      const innerW = Math.max(180, (fBody ? fBody.clientWidth : effCard.clientWidth) - 24);
      const customH = Number(effBox.dataset.customH) || 0;
      let eScale;
      if (customH > 0) {
        eScale = Math.min(innerW / 800, customH / 600);
      } else {
        eScale = Math.min(isFloat ? 1.0 : 0.68, innerW / 800);
        if (isFloat && fBody && fBody.clientHeight > 0) {
          const controlsH = getSiblingsHeight(fBody, effBox);
          const availH = Math.max(160, fBody.clientHeight - controlsH - 18);
          eScale = Math.min(eScale, availH / 600);
        }
      }
      const eW = Math.round(800 * eScale);
      const eH = Math.round(600 * eScale);
      effBox.dataset.baseScale = String(eScale);
      effBox.style.width = eW + "px";
      effBox.style.height = eH + "px";
      effBox.style.margin = "0 auto";
      effCnt.style.transform = bsGetZoomTransform("effects", eScale);
    }

    const prevCard = document.getElementById("bsCardPreview");
    const box = document.getElementById("bsTargetPreviewBox");
    const cnt = document.getElementById("bsTargetUnitPreviewImg");
    if (prevCard && box && cnt) {
      const isFloat = prevCard.classList.contains("bs-floating-panel");
      const fBody = isFloat ? prevCard.querySelector(".bs-float-body") : null;
      const innerW = Math.max(180, (fBody ? fBody.clientWidth : prevCard.clientWidth) - 24);
      let pScale = Math.min(isFloat ? 1.0 : 0.68, innerW / 800);
      if (isFloat && fBody && fBody.clientHeight > 0) {
        const controlsH = getSiblingsHeight(fBody, box);
        const availH = Math.max(150, fBody.clientHeight - controlsH - 18);
        pScale = Math.min(pScale, availH / 600);
      }
      const pW = Math.round(800 * pScale);
      const pH = Math.round(600 * pScale);
      box.dataset.baseScale = String(pScale);
      box.style.width = pW + "px";
      box.style.height = pH + "px";
      box.style.margin = "0 auto";
      cnt.style.transformOrigin = "top left";
      if (bsTargetPreviewDomain === "iso") {
        cnt.style.transform = bsGetZoomTransform("preview", 1);
      } else {
        cnt.style.transform = bsGetZoomTransform("preview", pScale);
      }
    }
  };

  function bsInitSplitters() {
    const leftPanel = document.querySelector("#battle-studio-modal .bs-sidebar");
    const rightPanel = document.getElementById("bsRightPanel");
    const resLeft = document.getElementById("bsResizerLeft");
    const resRight = document.getElementById("bsResizerRight");

    function bindResizer(resEl, panelEl, isRight, defaultW, minW, maxW) {
      if (!resEl || !panelEl) return;
      let dragging = false;
      let startX = 0;
      let startW = 0;

      resEl.addEventListener("mousedown", (e) => {
        e.preventDefault();
        dragging = true;
        startX = e.clientX;
        startW = panelEl.getBoundingClientRect().width;
        resEl.classList.add("active");
        document.body.style.cursor = "ew-resize";
      });

      const sideKey = isRight ? "rightW" : "leftW";
      try {
        const savedW = Number(localStorage.getItem(`bs_panel_${sideKey}`));
        if (savedW >= minW && savedW <= maxW) {
          panelEl.style.width = Math.round(savedW) + "px";
        }
      } catch (e) {}

      resEl.addEventListener("dblclick", () => {
        panelEl.style.width = defaultW + "px";
        try { localStorage.removeItem(`bs_panel_${sideKey}`); } catch (e) {}
        bsFitCenterStage();
      });

      window.addEventListener("mousemove", (e) => {
        if (!dragging) return;
        const dx = e.clientX - startX;
        const nextW = Math.max(minW, Math.min(maxW, isRight ? (startW - dx) : (startW + dx)));
        panelEl.style.width = Math.round(nextW) + "px";
        bsFitCenterStage();
      });

      window.addEventListener("mouseup", () => {
        if (!dragging) return;
        dragging = false;
        resEl.classList.remove("active");
        document.body.style.cursor = "";
        try { localStorage.setItem(`bs_panel_${sideKey}`, String(parseInt(panelEl.style.width, 10) || defaultW)); } catch (e) {}
        if (typeof bsSaveDockState === "function") bsSaveDockState();
        bsFitCenterStage();
      });
    }

    bindResizer(resLeft, leftPanel, false, 365, 260, 560);
    bindResizer(resRight, rightPanel, true, 430, 260, 600);
    window.addEventListener("resize", () => {
      const modal = document.getElementById("battle-studio-modal");
      if (modal && modal.classList.contains("open")) bsFitCenterStage();
    });
  }

  window.bsDetachWorkTab = function (mode, clientX, clientY) {
    const m = mode === "3d" ? "3d" : "2d";
    if (bsDetachedTabs[m]) return;
    const panel = document.getElementById(m === "2d" ? "bsPanel2D" : "bsPanel3D");
    const modal = document.getElementById("battle-studio-modal");
    if (!panel || !modal) return;

    bsDetachedTabs[m] = true;
    panel.classList.remove("bs-folder-body", "tab-left-active", "tab-right-active");
    panel.classList.add("bs-floating-panel");
    panel.style.display = "flex";
    panel.style.left = Math.max(12, Math.min(window.innerWidth - 380, Math.round((clientX || 260) - 90))) + "px";
    panel.style.top = Math.max(12, Math.min(window.innerHeight - 220, Math.round((clientY || 140) - 18))) + "px";

    let hdr = panel.querySelector(".bs-float-header");
    if (!hdr) {
      hdr = document.createElement("div");
      hdr.className = "bs-float-header";
      const titleColor = m === "2d" ? "#f39c12" : "#00ffcc";
      const titleTxt = m === "2d" ? "🎞️ 2D графика (.gif)" : "🗺️ 3D графика (.fbx)";
      hdr.innerHTML = `
        <span style="font-size:12px; font-weight:700; color:${titleColor};">${titleTxt}</span>
        <button type="button" style="padding:2px 7px; font-size:11px; border-color:${titleColor}; color:${titleColor};" onclick="bsDockWorkTab('${m}')" title="Вернуть панель обратно во вкладки">📌 Вернуть</button>
      `;
      panel.insertBefore(hdr, panel.firstChild);

      let dragWin = false;
      let startM = { x: 0, y: 0 };
      let startPos = { l: 0, t: 0 };
      hdr.addEventListener("mousedown", (ev) => {
        if (ev.target && ev.target.tagName === "BUTTON") return;
        ev.preventDefault();
        dragWin = true;
        startM = { x: ev.clientX, y: ev.clientY };
        startPos = { l: parseInt(panel.style.left, 10) || 100, t: parseInt(panel.style.top, 10) || 100 };
        document.querySelectorAll("#battle-studio-modal .bs-floating-panel").forEach(p => { p.style.zIndex = "460"; });
        panel.style.zIndex = "465";
        document.body.style.cursor = "move";
      });
      window.addEventListener("mousemove", (ev) => {
        if (!dragWin) return;
        const nl = Math.max(6, Math.min(window.innerWidth - 120, startPos.l + (ev.clientX - startM.x)));
        const nt = Math.max(6, Math.min(window.innerHeight - 60, startPos.t + (ev.clientY - startM.y)));
        panel.style.left = nl + "px";
        panel.style.top = nt + "px";
      });
      window.addEventListener("mouseup", () => {
        if (!dragWin) return;
        dragWin = false;
        document.body.style.cursor = "";
      });
    }

    modal.appendChild(panel);
    window.__bsSuppressTabClick = false;
    const otherMode = m === "2d" ? "3d" : "2d";
    if (!bsDetachedTabs[otherMode]) {
      bsSwitchWorkTab(otherMode);
    } else {
      bsSyncFolderTabsLayout();
    }
    bsSetStatus(`🪟 Вкладка «${m.toUpperCase()}» вынесена в отдельное окно (перетаскивайте за шапку, «📌 Вернуть» — обратно в панель).`);
  };

  window.bsDockWorkTab = function (mode, silent) {
    const m = mode === "3d" ? "3d" : "2d";
    const panel = document.getElementById(m === "2d" ? "bsPanel2D" : "bsPanel3D");
    const folderWrap = document.querySelector("#battle-studio-modal .bs-folder-wrap");
    if (!panel || !folderWrap) return;

    bsDetachedTabs[m] = false;
    panel.classList.remove("bs-floating-panel");
    panel.classList.add("bs-folder-body");
    panel.style.left = "";
    panel.style.top = "";
    panel.style.zIndex = "";
    const hdr = panel.querySelector(".bs-float-header");
    if (hdr) hdr.remove();

    folderWrap.appendChild(panel);
    if (!silent) {
      bsSwitchWorkTab(m);
      bsSetStatus(`📌 Вкладка «${m.toUpperCase()}» возвращена в левую панель.`);
    }
  };

  function bsInitDetachableTabs() {
    [
      { id: "bsTabBtn2D", mode: "2d" },
      { id: "bsTabBtn3D", mode: "3d" },
    ].forEach(({ id, mode }) => {
      const btn = document.getElementById(id);
      if (!btn) return;
      btn.title = "Клик — переключить вкладку • Потяните мышкой в сторону — вынести в отдельное окно";
      btn.addEventListener("mousedown", (e) => {
        if (e.button !== 0 || bsDetachedTabs[mode]) return;
        const sx = e.clientX;
        const sy = e.clientY;
        let detached = false;

        const onMove = (mv) => {
          if (detached) return;
          if (Math.hypot(mv.clientX - sx, mv.clientY - sy) >= 24) {
            detached = true;
            window.__bsSuppressTabClick = true;
            cleanup();
            bsDetachWorkTab(mode, mv.clientX, mv.clientY);
          }
        };
        const onUp = () => {
          cleanup();
        };
        const cleanup = () => {
          window.removeEventListener("mousemove", onMove);
          window.removeEventListener("mouseup", onUp);
        };
        window.addEventListener("mousemove", onMove);
        window.addEventListener("mouseup", onUp);
      });
    });
  }

  const BS_DOCK_META = {
    unit:    { elId: "bsCardUnit",    title: "🎯 Юнит",    color: "#f1c40f" },
    tab2d:   { elId: "bsPanel2D",     title: "🎞️ 2D",      color: "#f39c12" },
    tab3d:   { elId: "bsPanel3D",     title: "🗺️ 3D",      color: "#00ffcc" },
    sounds:  { elId: "bsCardSounds",  title: "🔊 Звуки",   color: "#58d68d" },
    preview: { elId: "bsCardPreview", title: "👁️ В игре",  color: "#f1c40f" },
    effects: { elId: "bsCardEffects", title: "✨ Эффекты", color: "#d291ff" },
  };
  const BS_DOCK_STORAGE_KEY = "bs_dock_layout_v1";

  function bsGetDefaultDockLayout() {
    return {
      left: [["unit"], ["tab2d", "tab3d"], ["sounds"]],
      right: [["preview"], ["effects"]],
      floating: [],
      activeTabs: { "tab2d+tab3d": "tab2d" },
    };
  }

  let bsDockState = null;

  function bsNormalizeDockState(parsed) {
    const def = bsGetDefaultDockLayout();
    if (!parsed || !Array.isArray(parsed.left) || !Array.isArray(parsed.right)) return def;

    const validIds = new Set(Object.keys(BS_DOCK_META));
    const seen = new Set();
    const cleanGroups = (cols) => cols
      .map(grp => (Array.isArray(grp) ? grp.filter(id => validIds.has(id) && !seen.has(id) && seen.add(id)) : []))
      .filter(grp => grp.length > 0);

    const left = cleanGroups(parsed.left);
    const right = cleanGroups(parsed.right);
    const maxX = Math.max(40, (window.innerWidth || 1280) - 180);
    const maxY = Math.max(40, (window.innerHeight || 720) - 100);
    const floating = Array.isArray(parsed.floating)
      ? parsed.floating
          .filter(f => f && validIds.has(f.id) && !seen.has(f.id) && seen.add(f.id))
          .map(f => ({
            id: f.id,
            x: Math.min(Math.max(6, Number(f.x) || 120), maxX),
            y: Math.min(Math.max(6, Number(f.y) || 100), maxY),
            w: f.w ? Math.max(250, Number(f.w)) : undefined,
            h: f.h ? Math.max(150, Number(f.h)) : undefined,
          }))
      : [];

    // Если какой-то модуль пропал из сохранённой схемы — добавляем его в левую панель
    validIds.forEach(id => {
      if (!seen.has(id)) left.push([id]);
    });

    return {
      left,
      right,
      floating,
      activeTabs: (parsed.activeTabs && typeof parsed.activeTabs === "object") ? parsed.activeTabs : def.activeTabs,
    };
  }

  function bsLoadDockState() {
    let raw = null;
    try { raw = localStorage.getItem(BS_DOCK_STORAGE_KEY); } catch (e) {}
    if (!raw && window.name && window.name.startsWith("BS_DOCK:")) {
      raw = window.name.slice("BS_DOCK:".length);
    }
    if (raw) {
      try {
        return bsNormalizeDockState(JSON.parse(raw));
      } catch (e) {}
    }
    return bsGetDefaultDockLayout();
  }

  async function bsLoadDockStateFromServer() {
    try {
      const resp = await fetch("/api/dock_layout");
      const data = await resp.json();
      if (data && data.ok && data.layout) {
        bsDockState = bsNormalizeDockState(data.layout);
        const serialized = JSON.stringify(bsDockState);
        try { localStorage.setItem(BS_DOCK_STORAGE_KEY, serialized); } catch (e) {}
        if (data.panel_widths) {
          const leftPanel = document.querySelector("#battle-studio-modal .bs-sidebar");
          const rightPanel = document.getElementById("bsRightPanel");
          if (leftPanel && data.panel_widths.leftW) {
            leftPanel.style.width = data.panel_widths.leftW + "px";
            try { localStorage.setItem("bs_panel_leftW", String(data.panel_widths.leftW)); } catch (e) {}
          }
          if (rightPanel && data.panel_widths.rightW) {
            rightPanel.style.width = data.panel_widths.rightW + "px";
            try { localStorage.setItem("bs_panel_rightW", String(data.panel_widths.rightW)); } catch (e) {}
          }
        }
        bsRenderDockLayout();
      }
    } catch (e) {}
  }

  let bsSaveServerTimer = null;
  function bsSaveDockState() {
    if (!bsDockState) return;
    (bsDockState.floating || []).forEach(fItem => {
      const meta = BS_DOCK_META[fItem.id];
      const card = meta ? document.getElementById(meta.elId) : null;
      if (card && card.classList.contains("bs-floating-panel")) {
        const l = parseInt(card.style.left, 10);
        const t = parseInt(card.style.top, 10);
        const w = parseInt(card.style.width, 10);
        const h = parseInt(card.style.height, 10);
        if (!Number.isNaN(l)) fItem.x = l;
        if (!Number.isNaN(t)) fItem.y = t;
        if (!Number.isNaN(w) && w >= 250) fItem.w = w;
        if (!Number.isNaN(h) && h >= 150) fItem.h = h;
      }
    });
    const serialized = JSON.stringify(bsDockState);
    try { localStorage.setItem(BS_DOCK_STORAGE_KEY, serialized); } catch (e) {}
    try { window.name = "BS_DOCK:" + serialized; } catch (e) {}

    clearTimeout(bsSaveServerTimer);
    bsSaveServerTimer = setTimeout(() => {
      const leftW = parseInt(document.querySelector("#battle-studio-modal .bs-sidebar")?.style.width, 10) || null;
      const rightW = parseInt(document.getElementById("bsRightPanel")?.style.width, 10) || null;
      fetch("/api/dock_layout", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          layout: bsDockState,
          panel_widths: { leftW, rightW }
        })
      }).catch(() => {});
    }, 150);
  }

  function bsRemoveModuleFromState(modId) {
    ["left", "right"].forEach(col => {
      bsDockState[col] = bsDockState[col].map(grp => grp.filter(id => id !== modId)).filter(grp => grp.length > 0);
    });
    bsDockState.floating = (bsDockState.floating || []).filter(f => f.id !== modId);
  }

  function bsRenderDockLayout() {
    const modal = document.getElementById("battle-studio-modal");
    const leftCol = modal?.querySelector(".bs-sidebar");
    const rightCol = document.getElementById("bsRightPanel");
    if (!modal || !leftCol || !rightCol) return;

    const oldFolder = modal.querySelector(".bs-folder-wrap");
    if (oldFolder) oldFolder.style.display = "none";

    Object.keys(BS_DOCK_META).forEach(modId => {
      const card = document.getElementById(BS_DOCK_META[modId].elId);
      if (card) {
        card.style.display = "flex";
        card.classList.remove("bs-floating-panel", "bs-folder-body", "tab-left-active", "tab-right-active", "bs-dyn-tab-body");
        card.style.left = "";
        card.style.top = "";
        card.style.width = "";
        card.style.height = "";
        card.style.zIndex = "";
        const oldFloatHdr = card.querySelector(".bs-float-header");
        if (oldFloatHdr) oldFloatHdr.remove();
        const oldFloatRes = card.querySelector(".bs-float-resizer");
        if (oldFloatRes) oldFloatRes.remove();
        const oldFloatBody = card.querySelector(".bs-float-body");
        if (oldFloatBody) {
          while (oldFloatBody.firstChild) {
            card.appendChild(oldFloatBody.firstChild);
          }
          oldFloatBody.remove();
        }
        modal.appendChild(card);
      }
    });
    modal.querySelectorAll(".bs-dyn-tab-wrap").forEach(w => w.remove());

    const renderColumn = (colEl, groups) => {
      groups.forEach(grp => {
        if (!grp.length) return;
        if (grp.length === 1) {
          const card = document.getElementById(BS_DOCK_META[grp[0]]?.elId);
          if (card) {
            card.style.display = "flex";
            colEl.appendChild(card);
            if (grp[0] === "tab2d" || grp[0] === "tab3d") bsWorkMode = grp[0] === "tab3d" ? "3d" : "2d";
          }
          return;
        }
        const grpKey = grp.join("+");
        const activeId = grp.includes(bsDockState.activeTabs[grpKey]) ? bsDockState.activeTabs[grpKey] : grp[0];
        bsDockState.activeTabs[grpKey] = activeId;

        const wrap = document.createElement("div");
        wrap.className = "bs-dyn-tab-wrap";
        const bar = document.createElement("div");
        bar.className = "bs-dyn-tabs-bar";

        grp.forEach(modId => {
          const meta = BS_DOCK_META[modId];
          if (!meta) return;
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "bs-dyn-tab-btn" + (modId === activeId ? " active" : "");
          btn.textContent = meta.title;
          btn.style.borderColor = modId === activeId ? meta.color : "#323244";
          btn.style.color = modId === activeId ? meta.color : "#9a9ab0";
          btn.onclick = () => {
            if (window.__bsSuppressTabClick) { window.__bsSuppressTabClick = false; return; }
            bsDockState.activeTabs[grpKey] = modId;
            bsSaveDockState();
            bsRenderDockLayout();
            if (modId === "tab2d" || modId === "tab3d") {
              bsSwitchWorkTab(modId === "tab3d" ? "3d" : "2d");
            }
          };
          bsBindDragStart(btn, modId, false);
          bar.appendChild(btn);
        });
        wrap.appendChild(bar);

        grp.forEach(modId => {
          const card = document.getElementById(BS_DOCK_META[modId]?.elId);
          if (!card) return;
          card.classList.add("bs-dyn-tab-body");
          card.style.display = (modId === activeId) ? "flex" : "none";
          wrap.appendChild(card);
        });
        colEl.appendChild(wrap);
      });
    };

    renderColumn(leftCol, bsDockState.left);
    renderColumn(rightCol, bsDockState.right);
    bsRenderFloatingModules(modal);
    if (typeof bsFitCenterStage === "function") bsFitCenterStage();
  }

  function bsRenderFloatingModules(modal) {
    (bsDockState.floating || []).forEach(fItem => {
      const meta = BS_DOCK_META[fItem.id];
      const card = meta ? document.getElementById(meta.elId) : null;
      if (!card) return;
      card.classList.add("bs-floating-panel");
      card.style.display = "flex";
      card.style.left = (fItem.x || 280) + "px";
      card.style.top = (fItem.y || 120) + "px";
      if (fItem.w) card.style.width = fItem.w + "px";
      if (fItem.h) card.style.height = fItem.h + "px";

      const hdr = document.createElement("div");
      hdr.className = "bs-float-header";
      hdr.innerHTML = `
        <span style="font-size:12px; font-weight:700; color:${meta.color};">${meta.title}</span>
        <button type="button" style="padding:2px 6px; font-size:10px; border-color:${meta.color}; color:${meta.color};">📌 В панель</button>
      `;
      hdr.querySelector("button").onclick = () => {
        bsRemoveModuleFromState(fItem.id);
        bsDockState.left.push([fItem.id]);
        bsSaveDockState();
        bsRenderDockLayout();
      };
      const bodyWrap = document.createElement("div");
      bodyWrap.className = "bs-float-body";
      while (card.firstChild) {
        bodyWrap.appendChild(card.firstChild);
      }
      card.appendChild(hdr);
      card.appendChild(bodyWrap);
      bsBindDragStart(hdr, fItem.id, true);

      const resizer = document.createElement("div");
      resizer.className = "bs-float-resizer";
      resizer.title = "Потяните, чтобы изменить размер окна";
      resizer.addEventListener("mousedown", (ev) => {
        if (ev.button !== 0) return;
        ev.preventDefault();
        ev.stopPropagation();
        const sx = ev.clientX;
        const sy = ev.clientY;
        const rect = card.getBoundingClientRect();
        const sw = rect.width;
        const sh = rect.height;
        document.body.style.cursor = "nwse-resize";

        const onResizeMove = (mv) => {
          const nw = Math.max(250, Math.min(window.innerWidth - 24, Math.round(sw + (mv.clientX - sx))));
          const nh = Math.max(150, Math.min(window.innerHeight - 24, Math.round(sh + (mv.clientY - sy))));
          card.style.width = nw + "px";
          card.style.height = nh + "px";
          fItem.w = nw;
          fItem.h = nh;
          if (typeof bsFitCenterStage === "function") bsFitCenterStage();
        };
        const onResizeUp = () => {
          document.body.style.cursor = "";
          window.removeEventListener("mousemove", onResizeMove);
          window.removeEventListener("mouseup", onResizeUp);
          bsSaveDockState();
        };
        window.addEventListener("mousemove", onResizeMove);
        window.addEventListener("mouseup", onResizeUp);
      });
      card.appendChild(resizer);

      modal.appendChild(card);
    });
  }

  function bsBindDragStart(handleEl, modId, alreadyFloating) {
    handleEl.addEventListener("mousedown", (e) => {
      if (e.button !== 0 || (e.target && ["BUTTON", "INPUT", "SELECT"].includes(e.target.tagName) && handleEl !== e.target)) return;
      const sx = e.clientX, sy = e.clientY;
      let dragging = Boolean(alreadyFloating);
      const card = document.getElementById(BS_DOCK_META[modId]?.elId);
      const modal = document.getElementById("battle-studio-modal");
      if (!card || !modal) return;
      const leftCol = modal.querySelector(".bs-sidebar");
      const rightCol = document.getElementById("bsRightPanel");
      let startPos = { l: parseInt(card.style.left, 10) || Math.max(12, sx - 120), t: parseInt(card.style.top, 10) || Math.max(12, sy - 16) };

      const clearHighlights = () => modal.querySelectorAll(".bs-dock-drop-col, .bs-dock-drop-tab").forEach(el => el.classList.remove("bs-dock-drop-col", "bs-dock-drop-tab"));

      const findDrop = (cx, cy) => {
        clearHighlights();
        card.style.pointerEvents = "none";
        const under = document.elementFromPoint(cx, cy);
        card.style.pointerEvents = "";
        if (!under) return null;

        const targetCard = under.closest("#battle-studio-modal .bs-card:not(.bs-floating-panel)");
        if (targetCard && targetCard.id !== card.id) {
          const targetMod = Object.keys(BS_DOCK_META).find(k => BS_DOCK_META[k].elId === targetCard.id);
          if (targetMod) { targetCard.classList.add("bs-dock-drop-tab"); return { type: "tab", targetMod }; }
        }
        const targetWrap = under.closest("#battle-studio-modal .bs-dyn-tab-wrap");
        if (targetWrap) {
          const firstCard = targetWrap.querySelector(".bs-card");
          const targetMod = firstCard ? Object.keys(BS_DOCK_META).find(k => BS_DOCK_META[k].elId === firstCard.id) : null;
          if (targetMod && targetMod !== modId) { targetWrap.classList.add("bs-dock-drop-tab"); return { type: "tab", targetMod }; }
        }
        if (leftCol && leftCol.contains(under)) { leftCol.classList.add("bs-dock-drop-col"); return { type: "col", col: "left" }; }
        if (rightCol && rightCol.contains(under)) { rightCol.classList.add("bs-dock-drop-col"); return { type: "col", col: "right" }; }
        return null;
      };

      const onMove = (mv) => {
        if (!dragging) {
          if (Math.hypot(mv.clientX - sx, mv.clientY - sy) < 22) return;
          dragging = true;
          window.__bsSuppressTabClick = true;
          startPos = { l: Math.max(12, mv.clientX - 120), t: Math.max(12, mv.clientY - 16) };
          bsRemoveModuleFromState(modId);
          bsDockState.floating.push({ id: modId, x: startPos.l, y: startPos.t });
          bsRenderDockLayout();
        }
        const curCard = document.getElementById(BS_DOCK_META[modId]?.elId);
        if (curCard) {
          const nl = Math.max(6, Math.min(window.innerWidth - 140, startPos.l + (mv.clientX - sx)));
          const nt = Math.max(6, Math.min(window.innerHeight - 60, startPos.t + (mv.clientY - sy)));
          curCard.style.left = nl + "px";
          curCard.style.top = nt + "px";
          const fObj = (bsDockState.floating || []).find(f => f.id === modId);
          if (fObj) { fObj.x = nl; fObj.y = nt; }
        }
        findDrop(mv.clientX, mv.clientY);
      };

      const onUp = (upEv) => {
        window.removeEventListener("mousemove", onMove);
        window.removeEventListener("mouseup", onUp);
        if (!dragging) return;
        const drop = findDrop(upEv.clientX, upEv.clientY);
        clearHighlights();
        if (drop) {
          bsRemoveModuleFromState(modId);
          if (drop.type === "tab") {
            let merged = false;
            ["left", "right"].forEach(col => bsDockState[col].forEach(grp => {
              if (grp.includes(drop.targetMod) && !grp.includes(modId)) { grp.push(modId); bsDockState.activeTabs[grp.join("+")] = modId; merged = true; }
            }));
            if (!merged) bsDockState.left.push([modId]);
          } else if (drop.type === "col") bsDockState[drop.col].push([modId]);
        }
        bsSaveDockState();
        bsRenderDockLayout();
      };
      window.addEventListener("mousemove", onMove);
      window.addEventListener("mouseup", onUp);
    });
  }

  window.bsResetDockLayout = function () {
    bsDockState = bsGetDefaultDockLayout();
    bsSaveDockState();
    try {
      localStorage.removeItem("bs_panel_leftW");
      localStorage.removeItem("bs_panel_rightW");
      if (window.name && window.name.startsWith("BS_DOCK:")) window.name = "";
    } catch (e) {}
    const leftPanel = document.querySelector("#battle-studio-modal .bs-sidebar");
    const rightPanel = document.getElementById("bsRightPanel");
    if (leftPanel) leftPanel.style.width = "365px";
    if (rightPanel) rightPanel.style.width = "430px";
    bsRenderDockLayout();
    bsSetStatus("↺ Раскладка панелей, вкладок и ширина колонок сброшены к стандартным.");
  };

  function bsInitModularDocking() {
    bsDockState = bsLoadDockState();
    Object.keys(BS_DOCK_META).forEach(modId => {
      const meta = BS_DOCK_META[modId];
      const card = document.getElementById(meta.elId);
      if (!card || card.querySelector(".bs-dock-handle")) return;
      const h = document.createElement("div");
      h.className = "bs-dock-handle";
      h.style.color = meta.color;
      h.innerHTML = `<span>⠿ ${meta.title}</span><span style="font-size:10px; color:#777;">тяните</span>`;
      h.title = "Потяните за заголовок, чтобы вынести в окно, перенести в другую панель или объединить во вкладки";
      card.insertBefore(h, card.firstChild);
      bsBindDragStart(h, modId, false);
    });
    bsRenderDockLayout();
    bsLoadDockStateFromServer();
  }

  const BS_KNOB_DIRS = [
    { dir: 0, angleDeg: 135, short: "0: ↙ Левый низ",   degTxt: "-45°" },
    { dir: 1, angleDeg: 180, short: "1: ← Влево",       degTxt: "-90°" },
    { dir: 2, angleDeg: 225, short: "2: ↖ Левый верх",  degTxt: "-135°" },
    { dir: 3, angleDeg: 270, short: "3: ↑ Вверх",       degTxt: "180°" },
    { dir: 4, angleDeg: 315, short: "4: ↗ Правый верх", degTxt: "+135°" },
    { dir: 5, angleDeg: 0,   short: "5: → Вправо",      degTxt: "+90°" },
    { dir: 6, angleDeg: 45,  short: "6: ↘ Правый низ",  degTxt: "+45°" },
    { dir: 7, angleDeg: 90,  short: "7: ↓ Вниз",        degTxt: "0°" },
  ];

  let bsCurrentIsoKnobDir = 0;

  window.bsSyncIsoDirectionKnobs = function (dirIdx, triggerPreview = false) {
    const d = ((Number(dirIdx) || 0) % 8 + 8) % 8;
    bsCurrentIsoKnobDir = d;
    const meta = BS_KNOB_DIRS[d];

    const sel = document.getElementById("bsIsoDirSelect");
    if (sel) sel.value = String(d);

    const lbl3D = document.getElementById("bsIsoKnob3DLabel");
    if (lbl3D) lbl3D.textContent = `${meta.short} (${meta.degTxt})`;
    const lbl2D = document.getElementById("bsIsoKnob2DLabel");
    if (lbl2D) lbl2D.textContent = meta.short;
    const lblEff = document.getElementById("bsIsoKnobEffLabel");
    if (lblEff) lblEff.textContent = meta.short;

    ["bsIsoKnob3D", "bsIsoKnob2D", "bsIsoKnobEff"].forEach((elId) => {
      const box = document.getElementById(elId);
      if (!box) return;
      const accent = elId === "bsIsoKnob2D" ? "#f39c12" : "#00ffcc";
      const needle = box.querySelector(".bs-knob-needle");
      const dot = box.querySelector(".bs-knob-dot");
      const centerNum = box.querySelector(".bs-knob-num");
      if (needle) needle.setAttribute("transform", `rotate(${meta.angleDeg} 50 50)`);
      if (dot) dot.setAttribute("transform", `rotate(${meta.angleDeg} 50 50)`);
      if (centerNum) centerNum.textContent = String(d);

      box.querySelectorAll(".bs-knob-tick").forEach((tEl) => {
        const tDir = Number(tEl.dataset.dir);
        const isAct = tDir === d;
        tEl.setAttribute("stroke", isAct ? accent : "#6c5238");
        tEl.setAttribute("stroke-width", isAct ? "3.2" : "2.0");
      });
    });

    if (triggerPreview) {
      if (bsEffDomain === "iso") {
        bsEffIsoDir = d;
        bsEffTrackerState.frameIdx = 0;
        if (typeof bsRenderDonorLayersList === "function") bsRenderDonorLayersList();
        if (typeof bsRenderEffectOverlays === "function") bsRenderEffectOverlays();
      }
      if (bsWorkMode === "3d" && typeof window.bsSetIsoDirPreview === "function") {
        window.bsSetIsoDirPreview(d);
      } else if (bsWorkMode === "2d" && typeof window.bsPreviewIso2DSlot === "function") {
        const act = typeof bsCurrentIso2DTab !== "undefined" ? bsCurrentIso2DTab : "STOP";
        if (bsIso2DSlotFrames[`${act}_${d}`]) {
          window.bsPreviewIso2DSlot(act, d);
        } else if (bsIso2DSlotFrames[`STOP_${d}`]) {
          window.bsPreviewIso2DSlot("STOP", d);
        } else if (bsIso2DSlotFrames[`MOVE_${d}`]) {
          window.bsPreviewIso2DSlot("MOVE", d);
        }
      }
    }
  };

  function bsInitIsoDirectionKnobs() {
    ["bsIsoKnob3D", "bsIsoKnob2D", "bsIsoKnobEff"].forEach((elId) => {
      const box = document.getElementById(elId);
      if (!box) return;
      const accent = elId === "bsIsoKnob2D" ? "#f39c12" : "#00ffcc";
      const gradId = `${elId}_grad`;

      const ticksSvg = BS_KNOB_DIRS.map((item) => `
        <g class="bs-knob-tick-hit" data-dir="${item.dir}" style="cursor:pointer;">
          <line x1="81" y1="50" x2="96" y2="50" transform="rotate(${item.angleDeg} 50 50)" stroke="transparent" stroke-width="11" />
          <line class="bs-knob-tick" data-dir="${item.dir}" x1="82" y1="50" x2="94" y2="50" transform="rotate(${item.angleDeg} 50 50)" stroke="#6c5238" stroke-width="2.0" stroke-linecap="round" />
        </g>
      `).join("");

      box.innerHTML = `
        <svg viewBox="0 0 100 100">
          <defs>
            <radialGradient id="${gradId}" cx="38%" cy="32%" r="68%">
              <stop offset="0%" stop-color="#2c313d" />
              <stop offset="70%" stop-color="#14161d" />
              <stop offset="100%" stop-color="#090a0e" />
            </radialGradient>
          </defs>
          ${ticksSvg}
          <circle cx="50" cy="50" r="32" fill="url(#${gradId})" stroke="#383e4d" stroke-width="1.8" />
          <circle cx="50" cy="50" r="28.5" fill="none" stroke="rgba(255,255,255,0.06)" stroke-width="1" />
          <line class="bs-knob-needle" x1="59" y1="50" x2="79" y2="50" stroke="${accent}" stroke-width="3.2" stroke-linecap="round" />
          <circle class="bs-knob-dot" cx="76" cy="50" r="2.4" fill="#ffffff" />
          <circle cx="50" cy="50" r="10.5" fill="#101218" stroke="#2d3340" stroke-width="1.2" />
          <text class="bs-knob-num" x="50" y="53.5" text-anchor="middle" fill="${accent}" font-size="11" font-weight="700" font-family="Segoe UI, sans-serif">0</text>
        </svg>
      `;

      const angleToNearestDir = (clientX, clientY) => {
        const rect = box.getBoundingClientRect();
        const cx = rect.left + rect.width / 2;
        const cy = rect.top + rect.height / 2;
        let deg = (Math.atan2(clientY - cy, clientX - cx) * 180) / Math.PI;
        if (deg < 0) deg += 360;
        let best = 0;
        let bestDiff = 999;
        BS_KNOB_DIRS.forEach((item) => {
          let diff = Math.abs(deg - item.angleDeg);
          if (diff > 180) diff = 360 - diff;
          if (diff < bestDiff) {
            bestDiff = diff;
            best = item.dir;
          }
        });
        return best;
      };

      let draggingKnob = false;
      box.addEventListener("mousedown", (e) => {
        if (e.button !== 0) return;
        e.preventDefault();
        draggingKnob = true;
        const nextD = angleToNearestDir(e.clientX, e.clientY);
        window.bsSyncIsoDirectionKnobs(nextD, true);
      });

      window.addEventListener("mousemove", (e) => {
        if (!draggingKnob) return;
        const nextD = angleToNearestDir(e.clientX, e.clientY);
        if (nextD !== bsCurrentIsoKnobDir) {
          window.bsSyncIsoDirectionKnobs(nextD, true);
        }
      });

      window.addEventListener("mouseup", () => {
        draggingKnob = false;
      });

      box.addEventListener("wheel", (e) => {
        e.preventDefault();
        const step = e.deltaY > 0 ? 1 : -1;
        window.bsSyncIsoDirectionKnobs(bsCurrentIsoKnobDir + step, true);
      }, { passive: false });
    });

    window.bsSyncIsoDirectionKnobs(0, false);
  }

  const bsZoomStates = {
    stage:   { z: 1, px: 0, py: 0 },
    preview: { z: 1, px: 0, py: 0 },
    effects: { z: 1, px: 0, py: 0 },
  };

  function bsGetZoomTransform(key, baseScale) {
    const st = bsZoomStates[key] || { z: 1, px: 0, py: 0 };
    const totalScale = (baseScale || 1) * st.z;
    return `translate(${st.px.toFixed(1)}px, ${st.py.toFixed(1)}px) scale(${totalScale.toFixed(4)})`;
  }

  function bsResetPreviewZoom(key) {
    if (!bsZoomStates[key]) return;
    bsZoomStates[key].z = 1;
    bsZoomStates[key].px = 0;
    bsZoomStates[key].py = 0;
    if (typeof bsFitCenterStage === "function") bsFitCenterStage();
  }

  function bsInitPreviewZoomControls() {
    const configs = [
      { key: "stage",   boxId: "bsStageSizer",       getBaseScale: () => Number(document.getElementById("bsStageWrap")?.dataset.baseScale) || 1 },
      { key: "preview", boxId: "bsTargetPreviewBox", getBaseScale: () => Number(document.getElementById("bsTargetPreviewBox")?.dataset.baseScale) || 1 },
      { key: "effects", boxId: "bsEffPreviewBox",    getBaseScale: () => Number(document.getElementById("bsEffPreviewBox")?.dataset.baseScale) || 1 },
    ];

    configs.forEach(({ key, boxId, getBaseScale }) => {
      const box = document.getElementById(boxId);
      if (!box || box.dataset.zoomBound === "1") return;
      box.dataset.zoomBound = "1";

      box.addEventListener("wheel", (e) => {
        if (!e.ctrlKey) return;
        e.preventDefault();
        e.stopPropagation();

        const st = bsZoomStates[key];
        const rect = box.getBoundingClientRect();
        if (!rect.width || !rect.height) return;

        const mx = e.clientX - rect.left;
        const my = e.clientY - rect.top;
        const oldZ = st.z;
        const factor = e.deltaY < 0 ? 1.2 : (1 / 1.2);
        const nextZ = Math.max(1, Math.min(6, Number((oldZ * factor).toFixed(3))));

        if (nextZ === 1) {
          st.z = 1;
          st.px = 0;
          st.py = 0;
        } else {
          // Сохраняем точку под курсором на месте при изменении масштаба
          const ratio = nextZ / oldZ;
          st.px = mx - ratio * (mx - st.px);
          st.py = my - ratio * (my - st.py);
          st.z = nextZ;

          const minPx = rect.width * (1 - nextZ);
          const minPy = rect.height * (1 - nextZ);
          st.px = Math.max(minPx, Math.min(0, st.px));
          st.py = Math.max(minPy, Math.min(0, st.py));
        }

        if (typeof bsFitCenterStage === "function") bsFitCenterStage();
        bsSetStatus(st.z > 1
          ? `🔍 Масштаб просмотра: ${Math.round(st.z * 100)}% (перетаскивание: СКМ или Ctrl+ЛКМ • сброс: двойной клик)`
          : "🔍 Масштаб просмотра: 100%"
        );
      }, { passive: false });

      // Панорамирование увеличенного изображения (СКМ или Ctrl + ЛКМ)
      let panning = false;
      let panStart = { x: 0, y: 0 };
      let origPan = { px: 0, py: 0 };

      box.addEventListener("mousedown", (e) => {
        const st = bsZoomStates[key];
        if (st.z <= 1) return;
        const blockCtrlPan = (key === "stage" && bsWorkMode === "2d");
        if (e.button === 1 || (e.button === 0 && e.ctrlKey && !blockCtrlPan)) {
          e.preventDefault();
          e.stopPropagation();
          panning = true;
          panStart = { x: e.clientX, y: e.clientY };
          origPan = { px: st.px, py: st.py };
          document.body.style.cursor = "grabbing";
        }
      }, true);

      window.addEventListener("mousemove", (e) => {
        if (!panning) return;
        const st = bsZoomStates[key];
        const rect = box.getBoundingClientRect();
        const minPx = rect.width * (1 - st.z);
        const minPy = rect.height * (1 - st.z);
        st.px = Math.max(minPx, Math.min(0, origPan.px + (e.clientX - panStart.x)));
        st.py = Math.max(minPy, Math.min(0, origPan.py + (e.clientY - panStart.y)));
        if (typeof bsFitCenterStage === "function") bsFitCenterStage();
      });

      window.addEventListener("mouseup", () => {
        if (!panning) return;
        panning = false;
        document.body.style.cursor = "";
      });

      // Двойной клик сбрасывает зум обратно на 100%
      box.addEventListener("dblclick", (e) => {
        if (bsZoomStates[key].z > 1) {
          e.preventDefault();
          e.stopPropagation();
          bsResetPreviewZoom(key);
          bsSetStatus("🔍 Масштаб просмотра сброшен на 100%");
        }
      }, true);
    });
  }

  window.bsResetEffectLayerTransform = function (idx) {
    const lyr = bsScannedDonorLayers[idx];
    if (!lyr) return;
    lyr.dx = 0;
    lyr.dy = 0;
    lyr.scale = 1.0;
    lyr.rot = 0;
    bsRenderDonorLayersList();
    bsRenderEffectOverlays();
  };

  function bsGetActiveEditableEffectLayer() {
    const side = bsEffUnitSide || "A00";
    const visibleForSide = bsScannedDonorLayers
      .map((lyr, idx) => ({ lyr, idx }))
      .filter(({ lyr }) => {
        if (!lyr.visible || !lyr.data_url) return false;
        if (!bsEffShowUnit) return true;
        const lSide = (lyr.side || "").toUpperCase();
        return !lSide || lSide === side || lSide === "B00";
      });
    if (!visibleForSide.length) return null;
    // Приоритет отдаём эффекту атаки (не HEFF/TUCH), иначе берём первый видимый слой
    return visibleForSide.find(({ lyr }) => !bsIsHitEffectLayer(lyr)) || visibleForSide[0];
  }

  function bsInitEffectLayerTransformControls() {
    const effBox = document.getElementById("bsEffPreviewBox");
    if (!effBox || effBox.dataset.altTransformBound === "1") return;
    effBox.dataset.altTransformBound = "1";
    effBox.title = "Alt + ЛКМ: сдвиг • Alt + ПКМ: поворот • Alt + колесо: размер • Ctrl + колесо: лупа";

    // Подвижный разделитель высоты окна просмотра эффектов
    const effResizer = document.getElementById("bsEffPreviewResizer");
    if (effResizer && effResizer.dataset.bound !== "1") {
      effResizer.dataset.bound = "1";
      let resDragging = false;
      let startY = 0;
      let startH = 240;

      effResizer.addEventListener("mousedown", (e) => {
        if (e.button !== 0) return;
        e.preventDefault();
        e.stopPropagation();
        resDragging = true;
        startY = e.clientY;
        startH = effBox.getBoundingClientRect().height || 240;
        document.body.style.cursor = "ns-resize";
      });

      window.addEventListener("mousemove", (e) => {
        if (!resDragging) return;
        const nextH = Math.max(140, Math.min(600, Math.round(startH + (e.clientY - startY))));
        effBox.dataset.customH = String(nextH);
        bsFitCenterStage();
        if (typeof bsRenderEffectOverlays === "function") bsRenderEffectOverlays();
      });

      window.addEventListener("mouseup", () => {
        if (!resDragging) return;
        resDragging = false;
        document.body.style.cursor = "";
      });

      effResizer.addEventListener("dblclick", (e) => {
        e.preventDefault();
        delete effBox.dataset.customH;
        bsFitCenterStage();
        if (typeof bsRenderEffectOverlays === "function") bsRenderEffectOverlays();
      });
    }

    let draggingEff = false;
    let rotatingEff = false;
    let blockNextContextMenu = false;
    let startMouse = { x: 0, y: 0 };
    let startLayerPos = { dx: 0, dy: 0 };
    let startLayerRot = 0;
    let targetEntry = null;

    effBox.addEventListener("contextmenu", (e) => {
      if (e.altKey || rotatingEff || blockNextContextMenu || bsEffTrackerState.mode === "2pt") {
        e.preventDefault();
        e.stopPropagation();
        blockNextContextMenu = false;
      }
    }, true);

    effBox.addEventListener("mousedown", (e) => {
      if (!e.altKey || e.ctrlKey) return;
      const active = bsGetActiveEditableEffectLayer();
      if (!active) return;

      if (e.button === 0) {
        e.preventDefault();
        e.stopPropagation();
        draggingEff = true;
        targetEntry = active;
        startMouse = { x: e.clientX, y: e.clientY };
        startLayerPos = { dx: Number(active.lyr.dx) || 0, dy: Number(active.lyr.dy) || 0 };
        document.body.style.cursor = "move";
      } else if (e.button === 2) {
        e.preventDefault();
        e.stopPropagation();
        rotatingEff = true;
        blockNextContextMenu = true;
        targetEntry = active;
        startMouse = { x: e.clientX, y: e.clientY };
        startLayerRot = Number(active.lyr.rot) || 0;
        document.body.style.cursor = "ew-resize";
      }
    }, true);

    window.addEventListener("mousemove", (e) => {
      if (draggingEff && targetEntry) {
        const baseScale = Number(effBox.dataset.baseScale) || 0.5;
        const viewZoom = (bsZoomStates.effects && bsZoomStates.effects.z) || 1;
        const totalScale = Math.max(0.05, baseScale * viewZoom);

        const screenDx = Math.round((e.clientX - startMouse.x) / totalScale);
        const screenDy = Math.round((e.clientY - startMouse.y) / totalScale);
        const isD00 = String(targetEntry.lyr.side || "").toUpperCase() === "D00";

        targetEntry.lyr.dx = startLayerPos.dx + (isD00 ? -screenDx : screenDx);
        targetEntry.lyr.dy = startLayerPos.dy + screenDy;

        const dxInp = document.getElementById(`bsEffDxInp_${targetEntry.idx}`);
        const dyInp = document.getElementById(`bsEffDyInp_${targetEntry.idx}`);
        if (dxInp) dxInp.value = targetEntry.lyr.dx;
        if (dyInp) dyInp.value = targetEntry.lyr.dy;

        bsRenderEffectOverlays();
        bsSetStatus(`✨ Слой ${targetEntry.lyr.suffix}: dX=${targetEntry.lyr.dx}, dY=${targetEntry.lyr.dy}, угол=${targetEntry.lyr.rot || 0}°, размер=${Math.round((targetEntry.lyr.scale || 1) * 100)}%`);
        return;
      }

      if (rotatingEff && targetEntry) {
        const isD00 = String(targetEntry.lyr.side || "").toUpperCase() === "D00";
        const deltaDeg = Math.round((e.clientX - startMouse.x) * 0.6);
        let nextRot = startLayerRot + (isD00 ? -deltaDeg : deltaDeg);
        // Нормализуем угол в диапазон -180..+180
        while (nextRot > 180) nextRot -= 360;
        while (nextRot < -180) nextRot += 360;
        targetEntry.lyr.rot = nextRot;

        const rotTag = document.getElementById(`bsEffRotTag_${targetEntry.idx}`);
        if (rotTag) rotTag.textContent = `${nextRot}°`;

        bsRenderEffectOverlays();
        bsSetStatus(`🔄 Слой ${targetEntry.lyr.suffix}: угол наклона ${nextRot}° (размер=${Math.round((targetEntry.lyr.scale || 1) * 100)}%, dX=${targetEntry.lyr.dx}, dY=${targetEntry.lyr.dy})`);
      }
    });

    window.addEventListener("mouseup", () => {
      if (draggingEff || rotatingEff) {
        draggingEff = false;
        rotatingEff = false;
        targetEntry = null;
        document.body.style.cursor = "";
      }
    });

    effBox.addEventListener("wheel", (e) => {
      if (!e.altKey || e.ctrlKey) return;
      const active = bsGetActiveEditableEffectLayer();
      if (!active) return;
      e.preventDefault();
      e.stopPropagation();

      const curScale = Number(active.lyr.scale) || 1.0;
      const step = e.shiftKey ? 0.02 : 0.05;
      const nextScale = Math.max(0.15, Math.min(3.0, Number((curScale + (e.deltaY < 0 ? step : -step)).toFixed(2))));
      active.lyr.scale = nextScale;

      const tagEl = document.getElementById(`bsEffScaleTag_${active.idx}`);
      if (tagEl) tagEl.textContent = `${Math.round(nextScale * 100)}%`;

      bsRenderEffectOverlays();
      bsSetStatus(`✨ Слой ${active.lyr.suffix}: размер ${Math.round(nextScale * 100)}% (dX=${active.lyr.dx}, dY=${active.lyr.dy})`);
    }, { passive: false });

    // ЛКМ = точка A (основание или 1-точечный маркер), ПКМ = точка B (кончик в режиме 2pt)
    effBox.addEventListener("mousedown", (e) => {
      if (e.altKey || e.ctrlKey || e.shiftKey) return;
      if (e.button !== 0 && e.button !== 2) return;
      if (bsEffTrackerState.mode === "off") return;
      if (bsEffTrackerState.mode === "1pt" && e.button !== 0) return;

      const anim = bsGetCurrentEffUnitAnim();
      if (!anim || !anim.seq_name) return;

      e.preventDefault();
      e.stopPropagation();

      // При постановке точки автоматически ставим плеер на паузу для точной подгонки
      if (bsEffTrackerState.playing) {
        bsEffTrackerState.playing = false;
        const pBtn = document.getElementById("bsEffFramePlayBtn");
        if (pBtn) pBtn.textContent = "▶";
      }

      const rect = effBox.getBoundingClientRect();
      const baseScale = Number(effBox.dataset.baseScale) || 0.5;
      const st = bsZoomStates.effects || { z: 1, px: 0, py: 0 };
      const totalScale = Math.max(0.05, baseScale * st.z);

      const x800 = Math.max(0, Math.min(800, Math.round((e.clientX - rect.left - st.px) / totalScale)));
      const y600 = Math.max(0, Math.min(600, Math.round((e.clientY - rect.top - st.py) / totalScale)));

      const fIdx = bsEffTrackerState.frameIdx;
      const seqMap = bsEffTrackerState.pointsBySeq[anim.seq_name] || {};
      const totalFrames = (anim.frame_urls && anim.frame_urls.length) || 1;

      if (bsEffTrackerState.mode === "1pt") {
        seqMap[fIdx] = { x1: x800, y1: y600 };
        bsEffTrackerState.pointsBySeq[anim.seq_name] = seqMap;
        bsSetStatus(`📍 Кадр ${fIdx + 1}/${totalFrames}: точка (${x800}, ${y600})`);
        if (fIdx + 1 < totalFrames) bsEffTrackerState.frameIdx = fIdx + 1;
      } else if (bsEffTrackerState.mode === "2pt") {
        const prevEntry = seqMap[fIdx] || {};
        if (e.button === 0) {
          seqMap[fIdx] = { ...prevEntry, x1: x800, y1: y600 };
          bsEffTrackerState.pointsBySeq[anim.seq_name] = seqMap;
          bsSetStatus(`🗡️ Кадр ${fIdx + 1}/${totalFrames}: точка A=(${x800}, ${y600}) • ПКМ — поставить кончик B`);
        } else if (e.button === 2) {
          seqMap[fIdx] = { ...prevEntry, x2: x800, y2: y600 };
          bsEffTrackerState.pointsBySeq[anim.seq_name] = seqMap;
          if (typeof seqMap[fIdx].x1 === "number") {
            bsSetStatus(`🗡️ Кадр ${fIdx + 1}/${totalFrames}: вектор A→B задан!`);
            if (fIdx + 1 < totalFrames) bsEffTrackerState.frameIdx = fIdx + 1;
          } else {
            bsSetStatus(`🗡️ Кадр ${fIdx + 1}/${totalFrames}: точка B=(${x800}, ${y600}) • ЛКМ — поставить основание A`);
          }
        }
      }

      bsRenderEffectOverlays();
    }, true);
  }

  function bsInitInteractions() {
    bsInitSplitters();
    bsInitModularDocking();
    bsInitIsoDirectionKnobs();
    bsInitPreviewZoomControls();
    bsInitEffectLayerTransformControls();

    const modalRoot = document.getElementById("battle-studio-modal");
    if (modalRoot) {
      modalRoot.addEventListener("click", async (e) => {
        const inp = e.target && e.target.tagName === "INPUT" && e.target.type === "file" ? e.target : null;
        if (!inp || inp.dataset.nativeBypass === "1") return;
        e.preventDefault();
        e.stopPropagation();

        const acc = inp.getAttribute("accept") || "";
        const cat = acc.includes(".fbx") ? "media_3d" : (acc.includes(".wav") || acc.includes(".mp3") ? "media_audio" : "media_2d");
        try {
          const resp = await fetch("/api/pick_media_file", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ accept: acc, category: cat }),
          });
          const data = await resp.json();
          if (!data || !data.ok || !data.data_url) return;

          const binResp = await fetch(data.data_url);
          const blob = await binResp.blob();
          const fileObj = new File([blob], data.filename || "file.bin", { type: blob.type });
          const dt = new DataTransfer();
          dt.items.add(fileObj);
          inp.files = dt.files;
          inp.dispatchEvent(new Event("change", { bubbles: true }));
        } catch (err) {
          bsSetStatus("Ошибка выбора файла: " + (err?.message || err));
        }
      }, true);

      // Drag-and-Drop строго 1 поддерживаемого файла на плашку слота 2D или 3D
      const getDropZoneFromTarget = (target) => {
        if (!target || typeof target.closest !== "function") return null;
        const zone = target.closest(".bs-slot-dropzone");
        if (zone && zone.querySelector("input[type='file']")) return zone;
        const row = target.closest(".bs-row");
        if (row) {
          const inp = row.querySelector("input[type='file']");
          if (inp && inp.parentElement && inp.parentElement.tagName === "LABEL") {
            inp.parentElement.classList.add("bs-slot-dropzone");
            return inp.parentElement;
          }
        }
        return null;
      };

      const checkAllowedExts = (inp, fileName) => {
        const acc = (inp?.getAttribute("accept") || "").toLowerCase();
        const allowed = acc.split(",").map(s => s.trim()).filter(Boolean);
        const lowName = (fileName || "").toLowerCase();
        if (!allowed.length) return { ok: true, allowed };
        const matched = allowed.some(ext => lowName.endsWith(ext));
        return { ok: matched, allowed };
      };

      let activeDropZone = null;
      const clearDropHighlight = () => {
        if (activeDropZone) {
          activeDropZone.classList.remove("bs-drag-valid", "bs-drag-invalid");
          activeDropZone = null;
        }
      };

      modalRoot.addEventListener("dragover", (e) => {
        const zone = getDropZoneFromTarget(e.target);
        if (!zone) {
          clearDropHighlight();
          return;
        }
        e.preventDefault();
        e.stopPropagation();
        if (activeDropZone && activeDropZone !== zone) clearDropHighlight();
        activeDropZone = zone;

        const dt = e.dataTransfer;
        const itemsCount = dt?.items ? dt.items.length : (dt?.files ? dt.files.length : 1);
        const singleFile = dt?.files && dt.files.length === 1 ? dt.files[0] : null;
        const inp = zone.querySelector("input[type='file']");

        if (itemsCount > 1) {
          zone.classList.remove("bs-drag-valid");
          zone.classList.add("bs-drag-invalid");
          if (dt) dt.dropEffect = "none";
          return;
        }
        if (singleFile && singleFile.name) {
          const chk = checkAllowedExts(inp, singleFile.name);
          zone.classList.toggle("bs-drag-valid", chk.ok);
          zone.classList.toggle("bs-drag-invalid", !chk.ok);
          if (dt) dt.dropEffect = chk.ok ? "copy" : "none";
        } else {
          zone.classList.remove("bs-drag-invalid");
          zone.classList.add("bs-drag-valid");
          if (dt) dt.dropEffect = "copy";
        }
      }, true);

      modalRoot.addEventListener("dragleave", (e) => {
        if (!activeDropZone) return;
        if (!e.relatedTarget || !activeDropZone.contains(e.relatedTarget)) {
          clearDropHighlight();
        }
      }, true);

      modalRoot.addEventListener("drop", (e) => {
        const zone = getDropZoneFromTarget(e.target);
        clearDropHighlight();
        if (!zone) return;

        e.preventDefault();
        e.stopPropagation();

        const files = e.dataTransfer?.files;
        if (!files || !files.length) return;

        if (files.length > 1) {
          const msg = "⚠️ Перетащите только ОДИН файл в слот (загрузка нескольких файлов сразу запрещена).";
          bsSetStatus(msg);
          bsAlert(msg);
          return;
        }

        const fileObj = files[0];
        const inp = zone.querySelector("input[type='file']");
        if (!inp) return;

        const chk = checkAllowedExts(inp, fileObj.name);
        if (!chk.ok) {
          const msg = `❌ Неподдерживаемый формат «${fileObj.name}». Для этого слота разрешены только: ${chk.allowed.join(", ")}`;
          bsSetStatus(msg);
          bsAlert(msg);
          return;
        }

        const dt = new DataTransfer();
        dt.items.add(fileObj);
        inp.files = dt.files;
        inp.dispatchEvent(new Event("change", { bubbles: true }));
      }, true);
    }
    const rawPrev = document.getElementById("bsRawPreview");
    if (rawPrev) {
      rawPrev.addEventListener("click", (e) => {
        const cvs = document.getElementById("bsRawCanvas");
        cvs.width = rawPrev.naturalWidth;
        cvs.height = rawPrev.naturalHeight;
        const ctx = cvs.getContext("2d");
        ctx.drawImage(rawPrev, 0, 0);
        const rect = rawPrev.getBoundingClientRect();
        const pxX = Math.floor((e.clientX - rect.left) * (rawPrev.naturalWidth / rect.width));
        const pxY = Math.floor((e.clientY - rect.top) * (rawPrev.naturalHeight / rect.height));
        const d = ctx.getImageData(pxX, pxY, 1, 1).data;
        const hex = "#" + [d[0], d[1], d[2]].map(v => v.toString(16).padStart(2, "0")).join("");
        document.getElementById("bsKeyColor").value = hex;
        document.getElementById("bsBgMode").value = "chromakey";
        bsOnBgModeChange();
        bsSetStatus(`💧 Пипеткой выбран цвет фона: ${hex}. Нажмите 🔄 для пересчёта.`);
      });
    }

    const stage = document.getElementById("bsStageWrap");
    if (stage) {
      let dragging = false;
      let drag2DMode = ""; // "model" | "shadow"
      let blockStageContext = false;
      let startMouse = { x: 0, y: 0 };
      let startOff = { x: 0, y: 0 };
      let redraw2DTimer = null;

      const schedule2DRedraw = (isIso2D) => {
        clearTimeout(redraw2DTimer);
        redraw2DTimer = setTimeout(() => {
          if (isIso2D && bsLastIsoPreviewUrl) {
            bsRenderIsoShadowPreview(bsLastIsoPreviewUrl, bsLastIsoPreviewKey);
          } else if (bsActive2DSlotKey && bs2DSlotFrames[bsActive2DSlotKey]) {
            bsShow2DDataUrl(bsActive2DSlotKey, bs2DSlotFrames[bsActive2DSlotKey], "");
          }
        }, 45);
      };

      stage.addEventListener("contextmenu", (e) => {
        if (e.ctrlKey || drag2DMode === "shadow" || blockStageContext) {
          e.preventDefault();
          e.stopPropagation();
          blockStageContext = false;
        }
      }, true);

      stage.addEventListener("mousedown", (e) => {
        if (bsWorkMode === "2d") {
          if (!e.ctrlKey || e.altKey) return;
          const isIso2D = Boolean(bsLastIsoPreviewUrl);
          if (!isIso2D && (!bsActive2DSlotKey || !bs2DSlotFrames[bsActive2DSlotKey])) return;

          if (e.button === 0) {
            e.preventDefault();
            e.stopPropagation();
            drag2DMode = "model";
            startMouse = { x: e.clientX, y: e.clientY };
            const tf = isIso2D
              ? (bsIso2DSlotTransforms[bsLastIsoPreviewKey] || { dx: 0, dy: 0, scale: 1.0 })
              : (bs2DSlotTransforms[bsActive2DSlotKey] || { dx: 0, dy: 0, scale: 1.0 });
            startOff = { x: Number(tf.dx) || 0, y: Number(tf.dy) || 0 };
            document.body.style.cursor = "move";
          } else if (e.button === 2) {
            e.preventDefault();
            e.stopPropagation();
            drag2DMode = "shadow";
            blockStageContext = true;
            startMouse = { x: e.clientX, y: e.clientY };
            startOff = isIso2D
              ? {
                  x: Number(document.getElementById("bsIsoShadowOffX")?.value) || 0,
                  y: Number(document.getElementById("bsIsoShadowOffY")?.value) || 0,
                }
              : {
                  x: Number(document.getElementById("bsBatShadowOffX")?.value) || 0,
                  y: Number(document.getElementById("bsBatShadowOffY")?.value) || 0,
                };
            document.body.style.cursor = "move";
          }
          return;
        }

        const isIsoDrag = (typeof window.bsHasActiveIso === "function") && window.bsHasActiveIso();
        dragging = true;
        startMouse = { x: e.clientX, y: e.clientY };
        startOff = {
          x: Number(document.getElementById(isIsoDrag ? "bsIsoModelOffX" : "bsModelOffX")?.value) || 0,
          y: Number(document.getElementById(isIsoDrag ? "bsIsoModelOffY" : "bsModelOffY")?.value) || 0,
        };
      }, true);

      window.addEventListener("mousemove", (e) => {
        if (drag2DMode) {
          const rect = stage.getBoundingClientRect();
          const stSize = bsGetCurrentStageSize();
          const kScale = rect.width ? (stSize.w / rect.width) : 1;
          const nx = startOff.x + Math.round((e.clientX - startMouse.x) * kScale);
          const ny = startOff.y + Math.round((e.clientY - startMouse.y) * kScale);
          const isIso2D = Boolean(bsLastIsoPreviewUrl);

          if (drag2DMode === "model") {
            if (isIso2D) {
              const cur = bsIso2DSlotTransforms[bsLastIsoPreviewKey] || { dx: 0, dy: 0, scale: 1.0 };
              bsIso2DSlotTransforms[bsLastIsoPreviewKey] = { ...cur, dx: nx, dy: ny };
            } else {
              const cur = bs2DSlotTransforms[bsActive2DSlotKey] || { dx: 0, dy: 0, scale: 1.0 };
              bs2DSlotTransforms[bsActive2DSlotKey] = { ...cur, dx: nx, dy: ny };
            }
            schedule2DRedraw(isIso2D);
          } else if (drag2DMode === "shadow") {
            if (isIso2D) {
              const xInp = document.getElementById("bsIsoShadowOffX");
              const yInp = document.getElementById("bsIsoShadowOffY");
              if (xInp) xInp.value = nx;
              if (yInp) yInp.value = ny;
              bsOnIsoShadowOffsetChange();
            } else {
              const xInp = document.getElementById("bsBatShadowOffX");
              const yInp = document.getElementById("bsBatShadowOffY");
              if (xInp) xInp.value = nx;
              if (yInp) yInp.value = ny;
              bsOnBatShadowOffsetChange();
            }
          }
          return;
        }

        if (!dragging) return;
        const rect = stage.getBoundingClientRect();
        const stSize = bsGetCurrentStageSize();
        const kScale = rect.width ? (stSize.w / rect.width) : 1;
        const nx = startOff.x + Math.round((e.clientX - startMouse.x) * kScale);
        const ny = startOff.y + Math.round((e.clientY - startMouse.y) * kScale);
        const isIso = (typeof window.bsHasActiveIso === "function") && window.bsHasActiveIso();
        const xEl = document.getElementById(isIso ? "bsIsoModelOffX" : "bsModelOffX");
        const yEl = document.getElementById(isIso ? "bsIsoModelOffY" : "bsModelOffY");
        if (xEl) xEl.value = nx;
        if (yEl) yEl.value = ny;
        const base = bsGetCellBase();
        const ch = document.getElementById("bsCrosshair");
        if (ch) {
          ch.style.left = (isIso ? (240 + nx) : (base.x + nx)) + "px";
          ch.style.top = (isIso ? (240 + ny) : (base.y + ny - 45)) + "px";
        }
        if (typeof bsUpdateFbxTransform === "function") bsUpdateFbxTransform();
      });

      window.addEventListener("mouseup", () => {
        if (drag2DMode) {
          drag2DMode = "";
          document.body.style.cursor = "";
        }
        if (dragging) {
          dragging = false;
          bsRepositionOnly();
        }
      });

      // Alt + колесо мыши в режиме 2D меняет масштаб модельки (тень пересчитывается автоматически)
      stage.addEventListener("wheel", (e) => {
        if (bsWorkMode !== "2d" || !e.altKey || e.ctrlKey) return;
        const isIso2D = Boolean(bsLastIsoPreviewUrl);
        if (!isIso2D && (!bsActive2DSlotKey || !bs2DSlotFrames[bsActive2DSlotKey])) return;

        e.preventDefault();
        e.stopPropagation();

        const step = e.shiftKey ? 0.02 : 0.05;
        const delta = e.deltaY < 0 ? step : -step;
        if (isIso2D) {
          const cur = bsIso2DSlotTransforms[bsLastIsoPreviewKey] || { dx: 0, dy: 0, scale: 1.0 };
          const nextSc = Math.max(0.2, Math.min(3.0, Number(((Number(cur.scale) || 1.0) + delta).toFixed(2))));
          for (const act of ["STOP", "MOVE"]) {
            for (let d = 0; d < 8; d++) {
              const k = `${act}_${d}`;
              const prev = bsIso2DSlotTransforms[k] || { dx: 0, dy: 0, scale: 1.0 };
              bsIso2DSlotTransforms[k] = { ...prev, scale: nextSc };
            }
          }
          bsSetStatus(`🗺️ Масштаб всех слотов ГК (16/16): ${Math.round(nextSc * 100)}%`);
        } else {
          const cur = bs2DSlotTransforms[bsActive2DSlotKey] || { dx: 0, dy: 0, scale: 1.0 };
          const nextSc = Math.max(0.2, Math.min(3.0, Number(((Number(cur.scale) || 1.0) + delta).toFixed(2))));
          Object.keys(bs2DSlotTransforms).forEach(k => {
            const prev = bs2DSlotTransforms[k] || { dx: 0, dy: 0, scale: 1.0 };
            bs2DSlotTransforms[k] = { ...prev, scale: nextSc };
          });
          bsSetStatus(`🎞️ Масштаб всех боевых слотов 2D (6/6): ${Math.round(nextSc * 100)}%`);
        }
        schedule2DRedraw(isIso2D);
      }, { passive: false });

      // Двойной клик с Ctrl — сброс позиции/масштаба 2D-модели и сдвига тени
      stage.addEventListener("dblclick", (e) => {
        if (bsWorkMode !== "2d" || !e.ctrlKey) return;
        const isIso2D = Boolean(bsLastIsoPreviewUrl);
        if (!isIso2D && (!bsActive2DSlotKey || !bs2DSlotFrames[bsActive2DSlotKey])) return;

        e.preventDefault();
        e.stopPropagation();

        if (isIso2D) {
          for (const act of ["STOP", "MOVE"]) {
            for (let d = 0; d < 8; d++) {
              const k = `${act}_${d}`;
              const prev = bsIso2DSlotTransforms[k] || { dx: 0, dy: 0, scale: 1.0 };
              bsIso2DSlotTransforms[k] = {
                dx: k === bsLastIsoPreviewKey ? 0 : prev.dx,
                dy: k === bsLastIsoPreviewKey ? 0 : prev.dy,
                scale: 1.0,
              };
            }
          }
          const xInp = document.getElementById("bsIsoShadowOffX");
          const yInp = document.getElementById("bsIsoShadowOffY");
          if (xInp) xInp.value = 0;
          if (yInp) yInp.value = 0;
          bsOnIsoShadowOffsetChange();
          bsRenderIsoShadowPreview(bsLastIsoPreviewUrl, bsLastIsoPreviewKey);
          bsSetStatus(`↺ Сброс 2D ГК (${bsLastIsoPreviewKey}): позиция (0, 0), масштаб 100%, тень (0, 0)`);
        } else {
          Object.keys(bs2DSlotTransforms).forEach(k => {
            const prev = bs2DSlotTransforms[k] || { dx: 0, dy: 0, scale: 1.0 };
            bs2DSlotTransforms[k] = {
              dx: k === bsActive2DSlotKey ? 0 : prev.dx,
              dy: k === bsActive2DSlotKey ? 0 : prev.dy,
              scale: 1.0,
            };
          });
          const xInp = document.getElementById("bsBatShadowOffX");
          const yInp = document.getElementById("bsBatShadowOffY");
          if (xInp) xInp.value = 0;
          if (yInp) yInp.value = 0;
          bsShow2DDataUrl(bsActive2DSlotKey, bs2DSlotFrames[bsActive2DSlotKey], "");
          bsSetStatus(`↺ Сброс 2D (${bsActive2DSlotKey}): позиция (0, 0), масштаб 100%, тень (0, 0)`);
        }
      }, true);
    }

    window.addEventListener("keydown", (e) => {
      const modal = document.getElementById("battle-studio-modal");
      if (!modal || !modal.classList.contains("open")) return;
      if (["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement?.tagName)) return;
      const step = e.shiftKey ? 10 : 1;
      let dx = 0, dy = 0;
      if (e.key === "ArrowLeft") dx = -step;
      else if (e.key === "ArrowRight") dx = step;
      else if (e.key === "ArrowUp") dy = -step;
      else if (e.key === "ArrowDown") dy = step;
      else return;
      e.preventDefault();
      const isIsoKey = (typeof window.bsHasActiveIso === "function") && window.bsHasActiveIso();
      const xEl = document.getElementById(isIsoKey ? "bsIsoModelOffX" : "bsModelOffX");
      const yEl = document.getElementById(isIsoKey ? "bsIsoModelOffY" : "bsModelOffY");
      if (xEl) xEl.value = (Number(xEl.value) || 0) + dx;
      if (yEl) yEl.value = (Number(yEl.value) || 0) + dy;
      bsRepositionOnly();
    });

    bsDrawCellMarker();
  }
  const BS_SOUND_SLOTS = [
    { key: "attack_list", label: "⚔️ Атака" },
    { key: "hit1_list", label: "💥 Удар 1" },
    { key: "hit2_list", label: "⚡ Удар 2" },
    { key: "damaged_list", label: "🩸 Ранение" },
    { key: "walk_list", label: "👣 Ходьба" },
  ];
  const bsUploadedWavs = {};
  let bsLstMap = {};
  const bsLstEdits = {};
  let bsAllWdbWavs = [];
  let bsMidgardVoicesList = [];
  const bsMidgardUploads = {};
  const bsMidgardDeleted = new Set();

  window.bsPlayWdbSound = function (name) {
    const q = (name || "").trim();
    if (!q) { bsAlert("Укажите имя звука или .LST списка!"); return; }
    const plr = document.getElementById("bsWdbAudioPlayer");
    if (!plr) return;
    plr.style.display = "block";
    plr.src = `/api/wdb_wav/${encodeURIComponent(q)}?t=${Date.now()}`;
    plr.play().catch(() => {});
  };

  window.bsFilterSlotWavPicker = function (slotKey, queryStr) {
    const sel = document.getElementById(`bsWavPickSel_${slotKey}`);
    if (!sel) return;
    const prevVal = sel.value;
    const q = (queryStr || "").trim().toUpperCase();
    const pool = Array.from(new Set([...bsAllWdbWavs, ...Object.keys(bsUploadedWavs)])).sort();
    const filtered = q ? pool.filter(w => w.includes(q)) : pool;
    sel.innerHTML = filtered.length
      ? filtered.map(w => `<option value="${w}" ${w === prevVal ? "selected" : ""}>${w}</option>`).join("")
      : `<option value="">(ничего не найдено)</option>`;
  };

  window.bsConfirmAddWavToSlotLst = function (slotKey) {
    const inp = document.getElementById(`bsSnd_${slotKey}`);
    const sel = document.getElementById(`bsWavPickSel_${slotKey}`);
    const listName = (inp?.value || "").trim().toUpperCase();
    const wavName = (sel?.value || "").trim().toUpperCase();
    if (!listName || !wavName) return;
    if (!bsLstEdits[listName]) bsLstEdits[listName] = [...(bsLstMap[listName] || [])];
    const wavFull = wavName.endsWith(".WAV") ? wavName : `${wavName}.WAV`;
    if (!bsLstEdits[listName].includes(wavName) && !bsLstEdits[listName].includes(wavFull)) {
      bsLstEdits[listName].push(wavFull);
    }
    bsLstMap[listName] = [...bsLstEdits[listName]];
    bsRenderSoundSlots(null);
    bsSetStatus(`➕ Звук ${wavFull} добавлен в ${listName}. Нажмите «💾 Сохранить звуки».`);
  };

  window.bsAddWavToSlotLst = function (slotKey) {
    const inp = document.getElementById(`bsSnd_${slotKey}`);
    const listName = (inp?.value || "").trim().toUpperCase();
    if (!listName || !listName.endsWith(".LST")) {
      bsAlert("Сначала выберите .LST список в выпадающем меню слота!");
      return;
    }
    const chipsBox = document.getElementById(`bsSndChips_${slotKey}`);
    if (!chipsBox) return;

    const existing = document.getElementById(`bsWavPickerBox_${slotKey}`);
    if (existing) {
      existing.remove();
      return;
    }

    const pool = Array.from(new Set([...bsAllWdbWavs, ...Object.keys(bsUploadedWavs)])).sort();
    if (!pool.length) {
      bsAlert("Список звуков WDB ещё не загружен — нажмите «🔄 Считать» в заголовке блока звуков.");
      return;
    }

    const picker = document.createElement("div");
    picker.id = `bsWavPickerBox_${slotKey}`;
    picker.style.cssText = "width:100%; margin-top:4px; padding:5px; background:#141c1a; border:1px solid #3c6e63; border-radius:4px; display:flex; flex-direction:column; gap:4px;";
    picker.innerHTML = `
      <input type="text" placeholder="🔍 Фильтр WAV (например SWORD, HIT)..." style="width:100%; font-size:11px; padding:3px 6px; background:#0d1211; border-color:#3c544b;" oninput="bsFilterSlotWavPicker('${slotKey}', this.value)">
      <div style="display:flex; align-items:center; gap:4px;">
        <select id="bsWavPickSel_${slotKey}" style="flex:1; min-width:0; padding:3px 5px; font-size:11px; background:#1b1f1e; color:#fff; border:1px solid #3c4d48;">
          ${pool.map(w => `<option value="${w}">${w}</option>`).join("")}
        </select>
        <button type="button" style="padding:2px 6px; font-size:11px;" onclick="bsPlayWdbSound(document.getElementById('bsWavPickSel_${slotKey}').value)" title="Прослушать выбранный WAV">▶</button>
        <button type="button" style="padding:2px 7px; font-size:11px; border-color:#58d68d; color:#58d68d;" onclick="bsConfirmAddWavToSlotLst('${slotKey}')" title="Добавить в ${listName}">➕</button>
        <button type="button" style="padding:2px 6px; font-size:11px; color:#ff7675;" onclick="document.getElementById('bsWavPickerBox_${slotKey}')?.remove()" title="Закрыть">✕</button>
      </div>
    `;
    chipsBox.appendChild(picker);
  };

  window.bsRemoveWavFromSlotLst = function (listName, idx) {
    if (!bsLstEdits[listName]) bsLstEdits[listName] = [...(bsLstMap[listName] || [])];
    bsLstEdits[listName].splice(idx, 1);
    bsRenderSoundSlots(null);
  };

  window.bsUploadWavForSlot = async function (slotKey, fileObj) {
    if (!fileObj) return;
    const uid = (document.getElementById("targetUid")?.value || document.getElementById("bsTargetUid")?.value || "G000UU9001").trim().toUpperCase();
    const shortTag = slotKey.replace("_list", "").toUpperCase().slice(0, 4);
    const defaultName = `${uid.slice(-4)}${shortTag}`.slice(0, 8);
    const sndNameRaw = await bsPrompt("Имя звука в архиве Battle.wdb (до 8 латинских символов):", defaultName, "Имя звукового файла", { maxLength: 8, uppercase: true });
    if (sndNameRaw === null) return;
    const sndName = (sndNameRaw || defaultName).trim().toUpperCase().replace(/[^A-Z0-9_]/g, "").slice(0, 8);
    if (!sndName) return;

    const b64 = await new Promise((res) => {
      const r = new FileReader();
      r.onload = () => res(r.result);
      r.readAsDataURL(fileObj);
    });
    bsUploadedWavs[sndName] = { b64, filename: fileObj.name };
    const inp = document.getElementById(`bsSnd_${slotKey}`);
    let listName = (inp?.value || "").trim().toUpperCase();
    if (!listName || !listName.endsWith(".LST")) {
      listName = `${sndName}.LST`;
    }
    if (!bsLstEdits[listName]) bsLstEdits[listName] = [...(bsLstMap[listName] || [])];
    const wavFull = `${sndName}.WAV`;
    if (!bsLstEdits[listName].includes(sndName) && !bsLstEdits[listName].includes(wavFull)) {
      bsLstEdits[listName].push(wavFull);
    }
    bsLstMap[listName] = [...bsLstEdits[listName]];
    bsRenderSoundSlots({ [slotKey]: listName });
    bsSetStatus(`🎵 Файл "${fileObj.name}" добавлен как ${wavFull} в список ${listName}. Нажмите «💾 Сохранить звуки»!`);
  };

  function bsGetLstWavs(lstKey) {
    if (!lstKey) return [];
    const norm = lstKey.trim().toUpperCase();
    for (const src of [bsLstEdits, bsLstMap]) {
      if (!src) continue;
      if (src[norm]) return src[norm];
      const foundKey = Object.keys(src).find(k => k.trim().toUpperCase() === norm);
      if (foundKey) return src[foundKey];
    }
    return [];
  }

  window.bsOnSelectLst = function (slotKey, newVal) {
    const curVal = (newVal || "").trim().toUpperCase();
    const chipsBox = document.getElementById(`bsSndChips_${slotKey}`);
    if (!chipsBox) return;
    if (!curVal) {
      chipsBox.style.display = "none";
      chipsBox.innerHTML = "";
      return;
    }
    const wavs = bsGetLstWavs(curVal);
    const chipsHtml = wavs.map((w, idx) => `
      <span style="display:inline-flex; align-items:center; gap:2px; background:#263530; border:1px solid #3c544b; border-radius:4px; padding:1px 5px; font-size:10px; color:#a3e4d7;">
        <span style="cursor:pointer;" onclick="bsPlayWdbSound('${w}')" title="Прослушать ${w}">▶ ${w}</span>
        ${curVal.endsWith(".LST") ? `<span style="cursor:pointer; color:#ff7675; margin-left:2px;" onclick="bsRemoveWavFromSlotLst('${curVal}', ${idx})" title="Убрать из списка">×</span>` : ""}
      </span>
    `).join("");
    chipsBox.style.display = "flex";
    chipsBox.innerHTML = `
      ${chipsHtml || '<span style="font-size:10px; color:#777;">(пусто или прямой WAV)</span>'}
      ${curVal.endsWith(".LST") ? `<button type="button" style="padding:1px 5px; font-size:10px;" onclick="bsAddWavToSlotLst('${slotKey}')" title="Добавить WAV в этот .LST">+ WAV</button>` : ""}
    `;
  };

  window.bsOpenNewLstCreator = function (slotKey) {
    const box = document.getElementById(`bsNewLstBox_${slotKey}`);
    if (!box) return;
    if (box.style.display === "flex") {
      box.style.display = "none";
      box.innerHTML = "";
      return;
    }
    const uid = (document.getElementById("bsTargetUid")?.value || "G000UU9001").trim().toUpperCase();
    const tagMap = {
      attack_list: "ATK",
      hit1_list: "HIT1",
      hit2_list: "HIT2",
      damaged_list: "DMG",
      walk_list: "WLK",
    };
    const defStem = `${uid.slice(-4)}${tagMap[slotKey] || "SND"}`.replace(/[^A-Z0-9_]/g, "").slice(0, 8);
    box.style.display = "flex";
    box.innerHTML = `
      <input type="text" id="bsNewLstInp_${slotKey}" value="${defStem}" maxlength="24" placeholder="Имя списка (A-Z, 0-9, пробел)" style="flex:1; min-width:0; padding:2px 5px; font-size:11px; background:#0d1211; border-color:#48c9b0; text-transform:uppercase;">
      <span style="font-size:11px; color:#a3e4d7; font-weight:600;">.LST</span>
      <button type="button" style="padding:2px 7px; font-size:11px; border-color:#58d68d; color:#58d68d;" onclick="bsConfirmCreateNewLst('${slotKey}')">Создать</button>
      <button type="button" style="padding:2px 5px; font-size:11px; color:#ff7675;" onclick="document.getElementById('bsNewLstBox_${slotKey}').style.display='none'">✕</button>
    `;
    const inp = document.getElementById(`bsNewLstInp_${slotKey}`);
    if (inp) {
      inp.focus();
      inp.select();
    }
  };

  window.bsConfirmCreateNewLst = function (slotKey) {
    const inp = document.getElementById(`bsNewLstInp_${slotKey}`);
    let rawStem = (inp?.value || "").trim().toUpperCase();
    if (rawStem.endsWith(".LST")) rawStem = rawStem.slice(0, -4);
    const cleanStem = rawStem.replace(/[^A-Z0-9_ \-]/g, "").trim().slice(0, 24);
    if (!cleanStem) {
      bsAlert("Введите корректное имя списка (латиница, цифры, пробелы, до 24 символов)!");
      return;
    }
    const newLstName = `${cleanStem}.LST`;
    if (!bsLstMap[newLstName]) bsLstMap[newLstName] = [];
    if (!bsLstEdits[newLstName]) bsLstEdits[newLstName] = [...bsLstMap[newLstName]];
    bsRenderSoundSlots({ [slotKey]: newLstName });
    bsSetStatus(`📝 Создан новый список ${newLstName}. Добавьте в него WAV (через «+ WAV» или «📁») и нажмите «💾 Сохранить звуки».`);
  };

  function bsRenderSoundSlots(entryData) {
    const box = document.getElementById("bsSoundSlotsBox");
    if (!box) return;
    const prevVals = {};
    BS_SOUND_SLOTS.forEach(s => {
      const el = document.getElementById(`bsSnd_${s.key}`);
      prevVals[s.key] = (entryData && s.key in entryData) ? (entryData[s.key] || "") : (el ? el.value : "");
    });
    const allLsts = Array.from(new Set([
      ...Object.keys(bsLstMap || {}).map(k => k.trim().toUpperCase()),
      ...Object.keys(bsLstEdits || {}).map(k => k.trim().toUpperCase()),
    ])).sort();
    box.innerHTML = "";
    BS_SOUND_SLOTS.forEach(s => {
      const curVal = (prevVals[s.key] || "").trim().toUpperCase();
      const wavs = bsGetLstWavs(curVal);
      const optsSet = new Set(allLsts);
      if (curVal) optsSet.add(curVal);
      const optsHtml = `<option value="">(нет / пусто)</option>` +
        Array.from(optsSet).sort().map(l => `<option value="${l}" ${l === curVal ? "selected" : ""}>${l}</option>`).join("");

      const wrap = document.createElement("div");
      wrap.style.cssText = "background:#1b2421; border:1px solid #2b3d37; border-radius:5px; padding:4px 6px; display:flex; flex-direction:column; gap:3px;";
      const chipsHtml = wavs.map((w, idx) => `
        <span style="display:inline-flex; align-items:center; gap:2px; background:#263530; border:1px solid #3c544b; border-radius:4px; padding:1px 5px; font-size:10px; color:#a3e4d7;">
          <span style="cursor:pointer;" onclick="bsPlayWdbSound('${w}')" title="Прослушать ${w}">▶ ${w}</span>
          ${curVal.endsWith(".LST") ? `<span style="cursor:pointer; color:#ff7675; margin-left:2px;" onclick="bsRemoveWavFromSlotLst('${curVal}', ${idx})" title="Убрать из списка">×</span>` : ""}
        </span>
      `).join("");

      wrap.innerHTML = `
        <div class="bs-row">
          <label style="min-width:68px; font-size:11px; color:#a9dfbf;">${s.label}:</label>
          <select id="bsSnd_${s.key}" style="flex:1; min-width:0; padding:3px 5px; font-size:11px; background:#1b1f1e; color:#fff; border:1px solid #3c4d48;" onchange="bsOnSelectLst('${s.key}', this.value)">
            ${optsHtml}
          </select>
          <button type="button" style="padding:2px 5px; font-size:10px; border-color:#48c9b0; color:#a3e4d7;" onclick="bsOpenNewLstCreator('${s.key}')" title="Создать свой новый .LST список для этого слота">+LST</button>
          <button type="button" style="padding:2px 6px; font-size:11px;" onclick="bsPlayWdbSound(document.getElementById('bsSnd_${s.key}').value)" title="Прослушать">▶</button>
          <label style="padding:2px 6px; font-size:11px; background:#262635; border:1px solid #3f3f55; border-radius:4px; cursor:pointer; color:#fff;" title="Загрузить WAV с диска">
            📁<input type="file" accept=".wav,.ogg,.mp3" style="display:none;" onchange="bsUploadWavForSlot('${s.key}', this.files[0])">
          </label>
        </div>
        <div id="bsNewLstBox_${s.key}" style="display:none; align-items:center; gap:4px; background:#141c1a; border:1px solid #3c6e63; border-radius:4px; padding:4px 5px;"></div>
        <div id="bsSndChips_${s.key}" style="display:${curVal ? "flex" : "none"}; flex-wrap:wrap; gap:3px; align-items:center;">
          ${chipsHtml || '<span style="font-size:10px; color:#777;">(пусто или прямой WAV)</span>'}
          ${curVal.endsWith(".LST") ? `<button type="button" style="padding:1px 5px; font-size:10px;" onclick="bsAddWavToSlotLst('${s.key}')" title="Добавить WAV в этот .LST">+ WAV</button>` : ""}
        </div>
      `;
      box.appendChild(wrap);
    });
  }
  function bsRenderMidgardVoices() {
    const box = document.getElementById("bsMidgardVoicesBox");
    if (!box) return;
    box.innerHTML = "";
    const allNames = Array.from(new Set([...bsMidgardVoicesList, ...Object.keys(bsMidgardUploads)]))
      .filter(n => !bsMidgardDeleted.has(n))
      .sort();
    if (!allNames.length) {
      box.innerHTML = `<div style="font-size:10px; color:#777;">Нет реплик в Midgard.wdb (только для лидеров или можно добавить).</div>`;
      return;
    }
    allNames.forEach(vname => {
      const row = document.createElement("div");
      row.style.cssText = "display:flex; align-items:center; justify-content:space-between; background:#1b2421; border:1px solid #2b3d37; border-radius:4px; padding:2px 6px; font-size:11px;";
      const isNew = Boolean(bsMidgardUploads[vname]);
      row.innerHTML = `
        <span style="color:${isNew ? '#f1c40f' : '#a3e4d7'}; font-weight:600;">${vname}${isNew ? ' *' : ''}</span>
        <div style="display:flex; gap:3px; align-items:center;">
          <button type="button" style="padding:1px 5px; font-size:10px;" onclick="bsPlayWdbSound('${vname}')" title="Прослушать">▶</button>
          <label style="padding:1px 5px; font-size:10px; background:#262635; border:1px solid #3f3f55; border-radius:3px; cursor:pointer; color:#fff;" title="Заменить WAV">
            📁<input type="file" accept=".wav,.ogg,.mp3" style="display:none;" onchange="bsReplaceMidgardVoice('${vname}', this.files[0])">
          </label>
          <button type="button" style="padding:1px 5px; font-size:10px; color:#ff7675;" onclick="bsDeleteMidgardVoice('${vname}')" title="Удалить реплику">×</button>
        </div>
      `;
      box.appendChild(row);
    });
  }

  window.bsReplaceMidgardVoice = async function (vname, fileObj) {
    if (!fileObj) return;
    const b64 = await new Promise((res) => {
      const r = new FileReader();
      r.onload = () => res(r.result);
      r.readAsDataURL(fileObj);
    });
    bsMidgardDeleted.delete(vname);
    bsMidgardUploads[vname] = { b64, filename: fileObj.name };
    bsRenderMidgardVoices();
    bsSetStatus(`🗣️ Реплика ${vname} заменена файлом "${fileObj.name}". Нажмите «💾 Сохранить звуки»!`);
  };

  window.bsAddNewMidgardVoice = async function (fileObj) {
    if (!fileObj) return;
    const uid = (document.getElementById("bsTargetUid")?.value || "G000UU9001").trim().toUpperCase();
    const defName = `${uid}_SEL01`;
    const vnameRaw = await bsPrompt("Имя новой записи в Midgard.wdb (например G000UU9001_SEL01):", defName, "Новая реплика лидера", { maxLength: 19, uppercase: true });
    if (vnameRaw === null) return;
    const vname = vnameRaw.trim().toUpperCase();
    if (!vname) return;
    await bsReplaceMidgardVoice(vname, fileObj);
  };

  window.bsDeleteMidgardVoice = function (vname) {
    delete bsMidgardUploads[vname];
    bsMidgardDeleted.add(vname);
    bsRenderMidgardVoices();
  };

  window.bsCloneMidgardVoicesFromDonor = async function () {
    const uid = (document.getElementById("bsTargetUid")?.value || "G000UU9001").trim().toUpperCase();
    const donorRaw = await bsPrompt(`Скопировать голосовые реплики из Midgard.wdb от лидера-донора в ${uid}:`, "G000UU0017", "Копирование реплик лидера", { maxLength: 10, uppercase: true });
    if (donorRaw === null) return;
    const donor = donorRaw.trim().toUpperCase();
    if (!donor) return;
    bsSetStatus(`⏳ Копируем реплики из ${donor} в ${uid}...`);
    const resp = await fetch("/api/clone_midgard_voices", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target_uid: uid, donor_uid: donor })
    });
    const data = await resp.json();
    bsSetStatus(data.message);
    await bsAlert(data.message);
    if (data.ok) bsLoadUnitSounds();
  };

  window.bsLoadUnitSounds = async function () {
    const uid = (document.getElementById("bsTargetUid")?.value || "G000UU9001").trim().toUpperCase();
    bsSetStatus(`⏳ Считываем звуки юнита ${uid} из Battle.wdt...`);
    const resp = await fetch(`/api/unit_sounds/${uid}`);
    const data = await resp.json();
    if (!data.ok) { bsSetStatus(data.message || "Ошибка чтения Battle.wdt"); return; }

    bsLstMap = data.lst_contents || {};
    Object.keys(bsLstEdits).forEach(k => delete bsLstEdits[k]);
    bsAllWdbWavs = (data.wdb_sounds || []).map(s => String(s).trim().toUpperCase()).filter(Boolean).sort();
    bsMidgardVoicesList = data.midgard_voices || [];
    Object.keys(bsMidgardUploads).forEach(k => delete bsMidgardUploads[k]);
    bsMidgardDeleted.clear();

    const dl = document.getElementById("bsWdbSoundsList");
    if (dl) {
      dl.innerHTML = "";
      (data.suggestions || data.wdb_sounds || []).forEach(s => {
        const opt = document.createElement("option");
        opt.value = s;
        dl.appendChild(opt);
      });
    }
    const e = data.entry || {};
    bsRenderSoundSlots(e);
    bsRenderMidgardVoices();
    document.getElementById("bsSndBegAtk").value = e.begin_atk ?? 1;
    document.getElementById("bsSndEndAtk").value = e.end_atk ?? 2;
    document.getElementById("bsSndBegHit").value = e.begin_hit ?? 1;
    document.getElementById("bsSndEndHit").value = e.end_hit ?? 0;
    bsSetStatus(`✅ Звуки ${uid} загружены (в Battle.wdb: ${(data.wdb_sounds || []).length} WAV, реплик: ${bsMidgardVoicesList.length}).`);
  };

  window.bsSaveUnitSounds = async function () {
    const uid = (document.getElementById("bsTargetUid")?.value || "G000UU9001").trim().toUpperCase();
    const entry = {
      attack_list: document.getElementById("bsSnd_attack_list")?.value || "",
      hit1_list: document.getElementById("bsSnd_hit1_list")?.value || "",
      hit2_list: document.getElementById("bsSnd_hit2_list")?.value || "",
      damaged_list: document.getElementById("bsSnd_damaged_list")?.value || "",
      walk_list: document.getElementById("bsSnd_walk_list")?.value || "",
      begin_atk: Number(document.getElementById("bsSndBegAtk")?.value) || 1,
      end_atk: Number(document.getElementById("bsSndEndAtk")?.value) || 2,
      begin_hit: Number(document.getElementById("bsSndBegHit")?.value) || 1,
      end_hit: Number(document.getElementById("bsSndEndHit")?.value) || 0,
      _lst_edits: bsLstEdits,
    };
    bsSetStatus(`⏳ Сохраняем звуки ${uid} в Battle.wdb / Battle.wdt / Midgard.wdb...`);
    const resp = await fetch("/api/save_unit_sounds", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        target_uid: uid,
        entry,
        uploaded_wavs: bsUploadedWavs,
        midgard_uploads: bsMidgardUploads,
        midgard_deleted: Array.from(bsMidgardDeleted),
      })
    });
    const data = await resp.json();
    bsSetStatus(data.message);
    await bsAlert(data.message);
    if (data.ok) {
      Object.keys(bsUploadedWavs).forEach(k => delete bsUploadedWavs[k]);
      bsLoadUnitSounds();
    }
  };
  function bsInit3DScene() {
    if (!window.THREE || !window.THREE.GLTFLoader) {
      const detail = window.__THREE_LOAD_ERR || ("THREE=" + Boolean(window.THREE) + ", GLTFLoader=" + Boolean(window.THREE && window.THREE.GLTFLoader));
      bsSetStatus("❌ Ошибка 3D: " + detail);
      return;
    }
    const THREE = window.THREE;
    const fbxCanvas = document.getElementById("bsFbxCanvas");
    const renderer = new THREE.WebGLRenderer({ canvas: fbxCanvas, alpha: true, antialias: false, preserveDrawingBuffer: true });
    renderer.setSize(800, 600, false);
    renderer.setClearColor(0x000000, 0);
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.BasicShadowMap;
    if ("outputColorSpace" in renderer && THREE.SRGBColorSpace) {
      renderer.outputColorSpace = THREE.SRGBColorSpace;
    } else if (THREE.sRGBEncoding) {
      renderer.outputEncoding = THREE.sRGBEncoding;
    }

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(32, 800 / 600, 0.1, 2000);
    camera.position.set(0, 140, 380);
    camera.lookAt(0, 75, 0);

    const hemiLight = new THREE.HemisphereLight(0xfff8ee, 0x4a4238, 1.65);
    const dirLight = new THREE.DirectionalLight(0xffe8c8, 0.55);
    dirLight.position.set(140, 260, 180);
    scene.add(hemiLight, dirLight);

    const gltfLoader = new THREE.GLTFLoader();
    const slotModels = { STIL: null, ATKA: null, HITA: null };
    const slotMixers = { STIL: null, ATKA: null, HITA: null };
    const slotDurations = { STIL: 1.0, ATKA: 1.0, HITA: 1.0 };

    const isoModels = { STOP: null, MOVE: null };
    const isoMixers = { STOP: null, MOVE: null };
    const isoDurations = { STOP: 1.0, MOVE: 1.0 };

    let activeSlot = null;
    let activeIsoSlot = null;
    let isoPreviewDir = 0;
    let fbxClock = new THREE.Clock();
    let fbxPreviewElapsed = 0;

    const slotTiming = {
      STIL: { stretch: 1.0, pingPong: false, trimStart: 0, trimEnd: 100 },
      ATKA: { stretch: 1.0, pingPong: false, trimStart: 0, trimEnd: 100 },
      HITA: { stretch: 1.0, pingPong: false, trimStart: 0, trimEnd: 100 },
      STOP: { stretch: 1.0, pingPong: false, trimStart: 0, trimEnd: 100 },
      MOVE: { stretch: 1.0, pingPong: false, trimStart: 0, trimEnd: 100 },
    };

    function bsCalcSlotFrameCount(slotKey) {
      const isIso = slotKey === "STOP" || slotKey === "MOVE";
      const baseF = isIso ? 10 : 16;
      const cfg = slotTiming[slotKey] || { stretch: 1.0, pingPong: false, trimStart: 0, trimEnd: 100 };
      const trimRatio = Math.max(0.05, (cfg.trimEnd - cfg.trimStart) / 100);
      const ppMult = cfg.pingPong ? 2 : 1;
      return Math.max(1, Math.round(baseF * trimRatio * cfg.stretch * ppMult));
    }

    function bsEval3DSlotTime(rawElapsed, dur, slotKey) {
      const cfg = slotTiming[slotKey] || { pingPong: false, trimStart: 0, trimEnd: 100 };
      const safeDur = Math.max(0.01, dur || 1.0);
      const t0 = (Math.max(0, Math.min(95, cfg.trimStart)) / 100) * safeDur;
      const t1 = (Math.max(cfg.trimStart + 5, Math.min(100, cfg.trimEnd)) / 100) * safeDur;
      const span = Math.max(0.01, t1 - t0);
      if (!cfg.pingPong) return t0 + (rawElapsed % span);
      const cycle = span * 2.0;
      const phase = rawElapsed % cycle;
      return phase <= span ? (t0 + phase) : (t1 - (phase - span));
    }

    function bsRefreshTimingUI(domain) {
      const isIso = domain === "iso";
      const key = isIso ? (activeIsoSlot || "STOP") : (activeSlot || "STIL");
      const cfg = slotTiming[key];
      if (!cfg) return;
      const p = isIso ? "bs3DIso" : "bs3DBat";
      const tag = document.getElementById(`${p}SlotTag`);
      const stInp = document.getElementById(`${p}Stretch`);
      const stVal = document.getElementById(`${p}StretchVal`);
      const fOut = document.getElementById(`${p}FramesOut`);
      const ppInp = document.getElementById(`${p}PingPong`);
      const tsInp = document.getElementById(`${p}TrimStart`);
      const teInp = document.getElementById(`${p}TrimEnd`);
      const tVal = document.getElementById(`${p}TrimVal`);
      if (tag) tag.textContent = key;
      if (stInp) stInp.value = String(cfg.stretch);
      if (stVal) stVal.textContent = Number(cfg.stretch).toFixed(2);
      if (fOut) fOut.textContent = String(bsCalcSlotFrameCount(key));
      if (ppInp) ppInp.checked = Boolean(cfg.pingPong);
      if (tsInp) tsInp.value = String(cfg.trimStart);
      if (teInp) teInp.value = String(cfg.trimEnd);
      if (tVal) tVal.textContent = `${cfg.trimStart}% – ${cfg.trimEnd}%`;
    }

    window.bsSaveActive3DSlotTiming = function (domain) {
      const isIso = domain === "iso";
      const key = isIso ? (activeIsoSlot || "STOP") : (activeSlot || "STIL");
      const cfg = slotTiming[key];
      if (!cfg) return;
      const p = isIso ? "bs3DIso" : "bs3DBat";
      cfg.stretch = Number(document.getElementById(`${p}Stretch`)?.value) || 1.0;
      cfg.pingPong = Boolean(document.getElementById(`${p}PingPong`)?.checked);
      let t0 = Number(document.getElementById(`${p}TrimStart`)?.value) || 0;
      let t1 = Number(document.getElementById(`${p}TrimEnd`)?.value) || 100;
      if (t0 > t1 - 5) t0 = Math.max(0, t1 - 5);
      cfg.trimStart = t0;
      cfg.trimEnd = t1;
      bsRefreshTimingUI(domain);
    };

    window.bsHasActiveIso = () => Boolean(activeIsoSlot);
    window.bsClearActive3D = () => {
      activeSlot = null;
      activeIsoSlot = null;
      hideAll3DModels();
      bsDrawCellMarker();
    };
    window.bsDisposeAll3DModels = () => {
      ["STIL", "ATKA", "HITA"].forEach(k => {
        if (slotModels[k]) {
          scene.remove(slotModels[k]);
          slotModels[k] = null;
        }
        slotMixers[k] = null;
        slotDurations[k] = 1.0;
      });
      ["STOP", "MOVE"].forEach(k => {
        if (isoModels[k]) {
          scene.remove(isoModels[k]);
          isoModels[k] = null;
        }
        isoMixers[k] = null;
        isoDurations[k] = 1.0;
      });
      ["STIL", "ATKA", "HITA"].forEach(k => bsMark3DSlotLoaded(k, "", false));
      ["STOP", "MOVE"].forEach(k => bsMark3DSlotLoaded(k, "", true));
      activeSlot = null;
      activeIsoSlot = null;
      isoPreviewDir = 0;
      renderer.clear();
    };
    window.bsRestoreLast3D = () => {
      const firstBat = ["STIL", "ATKA", "HITA"].find(k => slotModels[k] !== null);
      if (firstBat) {
        bsPreviewSlot(firstBat);
        return;
      }
      const firstIso = ["STOP", "MOVE"].find(k => isoModels[k] !== null);
      if (firstIso) {
        bsPreviewIsoSlot(firstIso);
        return;
      }
      hideAll3DModels();
      renderer.clear();
    };

    function hideAll3DModels() {
      Object.values(slotModels).forEach(m => { if (m) m.visible = false; });
      Object.values(isoModels).forEach(m => { if (m) m.visible = false; });
    }

    function normalizeAndWrapModel(rootObj) {
      rootObj.updateMatrixWorld(true);
      const box = new THREE.Box3().setFromObject(rootObj);
      const size = new THREE.Vector3();
      box.getSize(size);
      const baseScale = size.y > 0 ? (155.0 / size.y) : 1.0;
      rootObj.scale.set(baseScale, baseScale, baseScale);

      const box2 = new THREE.Box3().setFromObject(rootObj);
      const center = new THREE.Vector3();
      box2.getCenter(center);
      rootObj.position.set(-center.x, -box2.min.y, -center.z);

      const wrapper = new THREE.Group();
      wrapper.add(rootObj);
      wrapper.userData.baseScale = 1.0;

      let rootBone = null;
      wrapper.traverse((ch) => {
        if (!rootBone && ch.isBone && /hips|pelvis|root/i.test(ch.name || "")) {
          rootBone = ch;
        }
        if (ch.isMesh && ch.material) {
          const mats = Array.isArray(ch.material) ? ch.material : [ch.material];
          mats.forEach(m => {
            m.side = THREE.DoubleSide;
            if (m.map) {
              m.map.magFilter = THREE.LinearFilter;
              m.map.minFilter = THREE.LinearMipmapLinearFilter;
              if ("colorSpace" in m.map && THREE.SRGBColorSpace) {
                m.map.colorSpace = THREE.SRGBColorSpace;
              } else if (THREE.sRGBEncoding) {
                m.map.encoding = THREE.sRGBEncoding;
              }
            }
            if ("roughness" in m) m.roughness = 0.92;
            if ("metalness" in m) m.metalness = 0.05;
            if ("envMapIntensity" in m) m.envMapIntensity = 0.0;
            m.needsUpdate = true;
          });
        }
      });
      if (rootBone) {
        wrapper.userData.rootBone = rootBone;
        wrapper.userData.rootInitPos = rootBone.position.clone();
      }
      return wrapper;
    }

    async function convertFbxFileToModel(fileObj) {
      const b64 = await new Promise((res) => {
        const r = new FileReader();
        r.onload = () => res(r.result);
        r.readAsDataURL(fileObj);
      });
      const resp = await fetch("/api/convert_fbx_to_glb", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ file_b64: b64 })
      });
      const data = await resp.json();
      if (!data.ok) throw new Error(data.message || "Ошибка конвертации FBX");

      return await new Promise((resolve, reject) => {
        gltfLoader.load(data.glb_url, (gltf) => {
          const model = gltf.scene;
          const wrapper = normalizeAndWrapModel(model);
          let mixer = null;
          let duration = 1.0;
          if (gltf.animations && gltf.animations.length > 0) {
            const validClips = gltf.animations.filter(c => c && c.duration > 0.01 && c.tracks && c.tracks.length > 0);
            validClips.sort((a, b) => (b.duration * b.tracks.length) - (a.duration * a.tracks.length));
            const clip = validClips[0] || gltf.animations[0];
            if (clip && clip.duration > 0.01) {
              mixer = new THREE.AnimationMixer(model);
              duration = clip.duration;
              const action = mixer.clipAction(clip);
              action.play();
              mixer.update(0.01);
            }
          }
          resolve({ wrapper, mixer, duration });
        }, undefined, reject);
      });
    }

    const savedSideOffsets = { A00: { x: 0, y: 0 }, D00: { x: 0, y: 0 } };

    window.bsSetFbxPreset = function (side) {
      // Сохраняем текущий сдвиг предыдущей стороны перед переключением
      savedSideOffsets[bsPreviewSide] = {
        x: Number(document.getElementById("bsModelOffX")?.value) || 0,
        y: Number(document.getElementById("bsModelOffY")?.value) || 0,
      };
      bsPreviewSide = side;
      const nextOff = savedSideOffsets[side] || { x: 0, y: 0 };
      const oxEl = document.getElementById("bsModelOffX");
      const oyEl = document.getElementById("bsModelOffY");
      if (oxEl) oxEl.value = nextOff.x;
      if (oyEl) oyEl.value = nextOff.y;

      bsRenderEffectOverlays();
      bsRepositionOnly();
    };

    window.bsUpdateFbxTransform = function () {
      const l = Number(document.getElementById("bsFbxLight").value);
      dirLight.intensity = l;
      const deg2rad = (THREE.MathUtils || THREE.Math).degToRad;

      if (activeIsoSlot && isoModels[activeIsoSlot]) {
        if (fbxCanvas.width !== 360 || fbxCanvas.height !== 360) {
          fbxCanvas.width = 360;
          fbxCanvas.height = 360;
          fbxCanvas.style.left = "60px";
          fbxCanvas.style.top = "60px";
          fbxCanvas.style.width = "360px";
          fbxCanvas.style.height = "360px";
          renderer.setSize(360, 360, false);
          camera.aspect = 1.0;
          camera.updateProjectionMatrix();
        }
        const m = isoModels[activeIsoSlot];
        const isoScale = Number(document.getElementById("bsIsoScale").value) || 0.42;
        m.scale.set(isoScale, isoScale, isoScale);
        const tiltDeg = Number(document.getElementById("bsFbxTiltX").value) || 35;
        const dirDeg = -45 - (isoPreviewDir % 8) * 45;
        const ox = Number(document.getElementById("bsIsoModelOffX")?.value) || 0;
        const oy = Number(document.getElementById("bsIsoModelOffY")?.value) || 0;
        m.rotation.order = "YXZ";
        m.rotation.x = 0;
        m.rotation.y = deg2rad(dirDeg);
        m.position.set(ox * 0.55, -oy * 0.55, 0);
        const dist = 420;
        const radTilt = deg2rad(tiltDeg);
        camera.position.set(0, Math.sin(radTilt) * dist, Math.cos(radTilt) * dist);
        camera.lookAt(0, 0, 0);
        renderer.render(scene, camera);
        return;
      }

      if (fbxCanvas.width !== 800 || fbxCanvas.height !== 600) {
        fbxCanvas.width = 800;
        fbxCanvas.height = 600;
        fbxCanvas.style.left = "0px";
        fbxCanvas.style.top = "0px";
        fbxCanvas.style.width = "800px";
        fbxCanvas.style.height = "600px";
        renderer.setSize(800, 600, false);
        camera.aspect = 800 / 600;
        camera.updateProjectionMatrix();
      }

      if (!activeSlot || !slotModels[activeSlot]) return;
      const m = slotModels[activeSlot];
      const userScale = Number(document.getElementById("bsScaleRange").value);
      m.scale.set(userScale, userScale, userScale);

      const baseA00 = Number(document.getElementById("bsFbxRotY").value);
      const degY = bsPreviewSide === "A00" ? baseA00 : (baseA00 - 180);
      m.rotation.order = "YXZ";
      m.rotation.x = 0;
      m.rotation.y = deg2rad(degY);

      const fx = Number(document.getElementById("bsFootX").value);
      const fy = Number(document.getElementById("bsFootY").value);
      m.position.set((fx - 400) * 0.55, (510 - fy) * 0.55, 0);
      const radTilt = deg2rad(22);
      camera.position.set(0, 75 + Math.sin(radTilt) * 420, Math.cos(radTilt) * 420);
      camera.lookAt(0, 75, 0);
      renderer.render(scene, camera);
    };

    window.bsPreviewSlot = function (slotName) {
      if (!slotModels[slotName]) {
        bsAlert(`Сначала выберите .fbx файл для слота ${slotName}!`);
        return;
      }
      activeIsoSlot = null;
      activeSlot = slotName;
      hideAll3DModels();
      slotModels[slotName].visible = true;
      document.getElementById("bsAnimFrame").style.display = "none";
      fbxCanvas.style.display = "block";
      bsHighlightStageEyeBtn(`bsEye3D_${slotName}`, false);
      bsRefreshTimingUI("battle");
      bsRepositionOnly();
      bsSetStatus(`👁️ 3D-предпросмотр боевого слота: ${slotName}`);
    };

    function bsMark3DSlotLoaded(slotKey, fileName, isIso) {
      const titles = {
        STIL: "🧍 Стойка (STIL):",
        ATKA: "⚔️ Атака (ATKA):",
        HITA: "💥 Урон (HITA):",
        STOP: "🧍 Ожидание (STOP):",
        MOVE: "🏃 Движение (MOVE):",
      };
      const lbl = document.getElementById(`bsLbl3D_${slotKey}`);
      const box = document.getElementById(`bsBox3D_${slotKey}`);
      const nm = document.getElementById(`bsName3D_${slotKey}`);
      const loaded = Boolean(fileName);
      if (lbl) {
        lbl.textContent = (loaded ? "✅ " : "") + (titles[slotKey] || slotKey);
        lbl.style.color = loaded ? (isIso ? "#58d68d" : "#00ffcc") : "#b8b8c8";
      }
      if (box) {
        box.style.borderColor = loaded ? (isIso ? "#3c6e63" : "#00b894") : "#3f3f55";
        box.style.color = loaded ? (isIso ? "#a3e4d7" : "#a3fff0") : "#999";
        box.title = loaded ? fileName : "Не выбран";
      }
      if (nm) {
        nm.textContent = loaded ? fileName : "Не выбран";
      }
    }

    window.bsLoadSlotFbx = async function (slotName, fileObj) {
      if (!fileObj) return;
      bsSetStatus(`⏳ Загружаем 3D-анимацию ${slotName} (${fileObj.name})...`);
      try {
        if (slotModels[slotName]) scene.remove(slotModels[slotName]);
        const res = await convertFbxFileToModel(fileObj);
        slotModels[slotName] = res.wrapper;
        slotMixers[slotName] = res.mixer;
        slotDurations[slotName] = res.duration;
        scene.add(res.wrapper);
        bsMark3DSlotLoaded(slotName, fileObj.name || `${slotName}.fbx`, false);
        bsPreviewSlot(slotName);
        bsSetStatus(`✅ Боевой слот ${slotName} загружен (${res.duration.toFixed(2)} сек).`);
      } catch (err) {
        bsSetStatus(`Ошибка 3D (${slotName}): ${err.message}`);
      }
    };

    window.bsSetIsoDirPreview = function (dirIdx) {
      isoPreviewDir = dirIdx;
      if (activeIsoSlot) bsUpdateFbxTransform();
      else if (isoModels.STOP) bsPreviewIsoSlot("STOP");
      else if (isoModels.MOVE) bsPreviewIsoSlot("MOVE");
    };

    window.bsPreviewIsoSlot = function (slotName) {
      const target = slotName || activeIsoSlot || (isoModels.STOP ? "STOP" : "MOVE");
      if (!isoModels[target]) {
        bsAlert(`Сначала загрузите .fbx файл для глобальной карты (${target})!`);
        return;
      }
      activeSlot = null;
      activeIsoSlot = target;
      hideAll3DModels();
      isoModels[target].visible = true;
      document.getElementById("bsAnimFrame").style.display = "none";
      fbxCanvas.style.display = "block";
      bsHighlightStageEyeBtn(`bsEye3D_${target}`, true);
      bsRefreshTimingUI("iso");
      bsUpdateFbxTransform();
      bsRepositionOnly();
      bsSetStatus(`🗺️ 3D-предпросмотр глобальной карты: ${target} (направление ${isoPreviewDir} из 0..7)`);
    };

    window.bsLoadIsoSlotFbx = async function (slotName, fileObj) {
      if (!fileObj) return;
      bsSetStatus(`⏳ Загружаем 3D для карты ${slotName} (${fileObj.name})...`);
      try {
        if (isoModels[slotName]) scene.remove(isoModels[slotName]);
        const res = await convertFbxFileToModel(fileObj);
        isoModels[slotName] = res.wrapper;
        isoMixers[slotName] = res.mixer;
        isoDurations[slotName] = res.duration;
        scene.add(res.wrapper);
        bsMark3DSlotLoaded(slotName, fileObj.name || `${slotName}.fbx`, true);
        bsPreviewIsoSlot(slotName);
        bsSetStatus(`✅ Глобальный слот ${slotName} загружен (${res.duration.toFixed(2)} сек).`);
      } catch (err) {
        bsSetStatus(`Ошибка ISO 3D (${slotName}): ${err.message}`);
      }
    };
    const shadowGroundPlane = new THREE.Mesh(
      new THREE.PlaneGeometry(1600, 1600),
      new THREE.ShadowMaterial({ color: 0x010001, opacity: 1.0, depthTest: false, depthWrite: false })
    );
    shadowGroundPlane.rotation.x = -Math.PI / 2;
    shadowGroundPlane.receiveShadow = true;
    shadowGroundPlane.visible = false;
    scene.add(shadowGroundPlane);

    const shadowSunLight = new THREE.DirectionalLight(0xffffff, 1.0);
    shadowSunLight.castShadow = true;
    shadowSunLight.shadow.mapSize.width = 4096;
    shadowSunLight.shadow.mapSize.height = 4096;
    shadowSunLight.shadow.camera.near = 50;
    shadowSunLight.shadow.camera.far = 900;
    shadowSunLight.shadow.camera.left = -160;
    shadowSunLight.shadow.camera.right = 160;
    shadowSunLight.shadow.camera.top = 160;
    shadowSunLight.shadow.camera.bottom = -160;
    shadowSunLight.shadow.bias = -0.0002;
    shadowSunLight.visible = false;
    scene.add(shadowSunLight);
    scene.add(shadowSunLight.target);

    function renderModelShadowDataUrl(m, sunX, sunZ) {
      const savedState = [];
      const savedCast = [];
      m.traverse((ch) => {
        if (ch.isMesh && ch.material) {
          savedCast.push([ch, ch.castShadow]);
          ch.castShadow = true;
          const mats = Array.isArray(ch.material) ? ch.material : [ch.material];
          mats.forEach((mat) => {
            savedState.push([mat, mat.colorWrite, mat.depthWrite]);
            mat.colorWrite = false;
            mat.depthWrite = true;
          });
        }
      });

      const gx = m.position.x;
      const gy = m.position.y + 0.05;
      const gz = m.position.z;

      shadowGroundPlane.position.set(gx, gy, gz);
      shadowGroundPlane.visible = true;

      shadowSunLight.target.position.set(gx, gy, gz);
      shadowSunLight.position.set(gx - sunX * 320, gy + 320, gz - sunZ * 320);
      shadowSunLight.target.updateMatrixWorld(true);
      shadowSunLight.visible = true;

      renderer.render(scene, camera);
      const shadowUrl = fbxCanvas.toDataURL("image/png");

      shadowGroundPlane.visible = false;
      shadowSunLight.visible = false;
      savedState.forEach(([mat, cw, dw]) => {
        mat.colorWrite = cw;
        mat.depthWrite = dw;
      });
      savedCast.forEach(([ch, cs]) => { ch.castShadow = cs; });
      return shadowUrl;
    }

    async function captureSingleSlotSide(slotName, sideCode, numFramesOverride) {
      const m = slotModels[slotName];
      const mx = slotMixers[slotName];
      const dur = slotDurations[slotName];
      if (!m) return null;

      hideAll3DModels();
      m.visible = true;

      const userScale = Number(document.getElementById("bsScaleRange").value);
      m.scale.set(userScale, userScale, userScale);

      const baseA00 = Number(document.getElementById("bsFbxRotY").value);
      const degY = sideCode === "A00" ? baseA00 : (baseA00 - 180);

      const deg2rad = (THREE.MathUtils || THREE.Math).degToRad;
      m.rotation.order = "YXZ";
      m.rotation.x = 0;
      m.rotation.y = deg2rad(degY);

      savedSideOffsets[bsPreviewSide] = {
        x: Number(document.getElementById("bsModelOffX")?.value) || 0,
        y: Number(document.getElementById("bsModelOffY")?.value) || 0,
      };
      const sz = document.getElementById("bsCellSize")?.value || "1";
      const baseX = (sz === "2") ? (sideCode === "D00" ? 390 : 410) : (sideCode === "D00" ? 395 : 405);
      const baseY = (sz === "2") ? 520 : 510;
      const sideOff = savedSideOffsets[sideCode] || { x: 0, y: 0 };
      const fxSide = baseX + sideOff.x;
      const fySide = baseY + sideOff.y;
      m.position.set((fxSide - 400) * 0.55, (510 - fySide) * 0.55, 0);

      const radTilt = deg2rad(22);
      camera.position.set(0, 75 + Math.sin(radTilt) * 420, Math.cos(radTilt) * 420);
      camera.lookAt(0, 75, 0);

      const sunX = (sideCode === "A00") ? -0.35 : 0.35;
      const sunZ = -0.28;

      const cfg = slotTiming[slotName] || { stretch: 1.0, pingPong: false, trimStart: 0, trimEnd: 100 };
      const nFrames = numFramesOverride || bsCalcSlotFrameCount(slotName);
      const span = Math.max(0.01, ((cfg.trimEnd - cfg.trimStart) / 100) * dur);
      const totalSpan = cfg.pingPong ? span * 2.0 : span;
      const frames = [];
      const shadowFrames = [];
      for (let i = 0; i < nFrames; i++) {
        if (mx) {
          const progress = nFrames > 1 ? (i / nFrames) : 0;
          const t = bsEval3DSlotTime(progress * totalSpan, dur, slotName);
          if (typeof mx.setTime === "function") {
            mx.setTime(t);
          } else {
            mx._actions.forEach(a => { a.time = t; });
            mx.update(0);
          }
        }
        renderer.render(scene, camera);
        frames.push(fbxCanvas.toDataURL("image/png"));
        shadowFrames.push(renderModelShadowDataUrl(m, sunX, sunZ));
      }
      return { frames, shadowFrames };
    }

    window.bsCaptureAndApplyAll3D = async function () {
      const loadedSlots = ["STIL", "ATKA", "HITA"].filter(k => slotModels[k] !== null);
      if (!loadedSlots.length) {
        await bsAlert("Сначала загрузите хотя бы одну 3D-модель (STIL, ATKA или HITA)!");
        return;
      }

      const uid = (document.getElementById("bsTargetUid")?.value || "G000UU9001").trim().toUpperCase();
      const fx = Number(document.getElementById("bsFootX").value);
      const fy = Number(document.getElementById("bsFootY").value);
      document.getElementById("bsAnimFrame").style.display = "none";
      fbxCanvas.style.display = "block";

      if (typeof showBusyOverlay === "function") showBusyOverlay(`Рендер и упаковка 3D-анимаций боя в ${uid}...`);
      const summary = [];
      try {
        for (let idx = 0; idx < loadedSlots.length; idx++) {
          const sc = loadedSlots[idx];
          bsSetStatus(`⏳ [${idx + 1}/${loadedSlots.length}] Рендерим ${sc} + 3D-тень (A00 и D00)...`);
          const capA = await captureSingleSlotSide(sc, "A00", null);
          const capD = await captureSingleSlotSide(sc, "D00", null);

          bsSetStatus(`⏳ [${idx + 1}/${loadedSlots.length}] Упаковываем ${sc} в BatUnits.ff...`);
          const resp = await fetch("/api/apply_full_3d", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              target_uid: uid,
              slots: { [sc]: { A00: capA.frames, D00: capD.frames } },
              shadow_slots: { [sc]: { A00: capA.shadowFrames, D00: capD.shadowFrames } },
              foot_x: fx,
              foot_y: fy,
              scale: 1.0,
              keep_raw_pos: true,
            })
          });
          const data = await resp.json();
          if (!data.ok) throw new Error(data.message);
          summary.push(sc);
        }
        if (typeof hideBusyOverlay === "function") hideBusyOverlay();
        bsSetStatus(`✅ Готово! Вшито в ${uid}: ${summary.join(", ")} (A00 + D00)!`);
        await bsAlert(`✅ Готово! Вшито в ${uid}: ${summary.join(", ")} (A00 + D00)!`);
        bsLoadTargetUnitPreview();
      } catch (err) {
        if (typeof hideBusyOverlay === "function") hideBusyOverlay();
        bsSetStatus("Ошибка: " + err.message);
        await bsAlert("Ошибка: " + err.message);
      } finally {
        if (typeof hideBusyOverlay === "function") hideBusyOverlay();
        if (activeSlot && slotModels[activeSlot]) {
          bsPreviewSlot(activeSlot);
        }
      }
    };

    window.bsCaptureAndApplyIso3D = async function () {
      if (!isoModels.STOP || !isoModels.MOVE) {
        await bsAlert("Ошибка: для глобальной карты необходимо загрузить оба .fbx файла (STOP и MOVE)!");
        return;
      }

      const uid = (document.getElementById("bsTargetUid")?.value || "G000UU9001").trim().toUpperCase();
      document.getElementById("bsAnimFrame").style.display = "none";
      fbxCanvas.style.display = "block";

      if (typeof showBusyOverlay === "function") showBusyOverlay(`Рендер и упаковка 3D глобальной карты в ${uid}...`);
      try {

      const dirAnglesDeg = [0, 1, 2, 3, 4, 5, 6, 7].map(d => -45 - d * 45);
      const tiltDeg = Number(document.getElementById("bsFbxTiltX").value) || 35;
      const isoScale = Number(document.getElementById("bsIsoScale").value) || 0.42;
      const deg2rad = (THREE.MathUtils || THREE.Math).degToRad;

      const ox = Number(document.getElementById("bsIsoModelOffX")?.value) || 0;
      const oy = Number(document.getElementById("bsIsoModelOffY")?.value) || 0;

      if (fbxCanvas.width !== 360 || fbxCanvas.height !== 360) {
        fbxCanvas.width = 360;
        fbxCanvas.height = 360;
        fbxCanvas.style.left = "60px";
        fbxCanvas.style.top = "60px";
        fbxCanvas.style.width = "360px";
        fbxCanvas.style.height = "360px";
        renderer.setSize(360, 360, false);
        camera.aspect = 1.0;
        camera.updateProjectionMatrix();
      }

      const isoSlotsPayload = { STOP: {}, MOVE: {} };
      const isoShadowSlotsPayload = { STOP: {}, MOVE: {} };
      for (const act of ["STOP", "MOVE"]) {
        const m = isoModels[act];
        const mx = isoMixers[act];
        const dur = isoDurations[act];
        hideAll3DModels();
        m.visible = true;

        m.scale.set(isoScale, isoScale, isoScale);
        m.position.set(ox * 0.55, -oy * 0.55, 0);

        const radTilt = deg2rad(tiltDeg);
        camera.position.set(0, Math.sin(radTilt) * 420, Math.cos(radTilt) * 420);
        camera.lookAt(0, 0, 0);

        const isoCfg = slotTiming[act] || { stretch: 1.0, pingPong: false, trimStart: 0, trimEnd: 100 };
        const nFrames = bsCalcSlotFrameCount(act);
        const isoSpan = Math.max(0.01, ((isoCfg.trimEnd - isoCfg.trimStart) / 100) * dur);
        const isoTotal = isoCfg.pingPong ? isoSpan * 2.0 : isoSpan;
        for (let d = 0; d < 8; d++) {
          bsSetStatus(`⏳ Рендерим карту ${act} + 3D-тень — направление ${d}/7...`);
          m.rotation.order = "YXZ";
          m.rotation.x = 0;
          m.rotation.y = deg2rad(dirAnglesDeg[d]);

          const frames = [];
          const shFrames = [];
          for (let i = 0; i < nFrames; i++) {
            if (mx) {
              const progress = nFrames > 1 ? (i / nFrames) : 0;
              const t = bsEval3DSlotTime(progress * isoTotal, dur, act);
              if (typeof mx.setTime === "function") {
                mx.setTime(t);
              } else {
                mx._actions.forEach(a => { a.time = t; });
                mx.update(0);
              }
            }
            if (act === "MOVE" && m.userData.rootBone && m.userData.rootInitPos) {
              m.userData.rootBone.position.x = m.userData.rootInitPos.x;
              m.userData.rootBone.position.z = m.userData.rootInitPos.z;
            }
            renderer.render(scene, camera);
            frames.push(fbxCanvas.toDataURL("image/png"));
            shFrames.push(renderModelShadowDataUrl(m, 0.42, 0.25));
          }
          isoSlotsPayload[act][String(d)] = frames;
          isoShadowSlotsPayload[act][String(d)] = shFrames;
        }
      }

      bsPreviewIsoSlot(activeIsoSlot || "STOP");
      bsSetStatus(`⏳ Упаковываем STOP0..7 + MOVE0..7 в IsoUnit.ff для ${uid}...`);

      const resp = await fetch("/api/apply_full_iso_3d", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          target_uid: uid,
          iso_slots: isoSlotsPayload,
          iso_shadow_slots: isoShadowSlotsPayload,
          iso_scale: 1.0,
          keep_raw_pos: true,
          off_x: 0,
          off_y: 0,
          shadow_type: bsIsoShadowType,
          shadow_offset_y: Number(document.getElementById("bsIsoShadowOffY")?.value) || 0,
        })
      });
      const data = await resp.json();
      if (typeof hideBusyOverlay === "function") hideBusyOverlay();
      bsSetStatus(data.message);
      await bsAlert(data.message);
      bsTargetPreviewDomain = "iso";
      bsSwitchTargetPreviewDomain("iso");
      bsLoadTargetUnitPreview();
      } finally {
        if (typeof hideBusyOverlay === "function") hideBusyOverlay();
      }
    };

    function animate() {
      requestAnimationFrame(animate);
      const modal = document.getElementById("battle-studio-modal");
      if (!modal || !modal.classList.contains("open")) return;
      const dt = fbxClock.getDelta();
      const curM = (activeSlot && slotModels[activeSlot]) ? slotModels[activeSlot] : ((activeIsoSlot && isoModels[activeIsoSlot]) ? isoModels[activeIsoSlot] : null);
      const curMx = (activeSlot && slotMixers[activeSlot]) ? slotMixers[activeSlot] : ((activeIsoSlot && isoMixers[activeIsoSlot]) ? isoMixers[activeIsoSlot] : null);
      if (curM) {
        const curKey = activeSlot || activeIsoSlot || "STIL";
        const curDur = activeSlot ? slotDurations[activeSlot] : isoDurations[activeIsoSlot];
        const curCfg = slotTiming[curKey] || { stretch: 1.0 };
        fbxPreviewElapsed += dt / Math.max(0.1, curCfg.stretch);
        const previewT = bsEval3DSlotTime(fbxPreviewElapsed, curDur, curKey);
        if (curMx) {
          if (typeof curMx.setTime === "function") {
            curMx.setTime(previewT);
          } else {
            curMx._actions.forEach(a => { a.time = previewT; });
            curMx.update(0);
          }
        }
        if (activeIsoSlot === "MOVE" && curM.userData.rootBone && curM.userData.rootInitPos) {
          curM.userData.rootBone.position.x = curM.userData.rootInitPos.x;
          curM.userData.rootBone.position.z = curM.userData.rootInitPos.z;
        }
        renderer.render(scene, camera);
      }
    }
    animate();
  }
})();
