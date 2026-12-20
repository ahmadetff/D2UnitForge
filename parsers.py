import struct, os, io, base64, json, re
from operator import itemgetter
from PIL import Image
from dbfread import DBF
from config import *
image_cache, frame_cache, gif_cache = {}, {}, {}


def clean_id(val):
    if val is None: return ""
    return str(val).strip()

def remove_magenta(img, is_effect=False):
    """Удаляет розовый (255, 0, 255) и зелёный (0, 255, 0) хромакей и делает его прозрачным."""
    img = img.convert("RGBA")
    datas = img.getdata()
    if is_effect:
        new_data = [
            (0, 0, 0, 0) if ((r > 230 and g < 25 and b > 230) or (g > 235 and r < 25 and b < 25) or (r < 15 and g < 15 and b < 15)) else (r, g, b, max(r, g, b))
            for (r, g, b, a) in datas
        ]
    else:
        new_data = [
            (255, 255, 255, 0) if ((r > 230 and g < 25 and b > 230) or (g > 235 and r < 25 and b < 25)) else (r, g, b, a)
            for (r, g, b, a) in datas
        ]
    img.putdata(new_data)
    return img


def fix_capital_layer_transparency(img, is_overlay=False):
    """Убирает мадженту, а для погодных/световых оверлеев с чёрным фоном применяет аддитивную прозрачность."""
    img = remove_magenta(img)
    if not is_overlay:
        return img
    datas = list(img.getdata())
    if not datas:
        return img
    black_px = sum(1 for (r, g, b, a) in datas if a > 0 and r < 20 and g < 20 and b < 20)
    visible_px = sum(1 for (_, _, _, a) in datas if a > 0)
    if visible_px > 0 and (black_px / visible_px) > 0.35:
        new_data = []
        for (r, g, b, a) in datas:
            if a == 0:
                new_data.append((0, 0, 0, 0))
            else:
                lum = max(r, g, b)
                if lum < 18:
                    new_data.append((0, 0, 0, 0))
                else:
                    alpha = min(255, int((lum - 18) * (255.0 / 237.0)))
                    new_data.append((r, g, b, alpha))
        img.putdata(new_data)
    return img

def load_dbf_data(filepath):
    if not os.path.exists(filepath):
        return []
    try:
        rows = list(DBF(filepath, encoding='cp866', char_decode_errors='ignore', ignore_missing_memofile=True))
        if rows or os.path.getsize(filepath) <= 64:
            return rows
    except Exception:
        pass

    # Изолированный резервный парсер для нестандартных модовых DBF (например, Slasher MNS 3.0)
    try:
        import dbf as _dbf
        tbl = _dbf.Table(filepath, codepage='cp866', ignore_memos=True)
        tbl.open(mode=_dbf.READ_ONLY)
        fnames = list(tbl.field_names)
        fallback_rows = []
        for rec in tbl:
            if _dbf.is_deleted(rec):
                continue
            row_dict = {}
            for fn in fnames:
                try:
                    row_dict[fn] = rec[fn]
                except Exception:
                    row_dict[fn] = None
            fallback_rows.append(row_dict)
        tbl.close()
        return fallback_rows
    except Exception:
        return []

def parse_capital_icons_ff(filepath):
    """Извлекает 5 анимированных иконок столиц (GIF) из IsoAnim.ff."""
    target_map = {
        "G000RR0000": "G000FT0000HU0",
        "G000RR0001": "G000FT0000DWC0",
        "G000RR0002": "G000FT0000HE0",
        "G000RR0003": "G000FT0000UN0",
        "G000RR0005": "G000FT0000EL0",
    }
    if not os.path.exists(filepath):
        return {}

    with open(filepath, 'rb') as f:
        data = f.read()

    blocks = {}
    pos = 0x1C
    while pos <= len(data) - 28:
        if data[pos:pos+4] != b'MQRC':
            break
        uid, size, real_size, is_active = struct.unpack_from('<IIII', data, pos + 8)
        if is_active == 1:
            blocks[uid] = data[pos+28 : pos+28+size]
        pos += 28 + max(size, real_size)

    fl_data = blocks.get(2, b"")
    count, = struct.unpack_from('<I', fl_data, 0)
    p = 4
    name_to_uid = {}
    raw_images = {}
    for _ in range(count):
        if p + 260 > len(fl_data):
            break
        raw_part, _, _ = fl_data[p:p+256].partition(b'\x00')
        name = raw_part.decode('ascii', errors='ignore').upper()
        f_uid, = struct.unpack_from('<I', fl_data, p+256)
        name_to_uid[name] = f_uid
        if name.endswith('.PNG') and f_uid in blocks and blocks[f_uid].startswith(b'\x89PNG'):
            raw_images[f_uid] = blocks[f_uid]
        p += 260

    idx_uid = next((uid for n, uid in name_to_uid.items() if n.endswith("INDEX.OPT")), None)
    opt_uid = next((uid for n, uid in name_to_uid.items() if n.endswith("IMAGES.OPT")), None)
    anims_uid = next((uid for n, uid in name_to_uid.items() if n.endswith("ANIMS.OPT")), None)

    idx_data = blocks.get(idx_uid, b"") if idx_uid else b""
    img_opt = blocks.get(opt_uid, b"") if opt_uid else b""
    anims_data = blocks.get(anims_uid, b"") if anims_uid else b""
    if not (idx_data and img_opt and anims_data):
        return {}

    anim_offsets = {}
    frame_meta = {}
    cnt, = struct.unpack_from('<I', idx_data, 0)
    p = 4
    for _ in range(cnt):
        png_uid, = struct.unpack_from('<I', idx_data, p)
        p += 4
        end = idx_data.find(b'\x00', p)
        rec_name = idx_data[p:end].decode('ascii', errors='ignore').upper()
        p = end + 1
        off, _ = struct.unpack_from('<II', idx_data, p)
        p += 8
        if png_uid == 0xFFFFFFFF:
            anim_offsets[rec_name] = off
        elif png_uid in raw_images:
            frame_meta[rec_name] = (png_uid, off)

    decoded_atlases = {}
    def get_atlas(uid):
        if uid not in decoded_atlases:
            decoded_atlases[uid] = remove_magenta(Image.open(io.BytesIO(raw_images[uid])))
        return decoded_atlases[uid]

    def extract_frame(frame_name):
        meta = frame_meta.get(frame_name)
        if not meta:
            return None
        png_uid, img_off = meta
        ptr = img_off + 1035
        if ptr + 4 > len(img_opt):
            return None
        f_cnt, = struct.unpack_from('<I', img_opt, ptr)
        ptr += 4
        atlas = get_atlas(png_uid)
        first_canvas = None
        for _ in range(f_cnt):
            fe = img_opt.find(b'\x00', ptr)
            fn = img_opt[ptr:fe].decode('ascii', errors='ignore').upper()
            ptr = fe + 1
            pcnt, cw, ch = struct.unpack_from('<III', img_opt, ptr)
            ptr += 12
            canvas = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            for _ in range(pcnt):
                dx, dy, sx, sy, w, h = struct.unpack_from('<6I', img_opt, ptr)
                ptr += 24
                canvas.paste(atlas.crop((sx, sy, sx + w, sy + h)), (dx, dy))
            if fn == frame_name:
                return canvas
            if first_canvas is None:
                first_canvas = canvas
        return first_canvas

    cap_icons = {}
    for race_id, anim_key in target_map.items():
        off = anim_offsets.get(anim_key)
        if off is None:
            continue
        fcnt, = struct.unpack_from('<I', anims_data, off)
        ap = off + 4
        frames = []
        for _ in range(fcnt):
            fe = anims_data.find(b'\x00', ap)
            fn = anims_data[ap:fe].decode('ascii', errors='ignore').upper()
            ap = fe + 1
            im = extract_frame(fn)
            if im:
                frames.append(im)
        if frames:
            boxes = [f.getbbox() for f in frames if f.getbbox()]
            x1 = min(bx for bx, by, bw, bh in boxes)
            y1 = min(by for bx, by, bw, bh in boxes)
            x2 = max(bw for bx, by, bw, bh in boxes)
            y2 = max(bh for bx, by, bw, bh in boxes)
            aligned = []
            for f in frames:
                cropped = f.crop((x1, y1, x2, y2))
                p_canv = cropped.convert("P", palette=Image.ADAPTIVE, colors=255)
                _, _, _, alpha = cropped.split()
                p_canv.paste(255, mask=alpha.point(lambda a: 255 if a == 0 else 0))
                aligned.append(p_canv)
            out = io.BytesIO()
            first_aligned = aligned.pop(0)
            first_aligned.save(out, format="GIF", save_all=True, append_images=aligned, duration=140, loop=0, transparency=255, disposal=2)
            cap_icons[race_id] = f"data:image/gif;base64,{base64.b64encode(out.getvalue()).decode('utf-8')}"

    print(f"  Загружено иконок столиц из IsoAnim.ff: {len(cap_icons)}")
    return cap_icons

