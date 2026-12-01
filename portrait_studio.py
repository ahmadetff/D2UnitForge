import io
import os
import base64
import struct
from pathlib import Path
import dbf
from PIL import Image
import clone_unit_everywhere as cw
import config as root_cfg
from parsers import clean_id, load_dbf_data

def _resolve_frames_dir() -> Path:
    candidates = [
        Path(__file__).resolve().parent / "portrait_frames",
        Path(root_cfg.BASE_DIR) / "portrait_frames",
        Path.cwd() / "portrait_frames",
    ]
    for p in candidates:
        if p.is_dir():
            return p
    return candidates[0]


FRAMES_DIR = _resolve_frames_dir()

RACE_ID_TO_FRAME = {
    "G000RR0000": "empire.png",
    "G000RR0001": "dwarves.png",
    "G000RR0002": "legions.png",
    "G000RR0003": "undead.png",
    "G000RR0005": "elves.png",
    "G000RR0004": "neutral.png",
}

FRAME_PRESETS = [
    ("empire.png", "Защитники Империи", "G000UU9000"),
    ("dwarves.png", "Горные Кланы", "G000UU9000"),
    ("legions.png", "Легионы Проклятых", "G000UU9000"),
    ("undead.png", "Орды Нежити", "G000UU9000"),
    ("elves.png", "Эльфийский Союз", "G000UU9000"),
    ("neutral.png", "Нейтралы", "G000UU9000"),
]


def get_frames_list():
    items = []
    for fname, title, default_grid in FRAME_PRESETS:
        fp = FRAMES_DIR / fname
        if fp.exists():
            with Image.open(fp) as fim:
                fim_rgba = fim.convert("RGBA")
                bbox = fim_rgba.getbbox()
                if bbox:
                    fim_rgba = fim_rgba.crop(bbox)
                fw, fh = fim_rgba.size
                target_h = 420
                target_w = max(240, int(round(fw * (target_h / max(1, fh)))))
                buf = io.BytesIO()
                fim_rgba.save(buf, format="PNG")
                b64 = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
            items.append({
                "id": fname,
                "title": title,
                "grid_uid": default_grid,
                "w": target_w,
                "h": target_h,
                "src": b64,
            })
    return {"ok": True, "frames": items, "race_map": RACE_ID_TO_FRAME}


def check_unit_base_dependency(unit_uid: str):
    """Проверяет, не ссылается ли юнит на чужой BASE_UNIT в Gunits.dbf."""
    u_up = unit_uid.strip().upper()
    gunits = load_dbf_data(root_cfg.GUNITS_DBF)
    row = next((r for r in gunits if clean_id(r.get("UNIT_ID")).upper() == u_up), None)
    if not row:
        return {"has_base": False, "base_uid": ""}
    base_u = clean_id(row.get("BASE_UNIT")).upper()
    if base_u and base_u != "G000000000" and base_u != u_up:
        return {"has_base": True, "base_uid": base_u}
    return {"has_base": False, "base_uid": ""}

