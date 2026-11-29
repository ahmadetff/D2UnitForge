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
                target_h = 260
                target_w = max(150, int(round(fw * (target_h / max(1, fh)))))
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


def _get_events_piece_layout(h: cw.GraphicsFfHandler, unit_uid: str):
    idx_fid = h._find_system_file("INDEX.OPT")
    opt_fid = h._find_system_file("IMAGES.OPT")
    png_fid = h.files.get(f"{unit_uid.upper()}.PNG")
    if not idx_fid or not opt_fid or not png_fid:
        return None

    idx_data = bytes(h.active_records[idx_fid]["raw_block"][:h.active_records[idx_fid]["size"]])
    opt_data = bytes(h.active_records[opt_fid]["raw_block"][:h.active_records[opt_fid]["size"]])
    png_bytes = bytes(h.active_records[png_fid]["raw_block"][:h.active_records[png_fid]["size"]])
    orig_atlas = Image.open(io.BytesIO(png_bytes))

    target_rec = None
    if hasattr(h, "index_records") and unit_uid.upper() in h.index_records:
        ir = h.index_records[unit_uid.upper()]
        target_rec = (ir["a"], ir["b"])
    else:
        count, = struct.unpack_from("<I", idx_data, 0)
        p = 8
        for _ in range(count):
            if p >= len(idx_data):
                break
            end = idx_data.find(b"\x00", p)
            if end == -1:
                break
            nm = idx_data[p:end].decode("ascii", errors="ignore").upper()
            p = end + 1
            if p + 12 <= len(idx_data):
                a, b, c = struct.unpack_from("<III", idx_data, p)
                p += 12
            elif p + 8 <= len(idx_data):
                a, b = struct.unpack_from("<II", idx_data, p)
                p += 8
            else:
                break
            if nm == unit_uid.upper():
                target_rec = (a, b)
                break

    if not target_rec:
        return None

    desc_a, desc_b = target_rec
    desc_bytes = opt_data[desc_a : desc_a + desc_b]
    name_start = 1039
    name_end = desc_bytes.find(b"\x00", name_start)
    ptr = (name_end + 1) if (name_end != -1 and name_end - name_start <= 50) else 1050
    num_frames, canvas_w, canvas_h = struct.unpack_from("<III", desc_bytes, ptr)
    ptr += 12

    pieces = []
    for _ in range(num_frames):
        if ptr + 24 > len(desc_bytes):
            break
        dx, dy, sx, sy, w, h_px = struct.unpack_from("<6I", desc_bytes, ptr)
        ptr += 24
        if w > 0 and h_px > 0:
            pieces.append((dx, dy, sx, sy, w, h_px))

    if not pieces:
        return None

    min_x = min(dx for dx, dy, sx, sy, w, h_px in pieces)
    min_y = min(dy for dx, dy, sx, sy, w, h_px in pieces)
    max_x = max(dx + w for dx, dy, sx, sy, w, h_px in pieces)
    max_y = max(dy + h_px for dx, dy, sx, sy, w, h_px in pieces)

    return {
        "png_fid": png_fid,
        "desc_a": desc_a,
        "orig_atlas": orig_atlas,
        "canvas_size": (canvas_w, canvas_h),
        "content_box": (min_x, min_y, max_x, max_y),
        "pieces": pieces,
    }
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
    h = cw.GraphicsFfHandler(ev_ff)
    grid_up = (grid_uid or "G000UU9000").strip().upper()
    if grid_up and grid_up != u_up:
        h.clone_unit(grid_up, u_up)
        h.save(ev_ff)
        h = cw.GraphicsFfHandler(ev_ff)

    layout = _get_events_piece_layout(h, u_up)
    if not layout:
        return False

    bx1, by1, bx2, by2 = layout["content_box"]
    box_w, box_h = max(1, bx2 - bx1), max(1, by2 - by1)
    src_w, src_h = ev_img.size
    scale = min(box_w / max(1, src_w), box_h / max(1, src_h)) * 0.88
    new_w = max(1, int(round(src_w * scale)))
    new_h = max(1, int(round(src_h * scale)))
    fitted = ev_img.resize((new_w, new_h), Image.Resampling.LANCZOS).convert("RGBA")

    paste_x = bx1 + (box_w - new_w) // 2
    paste_y = max(by1, by1 + (box_h - new_h) // 2 - 6)
    full_canvas = Image.new("RGBA", layout["canvas_size"], (0, 0, 0, 0))
    full_canvas.paste(fitted, (paste_x, paste_y))

    atlas_rgba = Image.new("RGBA", layout["orig_atlas"].size, (0, 0, 0, 0))
    for dx, dy, sx, sy, w, h_px in layout["pieces"]:
        part = full_canvas.crop((dx, dy, dx + w, dy + h_px))
        atlas_rgba.paste(part, (sx, sy))

    png_bytes, new_pal = _quantize_8bit(atlas_rgba)

    opt_fid = h._find_system_file("IMAGES.OPT")
    if opt_fid and opt_fid in h.active_records:
        opt_rec = h.active_records[opt_fid]
        opt_buf = opt_rec["raw_block"]
        pal_off = layout["desc_a"] + 11
        if pal_off + 1024 <= len(opt_buf) and bytes(opt_buf[pal_off : pal_off + 3]) == b"\xff\x00\xff":
            rgb_pal = bytearray(1024)
            it_pal = iter(new_pal)
            for idx_c in range(256):
                r_c, g_c, b_c = next(it_pal), next(it_pal), next(it_pal)
                rgb_pal[idx_c * 4 : idx_c * 4 + 4] = bytes([r_c, g_c, b_c, 0x00])
            opt_buf[pal_off : pal_off + 1024] = rgb_pal
            opt_rec["real_size"] = opt_rec["size"]

    rec = h.active_records[layout["png_fid"]]
    rec["raw_block"] = bytearray(png_bytes)
    rec["size"] = len(png_bytes)
    rec["real_size"] = len(png_bytes)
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