def parse_midgard_wdb(filepath):
    """Извлекает голосовые реплики лидеров (.WAV) из Sounds\Midgard.wdb (блок UID=1)."""
    if not os.path.exists(filepath):
        print(f"  [!] Файл не найден: {filepath}")
        return {}

    with open(filepath, 'rb') as f:
        data = f.read()

    blocks = {}
    pos = 0x1C
    while pos < len(data) - 28:
        if data[pos:pos+4] != b'MQRC':
            break
        uid, size = struct.unpack_from('<II', data, pos + 8)
        blocks[uid] = data[pos+28 : pos+28+size]
        pos += 28 + size

    cat_data = blocks.get(1, b"")
    unit_voices = {}
    candidates = {}

    for m in re.finditer(rb"G\d{3}UU[0-9A-Z]{4}", cat_data):
        idx = m.start()
        if idx >= 4 and idx + 20 <= len(cat_data):
            wav_uid, = struct.unpack_from('<I', cat_data, idx - 4)
            raw_name = cat_data[idx : idx + 20]
            end = raw_name.find(b'\x00')
            full_id = (raw_name[:end] if end != -1 else raw_name).decode('ascii', errors='ignore').upper()

            if len(full_id) >= 10 and wav_uid in blocks and blocks[wav_uid].startswith(b'RIFF'):
                unit_id = full_id[:10]
                candidates.setdefault(unit_id, []).append((full_id, blocks[wav_uid]))

    for unit_id, wav_list in candidates.items():
        wav_list.sort(key=lambda item: (0 if ("ACK1" in item[0] or "SEL" in item[0]) else (1 if "ACK" in item[0] else 2), item[0]))
        wav_bytes = wav_list[0][1]
        unit_voices[unit_id] = f"data:audio/wav;base64,{base64.b64encode(wav_bytes).decode('utf-8')}"

    print(f"  Загружено голосовых реплик лидеров: {len(unit_voices)}")
    return unit_voices

def parse_batunits_ff(filepath):
    """Парсит BatUnits.ff так же, как движок игры: через -ANIMS.OPT -> -INDEX.OPT -> -IMAGES.OPT."""
    if not os.path.exists(filepath):
        return {}, {}, {}

    with open(filepath, 'rb') as f:
        data = f.read()

    blocks = {}
    pos = 0x1C
    while pos <= len(data) - 28:
        if data[pos:pos+4] != b'MQRC':
            break
        uid, size, real_size, is_active = struct.unpack_from('<IIII', data, pos + 8)
        if is_active == 1:
            blocks[uid] = data[pos+28 : pos+28+size]
        pos += 28 + max(size, real_size)

    raw_images = {}
    name_to_uid = {}

    fl_data = blocks.get(2, b"")
    if fl_data:
        count, = struct.unpack_from('<I', fl_data, 0)
        p = 4
        for _ in range(count):
            if p + 260 > len(fl_data):
                break
            raw_name = fl_data[p:p+256]
            end = raw_name.find(b'\x00')
            name = (raw_name[:end] if end != -1 else raw_name).decode('ascii', errors='ignore').upper()
            img_uid, = struct.unpack_from('<I', fl_data, p+256)
            name_to_uid[name] = img_uid
            if name.endswith('.PNG') and img_uid in blocks and blocks[img_uid].startswith(b'\x89PNG'):
                raw_images[img_uid] = blocks[img_uid]
            p += 260

    for b_uid, b_data in blocks.items():
        if b_uid not in raw_images and b_data.startswith(b'\x89PNG'):
            raw_images[b_uid] = b_data

    idx_uid = next((uid for name, uid in name_to_uid.items() if name.endswith("INDEX.OPT")), None)
    img_opt_uid = next((uid for name, uid in name_to_uid.items() if name.endswith("IMAGES.OPT")), None)
    anims_uid = next((uid for name, uid in name_to_uid.items() if name.endswith("ANIMS.OPT")), None)

    idx_data = blocks.get(idx_uid, b"") if idx_uid else b""
    img_opt = blocks.get(img_opt_uid, b"") if img_opt_uid else b""
    anims_data = blocks.get(anims_uid, b"") if anims_uid else b""

    print("  Индексируем боевые анимации через -ANIMS.OPT и -INDEX.OPT...")
    anim_offsets = {}
    frame_meta = {}

    if idx_data:
        cnt, = struct.unpack_from('<I', idx_data, 0)
        p = 4
        for _ in range(cnt):
            if p + 4 > len(idx_data):
                break
            png_uid, = struct.unpack_from('<I', idx_data, p)
            p += 4
            end = idx_data.find(b'\x00', p)
            if end == -1:
                break
            rec_name = idx_data[p:end].decode('ascii', errors='ignore').upper()
            p = end + 1
            if p + 8 > len(idx_data):
                break
            off, ln = struct.unpack_from('<II', idx_data, p)
            p += 8

            if png_uid == 0xFFFFFFFF:
                anim_offsets[rec_name] = off
            elif png_uid in raw_images:
                frame_meta[rec_name] = (png_uid, off)

    # Кэшируем разбор нарезки кадров в -IMAGES.OPT по смещению img_off
    parsed_slices_by_off = {}

    def get_frame_slice(frame_name):
        meta = frame_meta.get(frame_name)
        if not meta:
            return None
        png_uid, img_off = meta
        if img_off not in parsed_slices_by_off:
            slice_ptr = img_off + 1035
            if slice_ptr + 4 > len(img_opt):
                parsed_slices_by_off[img_off] = {}
            else:
                f_cnt, = struct.unpack_from('<I', img_opt, slice_ptr)
                slice_ptr += 4
                sub_map = {}
                for _ in range(f_cnt):
                    fe = img_opt.find(b'\x00', slice_ptr)
                    if fe == -1:
                        break
                    fn = img_opt[slice_ptr:fe].decode('ascii', errors='ignore').upper()
                    slice_ptr = fe + 1
                    if slice_ptr + 12 > len(img_opt):
                        break
                    pcnt, cw, ch = struct.unpack_from('<III', img_opt, slice_ptr)
                    slice_ptr += 12
                    pieces = []
                    for _ in range(pcnt):
                        if slice_ptr + 24 > len(img_opt):
                            break
                        pieces.append(struct.unpack_from('<6I', img_opt, slice_ptr))
                        slice_ptr += 24
                    sub_map[fn] = (cw, ch, pieces)
                parsed_slices_by_off[img_off] = sub_map

        sub = parsed_slices_by_off[img_off]
        if frame_name in sub:
            cw, ch, pieces = sub[frame_name]
            return (png_uid, cw, ch, pieces)
        if sub:
            cw, ch, pieces = next(iter(sub.values()))
            return (png_uid, cw, ch, pieces)
        return None

    atlas_slices = {}
    for anim_name, off in anim_offsets.items():
        if "SHAD" in anim_name or off + 4 > len(anims_data):
            continue
        fcnt, = struct.unpack_from('<I', anims_data, off)
        if fcnt == 0 or fcnt > 200:
            continue
        ap = off + 4
        frames_list = []
        for _ in range(fcnt):
            fe = anims_data.find(b'\x00', ap)
            if fe == -1:
                break
            fn = anims_data[ap:fe].decode('ascii', errors='ignore').upper()
            ap = fe + 1
            sl = get_frame_slice(fn)
            if sl:
                frames_list.append(sl)
        if frames_list:
            atlas_slices[anim_name] = frames_list

    print(f"  Успешно собрано боевых анимаций через -ANIMS.OPT: {len(atlas_slices)}")
    return raw_images, name_to_uid, atlas_slices

def _render_bat_layer(anim_key, raw_images, name_to_uid, atlas_slices, is_effect=False):
    """Собирает кадры одного слоя анимации из BatUnits.ff по реальному png_uid каждого кадра."""
    if anim_key not in atlas_slices:
        return []

    frames = []
    for png_uid, cw, ch, pieces in atlas_slices[anim_key]:
        if png_uid not in raw_images:
            continue
        img_key = f"BAT_{png_uid}_{is_effect}"
        if img_key not in image_cache:
            image_cache[img_key] = remove_magenta(Image.open(io.BytesIO(raw_images[png_uid])), is_effect=is_effect)
        atlas_img = image_cache[img_key]

        canvas = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        for dx, dy, sx, sy, w, h in pieces:
            try:
                piece = atlas_img.crop((sx, sy, sx + w, sy + h))
                canvas.paste(piece, (dx, dy))
            except Exception:
                pass
        frames.append(canvas)
    return frames