def _quantize_8bit(rgba_canvas: Image.Image) -> tuple[bytes, list[int]]:
    w, h = rgba_canvas.size
    px_rgba = list(rgba_canvas.getdata())

    opaque_rgb = []
    is_transparent = []
    for r, g, b, a in px_rgba:
        if a < 128 or (r > 245 and g < 15 and b > 245):
            is_transparent.append(True)
            opaque_rgb.append((0, 0, 0))
        else:
            is_transparent.append(False)
            if r == 255 and g == 0 and b == 255:
                r = 254
            opaque_rgb.append((r, g, b))

    tmp_rgb = Image.new("RGB", (w, h))
    tmp_rgb.putdata(opaque_rgb)

    q255 = tmp_rgb.quantize(colors=255, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
    old_pal = list(q255.getpalette() or ())
    if len(old_pal) < 765:
        old_pal.extend([0] * (765 - len(old_pal)))
    new_pal = [255, 0, 255] + old_pal[:765]

    q_idxs = list(q255.getdata())
    final_idxs = [
        0 if is_tr else min(255, q_i + 1)
        for is_tr, q_i in zip(is_transparent, q_idxs)
    ]
    out_p = Image.new("P", (w, h))
    out_p.putpalette(new_pal)
    out_p.putdata(final_idxs)

    buf = io.BytesIO()
    out_p.save(buf, format="PNG")
    return buf.getvalue(), new_pal


def _pack_events(ev_ff: Path, u_up: str, ev_img: Image.Image, grid_uid: str) -> bool:
    """Записывает цельный 1-кадровый портрет в Events.ff без нарезки на куски (как D2ResExplorer)."""
    h = cw.GraphicsFfHandler(ev_ff)
    idx_fid = h._find_system_file("INDEX.OPT")
    opt_fid = h._find_system_file("IMAGES.OPT")
    if not idx_fid or not opt_fid:
        return False

    # 1. Холст 350x450, но саму рамку вписываем во внутреннюю область ~282x362 (как в ванильных портретах)
    canvas_w, canvas_h = 350, 450
    inner_w, inner_h = 282, 362
    src_w, src_h = ev_img.size
    scale = min(inner_w / max(1, src_w), inner_h / max(1, src_h))
    new_w = max(1, int(round(src_w * scale)))
    new_h = max(1, int(round(src_h * scale)))
    fitted = ev_img.resize((new_w, new_h), Image.Resampling.LANCZOS).convert("RGBA")

    paste_x = (canvas_w - new_w) // 2 - 4
    paste_y = (canvas_h - new_h) // 2 - 6
    full_canvas = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    full_canvas.paste(fitted, (max(0, paste_x), max(0, paste_y)))
    png_bytes, new_pal = _quantize_8bit(full_canvas)

    # 2. Создаём или обновляем блок <UNIT_ID>.PNG в Events.ff
    png_name = f"{u_up}.PNG"
    if png_name in h.files:
        target_png_fid = h.files[png_name]
    else:
        target_png_fid = max(h.all_records.keys()) + 1

    new_png_rec = {
        "unk1": 0, "id": target_png_fid, "size": len(png_bytes), "real_size": len(png_bytes),
        "is_not_deleted": 1, "magic": 0, "raw_block": bytearray(png_bytes),
    }
    if target_png_fid in h.active_records:
        h.record_list.remove(h.active_records[target_png_fid])
    h.record_list.append(new_png_rec)
    h.active_records[target_png_fid] = new_png_rec
    h.all_records[target_png_fid] = new_png_rec
    h.files[png_name] = target_png_fid

    # 3. Собираем чистый 1-кадровый дескриптор для -IMAGES.OPT (без кусков!)
    opt_rec = h.active_records[opt_fid]
    opt_buf = bytearray(opt_rec["raw_block"][:opt_rec["size"]])

    # Берём реальные 1039 байт заголовка из существующего дескриптора в -IMAGES.OPT
    donor_pos = opt_buf.find(b"G000UU0001\x00")
    if donor_pos < 1039:
        donor_pos = opt_buf.find(b"G000UU")
    if donor_pos >= 1039:
        tpl_desc = bytearray(opt_buf[donor_pos - 1039 : donor_pos])
    else:
        tpl_desc = bytearray(1039)
        tpl_desc[0:3] = b"\x01\x00\x00"

    struct.pack_into("<II", tpl_desc, 3, canvas_w, canvas_h)
    pal_off = 11
    it_pal = iter(new_pal)
    for idx_c in range(256):
        r_c, g_c, b_c = next(it_pal), next(it_pal), next(it_pal)
        tpl_desc[pal_off + idx_c * 4 : pal_off + idx_c * 4 + 4] = bytes([r_c, g_c, b_c, 0x00])

    desc_bytes = bytearray(tpl_desc)
    desc_bytes += u_up.encode("ascii") + b"\x00"
    desc_bytes += struct.pack("<III", 1, canvas_w, canvas_h)
    desc_bytes += struct.pack("<6I", 0, 0, 0, 0, canvas_w, canvas_h)
    desc_len = len(desc_bytes)

    new_a = len(opt_buf)
    opt_buf.extend(desc_bytes)
    opt_rec["raw_block"] = opt_buf
    opt_rec["size"] = len(opt_buf)
    opt_rec["real_size"] = len(opt_buf)

    # 4. Обновляем или вставляем запись в -INDEX.OPT (GraphicsFfHandler.save отсортирует его сам)
    idx_rec = h.active_records[idx_fid]
    idx_data = bytes(idx_rec["raw_block"][:idx_rec["size"]])
    count, first_fid = struct.unpack_from("<II", idx_data, 0)
    records = []
    p = 8
    for _ in range(count):
        if p >= len(idx_data):
            break
        ne = idx_data.find(b"\x00", p)
        if ne == -1:
            break
        rn = idx_data[p:ne]
        p = ne + 1
        if p + 12 <= len(idx_data):
            a, b, c = struct.unpack_from("<III", idx_data, p)
            p += 12
        else:
            a, b = struct.unpack_from("<II", idx_data, p)
            c = None
            p += 8
        records.append({"name": rn.decode("ascii", errors="ignore").upper(), "raw_name": rn, "a": a, "b": b, "c": c})

    for i, r in enumerate(records):
        r["own_fid"] = first_fid if i == 0 else records[i - 1]["c"]

    existing = next((r for r in records if r["name"] == u_up), None)
    if existing:
        existing["own_fid"] = target_png_fid
        existing["a"] = new_a
        existing["b"] = desc_len
    else:
        records.append({
            "name": u_up,
            "raw_name": u_up.encode("ascii"),
            "a": new_a,
            "b": desc_len,
            "c": None,
            "own_fid": target_png_fid,
        })

    records.sort(key=lambda x: x["raw_name"])
    new_idx = bytearray(struct.pack("<II", len(records), records[0]["own_fid"]))
    for i, r in enumerate(records):
        new_idx += r["raw_name"] + b"\x00"
        if i < len(records) - 1:
            new_idx += struct.pack("<III", r["a"], r["b"], records[i + 1]["own_fid"])
        else:
            new_idx += struct.pack("<II", r["a"], r["b"])

    idx_rec["raw_block"] = new_idx
    idx_rec["size"] = len(new_idx)
    idx_rec["real_size"] = len(new_idx)

    h.save(ev_ff)
    return True


def _pack_faces(fc_ff: Path, u_up: str, sq_img: Image.Image, ci_img: Image.Image, is_large: bool) -> bool:
    h = cw.GraphicsFfHandler(fc_ff)
    face_keys = [k for k in h.files.keys() if k.startswith(u_up) and k.endswith(".PNG")]
    if not face_keys:
        donor_fc = "G000UU0059" if is_large else "G000UU0001"
        if donor_fc != u_up:
            h.clone_unit(donor_fc, u_up)
            h.save(fc_ff)
            h = cw.GraphicsFfHandler(fc_ff)
        face_keys = [k for k in h.files.keys() if k.startswith(u_up) and k.endswith(".PNG")]

    if not face_keys:
        return False

    for m_key in face_keys:
        png_fid = h.files[m_key]
        orig_bytes = bytes(h.active_records[png_fid]["raw_block"][:h.active_records[png_fid]["size"]])
        orig_im = Image.open(io.BytesIO(orig_bytes))
        orig_w, orig_h = orig_im.size
        orig_mode = orig_im.mode

        is_battle_circle = m_key.endswith("FACEB.PNG") or (orig_w == orig_h)
        if not is_battle_circle:
            if orig_h == 85:
                ow = 150 if is_large else 70
                oh = 85
            else:
                ow = 118 if is_large else 58
                oh = 65
        else:
            ow, oh = orig_w, orig_h

        active_src = ci_img if is_battle_circle else sq_img
        cropped_art = active_src.resize((ow, oh), Image.Resampling.LANCZOS).convert("RGBA")

        if is_battle_circle:
            orig_rgba = orig_im.convert("RGBA")
            opx = list(orig_rgba.getdata())
            art_px = list(cropped_art.getdata())
            masked_px = [
                ((255, 0, 255, 255) if orig_mode == "RGB" else (0, 0, 0, 0))
                if (or_r > 235 and or_g < 20 and or_b > 235)
                else a_px
                for (or_r, or_g, or_b, _), a_px in zip(opx, art_px)
            ]
            final_face = Image.new("RGBA", (ow, oh))
            final_face.putdata(masked_px)
        else:
            dark_bg = Image.new("RGBA", (ow, oh), (16, 16, 20, 255))
            final_face = Image.alpha_composite(dark_bg, cropped_art)

        if orig_mode == "RGB":
            buf_rgb = io.BytesIO()
            final_face.convert("RGB").save(buf_rgb, format="PNG")
            png_bytes = buf_rgb.getvalue()
        else:
            png_bytes, _ = _quantize_8bit(final_face)

        rec = h.active_records[png_fid]
        rec["raw_block"] = bytearray(png_bytes)
        rec["size"] = len(png_bytes)
        rec["real_size"] = len(png_bytes)

    h.save(fc_ff)
    return True


def _detach_base_unit_safely(target_uid: str, base_uid: str):
    game_root = os.path.dirname(root_cfg.DBF_DIR)
    gunits = load_dbf_data(root_cfg.GUNITS_DBF)
    row = next((r for r in gunits if clean_id(r.get("UNIT_ID")).upper() == target_uid), None)
    is_ldr = bool(row and int(row.get("UNIT_CAT") or 0) == 2)

    cw.clone_unit_everywhere(game_root, [{
        "target": target_uid,
        "sound": base_uid,
        "sound_wdb": base_uid,
        "sound_fallbacks": [target_uid, base_uid],
        "iso": base_uid if is_ldr else None,
        "battle": base_uid,
        "face": None,
    }])

    t_units = dbf.Table(root_cfg.GUNITS_DBF, codepage="cp866")
    t_units.open(mode=dbf.READ_WRITE)
    for rec in t_units:
        if str(rec["UNIT_ID"]).strip().lower() == target_uid.lower():
            dbf.write(rec, BASE_UNIT=target_uid.lower())
            break
    t_units.close()
    root_cfg.ensure_dbf_integrity(root_cfg.GUNITS_DBF)


def save_custom_portrait(payload: dict) -> tuple[bool, str, str]:
    uid = str(payload.get("target_uid", "")).strip().upper()
    grid_uid = str(payload.get("grid_uid", "G000UU9000")).strip().upper() or "G000UU9000"
    is_large = bool(payload.get("is_large", False))
    base_action = str(payload.get("base_action", "auto")).strip()

    if not uid:
        return False, "Не указан UNIT_ID юнита.", uid

    ev_ff = Path(root_cfg.EVENTS_FF)
    fc_ff = Path(root_cfg.FACES_FF)
    if not ev_ff.exists() or not fc_ff.exists():
        return False, "Не найдены архивы Imgs\\Events.ff или Imgs\\Faces.ff.", uid

    base_info = check_unit_base_dependency(uid)
    target_uid = uid
    if base_info["has_base"]:
        if base_action == "apply_base":
            target_uid = base_info["base_uid"]
        elif base_action != "detach":
            return False, f"NEED_BASE_DECISION:{base_info['base_uid']}", uid

    root_cfg.init_paths(os.path.dirname(root_cfg.DBF_DIR))
    snap = root_cfg.make_snapshot("Замена портрета юнита", f"{target_uid} (Events.ff + Faces.ff)")

    if base_info["has_base"] and base_action == "detach":
        _detach_base_unit_safely(uid, base_info["base_uid"])

    ev_b64 = payload["event_png_b64"].partition(",")[2]
    sq_b64 = payload["face_squad_b64"].partition(",")[2]
    ci_b64 = payload["face_circle_b64"].partition(",")[2]

    ev_img = Image.open(io.BytesIO(base64.b64decode(ev_b64))).convert("RGBA")
    sq_img = Image.open(io.BytesIO(base64.b64decode(sq_b64))).convert("RGBA")
    ci_img = Image.open(io.BytesIO(base64.b64decode(ci_b64))).convert("RGBA")

    ok1 = _pack_events(ev_ff, target_uid, ev_img, grid_uid)
    ok2 = _pack_faces(fc_ff, target_uid, sq_img, ci_img, is_large)
    if not ok1 or not ok2:
        return False, f"Ошибка упаковки портрета для {target_uid} (Events={ok1}, Faces={ok2}).", target_uid

    return True, f"Портрет успешно вшит для {target_uid}! Бэкап: {snap['folder']}", target_uid
