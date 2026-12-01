(function () {
    let psFrames = [];
    let psRaceMap = {};
    let psLoadedImg = null;
    let psOrigPortraitCanvas = null;
    let psCompareEnabled = true;
    let psCompareRatio = 0.35;
    let psFrameOverlay = null;
    let psInnerMask = null;
    let psInnerBounds = null;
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
            <div class="save-choice-box" style="width: 1100px; max-width: 96vw; max-height: 94vh; overflow-y: auto; border-color: #f1c40f; padding: 20px 24px;">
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
                            <div style="color:#f1c40f; font-weight:bold; font-size:0.86em;">Цветокоррекция арта (без рамки):</div>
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
                                <div style="width:100%; display:flex; justify-content:space-between; align-items:center;">
                                    <span style="color:#f1c40f; font-size:0.84em; font-weight:bold;">1. Большой портрет (Events.ff)</span>
                                    <label id="ps-compare-toggle-wrap" style="display:flex; align-items:center; gap:5px; font-size:0.78em; color:#ccc; cursor:pointer; user-select:none;">
                                        <input type="checkbox" id="ps-compare-chk" checked style="accent-color:#f1c40f; cursor:pointer;">
                                        <span>Шторка До / После</span>
                                    </label>
                                </div>
                                <div style="border:2px solid #f1c40f; border-radius:6px; overflow:hidden; cursor:grab; background:repeating-conic-gradient(#ff2e93 0% 25%, #ff85c0 0% 50%) 50% / 14px 14px;">
                                    <canvas id="ps-ev-canv" width="336" height="420"></canvas>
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
        ['ps-br', 'ps-ct', 'ps-sat'].forEach(id => {
            document.getElementById(id).addEventListener('input', psDrawAll);
        });
        document.getElementById('ps-compare-chk').addEventListener('change', e => {
            psCompareEnabled = e.target.checked;
            psDrawAll();
        });

        let dragSplit = false;
        Object.entries(psViews).forEach(([key, v]) => {
            const canv = document.getElementById(v.canvId);
            const zoomEl = document.getElementById(v.zoomId);
            zoomEl.addEventListener('input', () => {
                clampViewTransform(key);
                psDrawAll();
            });
            let drag = false, sx = 0, sy = 0;
            canv.addEventListener('mousedown', e => {
                if (key === 'ev' && psCompareEnabled && psOrigPortraitCanvas) {
                    const rect = canv.getBoundingClientRect();
                    const localX = (e.clientX - rect.left) * (canv.width / Math.max(1, rect.width));
                    const splitX = canv.width * psCompareRatio;
                    if (Math.abs(localX - splitX) <= 14) {
                        dragSplit = true;
                        e.preventDefault();
                        return;
                    }
                }
                drag = true;
                sx = e.clientX - v.ox;
                sy = e.clientY - v.oy;
            });
            window.addEventListener('mouseup', () => { drag = false; dragSplit = false; });
            window.addEventListener('mousemove', e => {
                if (dragSplit && key === 'ev') {
                    const rect = canv.getBoundingClientRect();
                    const localX = (e.clientX - rect.left) * (canv.width / Math.max(1, rect.width));
                    psCompareRatio = Math.min(0.96, Math.max(0.04, localX / canv.width));
                    psDrawAll();
                    return;
                }
                if (key === 'ev' && !drag && psCompareEnabled && psOrigPortraitCanvas) {
                    const rect = canv.getBoundingClientRect();
                    const localX = (e.clientX - rect.left) * (canv.width / Math.max(1, rect.width));
                    const splitX = canv.width * psCompareRatio;
                    canv.style.cursor = Math.abs(localX - splitX) <= 14 ? 'ew-resize' : 'grab';
                }
                if (!drag) return;
                v.ox = e.clientX - sx;
                v.oy = e.clientY - sy;
                clampViewTransform(key);
                psDrawAll();
            });
            canv.addEventListener('wheel', e => {
                e.preventDefault();
                const minZ = getMinZoomPercent(key);
                const step = Number(zoomEl.value) <= 30 ? 1 : 3;
                const nextZ = Math.min(300, Math.max(minZ, Number(zoomEl.value) + (e.deltaY < 0 ? step : -step)));
                zoomEl.value = nextZ;
                clampViewTransform(key);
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
        let minX = w, minY = h, maxX = 0, maxY = 0, foundAny = false;
        const out = tctx.createImageData(w, h);
        for (let y = 0; y < h; y++) {
            for (let x = 0; x < w; x++) {
                let inside = false;
                for (let dy = -3; dy <= 3 && !inside; dy++) {
                    for (let dx = -3; dx <= 3; dx++) {
                        const nx = x + dx, ny = y + dy;
                        if (nx >= 0 && nx < w && ny >= 0 && ny < h && visited[ny * w + nx]) { inside = true; break; }
                    }
                }
                if (inside) {
                    foundAny = true;
                    if (x < minX) minX = x;
                    if (x > maxX) maxX = x;
                    if (y < minY) minY = y;
                    if (y > maxY) maxY = y;
                }
                const p = (y * w + x) * 4;
                out.data[p] = 255; out.data[p + 1] = 255; out.data[p + 2] = 255;
                out.data[p + 3] = inside ? 255 : 0;
            }
        }
        tctx.putImageData(out, 0, 0);
        psInnerBounds = foundAny
            ? { minX, minY, maxX, maxY, w: Math.max(1, maxX - minX + 1), h: Math.max(1, maxY - minY + 1), cx: (minX + maxX) / 2, cy: (minY + maxY) / 2 }
            : null;
        return tmp;
    }

    function psApplyFrameById(frameId) {
        const evCanv = document.getElementById('ps-ev-canv');
        const item = psFrames.find(f => f.id === frameId);
        if (!item) {
            psFrameOverlay = null;
            psInnerMask = null;
            psInnerBounds = null;
            psDrawAll();
            return;
        }
        evCanv.width = item.w || 336;
        evCanv.height = item.h || 420;
        const img = new Image();
        img.onload = () => {
            psFrameOverlay = img;
            psInnerMask = buildInnerMask(img, evCanv.width, evCanv.height);
            psResetTransforms();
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

    function getViewTargetBox(key) {
        const canv = document.getElementById(psViews[key].canvId);
        if (key === 'ev' && psInnerBounds) {
            return {
                minX: psInnerBounds.minX,
                minY: psInnerBounds.minY,
                maxX: psInnerBounds.maxX + 1,
                maxY: psInnerBounds.maxY + 1,
                w: psInnerBounds.w,
                h: psInnerBounds.h,
                cx: psInnerBounds.cx,
                cy: psInnerBounds.cy
            };
        }
        if (key === 'ci') {
            // Внутренний круг боевого медальона: центр (65, 66), радиус 58
            return {
                minX: 65 - 58,
                minY: 66 - 58,
                maxX: 65 + 58,
                maxY: 66 + 58,
                w: 116,
                h: 116,
                cx: 65,
                cy: 66
            };
        }
        return {
            minX: 0,
            minY: 0,
            maxX: canv.width,
            maxY: canv.height,
            w: canv.width,
            h: canv.height,
            cx: canv.width / 2,
            cy: canv.height / 2
        };
    }

    function getMinZoomPercent(key) {
        if (!psLoadedImg) return 5;
        const box = getViewTargetBox(key);
        const exactMin = Math.max(box.w / psLoadedImg.width, box.h / psLoadedImg.height) * 100;
        // Округляем вверх, чтобы при минимальном масштабе картинка гарантированно перекрывала всю рамку
        return Math.min(300, Math.max(5, Math.ceil(exactMin)));
    }

    function clampViewTransform(key) {
        const v = psViews[key];
        const canv = document.getElementById(v.canvId);
        const zoomEl = document.getElementById(v.zoomId);
        if (!psLoadedImg || !canv || !zoomEl) return;

        const minZ = getMinZoomPercent(key);
        zoomEl.min = minZ;
        if (Number(zoomEl.value) < minZ) {
            zoomEl.value = minZ;
        }

        const zoom = Number(zoomEl.value) / 100;
        const box = getViewTargetBox(key);
        const imgW = psLoadedImg.width * zoom;
        const imgH = psLoadedImg.height * zoom;

        // Текущий левый верхний угол картинки:
        // dx = (canv.width - imgW) / 2 + v.ox
        // Требуем: dx <= box.minX  И  dx + imgW >= box.maxX
        const maxDx = box.minX;
        const minDx = box.maxX - imgW;
        const maxDy = box.minY;
        const minDy = box.maxY - imgH;

        const baseDx = (canv.width - imgW) / 2;
        const baseDy = (canv.height - imgH) / 2;

        const minOx = minDx - baseDx;
        const maxOx = maxDx - baseDx;
        const minOy = minDy - baseDy;
        const maxOy = maxDy - baseDy;

        v.ox = Math.min(maxOx, Math.max(minOx, v.ox));
        v.oy = Math.min(maxOy, Math.max(minOy, v.oy));
    }

    window.psResetTransforms = function () {
        document.getElementById('ps-br').value = 100;
        document.getElementById('ps-ct').value = 100;
        document.getElementById('ps-sat').value = 100;
        Object.entries(psViews).forEach(([key, v]) => {
            const canv = document.getElementById(v.canvId);
            const zoomEl = document.getElementById(v.zoomId);
            if (psLoadedImg) {
                const box = getViewTargetBox(key);
                const minZ = getMinZoomPercent(key);
                zoomEl.min = minZ;
                zoomEl.value = minZ;
                v.ox = Math.round(box.cx - canv.width / 2);
                v.oy = Math.round(box.cy - canv.height / 2);
                clampViewTransform(key);
            } else {
                v.ox = 0; v.oy = 0;
                zoomEl.min = 5;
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
            ctx.filter = 'none';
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
            const newRendered = renderPsView(key, 1);

            if (key === 'ev' && psCompareEnabled && psOrigPortraitCanvas) {
                const splitX = Math.round(canv.width * psCompareRatio);

                // Левая часть (ДО): обрезанный по границам рамки оригинал юнита
                ctx.save();
                ctx.beginPath();
                ctx.rect(0, 0, splitX, canv.height);
                ctx.clip();
                ctx.drawImage(psOrigPortraitCanvas, 0, 0, canv.width, canv.height);
                ctx.restore();

                // Правая часть (ПОСЛЕ): новый портрет с выбранной рамкой
                ctx.save();
                ctx.beginPath();
                ctx.rect(splitX, 0, canv.width - splitX, canv.height);
                ctx.clip();
                ctx.drawImage(newRendered, 0, 0);
                ctx.restore();

                // Вертикальная разделительная шторка и бегунок
                ctx.save();
                ctx.beginPath();
                ctx.moveTo(splitX + 0.5, 0);
                ctx.lineTo(splitX + 0.5, canv.height);
                ctx.lineWidth = 2;
                ctx.strokeStyle = '#f1c40f';
                ctx.shadowColor = 'rgba(0,0,0,0.85)';
                ctx.shadowBlur = 4;
                ctx.stroke();

                const handleY = Math.round(canv.height / 2);
                ctx.beginPath();
                ctx.arc(splitX, handleY, 13, 0, Math.PI * 2);
                ctx.fillStyle = '#14141c';
                ctx.fill();
                ctx.lineWidth = 2;
                ctx.strokeStyle = '#f1c40f';
                ctx.stroke();

                ctx.fillStyle = '#f1c40f';
                ctx.font = 'bold 11px sans-serif';
                ctx.textAlign = 'center';
                ctx.textBaseline = 'middle';
                ctx.fillText('◀▶', splitX, handleY + 0.5);

                // Подписи «Оригинал» и «Новый»
                ctx.shadowBlur = 0;
                ctx.font = 'bold 10px sans-serif';
                if (splitX > 66) {
                    ctx.fillStyle = 'rgba(10,10,16,0.78)';
                    ctx.fillRect(6, 6, 58, 17);
                    ctx.fillStyle = '#ddd';
                    ctx.fillText('ОРИГИНАЛ', 35, 15);
                }
                if (canv.width - splitX > 56) {
                    ctx.fillStyle = 'rgba(10,10,16,0.78)';
                    ctx.fillRect(canv.width - 54, 6, 48, 17);
                    ctx.fillStyle = '#f1c40f';
                    ctx.fillText('НОВЫЙ', canv.width - 30, 15);
                }
                ctx.restore();
            } else {
                ctx.drawImage(newRendered, 0, 0);
            }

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
        psOrigPortraitCanvas = null;
        psCompareRatio = 0.35;
        document.getElementById('ps-file-input').value = '';

        const toggleWrap = document.getElementById('ps-compare-toggle-wrap');
        if (psTargetUnit.portrait) {
            if (toggleWrap) toggleWrap.style.display = 'flex';
            const origImg = new Image();
            origImg.onload = () => {
                // Обрезаем прозрачные поля вокруг оригинальной рамки, чтобы она 1-в-1 совпала с новой
                const tmp = document.createElement('canvas');
                tmp.width = origImg.width;
                tmp.height = origImg.height;
                const tctx = tmp.getContext('2d');
                tctx.drawImage(origImg, 0, 0);
                const px = tctx.getImageData(0, 0, tmp.width, tmp.height).data;
                let minX = tmp.width, minY = tmp.height, maxX = 0, maxY = 0, hasPx = false;
                for (let y = 0; y < tmp.height; y++) {
                    for (let x = 0; x < tmp.width; x++) {
                        if (px[(y * tmp.width + x) * 4 + 3] > 20) {
                            hasPx = true;
                            if (x < minX) minX = x;
                            if (x > maxX) maxX = x;
                            if (y < minY) minY = y;
                            if (y > maxY) maxY = y;
                        }
                    }
                }
                if (hasPx) {
                    const cw = maxX - minX + 1, ch = maxY - minY + 1;
                    const cropped = document.createElement('canvas');
                    cropped.width = cw;
                    cropped.height = ch;
                    cropped.getContext('2d').drawImage(tmp, minX, minY, cw, ch, 0, 0, cw, ch);
                    psOrigPortraitCanvas = cropped;
                } else {
                    psOrigPortraitCanvas = tmp;
                }
                psDrawAll();
            };
            origImg.src = `${psTargetUnit.portrait}?t=${Date.now()}`;
        } else if (toggleWrap) {
            toggleWrap.style.display = 'none';
        }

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
            event_png_b64: renderPsView('ev', 2).toDataURL('image/png'),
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