def get_battle_gif(anim_name, raw_images, name_to_uid, atlas_slices):
    """Собирает многослойный GIF атаки (тело A1 + слой A2 + спецэффект HEFF) с обрезкой вокруг юнита."""
    cache_key = f"BAT_COMBO_{anim_name}"
    if cache_key in gif_cache:
        return gif_cache[cache_key]

    def load_with_parts(base_key, is_effect=False):
        if base_key not in atlas_slices:
            return []
        res_frames = _render_bat_layer(base_key, raw_images, name_to_uid, atlas_slices, is_effect=is_effect)
        if f"{base_key}_1" in atlas_slices:
            res_frames.extend(_render_bat_layer(f"{base_key}_1", raw_images, name_to_uid, atlas_slices, is_effect=is_effect))
        return res_frames

    # 1. Загружаем основное тело юнита (A1)
    body_frames = load_with_parts(anim_name, is_effect=False)
    if not body_frames:
        return None

    # 2. Загружаем второй слой свечения/оружия (A2), если он есть
    layer2_key = anim_name.replace("A1", "A2") if "A1" in anim_name else None
    layer2_frames = load_with_parts(layer2_key, is_effect=True) if layer2_key else []

   # 3. Если это анимация атаки (HMOV / ATTA / MAGA / TUCH), ищем спецэффект юнита (HEFF / HMAG)
    eff_frames = []
    if any(tag in anim_name for tag in ("HMOV", "ATTA", "MAGA", "TUCH")):
        unit_prefix = anim_name[:10]
        eff_key = next(
            (k for k in atlas_slices if k.startswith(unit_prefix) and k != anim_name and not k.endswith("_1") and ("HEFF" in k or "HMAG" in k) and ("A1" in k or "E1" in k)),
            None
        )
        if eff_key:
            eff_frames = load_with_parts(eff_key, is_effect=True)

    # Склеиваем слои самого юнита (A1 + A2)
    unit_len = max(len(body_frames), len(layer2_frames))
    unit_frames = []
    for i in range(unit_len):
        b_img = body_frames[min(i, len(body_frames) - 1)].copy()
        if i < len(layer2_frames) and layer2_frames[i].size == b_img.size:
            b_img = Image.alpha_composite(b_img, layer2_frames[i])
        unit_frames.append(b_img)

    # Накладываем спецэффект удара/заклинания (HEFF)
    start_eff_at = max(0, len(unit_frames) - len(eff_frames))
    total_len = max(len(unit_frames), start_eff_at + len(eff_frames))
    merged_frames = []

    for i in range(total_len):
        u_img = unit_frames[min(i, len(unit_frames) - 1)].copy()
        eff_idx = i - start_eff_at
        if 0 <= eff_idx < len(eff_frames):
            e_img = eff_frames[eff_idx]
            if e_img.size == u_img.size:
                u_img = Image.alpha_composite(u_img, e_img)
        merged_frames.append(u_img)

    # Вычисляем границы обрезки строго вокруг тела юнита, чтобы высокие молнии не уменьшали бойца
    body_boxes = [f.getbbox() for f in unit_frames if f.getbbox()]
    if not body_boxes:
        return None

    u_min_x = min(map(itemgetter(0), body_boxes))
    u_min_y = min(map(itemgetter(1), body_boxes))
    u_max_x = max(map(itemgetter(2), body_boxes))
    u_max_y = max(map(itemgetter(3), body_boxes))

    min_x = max(0, u_min_x - 70)
    min_y = max(0, u_min_y - 90)
    max_x = min(800, u_max_x + 70)
    max_y = min(600, u_max_y + 15)

    aligned = []
    for f in merged_frames:
        cropped = f.crop((min_x, min_y, max_x, max_y))
        p_canvas = cropped.convert("P", palette=Image.ADAPTIVE, colors=255)
        alpha_band = list(cropped.split()).pop()
        p_canvas.paste(255, mask=alpha_band.point(lambda a: 255 if a == 0 else 0))
        aligned.append(p_canvas)

    out = io.BytesIO()
    first_frame = aligned.pop(0)
    if not aligned:
        first_frame.save(out, format="PNG")
        res = f"data:image/png;base64,{base64.b64encode(out.getvalue()).decode('utf-8')}"
    else:
        first_frame.save(out, format="GIF", save_all=True, append_images=aligned, duration=120, loop=0, transparency=255, disposal=2)
        res = f"data:image/gif;base64,{base64.b64encode(out.getvalue()).decode('utf-8')}"

    gif_cache[cache_key] = res
    return res

def parse_events_ff(filepath):
    if not os.path.exists(filepath):
        return {}
    with open(filepath, 'rb') as f:
        data = f.read()

    uid_to_name = {}
    blocks = {}
    pos = 0x1C
    while pos < len(data) - 28:
        if data[pos:pos+4] != b'MQRC':
            break
        uid, size = struct.unpack_from('<II', data, pos + 8)
        blocks[uid] = data[pos+28 : pos+28+size]
        pos += 28 + size

    fl_data = blocks.get(2, b"")
    if fl_data:
        count, = struct.unpack_from('<I', fl_data, 0)
        p = 4
        for _ in range(count):
            if p + 260 > len(fl_data):
                break
            name = fl_data[p:p+256].split(b'\x00').pop(0).decode('ascii', errors='ignore').upper()
            f_uid, = struct.unpack_from('<I', fl_data, p+256)
            uid_to_name[f_uid] = name
            p += 260

    # Динамически находим ID блоков -INDEX.OPT и -IMAGES.OPT (работает после любых правок архива!)
    idx_uid = next((u for u, n in uid_to_name.items() if n.endswith("INDEX.OPT")), None)
    opt_uid = next((u for u, n in uid_to_name.items() if n.endswith("IMAGES.OPT")), None)

    idx_data = blocks.get(idx_uid, b"") if idx_uid else b""
    images_opt_data = blocks.get(opt_uid, b"") if opt_uid else b""

    images_raw = {u: b for u, b in blocks.items() if u in uid_to_name and b.startswith(b'\x89PNG')}
    idx_records = []
    if idx_data and len(idx_data) >= 8:
        rec_count, first_fid = struct.unpack_from('<II', idx_data, 0)
        p = 8
        for _ in range(rec_count):
            if p >= len(idx_data):
                break
            name_end = idx_data.find(b'\x00', p)
            if name_end == -1:
                break
            name = idx_data[p:name_end].decode('ascii', errors='ignore').upper()
            p = name_end + 1
            if p + 12 <= len(idx_data):
                a, b, c = struct.unpack_from('<III', idx_data, p)
                p += 12
            elif p + 8 <= len(idx_data):
                a, b = struct.unpack_from('<II', idx_data, p)
                c = None
                p += 8
            else:
                break
            idx_records.append({'name': name, 'a': a, 'b': b, 'c': c})

        for i, rec in enumerate(idx_records):
            rec['own_fid'] = first_fid if i == 0 else idx_records[i - 1]['c']

    portraits = {}
    for rec in idx_records:
        png_uid, desc_a, desc_b = rec.get('own_fid'), rec['a'], rec['b']
        if png_uid in images_raw and desc_b > 0 and desc_a + desc_b <= len(images_opt_data):
            try:
                desc_bytes = images_opt_data[desc_a : desc_a + desc_b]
                src_img = remove_magenta(Image.open(io.BytesIO(images_raw[png_uid])))
                name_start = 1039
                name_end = desc_bytes.find(b'\x00', name_start)
                p = (name_end + 1) if (name_end != -1 and name_end - name_start <= 50) else 1050
                num_frames, canvas_w, canvas_h = struct.unpack_from('<III', desc_bytes, p)
                frames_offset = p + 12
                if canvas_w == 0 or canvas_h == 0:
                    canvas_w, canvas_h = struct.unpack_from('<II', desc_bytes, 3)
                out_img = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
                for j in range(num_frames):
                    offset = frames_offset + j * 24
                    if offset + 24 > len(desc_bytes):
                        break
                    dest_x, dest_y, src_x, src_y, w, h = struct.unpack_from('<6I', desc_bytes, offset)
                    try:
                        piece = src_img.crop((src_x, src_y, src_x + w, src_y + h))
                        out_img.paste(piece, (dest_x, dest_y))
                    except Exception:
                        pass
                out_bytes = io.BytesIO()
                out_img.save(out_bytes, format="PNG")
                portraits[rec['name']] = f"data:image/png;base64,{base64.b64encode(out_bytes.getvalue()).decode('utf-8')}"
            except Exception:
                pass

    # Также подхватываем прямые PNG-файлы по имени, если они добавлены без нарезки
    for u, fname in uid_to_name.items():
        if fname.endswith(".PNG") and u in images_raw:
            key = fname[:-4]
            if key not in portraits:
                try:
                    img = remove_magenta(Image.open(io.BytesIO(images_raw[u])))
                    out_b = io.BytesIO()
                    img.save(out_b, format="PNG")
                    portraits[key] = f"data:image/png;base64,{base64.b64encode(out_b.getvalue()).decode('utf-8')}"
                except Exception:
                    pass

    print(f"  Загружено портретов из Events.ff: {len(portraits)}")
    return portraits

def parse_iso_ff(filepath):
    if not os.path.exists(filepath): return {}, {}, {}, {}, {}
    with open(filepath, 'rb') as f: data = f.read()
    try: toc_offset = struct.unpack_from('<I', data, 0x18)[0]
    except: return {}, {}, {}, {}, {}
    blocks = {}
    pos = 0x1C
    while pos < toc_offset:
        if data[pos:pos+4] != b'MQRC': break
        uid = struct.unpack_from('<I', data, pos + 8)[0]
        size = struct.unpack_from('<I', data, pos + 12)[0]
        blocks[uid] = data[pos+28 : pos+28+size]
        pos += 28 + size
        
    raw_images = {}
    fl_data = blocks.get(2, b"")
    if fl_data:
        count = struct.unpack_from('<I', fl_data, 0)[0]
        p = 4
        for _ in range(count):
            if p + 260 > len(fl_data): break
            name = fl_data[p:p+256].split(b'\x00')[0].decode('ascii', errors='ignore').upper()
            img_uid = struct.unpack_from('<I', fl_data, p+256)[0]
            if img_uid in blocks and blocks[img_uid].startswith(b'\x89PNG'):
                raw_images[img_uid] = blocks[img_uid]
            p += 260
            
    name_to_uid = {}
    name_to_anim = {}
    
    cat_entries = [
        (fl_data[p:p+256].split(b'\x00')[0].decode('ascii', errors='ignore').upper(), struct.unpack_from('<I', fl_data, p+256)[0])
        for p in range(4, len(fl_data), 260) if p + 260 <= len(fl_data)
    ]
    idx_uid = next((uid for n, uid in cat_entries if n.endswith("INDEX.OPT")), None)
    anims_uid = next((uid for n, uid in cat_entries if n.endswith("ANIMS.OPT")), None)
    img_opt_uid = next((uid for n, uid in cat_entries if n.endswith("IMAGES.OPT")), None)

    idx_data = blocks.get(idx_uid, b"") if idx_uid else b""
    anim_data = blocks.get(anims_uid, b"") if anims_uid else b""
    img_opt_data = blocks.get(img_opt_uid, b"") if img_opt_uid else b""

    if idx_data:
        idx_count = struct.unpack_from('<I', idx_data, 0)[0]
        p = 4
        for _ in range(idx_count):
            fid = struct.unpack_from('<I', idx_data, p)[0]
            p += 4
            name_end = idx_data.find(b'\x00', p)
            if name_end == -1:
                break
            name = idx_data[p:name_end].decode('ascii', errors='ignore').upper()
            p = name_end + 1
            anim_offset = struct.unpack_from('<I', idx_data, p)[0]
            p += 8
            name_to_uid[name] = fid
            name_to_anim[name] = anim_offset

    return raw_images, name_to_uid, name_to_anim, img_opt_data, anim_data

