(function () {
    let psFrames = [];
    let psRaceMap = {};
    let psLoadedImg = null;
    let psFrameOverlay = null;
    let psInnerMask = null;
    let psTargetUnit = null;

    const psViews = {
        ev: { canvId: 'ps-ev-canv', zoomId: 'ps-ev-zoom', valId: 'ps-ev-zval', ox: 0, oy: 0 },
        sq: { canvId: 'ps-sq-canv', zoomId: 'ps-sq-zoom', valId: 'ps-sq-zval', ox: 0, oy: 0 },
        ci: { canvId: 'ps-ci-canv', zoomId: 'ps-ci-zoom', valId: 'ps-ci-zval', ox: 0, oy: 0 }
    };

    function injectModalHtml() {
        if (document.getElementById('portrait-studio-modal')) return;
        const wrap = document.createElement('div');
        wrap.innerHTML = `
        <div class="save-choice-overlay" id="portrait-studio-modal" style="z-index: 280;" onclick="if(event.target===this) closePortraitStudio()">
            <div class="save-choice-box" style="width: 980px; max-width: 95vw; max-height: 92vh; overflow-y: auto; border-color: #f1c40f; padding: 20px 24px;">
                <div style="display:flex; justify-content:space-between; align-items:center; border-bottom:1px solid #2c2c38; padding-bottom:10px;">
                    <span style="color:#f1c40f; font-weight:bold; font-size:1.15em;">🎨 Студия портретов — <span id="ps-unit-title" style="color:#fff;"></span></span>
                    <button class="btn-back" style="margin-top:0; padding:4px 12px;" onclick="closePortraitStudio()">✕</button>
                </div>

                <div style="display:grid; grid-template-columns: 320px 1fr; gap: 20px; align-items:start;">
                    <div style="background:#14141a; border:1px solid #2e2e3a; border-radius:10px; padding:14px; display:flex; flex-direction:column; gap:12px;">
                        <div>
                            <label style="display:block; color:#aaa; font-size:0.84em; margin-bottom:5px;">Загрузить изображение (PNG / JPG / WEBP):</label>
                            <input type="file" id="ps-file-input" accept="image/*" class="u-edit-input" style="width:100%; box-sizing:border-box; padding:6px;">
                        </div>

                        <div id="ps-neutral-frame-box" style="display:none;">
                            <label style="display:block; color:#f1c40f; font-size:0.84em; margin-bottom:5px;">Рамка для нейтрального юнита:</label>
                            <select id="ps-frame-select" class="u-edit-input" style="width:100%;"></select>
                        </div>

                        <div id="ps-auto-race-badge" style="background:rgba(241,196,15,0.08); border:1px solid rgba(241,196,15,0.3); border-radius:6px; padding:8px 10px; font-size:0.84em; color:#ddd;"></div>

                        <div style="border-top:1px solid #2a2a36; padding-top:10px; display:flex; flex-direction:column; gap:8px;">
                            <div style="color:#f1c40f; font-weight:bold; font-size:0.86em;">Цветокоррекция (все 3 портрета):</div>
                            <div>
                                <div style="display:flex; justify-content:space-between; font-size:0.82em; color:#bbb;"><span>Яркость</span><span id="ps-br-val">100%</span></div>
                                <input type="range" id="ps-br" min="50" max="180" value="100" style="width:100%; accent-color:#f1c40f;">
                            </div>
                            <div>
                                <div style="display:flex; justify-content:space-between; font-size:0.82em; color:#bbb;"><span>Контраст</span><span id="ps-ct-val">100%</span></div>
                                <input type="range" id="ps-ct" min="50" max="180" value="100" style="width:100%; accent-color:#f1c40f;">
                            </div>
                            <div>
                                <div style="display:flex; justify-content:space-between; font-size:0.82em; color:#bbb;"><span>Насыщенность</span><span id="ps-sat-val">100%</span></div>
                                <input type="range" id="ps-sat" min="0" max="200" value="100" style="width:100%; accent-color:#f1c40f;">
                            </div>
                        </div>

                        <div style="display:flex; gap:8px; margin-top:4px;">
                            <button type="button" class="btn-back" style="margin-top:0; flex:1; height:38px; padding:0 10px; white-space:nowrap; display:inline-flex; align-items:center; justify-content:center; gap:5px;" onclick="psResetTransforms()">↺ Сбросить</button>
                            <button type="button" class="btn-back" style="margin-top:0; flex:1; height:38px; padding:0 10px; white-space:nowrap; display:inline-flex; align-items:center; justify-content:center; gap:5px; border-color:#2ecc71; color:#2ecc71; background:rgba(46,204,113,0.14); font-weight:bold;" onclick="psApplyPortrait()">✔ Применить</button>
                        </div>
                    </div>
                    <div style="background:#14141a; border:1px solid #2e2e3a; border-radius:10px; padding:14px; display:flex; flex-direction:column; gap:10px;">
                        <div style="color:#888; font-size:0.8em; text-align:center;">Перетаскивайте арт мышкой и масштабируйте колёсиком в каждом окне независимо</div>
                        <div style="display:grid; grid-template-columns: 1fr 240px; gap:16px; align-items:start;">
                            <div style="background:#1b1b24; border:1px solid #30303e; border-radius:8px; padding:10px; display:flex; flex-direction:column; align-items:center; gap:8px;">
                                <div style="color:#f1c40f; font-size:0.84em; font-weight:bold;">1. Большой портрет (Events.ff)</div>
                                <div style="border:2px solid #f1c40f; border-radius:6px; overflow:hidden; cursor:grab; background:repeating-conic-gradient(#222 0% 25%, #2b2b2b 0% 50%) 50% / 16px 16px;">
                                    <canvas id="ps-ev-canv" width="210" height="260"></canvas>
                                </div>
                                <div style="width:100%;">
                                    <div style="display:flex; justify-content:space-between; font-size:0.8em; color:#aaa;"><span>Масштаб</span><span id="ps-ev-zval">100%</span></div>
                                    <input type="range" id="ps-ev-zoom" min="5" max="300" value="100" style="width:100%; accent-color:#f1c40f;">
                                </div>
                            </div>

                            <div style="display:flex; flex-direction:column; gap:12px;">
                                <div style="background:#1b1b24; border:1px solid #30303e; border-radius:8px; padding:10px; display:flex; flex-direction:column; align-items:center; gap:6px;">
                                    <div style="color:#2ecc71; font-size:0.82em; font-weight:bold;">2. Иконка отряда (FACE)</div>
                                    <div style="border:2px solid #2ecc71; border-radius:6px; overflow:hidden; cursor:grab; background:#101014;">
                                        <canvas id="ps-sq-canv" width="105" height="128"></canvas>
                                    </div>
                                    <div style="width:100%;">
                                        <div style="display:flex; justify-content:space-between; font-size:0.78em; color:#aaa;"><span>Масштаб</span><span id="ps-sq-zval">100%</span></div>
                                        <input type="range" id="ps-sq-zoom" min="5" max="300" value="100" style="width:100%; accent-color:#2ecc71;">
                                    </div>
                                </div>

                                <div style="background:#1b1b24; border:1px solid #30303e; border-radius:8px; padding:10px; display:flex; flex-direction:column; align-items:center; gap:6px;">
                                    <div style="color:#3498db; font-size:0.82em; font-weight:bold;">3. Боевой медальон (FACEB)</div>
                                    <div style="border:2px solid #3498db; border-radius:6px; overflow:hidden; cursor:grab; background:#101014;">
                                        <canvas id="ps-ci-canv" width="130" height="142"></canvas>
                                    </div>
                                    <div style="width:100%;">
                                        <div style="display:flex; justify-content:space-between; font-size:0.78em; color:#aaa;"><span>Масштаб</span><span id="ps-ci-zval">100%</span></div>
                                        <input type="range" id="ps-ci-zoom" min="5" max="300" value="100" style="width:100%; accent-color:#3498db;">
                                    </div>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>
            </div>
        </div>`;
        document.body.appendChild(wrap.firstElementChild);

        document.getElementById('ps-file-input').addEventListener('change', psOnFileSelected);
        document.getElementById('ps-frame-select').addEventListener('change', () => psApplyFrameById(document.getElementById('ps-frame-select').value));
        ['ps-br', 'ps-ct', 'ps-sat', 'ps-ev-zoom', 'ps-sq-zoom', 'ps-ci-zoom'].forEach(id => {
            document.getElementById(id).addEventListener('input', psDrawAll);
        });

        Object.entries(psViews).forEach(([key, v]) => {
            const canv = document.getElementById(v.canvId);
            const zoomEl = document.getElementById(v.zoomId);
            let drag = false, sx = 0, sy = 0;
            canv.addEventListener('mousedown', e => { drag = true; sx = e.clientX - v.ox; sy = e.clientY - v.oy; });
            window.addEventListener('mouseup', () => { drag = false; });
            window.addEventListener('mousemove', e => { if (!drag) return; v.ox = e.clientX - sx; v.oy = e.clientY - sy; psDrawAll(); });
            canv.addEventListener('wheel', e => {
                e.preventDefault();
                const step = Number(zoomEl.value) <= 30 ? 2 : 5;
                zoomEl.value = Math.min(300, Math.max(5, Number(zoomEl.value) + (e.deltaY < 0 ? step : -step)));
                psDrawAll();
            });
        });
    }
    function buildInnerMask(frameImg, w, h) {
        const tmp = document.createElement('canvas');
        tmp.width = w; tmp.height = h;
        const tctx = tmp.getContext('2d');
        tctx.drawImage(frameImg, 0, 0, w, h);
        const d = tctx.getImageData(0, 0, w, h).data;
        const visited = new Uint8Array(w * h);
        const stack = [(h >> 1) * w + (w >> 1)];
        while (stack.length > 0) {
            const idx = stack.pop();
            if (visited[idx] || d[idx * 4 + 3] > 180) continue;
            visited[idx] = 1;
            const x = idx % w, y = (idx / w) | 0;
            if (x > 0) stack.push(idx - 1);
            if (x + 1 < w) stack.push(idx + 1);
            if (y > 0) stack.push(idx - w);
            if (y + 1 < h) stack.push(idx + w);
        }
        const out = tctx.createImageData(w, h);
        for (let y = 0; y < h; y++) {
            for (let x = 0; x < w; x++) {
                let inside = false;
                for (let dy = -2; dy <= 2 && !inside; dy++) {
                    for (let dx = -2; dx <= 2; dx++) {
                        const nx = x + dx, ny = y + dy;
                        if (nx >= 0 && nx < w && ny >= 0 && ny < h && visited[ny * w + nx]) { inside = true; break; }
                    }
                }
                const p = (y * w + x) * 4;
                out.data[p] = 255; out.data[p + 1] = 255; out.data[p + 2] = 255;
                out.data[p + 3] = inside ? 255 : 0;
            }
        }
        tctx.putImageData(out, 0, 0);
        return tmp;
    }

    function psApplyFrameById(frameId) {
        const evCanv = document.getElementById('ps-ev-canv');
        const item = psFrames.find(f => f.id === frameId);
        if (!item) {
            psFrameOverlay = null;
            psInnerMask = null;
            psDrawAll();
            return;
        }
        evCanv.width = item.w || 210;
        evCanv.height = item.h || 260;
        const img = new Image();
        img.onload = () => {
            psFrameOverlay = img;
            psInnerMask = buildInnerMask(img, evCanv.width, evCanv.height);
            psDrawAll();
        };
        img.src = item.src;
    }

    function psOnFileSelected(e) {
        const file = e.target.files.item(0);
        if (!file) return;
        const reader = new FileReader();
        reader.onload = ev => {
            const img = new Image();
            img.onload = () => {
                psLoadedImg = img;
                psResetTransforms();
            };
            img.src = ev.target.result;
        };
        reader.readAsDataURL(file);
    }

    window.psResetTransforms = function () {
        document.getElementById('ps-br').value = 100;
        document.getElementById('ps-ct').value = 100;
        document.getElementById('ps-sat').value = 100;
        Object.values(psViews).forEach(v => {
            const canv = document.getElementById(v.canvId);
            const zoomEl = document.getElementById(v.zoomId);
            v.ox = 0; v.oy = 0;
            if (psLoadedImg) {
                const fit = Math.round(Math.max(canv.width / psLoadedImg.width, canv.height / psLoadedImg.height) * 100);
                zoomEl.value = Math.min(300, Math.max(5, fit));
            } else {
                zoomEl.value = 100;
            }
        });
        psDrawAll();
    };

    function renderPsView(key, mult) {
        const v = psViews[key];
        const canv = document.getElementById(v.canvId);
        const zoom = Number(document.getElementById(v.zoomId).value) / 100;
        const out = document.createElement('canvas');
        out.width = canv.width * mult;
        out.height = canv.height * mult;
        const ctx = out.getContext('2d');
        ctx.imageSmoothingEnabled = true;
        ctx.imageSmoothingQuality = 'high';

        const br = document.getElementById('ps-br').value;
        const ct = document.getElementById('ps-ct').value;
        const sat = document.getElementById('ps-sat').value;
        const cssFilter = `brightness(${br}%) contrast(${ct}%) saturate(${sat}%)`;

        if (key !== 'ev') {
            ctx.fillStyle = '#101014';
            ctx.fillRect(0, 0, out.width, out.height);
        }

        if (psLoadedImg) {
            const artLayer = document.createElement('canvas');
            artLayer.width = out.width; artLayer.height = out.height;
            const actx = artLayer.getContext('2d');
            actx.imageSmoothingEnabled = true;
            actx.imageSmoothingQuality = 'high';
            actx.filter = cssFilter;
            const dw = psLoadedImg.width * zoom * mult, dh = psLoadedImg.height * zoom * mult;
            const dx = ((canv.width - psLoadedImg.width * zoom) / 2 + v.ox) * mult;
            const dy = ((canv.height - psLoadedImg.height * zoom) / 2 + v.oy) * mult;
            actx.drawImage(psLoadedImg, dx, dy, dw, dh);
            actx.filter = 'none';
            if (key === 'ev' && psInnerMask) {
                actx.globalCompositeOperation = 'destination-in';
                actx.drawImage(psInnerMask, 0, 0, out.width, out.height);
            }
            ctx.drawImage(artLayer, 0, 0);
        }

        if (key === 'ev' && psFrameOverlay) {
            ctx.save();
            ctx.filter = cssFilter;
            ctx.drawImage(psFrameOverlay, 0, 0, out.width, out.height);
            ctx.restore();
        }
        return out;
    }
    function psDrawAll() {
        document.getElementById('ps-br-val').innerText = document.getElementById('ps-br').value + '%';
        document.getElementById('ps-ct-val').innerText = document.getElementById('ps-ct').value + '%';
        document.getElementById('ps-sat-val').innerText = document.getElementById('ps-sat').value + '%';

        Object.entries(psViews).forEach(([key, v]) => {
            const canv = document.getElementById(v.canvId);
            const zoomEl = document.getElementById(v.zoomId);
            document.getElementById(v.valId).innerText = zoomEl.value + '%';
            const ctx = canv.getContext('2d');
            ctx.clearRect(0, 0, canv.width, canv.height);
            ctx.drawImage(renderPsView(key, 1), 0, 0);

            if (key === 'ci') {
                ctx.save();
                ctx.beginPath();
                ctx.rect(0, 0, 130, 142);
                ctx.arc(65, 66, 58, 0, Math.PI * 2, true);
                ctx.fillStyle = 'rgba(14, 16, 22, 0.88)';
                ctx.fill();
                ctx.beginPath();
                ctx.arc(65, 66, 58, 0, Math.PI * 2);
                ctx.lineWidth = 5;
                ctx.strokeStyle = '#4a4742';
                ctx.stroke();
                ctx.restore();
            }
        });
    }

    window.openPortraitStudio = async function () {
        if (!currentOpenedUnit || currentOpenedUnit.is_create_template) {
            await uiAlert('Сначала создайте и сохраните юнита (или откройте существующего), чтобы заменить ему портрет.');
            return;
        }
        injectModalHtml();
        psTargetUnit = currentOpenedUnit;
        psLoadedImg = null;
        document.getElementById('ps-file-input').value = '';

        const isSmall = (typeof getCurrentEditingIsSmall === 'function' && isEditingUnit)
            ? getCurrentEditingIsSmall()
            : (psTargetUnit.raw_dbf?.SIZE_SMALL !== false);
        const sqCanv = document.getElementById('ps-sq-canv');
        sqCanv.width = isSmall ? 105 : 225;
        sqCanv.height = 128;

        const activeRace = (document.getElementById('adv-race')?.value || psTargetUnit.race || 'G000RR0004').toUpperCase();
        document.getElementById('ps-unit-title').innerText = `${psTargetUnit.name} (${psTargetUnit.id}) • ${isSmall ? '1 клетка' : '2 клетки'}`;

        if (psFrames.length === 0) {
            try {
                const resp = await fetch('/api/portrait_frames?t=' + Date.now());
                const data = await resp.json();
                if (data.ok) {
                    psFrames = data.frames || [];
                    psRaceMap = data.race_map || {};
                }
            } catch (e) {}
        }

        const isNeutral = (activeRace === 'G000RR0004');
        const neutralBox = document.getElementById('ps-neutral-frame-box');
        const autoBadge = document.getElementById('ps-auto-race-badge');
        const frameSel = document.getElementById('ps-frame-select');

        if (isNeutral) {
            neutralBox.style.display = 'block';
            autoBadge.style.display = 'none';
            frameSel.innerHTML = `<option value="">— Без рамки (только арт) —</option>` +
                psFrames.map(f => `<option value="${f.id}">${f.title}</option>`).join('');
            const firstFrame = psFrames.at(0);
            const defNeutral = psRaceMap['G000RR0004'] || (firstFrame ? firstFrame.id : '');
            frameSel.value = defNeutral;
            psApplyFrameById(defNeutral);
        } else {
            neutralBox.style.display = 'none';
            autoBadge.style.display = 'block';
            const mappedFrameId = psRaceMap[activeRace] || 'empire.png';
            const foundFrame = psFrames.find(f => f.id === mappedFrameId);
            autoBadge.innerHTML = `Рамка фракции: <b style="color:#f1c40f;">${foundFrame ? foundFrame.title : mappedFrameId}</b>`;
            psApplyFrameById(mappedFrameId);
        }

        psResetTransforms();
        document.getElementById('portrait-studio-modal').style.display = 'flex';
    };

    window.closePortraitStudio = function () {
        const m = document.getElementById('portrait-studio-modal');
        if (m) m.style.display = 'none';
    };

    window.psApplyPortrait = async function (baseAction = 'auto') {
        if (!psTargetUnit) return;
        if (!psLoadedImg && !psFrameOverlay) {
            await uiAlert('Сначала выберите изображение для портрета!');
            return;
        }

        const isSmall = (typeof getCurrentEditingIsSmall === 'function' && isEditingUnit)
            ? getCurrentEditingIsSmall()
            : (psTargetUnit.raw_dbf?.SIZE_SMALL !== false);

        const payload = {
            target_uid: psTargetUnit.id,
            grid_uid: 'G000UU9000',
            is_large: !isSmall,
            base_action: baseAction,
            event_png_b64: renderPsView('ev', 3).toDataURL('image/png'),
            face_squad_b64: renderPsView('sq', 2).toDataURL('image/png'),
            face_circle_b64: renderPsView('ci', 2).toDataURL('image/png')
        };

        showBusyOverlay('Вшивание портрета в Events.ff и Faces.ff...');
        try {
            const resp = await fetch('/api/save_custom_portrait', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });
            const res = await resp.json();

            if (!res.ok && String(res.message || '').startsWith('NEED_BASE_DECISION:')) {
                hideBusyOverlay();
                const baseUid = res.message.split(':').at(1);
                const detach = await uiConfirm(
                    `У юнита ${psTargetUnit.id} в базе указан BASE_UNIT (${baseUid}) — игра берёт его портрет и спрайты от базового юнита.\n\nНажмите «Подтвердить», чтобы отвязать ${psTargetUnit.id} от ${baseUid} и назначить ему персональный портрет (боевые и полевые анимации при этом сохранятся).`,
                    'Наследование графики (BASE_UNIT)',
                    false
                );
                if (detach) {
                    await psApplyPortrait('detach');
                }
                return;
            }

            if (!res.ok) {
                await uiAlert('Ошибка: ' + res.message);
                return;
            }

            closePortraitStudio();
            catalogCacheBust = Date.now();
            await reloadCatalogData();
            const refreshed = allUnits.find(u => u.id === res.unit_id) || allUnits.find(u => u.id === psTargetUnit.id);
            if (refreshed) {
                currentOpenedUnit = refreshed;
                const portImg = document.getElementById('det-portrait');
                if (portImg) portImg.src = `${refreshed.portrait}?t=${catalogCacheBust}`;
            }
            await uiAlert(res.message);
        } catch (err) {
            await uiAlert('Ошибка связи с сервером: ' + err);
        } finally {
            hideBusyOverlay();
        }
    };
})();