def build_frame_index(img_map):
    print("  Индексируем IMAGES.OPT...")
    frame_index = {}
    p = 0
    while p < len(img_map):
        p += 1035
        if p + 4 > len(img_map): break
        file_frames = struct.unpack_from('<I', img_map, p)[0]
        p += 4
        for _ in range(file_frames):
            name_end = img_map.find(b'\x00', p)
            if name_end == -1: break
            curr_name = img_map[p:name_end].decode('ascii', errors='ignore').upper()
            p = name_end + 1
            if p + 12 > len(img_map): break
            pieces_count = struct.unpack_from('<I', img_map, p)[0]
            p += 4
            canvas_w = struct.unpack_from('<I', img_map, p)[0]
            p += 4
            canvas_h = struct.unpack_from('<I', img_map, p)[0]
            p += 4
            pieces = []
            for _ in range(pieces_count):
                if p + 24 > len(img_map): break
                pieces.append(struct.unpack_from('<6I', img_map, p))
                p += 24
            frame_index[curr_name] = (canvas_w, canvas_h, pieces)
    return frame_index

def reconstruct_frame(frame_name, raw_images, name_to_uid, frame_index, prefix="ISO"):
    cache_key = f"{prefix}_{frame_name}"
    if cache_key in frame_cache:
        return frame_cache[cache_key].copy()

    uid = name_to_uid.get(frame_name)
    if not uid:
        uid = name_to_uid.get(frame_name + ".PNG")

    if not uid or uid == 0xFFFFFFFF or uid not in raw_images:
        return None

    img_key = f"{prefix}_{uid}"
    if img_key not in image_cache:
        image_cache[img_key] = remove_magenta(Image.open(io.BytesIO(raw_images[uid])))
    bmp_in = image_cache[img_key]

    if frame_name not in frame_index:
        return None
    canvas_w, canvas_h, pieces = frame_index[frame_name]
    bmp_out = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    for (x1, y1, x2, y2, dx, dy) in pieces:
        try:
            piece = bmp_in.crop((x2, y2, x2 + dx, y2 + dy))
            bmp_out.paste(piece, (x1, y1))
        except Exception:
            pass
    frame_cache[cache_key] = bmp_out
    return bmp_out.copy()

def get_animation_gif(anim_name, raw_images, name_to_uid, name_to_anim, frame_index, anim_map, prefix="ISO"):
    cache_key = f"{prefix}_{anim_name}"
    if cache_key in gif_cache:
        return gif_cache[cache_key]
    if anim_name not in name_to_anim:
        return None
    anim_offset = name_to_anim[anim_name]
    frames = []
    if anim_offset < len(anim_map):
        count = struct.unpack_from('<I', anim_map, anim_offset)[0]
        if count > 100:
            return None 
        p = anim_offset + 4
        for _ in range(count):
            end = anim_map.find(b'\x00', p)
            if end == -1:
                break
            frame_name = anim_map[p:end].decode('ascii', errors='ignore').upper()
            p = end + 1
            frame_img = reconstruct_frame(frame_name, raw_images, name_to_uid, frame_index, prefix=prefix)
            if frame_img:
                frames.append(frame_img)
    if not frames:
        return None
    if len(frames) == 1:
        out = io.BytesIO()
        frames[0].save(out, format="PNG")
        res = f"data:image/png;base64,{base64.b64encode(out.getvalue()).decode('utf-8')}"
        gif_cache[cache_key] = res
        return res
    max_w = max(f.width for f in frames)
    max_h = max(f.height for f in frames)
    aligned = []
    for f in frames:
        canvas = Image.new("RGBA", (max_w, max_h), (0, 0, 0, 0))
        canvas.paste(f, ((max_w - f.width) // 2, max_h - f.height))
        p_canvas = canvas.convert("P", palette=Image.ADAPTIVE, colors=255)
        p_canvas.paste(255, mask=canvas.split()[3].point(lambda a: 255 if a == 0 else 0))
        aligned.append(p_canvas)
    out = io.BytesIO()
    aligned[0].save(out, format="GIF", save_all=True, append_images=aligned[1:], duration=150, loop=0, transparency=255, disposal=2)
    res = f"data:image/gif;base64,{base64.b64encode(out.getvalue()).decode('utf-8')}"
    gif_cache[cache_key] = res
    return res

def parse_simple_png_ff(filepath, strip_suffix=""):
    if not os.path.exists(filepath):
        return {}
    with open(filepath, 'rb') as f:
        data = f.read()

    blocks = {}
    pos = 0x1C
    while pos <= len(data) - 28:
        if data[pos:pos+4] != b'MQRC': break
        uid, size, real_size, is_active = struct.unpack_from('<IIII', data, pos + 8)
        if is_active == 1:
            blocks[uid] = data[pos+28 : pos+28+size]
        pos += 28 + max(size, real_size)

    fl_data = blocks.get(2, b"")
    count, = struct.unpack_from('<I', fl_data, 0)
    p = 4
    res = {}
    for _ in range(count):
        if p + 260 > len(fl_data): break
        raw_name = fl_data[p:p+256]
        end = raw_name.find(b'\x00')
        name = (raw_name[:end] if end != -1 else raw_name).decode('ascii', errors='ignore').upper()
        f_uid, = struct.unpack_from('<I', fl_data, p+256)
        p += 260
        if name.endswith('.PNG') and f_uid in blocks and blocks[f_uid].startswith(b'\x89PNG'):
            key = name[:-4]
            if strip_suffix and key.endswith(strip_suffix):
                key = key[:-len(strip_suffix)]
            res[key] = f"data:image/png;base64,{base64.b64encode(blocks[f_uid]).decode('utf-8')}"
    return res

def parse_capital_ff(filepath):
    """Мгновенно индексирует смещения спрайтов и анимаций Capital.ff без рендера картинок."""
    with open(filepath, 'rb') as f:
        data = f.read()

    blocks = {}
    pos = 0x1C
    while pos < len(data) - 28:
        if data[pos:pos+4] != b'MQRC': break
        uid, size = struct.unpack_from('<II', data, pos + 8)
        blocks[uid] = data[pos+28 : pos+28+size]
        pos += 28 + size

    fl_data = blocks.get(2, b"")
    count, = struct.unpack_from('<I', fl_data, 0)
    p = 4
    name_to_uid = {}
    raw_images = {}
    for _ in range(count):
        if p + 260 > len(fl_data): break
        raw_name = fl_data[p:p+256]
        end = raw_name.find(b'\x00')
        name = (raw_name[:end] if end != -1 else raw_name).decode('ascii', errors='ignore').upper()
        f_uid, = struct.unpack_from('<I', fl_data, p+256)
        name_to_uid[name] = f_uid
        if name.endswith('.PNG') and f_uid in blocks and blocks[f_uid].startswith(b'\x89PNG'):
            raw_images[f_uid] = blocks[f_uid]
        p += 260

    idx_data = blocks.get(name_to_uid.get("-INDEX.OPT"), b"")
    img_opt = blocks.get(name_to_uid.get("-IMAGES.OPT"), b"")
    anims_data = blocks.get(name_to_uid.get("-ANIMS.OPT"), b"")

    anim_offsets = {}
    frame_meta = {}
    if idx_data:
        cnt, = struct.unpack_from('<I', idx_data, 0)
        p = 4
        for _ in range(cnt):
            png_uid, = struct.unpack_from('<I', idx_data, p)
            p += 4
            end = idx_data.find(b'\x00', p)
            rec_name = idx_data[p:end].decode('ascii', errors='ignore').upper()
            p = end + 1
            off, ln = struct.unpack_from('<II', idx_data, p)
            p += 8
            if png_uid == 0xFFFFFFFF:
                anim_offsets[rec_name] = off
            elif png_uid in raw_images:
                frame_meta[rec_name] = (png_uid, off)

    decoded_atlases = {}
    rendered_cache = {}

    def is_overlay_sprite(spr_name: str) -> bool:
        up = spr_name.upper()
        return up in ("BG_EMPRAIN", "BG_LEGIONASH", "BG_DWSNOW", "BG_ELVESFALL", "EMP_ANIME2", "DW_ANIME", "HE_ANIME", "UN_ANIME")

    def get_atlas(uid, is_ov=False):
        if uid not in decoded_atlases:
            decoded_atlases[uid] = remove_magenta(Image.open(io.BytesIO(raw_images[uid])))
        return decoded_atlases[uid]

    def extract_single_frame(frame_name, is_ov=False):
        meta = frame_meta.get(frame_name)
        if not meta:
            uid = name_to_uid.get(frame_name + ".PNG")
            if uid and uid in raw_images:
                return get_atlas(uid, is_ov=is_ov)
            return None
        png_uid, img_off = meta
        ptr = img_off + 1035
        if ptr + 4 > len(img_opt): return None
        f_cnt, = struct.unpack_from('<I', img_opt, ptr)
        ptr += 4
        atlas = get_atlas(png_uid, is_ov=is_ov)
        first_canvas = None
        for _ in range(f_cnt):
            fe = img_opt.find(b'\x00', ptr)
            fn = img_opt[ptr:fe].decode('ascii', errors='ignore').upper()
            ptr = fe + 1
            pcnt, cw, ch = struct.unpack_from('<III', img_opt, ptr)
            ptr += 12
            canvas = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
            for _ in range(pcnt):
                dx, dy, sx, sy, w, h = struct.unpack_from('<6I', img_opt, ptr)
                ptr += 24
                canvas.paste(atlas.crop((sx, sy, sx + w, sy + h)), (dx, dy))
            if fn == frame_name:
                return canvas
            if first_canvas is None:
                first_canvas = canvas
        return first_canvas

    def get_frame_bbox_offset(frame_name):
        """Вычисляет ox, oy (верхний левый угол непрозрачных пикселей), учитывая полноэкранные слои 640x600."""
        meta = frame_meta.get(frame_name)
        if not meta:
            return 0, 0
        png_uid, img_off = meta
        ptr = img_off + 1035
        if ptr + 4 > len(img_opt):
            return 0, 0
        f_cnt, = struct.unpack_from('<I', img_opt, ptr)
        ptr += 4
        min_x, min_y = 99999, 99999
        found = False
        for _ in range(f_cnt):
            fe = img_opt.find(b'\x00', ptr)
            fn = img_opt[ptr:fe].decode('ascii', errors='ignore').upper()
            ptr = fe + 1
            pcnt, cw, ch = struct.unpack_from('<III', img_opt, ptr)
            ptr += 12
            if fn == frame_name or not found:
                cur_min_x, cur_min_y = 99999, 99999
                full_canvas_piece = None
                for _ in range(pcnt):
                    dx, dy, sx, sy, w, h = struct.unpack_from('<6I', img_opt, ptr)
                    ptr += 24
                    if w > 0 and h > 0:
                        if pcnt == 1 and dx == 0 and dy == 0 and w >= cw and h >= ch:
                            full_canvas_piece = (sx, sy, sx + w, sy + h)
                        cur_min_x = min(cur_min_x, dx)
                        cur_min_y = min(cur_min_y, dy)
                if full_canvas_piece is not None and png_uid in raw_images:
                    atlas = get_atlas(png_uid)
                    bb = atlas.crop(full_canvas_piece).getbbox()
                    if bb:
                        cur_min_x, cur_min_y = bb[0], bb[1]
                if cur_min_x < 99999:
                    min_x, min_y = cur_min_x, cur_min_y
                    found = True
                if fn == frame_name:
                    break
            else:
                ptr += pcnt * 24
        return (min_x, min_y) if found else (0, 0)

    def render_one_sprite(spr_key):
        if spr_key in rendered_cache:
            return rendered_cache[spr_key]
        ov_flag = is_overlay_sprite(spr_key)

        # 1. Анимация из -ANIMS.OPT (полный холст, ox=0, oy=0)
        if spr_key in anim_offsets:
            off = anim_offsets.get(spr_key, 0)
            if off + 4 <= len(anims_data):
                fcnt, = struct.unpack_from('<I', anims_data, off)
                if 0 < fcnt <= 200:
                    ap = off + 4
                    frames = []
                    for _ in range(fcnt):
                        fe = anims_data.find(b'\x00', ap)
                        if fe == -1:
                            break
                        fn = anims_data[ap:fe].decode('ascii', errors='ignore').upper()
                        ap = fe + 1
                        im = extract_single_frame(fn, is_ov=ov_flag)
                        if im:
                            frames.append(im)
                    if len(frames) == 1:
                        single = next(iter(frames))
                        bbox = single.getbbox()
                        if bbox:
                            single = single.crop(bbox)
                        out = io.BytesIO()
                        single.save(out, format="PNG")
                        res = ("image/png", out.getvalue())
                        rendered_cache[spr_key] = res
                        return res
                    elif len(frames) > 1:
                        boxes = [f.getbbox() for f in frames if f.getbbox()]
                        if boxes:
                            bx1 = min(b[0] for b in boxes)
                            by1 = min(b[1] for b in boxes)
                            bx2 = max(b[2] for b in boxes)
                            by2 = max(b[3] for b in boxes)
                            frames = [f.crop((bx1, by1, bx2, by2)) for f in frames]
                        max_w = max(f.width for f in frames)
                        max_h = max(f.height for f in frames)
                        out = io.BytesIO()
                        aligned = []
                        for f in frames:
                            canv = Image.new("RGBA", (max_w, max_h), (0, 0, 0, 0))
                            canv.paste(f, (0, 0))
                            r_ch, g_ch, b_ch, a_ch = canv.split()
                            p_canv = canv.convert("P", palette=Image.ADAPTIVE, colors=255)
                            p_canv.paste(255, mask=a_ch.point(lambda a: 255 if a == 0 else 0))
                            aligned.append(p_canv)
                        first_gif = aligned.pop(0)
                        first_gif.save(out, format="GIF", save_all=True, append_images=aligned, duration=150, loop=0, transparency=255, disposal=2)
                        res = ("image/gif", out.getvalue())
                        rendered_cache[spr_key] = res
                        return res

        # 2. Одиночный кадр или прямой PNG (обрезаем по bbox, т.к. ox/oy уже посчитаны)
        im = extract_single_frame(spr_key, is_ov=ov_flag)
        if im:
            bbox = im.getbbox()
            if bbox:
                im = im.crop(bbox)
            out = io.BytesIO()
            im.save(out, format="PNG")
            res = ("image/png", out.getvalue())
            rendered_cache[spr_key] = res
            return res
        return None

    sprites_meta = {"_render": render_one_sprite}
    for k, off in anim_offsets.items():
        ox, oy = 0, 0
        if off + 4 <= len(anims_data):
            fcnt, = struct.unpack_from('<I', anims_data, off)
            if 0 < fcnt <= 200:
                ap = off + 4
                xs, ys = [], []
                for _ in range(fcnt):
                    fe = anims_data.find(b'\x00', ap)
                    if fe == -1:
                        break
                    fn = anims_data[ap:fe].decode('ascii', errors='ignore').upper()
                    ap = fe + 1
                    if fn in frame_meta:
                        fx, fy = get_frame_bbox_offset(fn)
                        xs.append(fx)
                        ys.append(fy)
                if xs and ys:
                    ox, oy = min(xs), min(ys)
        sprites_meta[k] = {"ox": ox, "oy": oy, "is_overlay": is_overlay_sprite(k), "src": ""}

    for k in frame_meta:
        if k not in sprites_meta:
            ox, oy = get_frame_bbox_offset(k)
            sprites_meta[k] = {"ox": ox, "oy": oy, "is_overlay": is_overlay_sprite(k), "src": ""}

    for name, uid in name_to_uid.items():
        if name.endswith(".PNG") and uid in raw_images:
            k = name[:-4]
            if k not in sprites_meta:
                try:
                    im_sz = Image.open(io.BytesIO(raw_images[uid]))
                    cw, ch = im_sz.size
                except Exception:
                    cw, ch = 640, 600
                sprites_meta[k] = {"ox": 0, "oy": 0, "cw": cw, "ch": ch, "is_overlay": is_overlay_sprite(k), "src": ""}

    return sprites_meta

CAPITAL_MEDIA_CACHE = {"cap_path": "", "sprites": {}, "bld_path": "", "icons": {}, "face_path": "", "faces": {}}

def _get_cached_capital_sprites():
    if CAPITAL_MEDIA_CACHE["cap_path"] != CAPITAL_FF:
        CAPITAL_MEDIA_CACHE["cap_path"] = CAPITAL_FF
        CAPITAL_MEDIA_CACHE["sprites"] = parse_capital_ff(CAPITAL_FF) if os.path.exists(CAPITAL_FF) else {}
    return CAPITAL_MEDIA_CACHE["sprites"]


def _get_cached_bld_icons():
    if CAPITAL_MEDIA_CACHE["bld_path"] != ICONBLD_FF:
        CAPITAL_MEDIA_CACHE["bld_path"] = ICONBLD_FF
        CAPITAL_MEDIA_CACHE["icons"] = parse_simple_png_ff(ICONBLD_FF) if os.path.exists(ICONBLD_FF) else {}
    return CAPITAL_MEDIA_CACHE["icons"]


def _get_cached_unit_faces():
    if CAPITAL_MEDIA_CACHE["face_path"] != FACES_FF:
        CAPITAL_MEDIA_CACHE["face_path"] = FACES_FF
        CAPITAL_MEDIA_CACHE["faces"] = parse_simple_png_ff(FACES_FF, strip_suffix="FACE") if os.path.exists(FACES_FF) else {}
    return CAPITAL_MEDIA_CACHE["faces"]

def _parse_build_trees_data():
    interf_dir = os.path.join(os.path.dirname(DBF_DIR), "Interf")
    dlg_path = os.path.join(interf_dir, "Interf.dlg")
    ff_path = os.path.join(interf_dir, "Interf.ff")
    if not os.path.isfile(dlg_path) or not os.path.isfile(ff_path):
        return {}

    with open(dlg_path, "r", encoding="cp1251", errors="ignore") as f:
        dlg_txt = f.read()

    race_codes = {"H": "HUMAN", "M": "DWARF", "E": "HERETIC", "U": "UNDEAD", "F": "ELF"}
    branch_keys = ("FIGHTER", "ARCHER", "MAGE", "SUPPORT", "OTHER", "SPECIAL")
    trees = {}
    needed_sprites = set()

    for m_dlg in re.finditer(r"DIALOG\s+(DLG_([HMFUE])_([A-Z0-9_]+)),([^\r\n]+)\r?\nBEGIN([\s\S]*?)\r?\nEND", dlg_txt):
        r_letter = m_dlg.group(2)
        b_raw = m_dlg.group(3).upper()
        b_type = next((bk for bk in branch_keys if b_raw.startswith(bk)), "")
        if not b_type:
            continue
        if b_type == "OTHER":
            b_type = "SUPPORT"

        hdr_parts = [x.strip() for x in m_dlg.group(4).split(",")]
        dlg_w = int(hdr_parts[2]) if len(hdr_parts) > 2 and hdr_parts[2].isdigit() else 419
        dlg_h = int(hdr_parts[3]) if len(hdr_parts) > 3 and hdr_parts[3].isdigit() else 600
        bg_sprite = hdr_parts[4].upper() if len(hdr_parts) > 4 else ""
        if bg_sprite:
            needed_sprites.add(bg_sprite)

        slots, texts = {}, {}
        for ln in m_dlg.group(5).splitlines():
            ln_s = ln.strip()
            m_img = re.match(r"IMAGE\s+IMG_(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", ln_s)
            if m_img:
                num = int(m_img.group(1))
                x1, y1, x2, y2 = map(int, m_img.group(2, 3, 4, 5))
                slots[num] = {"build_id": f"g000bb{num:04d}", "x": x1, "y": y1, "w": x2 - x1, "h": y2 - y1}
                continue
            m_txt = re.match(r"TEXT\s+TXT_(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", ln_s)
            if m_txt:
                num = int(m_txt.group(1))
                tx1, ty1, tx2, ty2 = map(int, m_txt.group(2, 3, 4, 5))
                texts[num] = {"tx": tx1, "ty": ty1, "tw": tx2 - tx1, "th": ty2 - ty1}

        for num, sl in slots.items():
            if num in texts:
                sl.update(texts[num])

        race_key = race_codes[r_letter]
        trees.setdefault(race_key, {})[b_type] = {
            "width": dlg_w, "height": dlg_h, "bg_sprite": bg_sprite, "bg_b64": "",
            "slots": list(slots.values()),
        }

    if needed_sprites:
        ff_raw = open(ff_path, "rb").read()
        p0, bl = 0x1C, {}
        while p0 <= len(ff_raw) - 28 and ff_raw[p0:p0 + 4] == b"MQRC":
            uid, sz, rsz, act = struct.unpack_from("<IIII", ff_raw, p0 + 8)
            if act == 1:
                bl[uid] = ff_raw[p0 + 28:p0 + 28 + sz]
            p0 += 28 + max(sz, rsz)

        fl = bl.get(2, b"")
        name_to_uid, raw_pngs = {}, {}
        if fl:
            cnt, = struct.unpack_from("<I", fl, 0)
            for i in range(cnt):
                rec = fl[4 + i * 260:4 + (i + 1) * 260]
                if len(rec) < 260:
                    break
                sname = rec[:256].split(b"\x00")[0].decode("ascii", errors="ignore").upper()
                f_uid, = struct.unpack_from("<I", rec, 256)
                name_to_uid[sname] = f_uid
                if sname.endswith(".PNG") and f_uid in bl and bl[f_uid].startswith(b"\x89PNG"):
                    raw_pngs[f_uid] = bl[f_uid]

        idx_uid = next((u for n, u in name_to_uid.items() if n.endswith("INDEX.OPT")), None)
        opt_uid = next((u for n, u in name_to_uid.items() if n.endswith("IMAGES.OPT")), None)
        idx_data = bl.get(idx_uid, b"") if idx_uid else b""
        img_opt = bl.get(opt_uid, b"") if opt_uid else b""

        target_meta = {}
        if idx_data:
            icnt, = struct.unpack_from("<I", idx_data, 0)
            ip = 4
            for _ in range(icnt):
                if ip + 4 > len(idx_data):
                    break
                p_uid, = struct.unpack_from("<I", idx_data, ip)
                ip += 4
                end = idx_data.find(b"\x00", ip)
                if end == -1:
                    break
                rname = idx_data[ip:end].decode("ascii", errors="ignore").upper()
                ip = end + 1
                off, _ = struct.unpack_from("<II", idx_data, ip)
                ip += 8
                if rname in needed_sprites and p_uid in raw_pngs:
                    target_meta[rname] = (p_uid, off)

        decoded_atl = {}
        sprite_b64 = {}
        sprite_sizes = {}
        for rname in needed_sprites:
            if rname in target_meta:
                p_uid, off = target_meta[rname]
                ptr = off + 1035
                if ptr + 4 <= len(img_opt):
                    fcnt, = struct.unpack_from("<I", img_opt, ptr)
                    ptr += 4
                    if p_uid not in decoded_atl:
                        decoded_atl[p_uid] = remove_magenta(Image.open(io.BytesIO(raw_pngs[p_uid])))
                    atl = decoded_atl[p_uid]
                    for _ in range(fcnt):
                        fe = img_opt.find(b"\x00", ptr)
                        fn = img_opt[ptr:fe].decode("ascii", errors="ignore").upper()
                        ptr = fe + 1
                        pcnt, cw, ch = struct.unpack_from("<III", img_opt, ptr)
                        ptr += 12
                        if fn == rname:
                            canv = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
                            for _ in range(pcnt):
                                dx, dy, sx, sy, w, h = struct.unpack_from("<6I", img_opt, ptr)
                                ptr += 24
                                canv.paste(atl.crop((sx, sy, sx + w, sy + h)), (dx, dy))
                            out_b = io.BytesIO()
                            canv.save(out_b, format="PNG")
                            sprite_b64[rname] = "data:image/png;base64," + base64.b64encode(out_b.getvalue()).decode("ascii")
                            sprite_sizes[rname] = (cw, ch)
                            break
                        ptr += pcnt * 24
            elif f"{rname}.PNG" in name_to_uid and name_to_uid[f"{rname}.PNG"] in raw_pngs:
                im_bg = remove_magenta(Image.open(io.BytesIO(raw_pngs[name_to_uid[f"{rname}.PNG"]])))
                out_b = io.BytesIO()
                im_bg.save(out_b, format="PNG")
                sprite_b64[rname] = "data:image/png;base64," + base64.b64encode(out_b.getvalue()).decode("ascii")
                sprite_sizes[rname] = im_bg.size

        for r_dict in trees.values():
            for br in r_dict.values():
                br["bg_b64"] = sprite_b64.get(br["bg_sprite"], "")
                if br["bg_sprite"] in sprite_sizes:
                    br["width"], br["height"] = sprite_sizes[br["bg_sprite"]]

    return trees


def parse_capitals_data(lazy_media=False):
    tglobal = load_dbf_data(TGLOBAL_DBF)
    gbuild = load_dbf_data(GBUILD_DBF)
    gunits = load_dbf_data(GUNITS_DBF)

    txt_map = {str(r.get('TXT_ID', '')).strip().upper(): str(r.get('TEXT', '')).strip() for r in tglobal}
    bld_icons = _get_cached_bld_icons()
    unit_faces = _get_cached_unit_faces()

    units_info = {}
    soldiers_by_race = {}
    leaders_pool = []
    bld_to_evos = {}
    for u in gunits:
        uid = str(u.get('UNIT_ID', '')).strip().upper()
        if not uid:
            continue
        uname = txt_map.get(str(u.get('NAME_TXT', '')).strip().upper(), uid)
        base_u = str(u.get('BASE_UNIT', '')).strip().upper()
        face = unit_faces.get(uid) or unit_faces.get(base_u) or ""
        unit_cat = int(u.get('UNIT_CAT') if u.get('UNIT_CAT') is not None else -1)
        leader_cat = u.get('LEADER_CAT')
        has_leader_cat = (leader_cat is not None and str(leader_cat).strip() not in ("", "0", "None"))
        is_soldier = (unit_cat in (0, 8) and not has_leader_cat)
        is_small = bool(u.get('SIZE_SMALL') in (True, 'T', 1))
        race_id = str(u.get('RACE_ID', '')).strip().upper()
        level = u.get('LEVEL') or 1
        units_info[uid] = {"uid": uid, "name": uname, "face": face, "is_soldier": is_soldier, "is_small": is_small, "level": level, "unit_cat": unit_cat}
        if is_soldier and face:
            soldiers_by_race.setdefault(race_id, []).append({
                "uid": uid,
                "name": uname,
                "face": face,
                "level": level,
                "race": race_id,
                "is_small": is_small,
                "unit_cat": unit_cat
            })
        is_water_only = bool(u.get('WATER_ONLY') in (True, 'T', 't', 1))
        if unit_cat == 2 and face and not is_water_only:
            leaders_pool.append({
                "uid": uid,
                "name": uname,
                "face": face,
                "level": level,
                "race": race_id,
            })

    for u in gunits:
        uid = str(u.get('UNIT_ID', '')).strip().upper()
        prev_id = str(u.get('PREV_ID', '')).strip().upper()
        upg_b = str(u.get('UPGRADE_B', '')).strip().upper()
        enr_b = str(u.get('ENROLL_B', '')).strip().upper()

        if upg_b and upg_b != "G000000000":
            # Игнорируем технические дублёры нейтралов без PREV_ID (например G000UU8115), если уже есть основная ветка
            if prev_id == "G000000000" and upg_b in bld_to_evos:
                continue
            prev_u = units_info.get(prev_id, {})
            curr_u = units_info.get(uid, {})
            bld_to_evos.setdefault(upg_b, []).append({
                "type": "upgrade",
                "prev_uid": prev_id if prev_id != "G000000000" else "",
                "to_uid": uid,
                "from_name": prev_u.get("name", ""),
                "from_face": prev_u.get("face", ""),
                "from_level": prev_u.get("level", 1),
                "to_name": curr_u.get("name", ""),
                "to_face": curr_u.get("face", ""),
                "to_level": curr_u.get("level", 1),
                "is_small": curr_u.get("is_small", True),
            })
        if enr_b and enr_b != "G000000000":
            curr_u = units_info.get(uid, {})
            bld_to_evos.setdefault(enr_b, []).append({
                "type": "enroll",
                "prev_uid": "",
                "to_uid": uid,
                "from_name": "",
                "from_face": "",
                "from_level": 1,
                "to_name": curr_u.get("name", ""),
                "to_face": curr_u.get("face", ""),
                "to_level": curr_u.get("level", 1),
                "is_small": curr_u.get("is_small", True),
            })

    build_meta = {}
    for b in gbuild:
        bid = str(b.get('BUILD_ID', '')).strip().upper()
        nref = str(b.get('NAME_TXT', '')).strip().upper()
        dref = str(b.get('DESC_TXT', '')).strip().upper()
        req = str(b.get('REQUIRED', '')).strip().upper()
        cost_raw = str(b.get('COST', '')).strip()
        gold = 0
        for part in cost_raw.split(':'):
            if part.startswith('g') and part[1:].isdigit():
                gold = int(part[1:])
        build_meta[bid] = {
            "bid": bid,
            "title": txt_map.get(nref, bid),
            "desc": txt_map.get(dref, ""),
            "req": req if req != "G000000000" else "",
            "level": b.get('LEVEL') or 1,
            "cat": b.get('CATEGORY'),
            "branch": b.get('BRANCH'),
            "gold": gold,
            "icon": (f"/api/bld_icon/{bid}" if (lazy_media and bid in bld_icons) else bld_icons.get(bid, "")),
            "evo": (bld_to_evos[bid][0] if bid in bld_to_evos else None),
            "evos": bld_to_evos.get(bid, []),
            "conflicts": []
        }

    sprites = _get_cached_capital_sprites()
    capitals = {}
    if not os.path.exists(CAPITAL_DAT):
        return capitals
    curr_race = None
    for line in open(CAPITAL_DAT, 'r', encoding='cp1251', errors='ignore'):
        line = line.strip()
        if line.startswith('[') and line.endswith(']'):
            curr_race = line[1:-1].upper()
            capitals[curr_race] = {"layers": [], "buildings": []}
        elif curr_race and line.startswith('LAYER_'):
            left, right = line.split('=', 1)
            z_idx = int(left.split('_')[1])
            parts = right.split(',')
            bid = parts[0].strip().upper()
            spr_name = parts[1].strip().upper()
            if curr_race == "HUMAN" and spr_name == "BG_UNDEAD":
                spr_name = "BG_EMPIRE"
            x = int(parts[3]) if len(parts) > 3 and parts[3].strip() else 0
            y = int(parts[4]) if len(parts) > 4 and parts[4].strip() else 0
            if spr_name in sprites and not spr_name.endswith("_PLAN"):
                sp_info = sprites[spr_name]
                meta = build_meta.get(bid, {})
                pos_x = x + sp_info["ox"]
                pos_y = y + sp_info["oy"]
                cw, ch = sp_info.get("cw", 640), sp_info.get("ch", 600)
                if bid and pos_x == 0 and pos_y == 0 and (cw < 600 or ch < 550) and len(parts) > 10:
                    try:
                        hx, hy = int(parts[9].strip()), int(parts[10].strip())
                        if hx >= 0 and hy >= 0:
                            pos_x, pos_y = hx, hy
                    except ValueError:
                        pass
                capitals[curr_race]["layers"].append({
                    "z": z_idx,
                    "bid": bid,
                    "title": meta.get("title", spr_name),
                    "sprite": spr_name,
                    "x": pos_x,
                    "y": pos_y,
                    "is_overlay": (not bid) and bool(sp_info.get("is_overlay")),
                    "src": (f"/api/capital_sprite/{spr_name}" if lazy_media else sp_info["src"])
                })
                if bid and meta and not any(x["bid"] == bid for x in capitals[curr_race]["buildings"]):
                    capitals[curr_race]["buildings"].append(meta)

    # Подтягиваем все здания расы из Gbuild.dbf, даже если у модового здания нет отдельного спрайта в capital.dat
    race_prefix_to_cap = {
        "G000RR0000": "HUMAN",
        "G000RR0001": "DWARF",
        "G000RR0002": "HERETIC",
        "G000RR0003": "UNDEAD",
        "G000RR0005": "ELF",
    }
    # Определяем префиксы зданий (G000BB / G001BB и т.д.) по уже найденным зданиям каждой расы
    cap_building_prefixes = {}
    for ckey, cdata in capitals.items():
        prefs = set()
        for existing_b in cdata["buildings"]:
            ebid = existing_b["bid"]
            if len(ebid) >= 6:
                prefs.add(ebid[:6])
        cap_building_prefixes[ckey] = prefs

    for bid, meta in build_meta.items():
        if not bid or bid == "G000000000":
            continue
        # Определяем, к какой столице относится здание: по цепочке REQUIRED или по префиксу
        target_cap = None
        for ckey, cdata in capitals.items():
            if any(x["bid"] == bid for x in cdata["buildings"]):
                target_cap = ckey
                break
        if not target_cap:
            # Ищем по родительскому зданию REQUIRED
            visited_req = set()
            cur_req = meta.get("req")
            while cur_req and cur_req not in visited_req:
                visited_req.add(cur_req)
                for ckey, cdata in capitals.items():
                    if any(x["bid"] == cur_req for x in cdata["buildings"]):
                        target_cap = ckey
                        break
                if target_cap:
                    break
                cur_req = build_meta.get(cur_req, {}).get("req")
        if not target_cap and len(bid) >= 6:
            # Ищем по юнитам, которых нанимает/улучшает это здание
            evos = meta.get("evos") or []
            for ev in evos:
                to_u = units_info.get(ev.get("to_uid", ""))
                if to_u:
                    # Ищем расу юнита из gunits
                    u_row = next((u for u in gunits if str(u.get("UNIT_ID", "")).strip().upper() == to_u["uid"]), None)
                    if u_row:
                        r_id = str(u_row.get("RACE_ID", "")).strip().upper()
                        if r_id in race_prefix_to_cap:
                            target_cap = race_prefix_to_cap[r_id]
                            break

        if target_cap and not any(x["bid"] == bid for x in capitals[target_cap]["buildings"]):
            capitals[target_cap]["buildings"].append(meta)

    for r in capitals:
        blds = capitals[r]["buildings"]
        for i in range(len(blds)):
            for j in range(i + 1, len(blds)):
                b1, b2 = blds[i], blds[j]
                e1, e2 = b1.get("evo"), b2.get("evo")
                if e1 and e2 and e1.get("prev_uid") and e1["prev_uid"] == e2.get("prev_uid"):
                    b1["conflicts"].append(b2["bid"])
                    b2["conflicts"].append(b1["bid"])

        capitals[r]["layers"].sort(key=lambda item: item["z"])
        blds.sort(key=lambda item: (item["level"], item["bid"]))

    grace_path = os.path.join(DBF_DIR, "GRace.dbf")
    grace_rows = load_dbf_data(grace_path) if os.path.exists(grace_path) else []
    race_to_cap_key = {
        "G000RR0000": "HUMAN",
        "G000RR0001": "DWARF",
        "G000RR0002": "HERETIC",
        "G000RR0003": "UNDEAD",
        "G000RR0005": "ELF",
    }
    for gr in grace_rows:
        rid = str(gr.get("RACE_ID", "")).strip().upper()
        ckey = race_to_cap_key.get(rid)
        if not ckey or ckey not in capitals:
            continue
        race_leaders = []
        for idx_l in range(1, 5):
            col = f"LEADER_{idx_l}"
            l_uid = str(gr.get(col, "")).strip().upper()
            u_inf = units_info.get(l_uid, {})
            race_leaders.append({
                "slot": idx_l,
                "field": col,
                "race_id": rid,
                "uid": l_uid,
                "name": u_inf.get("name", l_uid or "Пусто"),
                "face": u_inf.get("face", ""),
                "level": u_inf.get("level", 1),
            })
        capitals[ckey]["leaders"] = race_leaders
        g_uid = str(gr.get("GUARDIAN", "")).strip().upper()
        g_inf = units_info.get(g_uid, {})
        capitals[ckey]["guardian"] = {
            "field": "GUARDIAN",
            "race_id": rid,
            "uid": g_uid,
            "name": g_inf.get("name", g_uid or "Пусто"),
            "face": g_inf.get("face", ""),
            "level": g_inf.get("level", 1),
        }

    for s_list in soldiers_by_race.values():
        s_list.sort(key=lambda x: (x["level"], x["name"]))
    leaders_pool.sort(key=lambda x: x["name"])
    import build_tree_editor as bte
    capitals["_soldiers"] = soldiers_by_race
    capitals["_leaders"] = leaders_pool
    capitals["_build_trees"] = _parse_build_trees_data()
    capitals["_build_tree_assets"] = bte.get_build_tree_assets()
    capitals["_all_bld_icons"] = sorted(_get_cached_bld_icons().keys())

    return capitals

from functools import lru_cache


class OnTheFlyResourceManager:
    """Мгновенно индексирует .ff и .wdb при старте и рендерит медиа-байты по запросу."""

    def __init__(self):
        self.portraits_map = {}      # uid -> ('slice', png_uid, desc_bytes) | ('raw', png_bytes)
        self.events_raw = {}         # png_uid -> bytes
        self.bat_raw = {}            # png_uid -> bytes
        self.bat_slices = {}         # anim_name -> list[(png_uid, cw, ch, pieces)]
        self.voices_raw = {}         # uid -> wav_bytes
        self.cap_icons_raw = {}      # race_id -> gif_bytes

    def build_indexes(self):
        print("Индексируем архивы ресурсов (on-the-fly)...")
        self._index_events(EVENTS_FF)
        self._index_batunits(BATUNITS_FF)
        self._index_voices(MIDGARD_WDB)
        cap_b64 = parse_capital_icons_ff(ISOANIM_FF)
        for race_id, data_uri in cap_b64.items():
            if "," in data_uri:
                self.cap_icons_raw[race_id] = base64.b64decode(data_uri.split(",", 1)[1])

    def _read_mqrc_blocks(self, filepath):
        if not os.path.exists(filepath):
            return {}
        with open(filepath, "rb") as f:
            data = f.read()
        blocks = {}
        pos = 0x1C
        while pos <= len(data) - 28:
            if data[pos:pos + 4] != b"MQRC":
                break
            uid, size, real_size, is_active = struct.unpack_from("<IIII", data, pos + 8)
            if is_active == 1:
                blocks[uid] = data[pos + 28:pos + 28 + size]
            pos += 28 + max(size, real_size)
        return blocks

    def _index_events(self, filepath):
        blocks = self._read_mqrc_blocks(filepath)
        if not blocks:
            return
        uid_to_name = {}
        fl_data = blocks.get(2, b"")
        if fl_data:
            count, = struct.unpack_from("<I", fl_data, 0)
            p = 4
            for _ in range(count):
                if p + 260 > len(fl_data):
                    break
                name = fl_data[p:p + 256].split(b"\x00")[0].decode("ascii", errors="ignore").upper()
                f_uid, = struct.unpack_from("<I", fl_data, p + 256)
                uid_to_name[f_uid] = name
                p += 260

        idx_uid = next((u for u, n in uid_to_name.items() if n.endswith("INDEX.OPT")), None)
        opt_uid = next((u for u, n in uid_to_name.items() if n.endswith("IMAGES.OPT")), None)
        idx_data = blocks.get(idx_uid, b"") if idx_uid else b""
        opt_data = blocks.get(opt_uid, b"") if opt_uid else b""
        self.events_raw = {u: b for u, b in blocks.items() if u in uid_to_name and b.startswith(b"\x89PNG")}

        idx_records = []
        if idx_data and len(idx_data) >= 8:
            rec_count, first_fid = struct.unpack_from("<II", idx_data, 0)
            p = 8
            for _ in range(rec_count):
                if p >= len(idx_data):
                    break
                name_end = idx_data.find(b"\x00", p)
                if name_end == -1:
                    break
                name = idx_data[p:name_end].decode("ascii", errors="ignore").upper()
                p = name_end + 1
                if p + 12 <= len(idx_data):
                    a, b, c = struct.unpack_from("<III", idx_data, p)
                    p += 12
                elif p + 8 <= len(idx_data):
                    a, b = struct.unpack_from("<II", idx_data, p)
                    c = None
                    p += 8
                else:
                    break
                idx_records.append({"name": name, "a": a, "b": b, "c": c})

            for i, rec in enumerate(idx_records):
                rec["own_fid"] = first_fid if i == 0 else idx_records[i - 1]["c"]

        for rec in idx_records:
            png_uid, desc_a, desc_b = rec.get("own_fid"), rec["a"], rec["b"]
            if png_uid in self.events_raw and desc_b > 0 and desc_a + desc_b <= len(opt_data):
                self.portraits_map[rec["name"]] = ("slice", png_uid, opt_data[desc_a:desc_a + desc_b])

        for u, fname in uid_to_name.items():
            if fname.endswith(".PNG") and u in self.events_raw:
                key = fname[:-4]
                if key not in self.portraits_map:
                    self.portraits_map[key] = ("raw", self.events_raw[u])

    def _index_batunits(self, filepath):
        self.bat_raw, _, self.bat_slices = parse_batunits_ff(filepath)

    def _index_voices(self, filepath):
        blocks = self._read_mqrc_blocks(filepath)
        cat_data = blocks.get(1, b"")
        candidates = {}
        for m in re.finditer(rb"G\d{3}UU[0-9A-Z]{4}", cat_data):
            idx = m.start()
            if idx >= 4 and idx + 20 <= len(cat_data):
                wav_uid, = struct.unpack_from("<I", cat_data, idx - 4)
                raw_name = cat_data[idx:idx + 20]
                end = raw_name.find(b"\x00")
                full_id = (raw_name[:end] if end != -1 else raw_name).decode("ascii", errors="ignore").upper()
                if len(full_id) >= 10 and wav_uid in blocks and blocks[wav_uid].startswith(b"RIFF"):
                    candidates.setdefault(full_id[:10], []).append((full_id, blocks[wav_uid]))
        for unit_id, wav_list in candidates.items():
            wav_list.sort(key=lambda it: (0 if ("ACK1" in it[0] or "SEL" in it[0]) else (1 if "ACK" in it[0] else 2), it[0]))
            self.voices_raw[unit_id] = wav_list[0][1]

    @lru_cache(maxsize=512)
    def get_portrait_png(self, uid):
        entry = self.portraits_map.get(uid)
        if not entry:
            return None
        try:
            if entry[0] == "raw":
                img = remove_magenta(Image.open(io.BytesIO(entry[1])))
            else:
                _, png_uid, desc_bytes = entry
                src_key = f"EVT_RAW_{png_uid}"
                if src_key not in image_cache:
                    image_cache[src_key] = remove_magenta(Image.open(io.BytesIO(self.events_raw[png_uid])))
                src_img = image_cache[src_key]
                name_start = 1039
                name_end = desc_bytes.find(b"\x00", name_start)
                p = (name_end + 1) if (name_end != -1 and name_end - name_start <= 50) else 1050
                num_frames, canvas_w, canvas_h = struct.unpack_from("<III", desc_bytes, p)
                frames_offset = p + 12
                if canvas_w == 0 or canvas_h == 0:
                    canvas_w, canvas_h = struct.unpack_from("<II", desc_bytes, 3)
                img = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
                for j in range(num_frames):
                    offset = frames_offset + j * 24
                    if offset + 24 > len(desc_bytes):
                        break
                    dx, dy, sx, sy, w, h = struct.unpack_from("<6I", desc_bytes, offset)
                    img.paste(src_img.crop((sx, sy, sx + w, sy + h)), (dx, dy))
            out = io.BytesIO()
            img.save(out, format="PNG")
            return out.getvalue()
        except Exception:
            return None

    def find_best_battle_key(self, target_uid):
        if not target_uid or target_uid == "G000000000":
            return None
        prefixes = [target_uid]
        cands = []
        for pref in prefixes:
            for k in self.bat_slices.keys():
                if not k.startswith(pref):
                    continue
                suffix = k[len(pref):]
                if suffix.endswith("_1") or any(b in suffix for b in ("SHAD", "EFF", "PROJ", "S1", "S2", "S0", "E1", "E2", "E0", "A2", "B2", "ART")):
                    continue
                cands.append((pref, k))

        def prio(item):
            pref, name = item
            pr = prefixes.index(pref) * 100
            sfx = name[len(pref):]
            sb = 0 if (sfx.endswith("A00") or sfx.endswith("A01")) else 50
            if any(t in sfx for t in ("MOVA1", "ATTA1", "CASTA1", "MOVB1", "ATTB1", "CASTB1")):
                return pr + 1 + sb
            if "HITA1" in sfx or "HITB1" in sfx:
                return pr + 2 + sb
            if "STILA1" in sfx or "IDLEA1" in sfx or "STILB1" in sfx:
                return pr + 3 + sb
            return pr + 10 + sb

        cands.sort(key=prio)
        return cands[0][1] if cands else None

    @lru_cache(maxsize=256)
    def get_battle_media(self, anim_key):
        if not anim_key:
            return None
        data_uri = get_battle_gif(anim_key, self.bat_raw, {}, self.bat_slices)
        if not data_uri or "," not in data_uri:
            return None
        header, b64_part = data_uri.split(",", 1)
        mime = "image/gif" if "gif" in header else "image/png"
        return mime, base64.b64decode(b64_part)