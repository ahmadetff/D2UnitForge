import os
import sys
import io
import json
import base64
import threading
import webbrowser
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn
from urllib.parse import urlparse

from PIL import Image, ImageSequence, ImageFilter, ImageDraw

from pathlib import Path
import struct
import config as root_cfg
import clone_unit_everywhere as cue


def _get_game_dir() -> str:
    return getattr(root_cfg, "GAME_DIR", "") or ""


def _get_batunits_ff() -> str:
    gdir = _get_game_dir()
    return getattr(root_cfg, "BATUNITS_FF", "") or (os.path.join(gdir, "Imgs", "BatUnits.ff") if gdir else "")


def _get_isounit_ff() -> str:
    gdir = _get_game_dir()
    return getattr(root_cfg, "ISOUNIT_FF", "") or (os.path.join(gdir, "Imgs", "IsoUnit.ff") if gdir else "")


def _get_studio_dir() -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    if os.path.isdir(os.path.join(here, "vendor")):
        return here
    test_dir = os.path.join(root_cfg.BASE_DIR, "TestBuild")
    return test_dir if os.path.isdir(test_dir) else root_cfg.BASE_DIR

def extract_gif_frames_raw(gif_bytes: bytes) -> list[Image.Image]:
    """Извлекает кадры из .gif в исходном виде с сохранением прозрачности."""
    im = Image.open(io.BytesIO(gif_bytes))
    raw_frames = []
    for frame in ImageSequence.Iterator(im):
        raw_frames.append(frame.convert("RGBA"))
    if not raw_frames:
        raw_frames = [im.convert("RGBA")]
    return raw_frames


def compute_union_anchor(frames: list[Image.Image]) -> dict:
    """Находит общий прямоугольник по всем кадрам анимации и единую опорную точку ног (bottom-center)."""
    min_x, min_y = 999999, 999999
    max_x, max_y = -1, -1
    for fr in frames:
        bbox = fr.getbbox()
        if bbox:
            min_x = min(min_x, bbox[0])
            min_y = min(min_y, bbox[1])
            max_x = max(max_x, bbox[2])
            max_y = max(max_y, bbox[3])
    if max_x < 0:
        w, h = frames[0].size
        return {"min_x": 0, "min_y": 0, "max_x": w, "max_y": h, "foot_x": w // 2, "foot_y": h}
    return {
        "min_x": min_x,
        "min_y": min_y,
        "max_x": max_x,
        "max_y": max_y,
        "foot_x": (min_x + max_x) // 2,
        "foot_y": max_y,
    }


def build_shadow_frame(
    scaled_rgba: Image.Image,
    nw: int,
    nh: int,
    dx: int,
    dy: int,
    target_foot_x: int,
    target_foot_y: int,
    squash_y: float = 0.37,
    shear_x: float = 0.35,
    dir_sign: int = -1,
    flat_ground: bool = False,
    is_flying: bool = False,
    shadow_off_x: int = 0,
    shadow_off_y: int = 0,
) -> tuple[Image.Image, int, int, int, int]:
    """Точный алгоритм: кадр 800x600 -> flip по вертикали -> сжатие до 800x221 -> сдвиг (-15 + dX, 450 + dY) -> наклон на -15°."""
    from PIL import ImageOps

    # 1. Собираем кадр 800x600 с текущей позицией персонажа
    full_alpha = Image.new("L", (800, 600), 0)
    full_alpha.paste(scaled_rgba.getchannel("A"), (dx, dy))

    # 2. Отражаем вверх ногами
    flipped = ImageOps.flip(full_alpha)

    # 3. Сжимаем до 800x221 (к своему центру)
    squashed = flipped.resize((800, 221), Image.Resampling.BICUBIC)

    # 4. Смещаем на (-15 + shadow_off_x, 450 + shadow_off_y) на холсте 800x600
    sx0 = -15 + int(shadow_off_x)
    sy0 = 450 + int(shadow_off_y)
    shifted = Image.new("L", (800, 600), 0)
    shifted.paste(squashed, (sx0, sy0))

    # 5. Наклоняем на -15° вокруг центра слоя (sx0 + 400, sy0 + 110) внутри 800x600
    tilted = shifted.rotate(-15.0, resample=Image.Resampling.BICUBIC, expand=False, center=(sx0 + 400, sy0 + 110))

    # Формируем чёткую 1-битную маску тени без размытых краёв
    clean_mask = tilted.point(lambda v: 255 if v >= 115 else 0)
    sh_rgba = Image.new("RGBA", (800, 600), (0, 0, 0, 0))
    sh_rgba.paste(Image.new("RGBA", (800, 600), (1, 0, 1, 255)), (0, 0), clean_mask)

    bbox = sh_rgba.getbbox()
    if bbox:
        cropped_sh = sh_rgba.crop(bbox)
        sw, sh_h = cropped_sh.size
        return cropped_sh, sw, sh_h, bbox[0], bbox[1]

    empty = Image.new("RGBA", (4, 4), (0, 0, 0, 0))
    return empty, 4, 4, max(0, dx), max(0, dy)


def _prepare_rendered_3d_shadow(
    raw_b64_url: str,
    scale: float = 1.0,
    offset_dx: int = 0,
    offset_dy: int = 0,
    clamp_cw: int = 800,
    clamp_ch: int = 600,
) -> tuple[Image.Image, int, int, int, int]:
    """Обрабатывает готовую 3D-проекцию или пользовательский 2D-кадр тени (прозрачный или на фоне #FF00FF)."""
    b64 = raw_b64_url.split(",", 1)[1] if "," in raw_b64_url else raw_b64_url
    im = Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGBA")
    # Если пользовательская тень на маджентовом фоне (#FF00FF) или зелёном хромакее — превращаем фон в прозрачность
    px = im.load()
    iw, ih = im.size
    has_key_bg = any(
        (px[x, y][0] > 230 and px[x, y][2] > 230 and px[x, y][1] < 30)
        for y in (0, ih - 1) for x in range(0, iw, max(1, iw // 16))
    )
    if has_key_bg:
        for y in range(ih):
            for x in range(iw):
                r, g, b, a = px[x, y]
                if (r > 230 and b > 230 and g < 30) or a < 64:
                    px[x, y] = (0, 0, 0, 0)
    raw_alpha = im.getchannel("A")
    bbox = raw_alpha.point(lambda v: 255 if v >= 64 else 0).getbbox()
    if not bbox:
        empty = Image.new("RGBA", (4, 4), (0, 0, 0, 0))
        return empty, 4, 4, max(0, offset_dx), max(0, offset_dy)

    cropped_a = raw_alpha.crop(bbox)
    uw, uh = cropped_a.size
    sw = max(2, int(round(uw * scale)))
    sh_h = max(2, int(round(uh * scale)))
    if sw != uw or sh_h != uh:
        cropped_a = cropped_a.resize((sw, sh_h), Image.Resampling.LANCZOS)

    clean_mask = cropped_a.point(lambda v: 255 if v >= 120 else 0)
    out_rgba = Image.new("RGBA", (sw, sh_h), (0, 0, 0, 0))
    solid_shadow = Image.new("RGBA", (sw, sh_h), (1, 0, 1, 255))
    out_rgba.paste(solid_shadow, (0, 0), clean_mask)

    sdx = max(0, min(clamp_cw - sw, int(round(bbox[0] * scale)) + offset_dx))
    sdy = max(0, min(clamp_ch - sh_h, int(round(bbox[1] * scale)) + offset_dy))
    return out_rgba, sw, sh_h, sdx, sdy


def inject_full_unit_anims_to_batunits(
    target_uid: str,
    slots_payload: dict,
    target_foot_x_a00: int = 405,
    target_foot_y: int = 510,
    scale: float = 1.0,
    keep_raw_pos: bool = False,
    shadow_slots_payload: dict | None = None,
    shadow_off_x: int = 0,
    shadow_off_y: int = 0,
) -> str:
    """Упаковывает все загруженные анимации (STIL, ATKA, HITA, DTHA) сразу для A00 и D00 в BatUnits.ff."""
    batunits_ff = _get_batunits_ff()
    game_dir = _get_game_dir()
    if not batunits_ff or not os.path.exists(batunits_ff):
        raise RuntimeError("Не найден BatUnits.ff. Проверьте путь к игре.")

    uid = target_uid.strip().upper()
    root_cfg.make_snapshot(
        f"BattleStudio 3D/2D: {uid}",
        "Анимации боя (BatUnits.ff / Battle.wdt)",
        only_files=["Imgs/BatUnits.ff"],
    )

    import gc
    gc.collect()
    bat_path = Path(batunits_ff)
    ff = cue.GraphicsFfHandler(bat_path)
    idx_id = ff._find_system_file("INDEX.OPT")
    img_id = ff._find_system_file("IMAGES.OPT")
    anims_id = ff._find_system_file("ANIMS.OPT")
    if not (idx_id and img_id and anims_id):
        raise RuntimeError("В BatUnits.ff не найдены системные таблицы INDEX/IMAGES/ANIMS.")

    idx_rec = ff.active_records[idx_id]
    img_rec = ff.active_records[img_id]
    anims_rec = ff.active_records[anims_id]

    idx_data = bytes(idx_rec["raw_block"][:idx_rec["size"]])
    img_buf = bytearray(img_rec["raw_block"][:img_rec["size"]])
    anims_buf = bytearray(anims_rec["raw_block"][:anims_rec["size"]])

    slot_to_d2 = {
        "STIL": ["STIL", "IDLE"],
        "ATKA": ["HMOV"],
        "HITA": ["HHIT"],
    }
    prefixes_to_clear = set()
    seqs_to_clear = set()
    for slot_code in slots_payload.keys():
        for d2c in slot_to_d2.get(slot_code.upper(), [slot_code.upper()]):
            prefixes_to_clear.add(f"{uid}{d2c}A1F")
            prefixes_to_clear.add(f"{uid}{d2c}S1F")
            for side in ("A00", "D00"):
                seqs_to_clear.add(f"{uid}{d2c}A1{side}")
                seqs_to_clear.add(f"{uid}{d2c}S1{side}")

    removed_fids = set()
    for fn in list(ff.files.keys()):
        up = fn.upper()
        if any(up.startswith(p) for p in prefixes_to_clear) or any(up.startswith(s) for s in seqs_to_clear):
            removed_fids.add(ff.files.pop(fn))

    still_used_fids = set(ff.files.values())
    for fid in (removed_fids - still_used_fids):
        if fid > 10:
            rec = ff.active_records.pop(fid, None)
            ff.all_records.pop(fid, None)
            if rec and rec in ff.record_list:
                ff.record_list.remove(rec)

    count = cue.read_u32(idx_data, 0)
    records = []
    p = 4
    for _ in range(count):
        start = p
        p += 4
        name, p = cue.read_cstring(idx_data, p)
        p += 8
        up = name.upper()
        if not any(up.startswith(p_x) for p_x in prefixes_to_clear) and up not in seqs_to_clear:
            records.append((up, bytes(idx_data[start:p])))

    max_rec_id = max(ff.all_records.keys())
    target_foot_x_d00 = 800 - target_foot_x_a00

    sh_pal_rgb = [255, 0, 255, 1, 0, 1] + ([0] * 762)
    sh_pal_rgba = bytearray(1024)
    sh_pal_rgba[0:4] = b"\xff\x00\xff\x77"
    sh_pal_rgba[4:8] = b"\x01\x00\x01\x77"
    sh_base_pal = bytes(sh_pal_rgba)

# Узнаём длину эффекта атаки (HMOVA2) и end_atk из Battle.wdt, чтобы подогнать HMOVA1 ровно под 1 цикл!
    target_atk_len = 0
    p_scan = 4
    n_idx_scan = cue.read_u32(idx_data, 0)
    for _ in range(n_idx_scan):
        fid_s = cue.read_u32(idx_data, p_scan)
        p_scan += 4
        nm_s, p_scan = cue.read_cstring(idx_data, p_scan)
        off_s, len_s = struct.unpack_from("<II", idx_data, p_scan)
        p_scan += 8
        if fid_s == 0xFFFFFFFF and nm_s.upper() in (f"{uid}HMOVA2A00", f"{uid}HMOVA2D00"):
            if off_s + 4 <= len(anims_buf):
                cnt_s = cue.read_u32(anims_buf, off_s)
                if cnt_s > target_atk_len:
                    target_atk_len = cnt_s

    gdir = _get_game_dir()
    if gdir:
        wdt_check = Path(gdir) / "Sounds" / "Battle.wdt"
        if wdt_check.exists():
            wdt_tmp = cue.BattleWdtHandler(wdt_check)
            if uid in wdt_tmp.units:
                e_atk_orig = int(wdt_tmp.units[uid].get("end_atk", 0) or 0)
                if e_atk_orig + 1 > target_atk_len:
                    target_atk_len = e_atk_orig + 1

    injected_summary = []

    for slot_code, sides_dict in slots_payload.items():
        sc = slot_code.upper()
        d2_all = slot_to_d2.get(sc, [sc])
        d2_main = d2_all[0]
        frame_counter = 0

        for side in ("A00", "D00"):
            raw_urls = sides_dict.get(side, [])
            if not raw_urls:
                continue

            clean_frames = []
            for u in raw_urls:
                b64 = u.split(",", 1)[1] if "," in u else u
                im = Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGBA")
                alpha = im.getchannel("A").point(lambda v: 255 if v >= 140 else 0)
                r_ch, g_ch, b_ch, _ = im.split()
                clean_frames.append(Image.merge("RGBA", (r_ch, g_ch, b_ch, alpha)))

            anchor = compute_union_anchor(clean_frames)
            fx, fy = anchor["foot_x"], anchor["foot_y"]
            ux0, uy0, ux1, uy1 = anchor["min_x"], anchor["min_y"], anchor["max_x"], anchor["max_y"]
            uw, uh = max(1, ux1 - ux0), max(1, uy1 - uy0)
            if keep_raw_pos:
                nw, nh = uw, uh
                cur_foot_x, cur_foot_y = fx, fy
                dx, dy = max(0, ux0), max(0, uy0)
            else:
                nw = max(1, int(round(uw * scale)))
                nh = max(1, int(round(uh * scale)))
                cur_foot_x = target_foot_x_a00 if side == "A00" else target_foot_x_d00
                cur_foot_y = target_foot_y
                dx = max(0, int(round(cur_foot_x + (ux0 - fx) * scale)))
                dy = max(0, int(round(target_foot_y + (uy0 - fy) * scale)))

            prepared_frames = []
            sheet = Image.new("RGB", (nw * len(clean_frames), nh), (0, 255, 0))
            for i, fr in enumerate(clean_frames):
                cropped = fr.crop((ux0, uy0, ux1, uy1))
                scaled = cropped if (nw == uw and nh == uh) else cropped.resize((nw, nh), Image.Resampling.NEAREST)
                prepared_frames.append((scaled, nw, nh, dx, dy))
                sheet.paste(scaled.convert("RGB"), (i * nw, 0), scaled.getchannel("A"))

            master_q = sheet.quantize(colors=255, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
            q_pal = master_q.getpalette() or ([0] * 768)
            pal_rgb = [0, 255, 0] + q_pal[:255 * 3]
            if len(pal_rgb) < 768:
                pal_rgb.extend([0] * (768 - len(pal_rgb)))

            palette_entries = [
                (pal_rgb[idx_c * 3], pal_rgb[idx_c * 3 + 1], pal_rgb[idx_c * 3 + 2])
                for idx_c in range(1, 256)
            ]

            own_pal_rgba = bytearray(1024)
            for idx_c in range(256):
                r_c, g_c, b_c = pal_rgb[idx_c * 3 : idx_c * 3 + 3]
                a_c = 0 if idx_c == 0 else 255
                own_pal_rgba[idx_c * 4 : idx_c * 4 + 4] = bytes([r_c, g_c, b_c, a_c])
            base_pal = bytes(own_pal_rgba)

            rgb_to_idx_cache = {}
            def map_rgb_exact(r: int, g: int, b: int) -> int:
                key = (r, g, b)
                res = rgb_to_idx_cache.get(key)
                if res is not None:
                    return res
                best_i = 1
                best_d = 10**9
                for i_p, (pr, pg, pb) in enumerate(palette_entries, start=1):
                    d = (r - pr) * (r - pr) + (g - pg) * (g - pg) + (b - pb) * (b - pb)
                    if d < best_d:
                        best_d = d
                        best_i = i_p
                        if d == 0:
                            break
                rgb_to_idx_cache[key] = best_i
                return best_i

            frame_names = []
            shadow_frame_names = []

            raw_sh_urls = ((shadow_slots_payload or {}).get(sc) or {}).get(side) or []

            for local_i, (scaled, nw, nh, dx, dy) in enumerate(prepared_frames):
                f_idx_num = frame_counter
                frame_counter += 1

                frame_name = f"{uid}{d2_main}A1F{f_idx_num:02d}"
                frame_names.append(frame_name)

                s_px = scaled.load()
                out_p = Image.new("P", (nw, nh), 0)
                out_p.putpalette(pal_rgb)
                opx = out_p.load()
                for yy in range(nh):
                    for xx in range(nw):
                        r, g, b, a = s_px[xx, yy]
                        if a >= 128:
                            opx[xx, yy] = map_rgb_exact(r, g, b)

                png_buf = io.BytesIO()
                out_p.save(png_buf, format="PNG")
                raw_png = png_buf.getvalue()

                max_rec_id += 1
                png_fid = max_rec_id
                new_png_rec = {
                    "unk1": 0, "id": png_fid, "size": len(raw_png),
                    "real_size": len(raw_png), "is_not_deleted": 1, "magic": 0,
                    "raw_block": bytearray(raw_png),
                }
                ff.record_list.append(new_png_rec)
                ff.active_records[png_fid] = new_png_rec
                ff.all_records[png_fid] = new_png_rec
                ff.files[f"{frame_name}.PNG"] = png_fid

                img_header = b"\x00\xff\x00" + struct.pack("<II", nw, nh) + base_pal
                img_body = (
                    struct.pack("<I", 1) + frame_name.encode("ascii") + b"\x00"
                    + struct.pack("<III", 1, 800, 600) + struct.pack("<6I", dx, dy, 0, 0, nw, nh)
                )
                block_bytes = img_header + img_body
                img_off = len(img_buf)
                img_buf += block_bytes
                records.append((
                    frame_name.upper(),
                    struct.pack("<I", png_fid) + frame_name.encode("ascii") + b"\x00" + struct.pack("<II", img_off, len(block_bytes))
                ))

                sh_name = f"{uid}{d2_main}S1F{f_idx_num:02d}"
                shadow_frame_names.append(sh_name)
                if local_i < len(raw_sh_urls) and raw_sh_urls[local_i]:
                    sh_rgba, sw, sh_h, sdx, sdy = _prepare_rendered_3d_shadow(
                        raw_sh_urls[local_i], scale=1.0, offset_dx=shadow_off_x, offset_dy=shadow_off_y, clamp_cw=800, clamp_ch=600
                    )
                else:
                    sh_rgba, sw, sh_h, sdx, sdy = build_shadow_frame(
                        scaled, nw, nh, dx, dy, cur_foot_x, cur_foot_y,
                        shear_x=(0.35 if side == "A00" else -0.35),
                        shadow_off_x=shadow_off_x,
                        shadow_off_y=shadow_off_y,
                    )
                sa_px = sh_rgba.getchannel("A").load()
                sh_p = Image.new("P", (sw, sh_h), 0)
                sh_p.putpalette(sh_pal_rgb)
                sopx = sh_p.load()
                for yy in range(sh_h):
                    for xx in range(sw):
                        if sa_px[xx, yy] >= 128:
                            sopx[xx, yy] = 1

                s_png_buf = io.BytesIO()
                sh_p.save(s_png_buf, format="PNG")
                s_raw_png = s_png_buf.getvalue()

                max_rec_id += 1
                s_fid = max_rec_id
                s_rec = {
                    "unk1": 0, "id": s_fid, "size": len(s_raw_png),
                    "real_size": len(s_raw_png), "is_not_deleted": 1, "magic": 0,
                    "raw_block": bytearray(s_raw_png),
                }
                ff.record_list.append(s_rec)
                ff.active_records[s_fid] = s_rec
                ff.all_records[s_fid] = s_rec
                ff.files[f"{sh_name}.PNG"] = s_fid

                s_hdr = b"\x00\x80\x00" + struct.pack("<II", sw, sh_h) + sh_base_pal
                s_body = (
                    struct.pack("<I", 1) + sh_name.encode("ascii") + b"\x00"
                    + struct.pack("<III", 1, 800, 600) + struct.pack("<6I", sdx, sdy, 0, 0, sw, sh_h)
                )
                s_block = s_hdr + s_body
                s_off = len(img_buf)
                img_buf += s_block
                records.append((
                    sh_name.upper(),
                    struct.pack("<I", s_fid) + sh_name.encode("ascii") + b"\x00" + struct.pack("<II", s_off, len(s_block))
                ))

            if not keep_raw_pos and sc == "STIL" and len(frame_names) >= 3:
                # Пинг-понг цикл (0..N-1..1) только для 3D-рендера стойки (STIL), для 2D GIF не применяется
                seq_body_names = frame_names + frame_names[-2:0:-1]
                seq_sh_names = shadow_frame_names + shadow_frame_names[-2:0:-1]
            else:
                seq_body_names = frame_names
                seq_sh_names = shadow_frame_names

            anim_block = bytearray(struct.pack("<I", len(seq_body_names)))
            for fn in seq_body_names:
                anim_block += fn.encode("ascii") + b"\x00"
            seq_off = len(anims_buf)
            anims_buf += anim_block

            seq_suffixes = [f"{c}A1{side}" for c in d2_all]
            for sfx in seq_suffixes:
                afn = f"{uid}{sfx}"
                records.append((
                    afn.upper(),
                    struct.pack("<I", 0xFFFFFFFF) + afn.encode("ascii") + b"\x00" + struct.pack("<II", seq_off, len(anim_block))
                ))

            sh_anim_block = bytearray(struct.pack("<I", len(seq_sh_names)))
            for sfn in seq_sh_names:
                sh_anim_block += sfn.encode("ascii") + b"\x00"
            sh_seq_off = len(anims_buf)
            anims_buf += sh_anim_block

            sh_suffixes = [f"{c}S1{side}" for c in d2_all]
            for sfx in sh_suffixes:
                afn = f"{uid}{sfx}"
                records.append((
                    afn.upper(),
                    struct.pack("<I", 0xFFFFFFFF) + afn.encode("ascii") + b"\x00" + struct.pack("<II", sh_seq_off, len(sh_anim_block))
                ))

            injected_summary.append(f"{sc}({side}:{len(frame_names)}к)")

    records.sort(key=lambda x: x[0])
    new_idx = bytearray(struct.pack("<I", len(records)))
    for _, raw_e in records:
        new_idx += raw_e

    idx_rec["raw_block"] = new_idx
    idx_rec["size"] = len(new_idx)
    idx_rec["real_size"] = len(new_idx)
    img_rec["raw_block"] = img_buf
    img_rec["size"] = len(img_buf)
    img_rec["real_size"] = len(img_buf)
    anims_rec["raw_block"] = anims_buf
    anims_rec["size"] = len(anims_buf)
    anims_rec["real_size"] = len(anims_buf)

    ff.save(bat_path)
    del ff, idx_data, img_buf, anims_buf, records, new_idx
    import gc
    gc.collect()

    if gdir and "ATKA" in slots_payload:
        new_atk_frames = len((slots_payload.get("ATKA") or {}).get("A00") or [])
        wdt_path = Path(gdir) / "Sounds" / "Battle.wdt"
        if new_atk_frames > 0 and wdt_path.exists():
            wdt_sync = cue.BattleWdtHandler(wdt_path)
            if uid in wdt_sync.units:
                u_snd = wdt_sync.units[uid]
                new_end = max(0, new_atk_frames - 1)
                u_snd["end_atk"] = new_end
                if int(u_snd.get("begin_atk") or 0) > new_end:
                    u_snd["begin_atk"] = max(0, new_end // 2)
                wdt_sync.save(wdt_path)


    return f"Успешно вшито в {uid}: " + ", ".join(injected_summary)


def _shift_rgb_color(r: int, g: int, b: int, h_shift: float, s_mult: float) -> tuple[int, int, int]:
    import colorsys
    if (r == 0 and g == 0 and b == 0) or (r == 255 and g == 0 and b == 255):
        return r, g, b
    h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
    nh = (h + h_shift) % 1.0
    ns = min(1.0, s * s_mult)
    nr, ng, nb = colorsys.hsv_to_rgb(nh, ns, v)
    return int(round(nr * 255)), int(round(ng * 255)), int(round(nb * 255))


def _recolor_png_plte_in_place(raw_png: bytes, hue_deg: int = 0, sat_pct: int = 100) -> bytes:
    """Побайтово перекрашивает только чанк PLTE внутри оригинального PNG без пересборки заголовков и IDAT."""
    import zlib
    if (hue_deg == 0 and sat_pct == 100) or raw_png[:8] != b"\x89PNG\r\n\x1a\n":
        return raw_png
    h_shift = (hue_deg % 360) / 360.0
    s_mult = max(0.0, sat_pct / 100.0)

    out = bytearray(raw_png)
    pos = 8
    while pos + 12 <= len(out):
        c_len = struct.unpack_from(">I", out, pos)[0]
        c_type = bytes(out[pos + 4 : pos + 8])
        data_start = pos + 8
        data_end = data_start + c_len
        if data_end + 4 > len(out):
            break
        if c_type == b"PLTE":
            # Индекс 0 — ключ прозрачности, перекрашиваем индексы 1..(c_len//3 - 1)
            for idx in range(1, c_len // 3):
                p = data_start + idx * 3
                nr, ng, nb = _shift_rgb_color(out[p], out[p + 1], out[p + 2], h_shift, s_mult)
                out[p], out[p + 1], out[p + 2] = nr, ng, nb
            new_crc = zlib.crc32(out[pos + 4 : data_end]) & 0xFFFFFFFF
            struct.pack_into(">I", out, data_end, new_crc)
            break
        pos = data_end + 4
    return bytes(out)


def transfer_attack_effect_in_batunits(
    target_uid: str,
    donor_uid: str,
    caster_dx: int = 0,
    caster_dy: int = 0,
    target_dx: int = 0,
    target_dy: int = 0,
    selected_layers: list | None = None,
    effect_placement: str = "donor",
    hue_deg: int = 0,
    sat_pct: int = 100,
) -> str:
    """Универсально переносит выбранные слои эффектов от donor_uid в target_uid с индивидуальными dX/dY."""
    batunits_ff = _get_batunits_ff()
    game_dir = _get_game_dir()
    if not batunits_ff or not os.path.exists(batunits_ff):
        raise RuntimeError("Не найден BatUnits.ff.")

    t_uid = target_uid.strip().upper()
    d_uid = donor_uid.strip().upper()

    root_cfg.make_snapshot(
        f"BattleStudio Эффект: {d_uid} -> {t_uid}",
        "Перенос спецэффектов атаки (BatUnits.ff / Battle.wdt)",
        only_files=["Imgs/BatUnits.ff", "Sounds/Battle.wdt"],
    )

    import gc
    gc.collect()
    bat_path = Path(batunits_ff)
    ff = cue.GraphicsFfHandler(bat_path)
    idx_id = ff._find_system_file("INDEX.OPT")
    img_id = ff._find_system_file("IMAGES.OPT")
    anims_id = ff._find_system_file("ANIMS.OPT")

    idx_rec = ff.active_records[idx_id]
    img_rec = ff.active_records[img_id]
    anims_rec = ff.active_records[anims_id]

    idx_data = bytes(idx_rec["raw_block"][:idx_rec["size"]])
    img_buf = bytearray(img_rec["raw_block"][:img_rec["size"]])
    anims_buf = bytearray(anims_rec["raw_block"][:anims_rec["size"]])

    def _is_unit_body_or_shadow_tail(tail: str) -> bool:
        # Основное тело и его тень: STIL/IDLE/HMOV/HHIT + (A|S) + '1'
        return tail[:4] in ("STIL", "IDLE", "HMOV", "HHIT") and tail[4:5] in ("A", "S") and tail[5:6] == "1"

    layer_cfg_map = {}
    layer_target_suffix_map = {}
    layer_keyframes_map = {}
    layer_mode_map = {}
    custom_layer_data_map = {}
    if selected_layers:
        for c_idx, item in enumerate(selected_layers):
            if item.get("enabled", True):
                sfx = str(item.get("suffix", "")).strip().upper()
                c_url = str(item.get("custom_data_url") or "").strip()
                if c_url:
                    full_d_seq = f"CUSTOM_{c_idx}_{sfx}"
                    custom_layer_data_map[full_d_seq] = c_url
                elif sfx:
                    full_d_seq = f"{d_uid}{sfx}"
                else:
                    continue

                layer_cfg_map[full_d_seq] = (
                    int(item.get("dx", 0)),
                    int(item.get("dy", 0)),
                    float(item.get("scale", 1.0) or 1.0),
                    float(item.get("rot", 0.0) or 0.0),
                )
                l_mode = str(item.get("layer_mode") or "cover").strip().lower()
                if l_mode in ("cover", "aura"):
                    layer_mode_map[full_d_seq] = l_mode
                t_sfx = str(item.get("target_suffix") or sfx).strip().upper()
                if t_sfx:
                    layer_target_suffix_map[full_d_seq] = t_sfx
                if isinstance(item.get("keyframes"), list) and item["keyframes"]:
                    layer_keyframes_map[full_d_seq] = item["keyframes"]

    def is_effect_seq(uid_prefix: str, seq_name_up: str) -> bool:
        if not seq_name_up.startswith(uid_prefix):
            return False
        tail = seq_name_up[len(uid_prefix):]
        return len(tail) >= 6 and not _is_unit_body_or_shadow_tail(tail)

    def _read_seq_frames(seq_off: int, seq_len: int) -> list[str]:
        if seq_off + 4 > len(anims_buf):
            return []
        sb = bytes(anims_buf[seq_off : seq_off + seq_len])
        cf = cue.read_u32(sb, 0)
        sp_loc = 4
        out_f = []
        for _ in range(cf):
            fn_l, sp_loc = cue.read_cstring(sb, sp_loc)
            out_f.append(fn_l.upper())
        return out_f

    count = cue.read_u32(idx_data, 0)
    raw_idx_entries = []
    all_img_entries = {}
    donor_seqs = {}
    target_existing_seqs = {}
    p = 4
    for _ in range(count):
        start = p
        fid = cue.read_u32(idx_data, p)
        p += 4
        name, p = cue.read_cstring(idx_data, p)
        off, length = struct.unpack_from("<II", idx_data, p)
        p += 8
        up = name.upper()
        raw_idx_entries.append((fid, up, off, length, bytes(idx_data[start:p])))

        if fid != 0xFFFFFFFF:
            all_img_entries[up] = (fid, off, length)
        else:
            if is_effect_seq(t_uid, up):
                target_existing_seqs[up] = (off, length)
            if d_uid and is_effect_seq(d_uid, up):
                if not layer_cfg_map or up in layer_cfg_map:
                    donor_seqs[up] = (off, length)

    z_prefix = f"Z{t_uid[-2:]}"

    # Полная очистка только при нажатии кнопки «Очистить» (d_uid == "" и нет загруженных с диска файлов)
    if not d_uid and not custom_layer_data_map:
        for fn in list(ff.files.keys()):
            up = fn.upper()
            if up.startswith(f"{t_uid}EF") or up.startswith(f"{t_uid}E") or up.startswith(z_prefix) or is_effect_seq(t_uid, up):
                del ff.files[fn]
        kept_records = [
            (up, raw_b)
            for _, up, _, _, raw_b in raw_idx_entries
            if not up.startswith(f"{t_uid}EF") and not up.startswith(f"{t_uid}E") and not up.startswith(z_prefix) and not is_effect_seq(t_uid, up)
        ]
        kept_records.sort(key=lambda x: x[0])
        new_idx = bytearray(struct.pack("<I", len(kept_records)))
        for _, raw_e in kept_records:
            new_idx += raw_e
        idx_rec["raw_block"] = new_idx
        idx_rec["size"] = len(new_idx)
        idx_rec["real_size"] = len(new_idx)
        ff.save(bat_path)
        if game_dir:
            wdt_path = Path(game_dir) / "Sounds" / "Battle.wdt"
            if wdt_path.exists():
                wdt = cue.BattleWdtHandler(wdt_path)
                if t_uid in wdt.units:
                    wdt.units[t_uid]["hit1_list"] = ""
                    wdt.save(wdt_path)
        return f"Эффекты атаки очищены для {t_uid}."

    if not donor_seqs and not custom_layer_data_map:
        raise RuntimeError(f"У донора {d_uid} не найдены слои эффектов.")

    # Заранее формируем список задач и определяем, какие именно целевые последовательности будут перезаписаны
    has_explicit_hit = any(
        k[len(d_uid):].startswith(("HEFFA1", "TUCHA1")) for k in donor_seqs
    )
    transfer_plan = []
    planned_targets = set()
    for old_sname, (old_soff, old_slen) in donor_seqs.items():
        orig_tail = old_sname[len(d_uid):]
        explicit_tail = layer_target_suffix_map.get(old_sname, "")
        target_tail = explicit_tail or orig_tail

        # Общий режим «Куда накладывать эффект попадания» применяем только если слот не переопределён вручную в списке
        if not explicit_tail or explicit_tail == orig_tail:
            is_hit_seq = orig_tail.startswith(("HEFFA1", "TUCHA1")) or (
                not has_explicit_hit and orig_tail.startswith("HMOVA2")
            )
            if is_hit_seq:
                if effect_placement == "target":
                    if orig_tail.endswith("D00"):
                        continue
                    target_tail = "TUCHA1B00"
                elif effect_placement == "area":
                    if orig_tail.endswith("D00"):
                        continue
                    target_tail = "HEFFA1B00"

        new_sname_up = f"{t_uid}{target_tail}".upper()
        if new_sname_up in planned_targets:
            continue
        planned_targets.add(new_sname_up)
        transfer_plan.append((old_sname, old_soff, old_slen, target_tail, new_sname_up))

    # Добавляем пользовательские эффекты, загруженные с диска (.gif / .png)
    for c_seq_key in custom_layer_data_map.keys():
        t_tail = layer_target_suffix_map.get(c_seq_key, "HMOVA2A00")
        new_sname_up = f"{t_uid}{t_tail}".upper()
        if new_sname_up in planned_targets:
            continue
        planned_targets.add(new_sname_up)
        transfer_plan.append((c_seq_key, 0, 0, t_tail, new_sname_up))

    # Находим кадры, которые использовались ТОЛЬКО в перезаписываемых слоях и больше нигде не нужны
    frames_in_replaced = set()
    for t_seq_up in planned_targets:
        if t_seq_up in target_existing_seqs:
            frames_in_replaced.update(_read_seq_frames(*target_existing_seqs[t_seq_up]))

    frames_still_needed = set()
    for fid_i, up_i, off_i, len_i, _ in raw_idx_entries:
        if fid_i == 0xFFFFFFFF and up_i not in planned_targets:
            frames_still_needed.update(_read_seq_frames(off_i, len_i))

    orphan_custom_frames = {
        fn for fn in (frames_in_replaced - frames_still_needed)
        if fn.startswith(f"{t_uid}E") or fn.startswith(z_prefix)
    }
    orphan_fids = {all_img_entries[fn][0] for fn in orphan_custom_frames if fn in all_img_entries}
    still_used_fids = {
        fid_i for fid_i, up_i, _, _, _ in raw_idx_entries
        if fid_i != 0xFFFFFFFF and up_i not in orphan_custom_frames
    }
    fids_to_drop = orphan_fids - still_used_fids

    for fn in list(ff.files.keys()):
        up = fn.upper()
        if up.startswith(z_prefix) or ff.files[fn] in fids_to_drop or up[:-4] in orphan_custom_frames:
            del ff.files[fn]

    kept_records = [
        (up, raw_b)
        for fid_i, up, _, _, raw_b in raw_idx_entries
        if not up.startswith(z_prefix)
        and up not in planned_targets
        and up not in orphan_custom_frames
    ]

    max_rec_id = max(ff.all_records.keys())
    need_recolor = (hue_deg != 0 or sat_pct != 100)
    h_shift = (hue_deg % 360) / 360.0
    s_mult = max(0.0, sat_pct / 100.0)
    recolored_fids = {}
    processed_atlases = {}
    kept_names_set = {r[0] for r in kept_records}
    next_atlas_num = 0
    while any(k.startswith(f"{t_uid}E{next_atlas_num:01d}") for k in kept_names_set):
        next_atlas_num += 1

    copied_names = []

    for old_sname, old_soff, old_slen, target_tail, new_sname in transfer_plan:
        raw_dx, raw_dy, scale_val, raw_rot = layer_cfg_map.get(old_sname, (0, 0, 1.0, 0.0))
        keyframes_list = layer_keyframes_map.get(old_sname)
        custom_b64 = custom_layer_data_map.get(old_sname)
        is_aura = (layer_mode_map.get(old_sname, "cover") == "aura")
        is_d00 = target_tail.endswith("D00")
        dx_shift = -raw_dx if is_d00 else raw_dx
        dy_shift = raw_dy
        rot_deg = -raw_rot if is_d00 else raw_rot
        side_tag = "D" if is_d00 else ("A" if target_tail.endswith("A00") else "B")
        need_raster_xform = is_aura or bool(custom_b64) or bool(keyframes_list) or (abs(scale_val - 1.0) > 1e-4) or (abs(rot_deg) > 1e-4)

        seq_bytes = b"" if custom_b64 else bytes(anims_buf[old_soff : old_soff + old_slen])

        # Если загружен свой файл, режим «Аура», включён трекинг (keyframes), изменён размер или угол — собираем многокадровый атлас на чёрном фоне (0,0,0)
        if need_raster_xform:
            from parsers import OnTheFlyResourceManager, _render_bat_layer
            if "scaled_mgr" not in locals():
                scaled_mgr = OnTheFlyResourceManager()
                scaled_mgr._index_batunits(batunits_ff)

            if custom_b64:
                raw_b64_part = custom_b64.split(",", 1)[1] if "," in custom_b64 else custom_b64
                pil_src = Image.open(io.BytesIO(base64.b64decode(raw_b64_part)))
                raw_layer_frames = []
                for f_seq in ImageSequence.Iterator(pil_src):
                    fr_c = f_seq.convert("RGBA")
                    px_data = fr_c.load()
                    has_alpha = any(px_data[x, y][3] < 250 for y in range(0, fr_c.height, 4) for x in range(0, fr_c.width, 4))
                    if not has_alpha:
                        for y in range(fr_c.height):
                            for x in range(fr_c.width):
                                r, g, b, a = px_data[x, y]
                                if max(r, g, b) < 12:
                                    px_data[x, y] = (0, 0, 0, 0)
                    raw_layer_frames.append(fr_c)
            else:
                raw_layer_frames = _render_bat_layer(old_sname, scaled_mgr.bat_raw, {}, scaled_mgr.bat_slices, is_effect=True)

            # В режиме «Аура» готовим маски силуэта целевого юнита (800x600), чтобы вырезать его контур чёрным фоном
            aura_unit_masks = []
            if is_aura:
                act_4 = target_tail[:4] if len(target_tail) >= 4 else "STIL"
                if act_4 not in ("STIL", "IDLE", "HMOV", "HHIT"):
                    act_4 = "STIL"
                side_3 = "D00" if is_d00 else "A00"
                cand_body_seqs = [
                    f"{t_uid}{act_4}A1{side_3}",
                    f"{t_uid}STILA1{side_3}",
                    f"{t_uid}IDLEA1{side_3}",
                    f"{t_uid}HMOVA1{side_3}",
                ]
                unit_body_frames = []
                for b_seq in cand_body_seqs:
                    if b_seq in scaled_mgr.bat_slices:
                        unit_body_frames = _render_bat_layer(b_seq, scaled_mgr.bat_raw, {}, scaled_mgr.bat_slices, is_effect=False)
                        if unit_body_frames:
                            break
                for u_fr in unit_body_frames:
                    u_rgba = u_fr.convert("RGBA")
                    if u_rgba.size != (800, 600):
                        u_800 = Image.new("RGBA", (800, 600), (0, 0, 0, 0))
                        u_800.paste(u_rgba, (0, 0))
                        u_rgba = u_800
                    aura_unit_masks.append(u_rgba.getchannel("A").point(lambda v: 255 if v >= 128 else 0))

            if raw_layer_frames:
                scaled_frames_800 = []
                n_eff = len(raw_layer_frames)
                out_count = max(len(keyframes_list) if keyframes_list else n_eff, len(aura_unit_masks) if is_aura else 0)

                for out_i in range(out_count):
                    src_i = out_i % n_eff
                    fr_rgba = raw_layer_frames[src_i].convert("RGBA")
                    if fr_rgba.size != (800, 600):
                        base_800 = Image.new("RGBA", (800, 600), (0, 0, 0, 0))
                        base_800.paste(fr_rgba, (0, 0))
                        fr_rgba = base_800

                    if keyframes_list:
                        kf = keyframes_list[out_i % len(keyframes_list)]
                        k_dx = int(kf.get("dx", 0))
                        k_dy = int(kf.get("dy", 0))
                        k_rot = float(kf.get("rot", 0.0) or 0.0)
                        k_sc = float(kf.get("scale", 1.0) or 1.0)
                        cur_dx = -k_dx if is_d00 else k_dx
                        cur_dy = k_dy
                        cur_rot = -k_rot if is_d00 else k_rot
                        cur_sc = max(0.1, k_sc)
                    else:
                        cur_dx, cur_dy, cur_rot, cur_sc = dx_shift, dy_shift, rot_deg, scale_val

                    nw = max(1, int(round(800 * cur_sc)))
                    nh = max(1, int(round(600 * cur_sc)))
                    paste_x = 400 - (nw // 2) + cur_dx
                    paste_y = 300 - (nh // 2) + cur_dy

                    # Композитим на сплошной чёрный фон (0,0,0), как в родных аддитивных атласах Disciples II
                    black_bg = Image.new("RGBA", (800, 600), (0, 0, 0, 255))
                    fr_rgb = Image.alpha_composite(black_bg, fr_rgba).convert("RGB")

                    if abs(cur_rot) > 1e-4:
                        # В PIL положительный угол крутит против часовой стрелки, в CSS rotate() — по часовой (-cur_rot)
                        fr_rgb = fr_rgb.rotate(-cur_rot, resample=Image.Resampling.BICUBIC, expand=False, center=(400, 300), fillcolor=(0, 0, 0))
                    resized_fr = fr_rgb if (nw == 800 and nh == 600) else fr_rgb.resize((nw, nh), Image.Resampling.LANCZOS)
                    canv_800 = Image.new("RGB", (800, 600), (0, 0, 0))
                    canv_800.paste(resized_fr, (paste_x, paste_y))

                    # Если включён режим «Аура» — затираем силуэт юнита сплошным чёрным (0, 0, 0)
                    if is_aura and aura_unit_masks:
                        u_mask = aura_unit_masks[out_i % len(aura_unit_masks)]
                        canv_800.paste((0, 0, 0), (0, 0), u_mask)

                    scaled_frames_800.append(canv_800)

                # Нарезаем плотные прямоугольники кадров и упаковываем сеткой <= 1024x1024 (лимит текстур DirectDraw в Disciples II)
                cropped_list = []
                max_single_w = 4
                for sfr in scaled_frames_800:
                    bbox = sfr.getbbox()
                    if bbox:
                        bx0, by0, bx1, by1 = bbox
                    else:
                        bx0, by0, bx1, by1 = 0, 0, 4, 4
                    cw_f, ch_f = max(1, bx1 - bx0), max(1, by1 - by0)
                    if cw_f > 800:
                        cw_f = 800
                        bx1 = bx0 + 800
                    if ch_f > 600:
                        ch_f = 600
                        by1 = by0 + 600
                    cropped_list.append((bx0, by0, cw_f, ch_f, sfr.crop((bx0, by0, bx1, by1))))
                    if cw_f > max_single_w:
                        max_single_w = cw_f

                max_row_w = min(1024, max(512, max_single_w))
                max_sheet_h = 1024

                # Разбиваем кадры на листы строго <= 1024x1024 (как в эталоне D2: <SEQ>.PNG, <SEQ>_1.PNG...)
                pages = []
                cur_x = 0
                cur_y = 0
                row_h = 0
                page_w = 4
                page_items = []
                for bx0, by0, cw_f, ch_f, c_im in cropped_list:
                    if cur_x > 0 and cur_x + cw_f > max_row_w:
                        cur_x = 0
                        cur_y += row_h
                        row_h = 0
                    if page_items and cur_y + max(row_h, ch_f) > max_sheet_h:
                        pages.append((page_w, max(4, cur_y + row_h), page_items))
                        cur_x = 0
                        cur_y = 0
                        row_h = 0
                        page_w = 4
                        page_items = []
                    page_items.append((bx0, by0, cur_x, cur_y, cw_f, ch_f, c_im))
                    cur_x += cw_f
                    if cur_x > page_w:
                        page_w = cur_x
                    if ch_f > row_h:
                        row_h = ch_f
                if page_items:
                    pages.append((page_w, max(4, cur_y + row_h), page_items))

                eff_letters = "EFGHIJKLMNOPQRSTUVWXYZ"
                eff_tag = "E"
                for ch_cand in eff_letters:
                    if not any(k.startswith(f"{t_uid}{ch_cand}") and len(k) == len(t_uid) + 3 for k in kept_names_set):
                        eff_tag = ch_cand
                        break

                new_seq_block = bytearray(struct.pack("<I", len(cropped_list)))
                global_f_idx = 0

                for page_idx, (atlas_w, atlas_h, placements) in enumerate(pages):
                    sheet = Image.new("RGB", (atlas_w, atlas_h), (0, 0, 0))
                    for bx0, by0, sx0, sy0, cw_f, ch_f, c_im in placements:
                        sheet.paste(c_im, (sx0, sy0))

                    master_q = sheet.quantize(colors=255, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
                    q_pal = master_q.getpalette() or ([0] * 768)
                    pal_rgb = [0, 0, 0] + q_pal[:255 * 3]
                    if len(pal_rgb) < 768:
                        pal_rgb.extend([0] * (768 - len(pal_rgb)))
                    if need_recolor:
                        for idx_p in range(1, 256):
                            nr, ng, nb = _shift_rgb_color(pal_rgb[idx_p * 3], pal_rgb[idx_p * 3 + 1], pal_rgb[idx_p * 3 + 2], h_shift, s_mult)
                            pal_rgb[idx_p * 3 : idx_p * 3 + 3] = [nr, ng, nb]

                    own_pal_rgba = bytearray(1024)
                    own_pal_rgba[0:4] = b"\x00\x00\x00\x77"
                    palette_entries = []
                    for ic in range(1, 256):
                        rc, gc_v, bc = pal_rgb[ic * 3 : ic * 3 + 3]
                        own_pal_rgba[ic * 4 : ic * 4 + 4] = bytes([rc, gc_v, bc, 0x77])
                        palette_entries.append((ic, rc, gc_v, bc))
                    base_pal = bytes(own_pal_rgba)

                    rgb_cache = {}
                    def _map_rgb_eff(r: int, g: int, b: int) -> int:
                        k = (r >> 1, g >> 1, b >> 1)
                        res = rgb_cache.get(k)
                        if res is not None:
                            return res
                        bi, bd = 1, 10**9
                        for ip, pr, pg, pb in palette_entries:
                            d = (r - pr) ** 2 + (g - pg) ** 2 + (b - pb) ** 2
                            if d < bd:
                                bd, bi = d, ip
                                if d == 0:
                                    break
                        rgb_cache[k] = bi
                        return bi

                    s_px = sheet.load()
                    out_p = Image.new("P", (atlas_w, atlas_h), 0)
                    out_p.putpalette(pal_rgb)
                    opx = out_p.load()
                    for yy in range(atlas_h):
                        for xx in range(atlas_w):
                            r, g, b = s_px[xx, yy]
                            if r > 8 or g > 8 or b > 8:
                                opx[xx, yy] = _map_rgb_eff(r, g, b)

                    png_buf = io.BytesIO()
                    out_p.save(png_buf, format="PNG")
                    raw_png = png_buf.getvalue()

                    max_rec_id += 1
                    use_fid = max_rec_id
                    new_rec = {
                        "unk1": 0, "id": use_fid, "size": len(raw_png),
                        "real_size": len(raw_png), "is_not_deleted": 1, "magic": 0,
                        "raw_block": bytearray(raw_png),
                    }
                    ff.record_list.append(new_rec)
                    ff.active_records[use_fid] = new_rec
                    ff.all_records[use_fid] = new_rec

                    atlas_png_name = f"{new_sname.upper()}.PNG" if page_idx == 0 else f"{new_sname.upper()}_{page_idx}.PNG"
                    ff.files[atlas_png_name] = use_fid

                    blk = bytearray(b"\x00\x2c\x01" + struct.pack("<II", atlas_w, atlas_h) + base_pal)
                    blk += struct.pack("<I", len(placements))
                    sub_names_created = []

                    for bx0, by0, sx0, sy0, cw_f, ch_f, _ in placements:
                        sub_nm = f"{t_uid}{eff_tag}{global_f_idx:02d}"
                        global_f_idx += 1
                        sub_names_created.append(sub_nm)
                        kept_names_set.add(sub_nm)
                        blk += sub_nm.encode("ascii") + b"\x00"
                        blk += struct.pack("<III", 1, 800, 600)
                        blk += struct.pack("<6I", bx0, by0, sx0, sy0, cw_f, ch_f)
                        new_seq_block += sub_nm.encode("ascii") + b"\x00"

                    new_off = len(img_buf)
                    img_buf += blk
                    for sub_nm in sub_names_created:
                        kept_records.append((
                            sub_nm,
                            struct.pack("<I", use_fid) + sub_nm.encode("ascii") + b"\x00" + struct.pack("<II", new_off, len(blk))
                        ))

                new_soff = len(anims_buf)
                anims_buf += new_seq_block
                kept_records.append((
                    new_sname.upper(),
                    struct.pack("<I", 0xFFFFFFFF) + new_sname.encode("ascii") + b"\x00" + struct.pack("<II", new_soff, len(new_seq_block))
                ))
                copied_names.append(new_sname.upper())
                continue

        if dx_shift == 0 and dy_shift == 0 and not need_recolor:
            new_soff = len(anims_buf)
            anims_buf += seq_bytes
            kept_records.append((
                new_sname,
                struct.pack("<I", 0xFFFFFFFF) + new_sname.encode("ascii") + b"\x00" + struct.pack("<II", new_soff, len(seq_bytes))
            ))
            copied_names.append(new_sname)
            continue

        cnt_f = cue.read_u32(seq_bytes, 0)
        sp = 4
        new_seq_block = bytearray(struct.pack("<I", cnt_f))

        for _ in range(cnt_f):
            fn_item, sp = cue.read_cstring(seq_bytes, sp)
            fn_up = fn_item.upper()
            if fn_up in all_img_entries:
                old_fid, old_off, old_len = all_img_entries[fn_up]
                atlas_key = (old_fid, side_tag, dx_shift, dy_shift, hue_deg, sat_pct)

                if atlas_key not in processed_atlases:
                    use_fid = old_fid
                    if need_recolor and old_fid in ff.active_records:
                        if old_fid in recolored_fids:
                            use_fid = recolored_fids[old_fid]
                        else:
                            orig_png = bytes(ff.active_records[old_fid]["raw_block"][:ff.active_records[old_fid]["size"]])
                            new_png = _recolor_png_plte_in_place(orig_png, hue_deg=hue_deg, sat_pct=sat_pct)
                            max_rec_id += 1
                            use_fid = max_rec_id
                            recolored_fids[old_fid] = use_fid
                            new_rec = {
                                "unk1": 0, "id": use_fid, "size": len(new_png),
                                "real_size": len(new_png), "is_not_deleted": 1, "magic": 0,
                                "raw_block": bytearray(new_png),
                            }
                            ff.record_list.append(new_rec)
                            ff.active_records[use_fid] = new_rec
                            ff.all_records[use_fid] = new_rec
                            ff.files[f"{t_uid}EF{use_fid:04d}.PNG"] = use_fid

                    blk = bytearray(img_buf[old_off : old_off + old_len])
                    if need_recolor and len(blk) >= 1035:
                        for idx_p in range(1, 256):
                            p_off = 11 + idx_p * 4
                            nr, ng, nb = _shift_rgb_color(blk[p_off], blk[p_off + 1], blk[p_off + 2], h_shift, s_mult)
                            blk[p_off], blk[p_off + 1], blk[p_off + 2] = nr, ng, nb

                    sub_name_map = {}
                    eff_letters = "EFGHIJKLMNOPQRSTUVWXYZ"
                    eff_tag = "E"
                    for ch_cand in eff_letters:
                        if not any(k.startswith(f"{t_uid}{ch_cand}") and len(k) == len(t_uid) + 3 for k in kept_names_set):
                            eff_tag = ch_cand
                            break
                    if len(blk) > 1039:
                        num_sub = struct.unpack_from("<I", blk, 1035)[0]
                        bp = 1039
                        for s_idx in range(num_sub):
                            s_nm, bp = cue.read_cstring(blk, bp)
                            s_up = s_nm.upper()
                            new_sub = f"{t_uid}{eff_tag}{s_idx:02d}"
                            sub_name_map[s_up] = new_sub

                            old_bytes_len = len(s_nm) + 1
                            new_b = new_sub.encode("ascii") + b"\x00"
                            blk = blk[:bp - old_bytes_len] + new_b + blk[bp:]
                            bp = (bp - old_bytes_len) + len(new_b)

                            n_rects, rw, rh = struct.unpack_from("<3I", blk, bp)
                            bp += 12
                            for _ in range(n_rects):
                                rdx, rdy, rsx, rsy, rrw, rrh = struct.unpack_from("<6I", blk, bp)
                                struct.pack_into("<2I", blk, bp, max(0, rdx + dx_shift), max(0, rdy + dy_shift))
                                bp += 24

                    new_off = len(img_buf)
                    img_buf += blk
                    for orig_sub_up, new_sub_nm in sub_name_map.items():
                        kept_names_set.add(new_sub_nm)
                        kept_records.append((
                            new_sub_nm,
                            struct.pack("<I", use_fid) + new_sub_nm.encode("ascii") + b"\x00" + struct.pack("<II", new_off, len(blk))
                        ))
                    processed_atlases[atlas_key] = sub_name_map

                sub_map = processed_atlases[atlas_key]
                shifted_name = sub_map.get(fn_up, fn_up)
            else:
                shifted_name = fn_up
            new_seq_block += shifted_name.encode("ascii") + b"\x00"

        new_soff = len(anims_buf)
        anims_buf += new_seq_block
        kept_records.append((
            new_sname.upper(),
            struct.pack("<I", 0xFFFFFFFF) + new_sname.encode("ascii") + b"\x00" + struct.pack("<II", new_soff, len(new_seq_block))
        ))
        copied_names.append(new_sname.upper())

    kept_records.sort(key=lambda x: x[0])
    new_idx = bytearray(struct.pack("<I", len(kept_records)))
    for _, raw_e in kept_records:
        new_idx += raw_e

    idx_rec["raw_block"] = new_idx
    idx_rec["size"] = len(new_idx)
    idx_rec["real_size"] = len(new_idx)
    img_rec["raw_block"] = img_buf
    img_rec["size"] = len(img_buf)
    img_rec["real_size"] = len(img_buf)
    anims_rec["raw_block"] = anims_buf
    anims_rec["size"] = len(anims_buf)
    anims_rec["real_size"] = len(anims_buf)

    ff.save(bat_path)
    del ff, idx_data, img_buf, anims_buf, kept_records, new_idx
    gc.collect()

    src_label = f"от {d_uid}" if d_uid else "из загруженных файлов"
    return f"Перенесены эффекты {src_label} в {t_uid}: {', '.join(copied_names)}"


def _render_iso_effect_layer(seq_name_up: str, i_img: bytes, i_anm: bytes, iff: cue.GraphicsFfHandler, iso_seqs: dict, iso_frames_meta: dict) -> list[Image.Image]:
    """Извлекает кадры слоя эффекта глобальной карты (STO20..7 / MOV20..7) из IsoUnit.ff."""
    seq_off = iso_seqs.get(seq_name_up)
    if seq_off is None or seq_off + 4 > len(i_anm):
        return []
    fc = cue.read_u32(i_anm, seq_off)
    sp = seq_off + 4
    f_names = []
    for _ in range(fc):
        fn_s, sp = cue.read_cstring(i_anm, sp)
        f_names.append(fn_s.upper())

    atlases: dict[int, Image.Image] = {}
    out_frames: list[Image.Image] = []
    for fn_up in f_names:
        meta = iso_frames_meta.get(fn_up)
        if not meta:
            continue
        f_id, f_off = meta
        if f_id not in iff.active_records:
            continue
        if f_id not in atlases:
            raw_p = bytes(iff.active_records[f_id]["raw_block"][:iff.active_records[f_id]["size"]])
            im_a = Image.open(io.BytesIO(raw_p)).convert("RGBA")
            apx = im_a.load()
            for yy in range(im_a.height):
                for xx in range(im_a.width):
                    r, g, b, a = apx[xx, yy]
                    mx = max(r, g, b)
                    if a == 0 or (r > 230 and b > 230 and g < 30) or mx < 10:
                        apx[xx, yy] = (0, 0, 0, 0)
                    else:
                        apx[xx, yy] = (r, g, b, min(255, mx))
            atlases[f_id] = im_a
        atlas = atlases[f_id]

        ptr = f_off + 1035
        if ptr + 4 > len(i_img):
            continue
        sub_cnt = struct.unpack_from("<I", i_img, ptr)[0]
        ptr += 4
        for s_i in range(sub_cnt):
            sub_nm, ptr = cue.read_cstring(i_img, ptr)
            pcnt, cw_f, ch_f = struct.unpack_from("<3I", i_img, ptr)
            ptr += 12
            if sub_nm.upper() == fn_up or s_i == 0:
                canv = Image.new("RGBA", (max(1, cw_f, 360), max(1, ch_f, 360)), (0, 0, 0, 0))
                for _ in range(pcnt):
                    dx, dy, sx, sy, pw, ph = struct.unpack_from("<6I", i_img, ptr)
                    ptr += 24
                    canv.paste(atlas.crop((sx, sy, sx + pw, sy + ph)), (dx, dy))
                if sub_nm.upper() == fn_up:
                    out_frames.append(canv)
                    break
            else:
                ptr += pcnt * 24
    return out_frames


def scan_iso_donor_effects(d_uid: str) -> list[dict]:
    """Сканирует слои эффектов глобальной карты (STO20..7, MOV20..7) у донора в IsoUnit.ff."""
    iso_ff_path = _get_isounit_ff()
    if not (iso_ff_path and os.path.exists(iso_ff_path) and d_uid):
        return []
    iff = cue.GraphicsFfHandler(Path(iso_ff_path))
    i_idx = bytes(iff.active_records[iff._find_system_file("INDEX.OPT")]["raw_block"])
    i_img = bytes(iff.active_records[iff._find_system_file("IMAGES.OPT")]["raw_block"])
    i_anm = bytes(iff.active_records[iff._find_system_file("ANIMS.OPT")]["raw_block"])

    iso_seqs, iso_frames_meta = {}, {}
    pi = 4
    for _ in range(cue.read_u32(i_idx, 0)):
        fid_i = cue.read_u32(i_idx, pi)
        nm_i, pi = cue.read_cstring(i_idx, pi + 4)
        off_i, _ = struct.unpack_from("<II", i_idx, pi)
        pi += 8
        up_i = nm_i.upper()
        if fid_i == 0xFFFFFFFF:
            iso_seqs[up_i] = off_i
        else:
            iso_frames_meta[up_i] = (fid_i, off_i)

    layers = []
    for up_seq, off_seq in sorted(iso_seqs.items()):
        if not up_seq.startswith(d_uid):
            continue
        tail = up_seq[len(d_uid):]
        if not (len(tail) == 5 and tail[:3] in ("STO", "MOV") and tail[3].isdigit() and int(tail[3]) >= 2 and tail[4] in "01234567"):
            continue
        f_cnt = cue.read_u32(i_anm, off_seq) if off_seq + 4 <= len(i_anm) else 0
        layer_frames = _render_iso_effect_layer(up_seq, i_img, i_anm, iff, iso_seqs, iso_frames_meta)
        data_url = ""
        if layer_frames:
            out_buf = io.BytesIO()
            if len(layer_frames) > 1:
                _save_webp_safe(layer_frames, out_buf, duration=95)
                data_url = "data:image/webp;base64," + base64.b64encode(out_buf.getvalue()).decode("ascii")
            else:
                layer_frames[0].save(out_buf, format="PNG")
                data_url = "data:image/png;base64," + base64.b64encode(out_buf.getvalue()).decode("ascii")
        layers.append({"seq_name": up_seq, "suffix": tail, "side": tail[4], "frames": f_cnt, "data_url": data_url})
    return layers


def transfer_iso_effect_in_isounit(
    target_uid: str,
    donor_uid: str,
    selected_layers: list | None = None,
    hue_deg: int = 0,
    sat_pct: int = 100,
) -> str:
    """Переносит или вшивает слои эффектов глобальной карты (STO20..7, MOV20..7) в IsoUnit.ff."""
    iso_ff_path = _get_isounit_ff()
    if not iso_ff_path or not os.path.exists(iso_ff_path):
        raise RuntimeError("Не найден IsoUnit.ff.")

    t_uid, d_uid = target_uid.strip().upper(), donor_uid.strip().upper()
    root_cfg.make_snapshot(f"BattleStudio ГК Эффект: {d_uid or 'FILE'} -> {t_uid}", "Эффекты ГК (IsoUnit.ff)", only_files=["Imgs/IsoUnit.ff"])

    import gc
    gc.collect()
    iso_path = Path(iso_ff_path)
    iff = cue.GraphicsFfHandler(iso_path)
    idx_rec = iff.active_records[iff._find_system_file("INDEX.OPT")]
    img_rec = iff.active_records[iff._find_system_file("IMAGES.OPT")]
    anims_rec = iff.active_records[iff._find_system_file("ANIMS.OPT")]

    idx_data = bytes(idx_rec["raw_block"][:idx_rec["size"]])
    img_buf = bytearray(img_rec["raw_block"][:img_rec["size"]])
    anims_buf = bytearray(anims_rec["raw_block"][:anims_rec["size"]])

    def _is_iso_eff_seq(uid_pref: str, seq_up: str) -> bool:
        tail = seq_up[len(uid_pref):] if seq_up.startswith(uid_pref) else ""
        return len(tail) == 5 and tail[:3] in ("STO", "MOV") and tail[3].isdigit() and int(tail[3]) >= 2 and tail[4] in "01234567"

    def _read_seq_frames(seq_off: int, seq_len: int) -> list[str]:
        if seq_off + 4 > len(anims_buf):
            return []
        sb = bytes(anims_buf[seq_off : seq_off + seq_len])
        sp_loc, out_f = 4, []
        for _ in range(cue.read_u32(sb, 0)):
            fn_l, sp_loc = cue.read_cstring(sb, sp_loc)
            out_f.append(fn_l.upper())
        return out_f

    raw_idx_entries, all_img_entries, iso_seqs_off, iso_frames_meta, target_existing_seqs = [], {}, {}, {}, {}
    p = 4
    for _ in range(cue.read_u32(idx_data, 0)):
        start = p
        fid = cue.read_u32(idx_data, p)
        name, p = cue.read_cstring(idx_data, p + 4)
        off, length = struct.unpack_from("<II", idx_data, p)
        p += 8
        up = name.upper()
        raw_idx_entries.append((fid, up, off, length, bytes(idx_data[start:p])))
        if fid != 0xFFFFFFFF:
            all_img_entries[up] = (fid, off, length)
            iso_frames_meta[up] = (fid, off)
        else:
            iso_seqs_off[up] = off
            if _is_iso_eff_seq(t_uid, up):
                target_existing_seqs[up] = (off, length)

    if not d_uid and not selected_layers:
        eff_seq_names = set(target_existing_seqs.keys())
        orphan_f = {fn for sl in target_existing_seqs.values() for fn in _read_seq_frames(*sl)}
        other_used_f = {fn for fid_i, up_i, off_i, len_i, _ in raw_idx_entries if fid_i == 0xFFFFFFFF and up_i not in eff_seq_names for fn in _read_seq_frames(off_i, len_i)}
        drop_frames = {fn for fn in (orphan_f - other_used_f) if fn.startswith(t_uid) or len(fn) <= 3}
        drop_fids = {all_img_entries[fn][0] for fn in drop_frames if fn in all_img_entries}
        still_fids = {fid_i for fid_i, up_i, _, _, _ in raw_idx_entries if fid_i != 0xFFFFFFFF and up_i not in drop_frames}
        for fn in list(iff.files.keys()):
            if iff.files[fn] in (drop_fids - still_fids) or fn.upper()[:-4] in drop_frames:
                del iff.files[fn]
        kept = sorted([(up, rb) for _, up, _, _, rb in raw_idx_entries if up not in eff_seq_names and up not in drop_frames], key=lambda x: x[0])
        new_idx = bytearray(struct.pack("<I", len(kept)))
        for _, rb in kept:
            new_idx += rb
        idx_rec["raw_block"] = new_idx
        idx_rec["size"] = idx_rec["real_size"] = len(new_idx)
        iff.save(iso_path)
        return f"Эффекты глобальной карты очищены для {t_uid}."

    plan, planned_targets = [], set()
    for c_idx, item in enumerate(selected_layers or []):
        if not item.get("enabled", True):
            continue
        sfx = str(item.get("suffix") or "").strip().upper()
        t_tail = str(item.get("target_suffix") or sfx).strip().upper()
        if not t_tail or t_tail.startswith("FILE:"):
            t_tail = "STO20"
        new_sname = f"{t_uid}{t_tail}"
        if new_sname not in planned_targets:
            planned_targets.add(new_sname)
            plan.append((c_idx, item, f"{d_uid}{sfx}", t_tail, new_sname))
    if not plan:
        raise RuntimeError("Не выбрано ни одного слоя эффекта ГК для вшивания.")

    frames_in_replaced = {fn for t_seq_up in planned_targets if t_seq_up in target_existing_seqs for fn in _read_seq_frames(*target_existing_seqs[t_seq_up])}
    frames_still_needed = {fn for fid_i, up_i, off_i, len_i, _ in raw_idx_entries if fid_i == 0xFFFFFFFF and up_i not in planned_targets for fn in _read_seq_frames(off_i, len_i)}
    orphan_frames = {fn for fn in (frames_in_replaced - frames_still_needed) if fn.startswith(t_uid) or len(fn) <= 3}
    orphan_fids = {all_img_entries[fn][0] for fn in orphan_frames if fn in all_img_entries}
    still_used_fids = {fid_i for fid_i, up_i, _, _, _ in raw_idx_entries if fid_i != 0xFFFFFFFF and up_i not in orphan_frames}
    for fn in list(iff.files.keys()):
        if iff.files[fn] in (orphan_fids - still_used_fids) or fn.upper()[:-4] in orphan_frames:
            del iff.files[fn]

    kept_records = [(up, rb) for _, up, _, _, rb in raw_idx_entries if up not in planned_targets and up not in orphan_frames]
    max_rec_id = max(iff.all_records.keys())
    need_recolor = (hue_deg != 0 or sat_pct != 100)
    h_shift, s_mult = (hue_deg % 360) / 360.0, max(0.0, sat_pct / 100.0)
    kept_names_set = {r[0] for r in kept_records}
    copied_names = []

    for c_idx, item, old_sname, t_tail, new_sname in plan:
        dx_shift, dy_shift = int(item.get("dx", 0) or 0), int(item.get("dy", 0) or 0)
        scale_val, rot_deg = float(item.get("scale", 1.0) or 1.0), float(item.get("rot", 0.0) or 0.0)
        keyframes_list = item.get("keyframes") if isinstance(item.get("keyframes"), list) else None
        custom_b64 = str(item.get("custom_data_url") or "").strip()

        if custom_b64:
            pil_src = Image.open(io.BytesIO(base64.b64decode(custom_b64.split(",", 1)[1] if "," in custom_b64 else custom_b64)))
            raw_layer_frames = []
            for f_seq in ImageSequence.Iterator(pil_src):
                fr_c = f_seq.convert("RGBA")
                px_data = fr_c.load()
                if not any(px_data[x, y][3] < 250 for y in range(0, fr_c.height, 4) for x in range(0, fr_c.width, 4)):
                    for y in range(fr_c.height):
                        for x in range(fr_c.width):
                            r, g, b, a = px_data[x, y]
                            if max(r, g, b) < 12 or (r > 230 and b > 230 and g < 30):
                                px_data[x, y] = (0, 0, 0, 0)
                raw_layer_frames.append(fr_c)
        else:
            raw_layer_frames = _render_iso_effect_layer(old_sname, bytes(img_buf), bytes(anims_buf), iff, iso_seqs_off, iso_frames_meta)
        if not raw_layer_frames:
            continue

        n_eff = len(raw_layer_frames)
        out_count = len(keyframes_list) if keyframes_list else n_eff
        cropped_list = []
        for out_i in range(out_count):
            fr_rgba = raw_layer_frames[out_i % n_eff].convert("RGBA")
            if fr_rgba.size != (360, 360):
                b360 = Image.new("RGBA", (360, 360), (0, 0, 0, 0))
                b360.paste(fr_rgba, ((360 - fr_rgba.width) // 2, (360 - fr_rgba.height) // 2))
                fr_rgba = b360
            kf = keyframes_list[out_i % len(keyframes_list)] if keyframes_list else None
            cur_dx = int(kf.get("dx", 0)) if kf else dx_shift
            cur_dy = int(kf.get("dy", 0)) if kf else dy_shift
            cur_rot = float(kf.get("rot", 0.0) or 0.0) if kf else rot_deg
            cur_sc = max(0.1, float(kf.get("scale", 1.0) or 1.0)) if kf else scale_val

            nw, nh = max(1, int(round(360 * cur_sc))), max(1, int(round(360 * cur_sc)))
            fr_rgb = Image.alpha_composite(Image.new("RGBA", (360, 360), (0, 0, 0, 255)), fr_rgba).convert("RGB")
            if abs(cur_rot) > 1e-4:
                fr_rgb = fr_rgb.rotate(-cur_rot, resample=Image.Resampling.BICUBIC, expand=False, center=(180, 180), fillcolor=(0, 0, 0))
            resized_fr = fr_rgb if (nw == 360 and nh == 360) else fr_rgb.resize((nw, nh), Image.Resampling.LANCZOS)
            canv_360 = Image.new("RGB", (360, 360), (0, 0, 0))
            canv_360.paste(resized_fr, (180 - (nw // 2) + cur_dx, 180 - (nh // 2) + cur_dy))
            bx0, by0, bx1, by1 = canv_360.getbbox() or (0, 0, 4, 4)
            cropped_list.append((bx0, by0, max(1, bx1 - bx0), max(1, by1 - by0), canv_360.crop((bx0, by0, bx1, by1))))

        pages, cur_x, cur_y, row_h, page_w, page_items = [], 0, 0, 0, 4, []
        for bx0, by0, cw_f, ch_f, c_im in cropped_list:
            if cur_x > 0 and cur_x + cw_f > 1024:
                cur_x, cur_y, row_h = 0, cur_y + row_h, 0
            if page_items and cur_y + max(row_h, ch_f) > 1024:
                pages.append((page_w, max(4, cur_y + row_h), page_items))
                cur_x, cur_y, row_h, page_w, page_items = 0, 0, 0, 4, []
            page_items.append((bx0, by0, cur_x, cur_y, cw_f, ch_f, c_im))
            cur_x += cw_f
            page_w, row_h = max(page_w, cur_x), max(row_h, ch_f)
        if page_items:
            pages.append((page_w, max(4, cur_y + row_h), page_items))

        _b36 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ_"
        def _next_short_subname() -> str:
            idx_num = len(kept_names_set)
            while True:
                c0 = _b36[idx_num % 37]
                c1 = _b36[(idx_num // 37) % 37]
                c2 = _b36[(idx_num // 1369) % 37]
                cand = f"{c0}{c1}{c2}"
                idx_num += 1
                if cand not in kept_names_set:
                    return cand

        new_seq_block = bytearray(struct.pack("<I", len(cropped_list)))
        for page_idx, (atlas_w, atlas_h, placements) in enumerate(pages):
            sheet = Image.new("RGB", (atlas_w, atlas_h), (0, 0, 0))
            for bx0, by0, sx0, sy0, cw_f, ch_f, c_im in placements:
                sheet.paste(c_im, (sx0, sy0))
            q_pal = sheet.quantize(colors=255, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE).getpalette() or ([0] * 768)
            pal_rgb = ([0, 0, 0] + q_pal[:255 * 3] + [0] * 768)[:768]
            if need_recolor:
                for idx_p in range(1, 256):
                    pal_rgb[idx_p * 3 : idx_p * 3 + 3] = list(_shift_rgb_color(pal_rgb[idx_p * 3], pal_rgb[idx_p * 3 + 1], pal_rgb[idx_p * 3 + 2], h_shift, s_mult))
            own_pal_rgba = bytearray(b"\x00\x00\x00\x77")
            palette_entries = []
            for ic in range(1, 256):
                rc, gc_v, bc = pal_rgb[ic * 3 : ic * 3 + 3]
                own_pal_rgba += bytes([rc, gc_v, bc, 0x77])
                palette_entries.append((ic, rc, gc_v, bc))
            rgb_cache = {}
            s_px = sheet.load()
            out_p = Image.new("P", (atlas_w, atlas_h), 0)
            out_p.putpalette(pal_rgb)
            opx = out_p.load()
            for yy in range(atlas_h):
                for xx in range(atlas_w):
                    r, g, b = s_px[xx, yy]
                    if r > 8 or g > 8 or b > 8:
                        k = (r >> 1, g >> 1, b >> 1)
                        bi = rgb_cache.get(k)
                        if bi is None:
                            bi = min(palette_entries, key=lambda it: (r - it[1]) ** 2 + (g - it[2]) ** 2 + (b - it[3]) ** 2)[0]
                            rgb_cache[k] = bi
                        opx[xx, yy] = bi
            png_buf = io.BytesIO()
            out_p.save(png_buf, format="PNG")
            raw_png = png_buf.getvalue()
            max_rec_id += 1
            use_fid = max_rec_id
            new_rec = {"unk1": 0, "id": use_fid, "size": len(raw_png), "real_size": len(raw_png), "is_not_deleted": 1, "magic": 0, "raw_block": bytearray(raw_png)}
            iff.record_list.append(new_rec)
            iff.active_records[use_fid] = iff.all_records[use_fid] = new_rec
            iff.files[f"{new_sname}.PNG" if page_idx == 0 else f"{new_sname}_{page_idx}.PNG"] = use_fid

            blk = bytearray(b"\x00\x2c\x01" + struct.pack("<II", atlas_w, atlas_h) + bytes(own_pal_rgba) + struct.pack("<I", len(placements)))
            sub_names = []
            for bx0, by0, sx0, sy0, cw_f, ch_f, _ in placements:
                sub_nm = _next_short_subname()
                sub_names.append(sub_nm)
                kept_names_set.add(sub_nm)
                blk += sub_nm.encode("ascii") + b"\x00" + struct.pack("<III6I", 1, 360, 360, bx0, by0, sx0, sy0, cw_f, ch_f)
                new_seq_block += sub_nm.encode("ascii") + b"\x00"
            new_off = len(img_buf)
            img_buf += blk
            for sub_nm in sub_names:
                kept_records.append((sub_nm, struct.pack("<I", use_fid) + sub_nm.encode("ascii") + b"\x00" + struct.pack("<II", new_off, len(blk))))

        new_soff = len(anims_buf)
        anims_buf += new_seq_block
        kept_records.append((new_sname, struct.pack("<I", 0xFFFFFFFF) + new_sname.encode("ascii") + b"\x00" + struct.pack("<II", new_soff, len(new_seq_block))))
        copied_names.append(new_sname)

    kept_records.sort(key=lambda x: x[0])
    new_idx = bytearray(struct.pack("<I", len(kept_records)))
    for _, rb in kept_records:
        new_idx += rb
    idx_rec["raw_block"], idx_rec["size"], idx_rec["real_size"] = new_idx, len(new_idx), len(new_idx)
    img_rec["raw_block"], img_rec["size"], img_rec["real_size"] = img_buf, len(img_buf), len(img_buf)
    anims_rec["raw_block"], anims_rec["size"], anims_rec["real_size"] = anims_buf, len(anims_buf), len(anims_buf)
    iff.save(iso_path)
    del iff, idx_data, img_buf, anims_buf, kept_records, new_idx
    gc.collect()
    return f"Перенесены эффекты ГК в {t_uid} (IsoUnit.ff): {', '.join(copied_names)}"


_ISO_EXE_ORIG_HEAD = bytes.fromhex("8b 44 24 04 8b 08 b8")
_ISO_EXE_PATCH_HEAD = bytes.fromhex("b0 01 c2 04 00 b8")
_ISO_EXE_TAIL = bytes.fromhex("33 d2 39 08")


def _find_iso_exe_sig(buf: bytes | bytearray, head: bytes) -> int:
    pos = 0
    while True:
        idx = buf.find(head, pos)
        if idx == -1 or idx + 15 > len(buf):
            return -1
        if buf[idx + 11 : idx + 15] == _ISO_EXE_TAIL:
            return idx
        pos = idx + 1


def check_iso_exe_patch_status() -> dict:
    """Проверяет, нужна ли разблокировка эффектов ГК в Discipl2.exe (учитывая кастомный mss32.dll)."""
    game_dir = _get_game_dir()
    if not game_dir:
        return {"ok": False, "status": "no_game_dir", "message": "Не задан путь к папке игры."}

    gpath = Path(game_dir)
    exe_path = gpath / "Discipl2.exe"
    if not exe_path.exists():
        return {"ok": False, "status": "no_exe", "message": "Не найден файл Discipl2.exe."}

    mss_path = gpath / "mss32.dll"
    if mss_path.exists():
        try:
            mss_size = mss_path.stat().st_size
            if mss_size > 1024 * 1024:
                return {"ok": True, "status": "modded"}
        except Exception:
            pass

    exe_bytes = exe_path.read_bytes()
    if _find_iso_exe_sig(exe_bytes, _ISO_EXE_PATCH_HEAD) != -1:
        return {"ok": True, "status": "already_patched"}
    if _find_iso_exe_sig(exe_bytes, _ISO_EXE_ORIG_HEAD) != -1:
        return {"ok": True, "status": "needs_patch"}
    return {"ok": True, "status": "unknown_exe"}


def apply_iso_exe_patch() -> dict:
    """Создаёт нулевой нестираемый бэкап Discipl2.exe и применяет 5-байтный патч разблокировки эффектов ГК."""
    st = check_iso_exe_patch_status()
    if st.get("status") in ("modded", "already_patched"):
        return {"ok": True, "status": st["status"], "message": "Патч не требуется."}
    if st.get("status") != "needs_patch":
        raise RuntimeError("Версия Discipl2.exe не поддерживается для автоматического патча эффектов глобальной карты.")

    game_dir = _get_game_dir()
    root_cfg.ensure_zero_backup(game_dir)

    exe_path = Path(game_dir) / "Discipl2.exe"
    data = bytearray(exe_path.read_bytes())
    off = _find_iso_exe_sig(data, _ISO_EXE_ORIG_HEAD)
    if off == -1:
        raise RuntimeError("Версия Discipl2.exe не поддерживается для автоматического патча эффектов глобальной карты.")

    data[off : off + 5] = bytes.fromhex("b0 01 c2 04 00")
    exe_path.write_bytes(data)
    return {"ok": True, "status": "patched", "message": "Патч Discipl2.exe успешно установлен (оригинал сохранён в нулевом бэкапе)."}


def delete_unit_animation_seq(target_uid: str, seq_name: str, domain: str = "battle") -> str:
    """Удаляет конкретную последовательность анимации (и её осиротевшие кадры) из BatUnits.ff или IsoUnit.ff."""
    uid = target_uid.strip().upper()
    s_name = seq_name.strip().upper()
    is_iso = (domain == "iso")
    ff_path_str = _get_isounit_ff() if is_iso else _get_batunits_ff()
    if not ff_path_str or not os.path.exists(ff_path_str):
        raise RuntimeError(f"Не найден архив {'IsoUnit.ff' if is_iso else 'BatUnits.ff'}.")

    rel_arc = "Imgs/IsoUnit.ff" if is_iso else "Imgs/BatUnits.ff"
    root_cfg.make_snapshot(
        f"BattleStudio Удаление: {s_name}",
        f"Удаление анимации {s_name} ({rel_arc})",
        only_files=[rel_arc],
    )

    import gc
    gc.collect()
    ff_path = Path(ff_path_str)
    ff = cue.GraphicsFfHandler(ff_path)
    idx_id = ff._find_system_file("INDEX.OPT")
    anims_id = ff._find_system_file("ANIMS.OPT")
    if not (idx_id and anims_id):
        raise RuntimeError("В архиве не найдены системные таблицы INDEX.OPT / ANIMS.OPT.")

    idx_rec = ff.active_records[idx_id]
    anims_rec = ff.active_records[anims_id]
    idx_data = bytes(idx_rec["raw_block"][:idx_rec["size"]])
    anims_buf = bytes(anims_rec["raw_block"][:anims_rec["size"]])

    def _read_seq_frames(seq_off: int, seq_len: int) -> list[str]:
        if seq_off + 4 > len(anims_buf):
            return []
        sb = anims_buf[seq_off : seq_off + seq_len]
        cf = cue.read_u32(sb, 0)
        sp_loc = 4
        out_f = []
        for _ in range(cf):
            fn_l, sp_loc = cue.read_cstring(sb, sp_loc)
            out_f.append(fn_l.upper())
        return out_f

    count = cue.read_u32(idx_data, 0)
    raw_entries = []
    all_img_fids = {}
    frames_in_target = set()
    p = 4
    found = False

    for _ in range(count):
        start = p
        fid = cue.read_u32(idx_data, p)
        p += 4
        name, p = cue.read_cstring(idx_data, p)
        off, length = struct.unpack_from("<II", idx_data, p)
        p += 8
        up = name.upper()
        raw_entries.append((fid, up, off, length, bytes(idx_data[start:p])))
        if fid != 0xFFFFFFFF:
            all_img_fids[up] = fid
        elif up == s_name:
            found = True
            frames_in_target.update(_read_seq_frames(off, length))

    if not found:
        del ff
        gc.collect()
        return f"Анимация {s_name} не найдена в архиве."

    frames_still_used = set()
    for fid, up, off, length, _ in raw_entries:
        if fid == 0xFFFFFFFF and up != s_name:
            frames_still_used.update(_read_seq_frames(off, length))

    # Удаляем только кадры этого юнита, которые больше нигде не используются
    orphan_frames = {
        fn for fn in (frames_in_target - frames_still_used)
        if fn.startswith(uid)
    }
    orphan_fids = {all_img_fids[fn] for fn in orphan_frames if fn in all_img_fids}
    still_used_fids = {
        fid for fid, up, _, _, _ in raw_entries
        if fid != 0xFFFFFFFF and up not in orphan_frames
    }
    fids_to_drop = orphan_fids - still_used_fids

    for fn in list(ff.files.keys()):
        up = fn.upper()
        if ff.files[fn] in fids_to_drop or up[:-4] in orphan_frames:
            del ff.files[fn]

    kept_records = [
        (up, raw_b)
        for _, up, _, _, raw_b in raw_entries
        if up != s_name and up not in orphan_frames
    ]
    kept_records.sort(key=lambda x: x[0])
    new_idx = bytearray(struct.pack("<I", len(kept_records)))
    for _, raw_e in kept_records:
        new_idx += raw_e

    idx_rec["raw_block"] = new_idx
    idx_rec["size"] = len(new_idx)
    idx_rec["real_size"] = len(new_idx)

    ff.save(ff_path)
    del ff, idx_data, anims_buf, kept_records, new_idx
    gc.collect()
    return f"Анимация {s_name} удалена!"


def inject_iso_unit_anims_to_isounit(
    target_uid: str,
    iso_slots_payload: dict,
    iso_scale: float = 0.42,
    off_x: int = 0,
    off_y: int = 0,
    keep_raw_pos: bool = False,
    shadow_offset_y: int = 0,
    shadow_type: str = "ground",
    iso_shadow_slots_payload: dict | None = None,
    shadow_offset_x: int = 0,
) -> str:
    """Упаковывает глобальные 3D-анимации (STOP0..7 и MOVE0..7) со всеми 8 направлениями и тенями в IsoUnit.ff."""
    iso_ff_path = _get_isounit_ff()
    if not iso_ff_path or not os.path.exists(iso_ff_path):
        raise RuntimeError("Не найден IsoUnit.ff. Проверьте путь к игре.")

    uid = target_uid.strip().upper()
    root_cfg.make_snapshot(
        f"BattleStudio ISO 3D: {uid}",
        "Анимации глобальной карты (IsoUnit.ff)",
        only_files=["Imgs/IsoUnit.ff"],
    )

    import gc
    gc.collect()
    iso_path = Path(iso_ff_path)
    ff = cue.GraphicsFfHandler(iso_path)
    idx_id = ff._find_system_file("INDEX.OPT")
    img_id = ff._find_system_file("IMAGES.OPT")
    anims_id = ff._find_system_file("ANIMS.OPT")
    if not (idx_id and img_id and anims_id):
        raise RuntimeError("В IsoUnit.ff не найдены системные таблицы INDEX/IMAGES/ANIMS.")

    idx_rec = ff.active_records[idx_id]
    img_rec = ff.active_records[img_id]
    anims_rec = ff.active_records[anims_id]

    idx_data = bytes(idx_rec["raw_block"][:idx_rec["size"]])
    img_buf = bytearray(img_rec["raw_block"][:img_rec["size"]])
    anims_buf = bytearray(anims_rec["raw_block"][:anims_rec["size"]])

    seqs_to_clear = set()
    for d_idx in range(8):
        seqs_to_clear.add(f"{uid}STOP{d_idx}")
        seqs_to_clear.add(f"{uid}SSTO{d_idx}")
        seqs_to_clear.add(f"{uid}MOVE{d_idx}")
        seqs_to_clear.add(f"{uid}SMOV{d_idx}")

    frame_prefixes = (f"{uid}ST", f"{uid}SS", f"{uid}MV", f"{uid}SM", f"{uid}SH")
    removed_fids = set()
    for fn in list(ff.files.keys()):
        up = fn.upper()
        if up.startswith(frame_prefixes) or up in seqs_to_clear:
            removed_fids.add(ff.files.pop(fn))

    still_used_fids = set(ff.files.values())
    for fid in (removed_fids - still_used_fids):
        if fid > 10:
            rec = ff.active_records.pop(fid, None)
            ff.all_records.pop(fid, None)
            if rec and rec in ff.record_list:
                ff.record_list.remove(rec)

    count = cue.read_u32(idx_data, 0)
    records = []
    p = 4
    for _ in range(count):
        start = p
        p += 4
        name, p = cue.read_cstring(idx_data, p)
        p += 8
        up = name.upper()
        if not up.startswith(frame_prefixes) and up not in seqs_to_clear:
            records.append((up, bytes(idx_data[start:p])))

    max_rec_id = max(ff.all_records.keys())
    cw, ch = 320, 320
    foot_x, foot_y = 160 + int(off_x), 185 + int(off_y)

    sh_pal_rgb = [255, 0, 255, 1, 0, 1] + ([0] * 762)
    sh_pal_rgba = bytearray(1024)
    sh_pal_rgba[0:4] = b"\xff\x00\xff\x77"
    sh_pal_rgba[4:8] = b"\x01\x00\x01\x77"
    sh_base_pal = bytes(sh_pal_rgba)

    summary = []
    for action_code in ("STOP", "MOVE"):
        dirs_map = iso_slots_payload.get(action_code) or {}
        if not dirs_map:
            continue
        body_tag = "ST" if action_code == "STOP" else "MV"
        shad_tag = "SS" if action_code == "STOP" else "SM"
        shad_seq_prefix = "SSTO" if action_code == "STOP" else "SMOV"

        for d_idx in range(8):
            raw_urls = dirs_map.get(str(d_idx)) or []
            if not raw_urls:
                continue

            clean_frames = []
            for u in raw_urls:
                b64 = u.split(",", 1)[1] if "," in u else u
                im = Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGBA")
                alpha = im.getchannel("A").point(lambda v: 255 if v >= 140 else 0)
                r_ch, g_ch, b_ch, _ = im.split()
                clean_frames.append(Image.merge("RGBA", (r_ch, g_ch, b_ch, alpha)))

            anchor = compute_union_anchor(clean_frames)
            base_anchor = compute_union_anchor([clean_frames[0]])
            fx, fy = base_anchor["foot_x"], base_anchor["foot_y"]
            ux0, uy0, ux1, uy1 = anchor["min_x"], anchor["min_y"], anchor["max_x"], anchor["max_y"]
            uw, uh = max(1, ux1 - ux0), max(1, uy1 - uy0)
            if keep_raw_pos:
                nw, nh = uw, uh
                cur_cw, cur_ch = clean_frames[0].size
                dx, dy = max(0, ux0), max(0, uy0)
                cur_foot_x, cur_foot_y = fx, fy
            else:
                nw = max(1, int(round(uw * iso_scale)))
                nh = max(1, int(round(uh * iso_scale)))
                cur_cw, cur_ch = cw, ch
                dx = max(0, int(round(foot_x + (ux0 - fx) * iso_scale)))
                dy = max(0, int(round(foot_y + (uy0 - fy) * iso_scale)))
                cur_foot_x, cur_foot_y = foot_x, foot_y

            prepared = []
            sheet = Image.new("RGB", (nw * len(clean_frames), nh), (0, 255, 0))
            for i, fr in enumerate(clean_frames):
                cropped = fr.crop((ux0, uy0, ux1, uy1))
                scaled = cropped if (nw == uw and nh == uh) else cropped.resize((nw, nh), Image.Resampling.NEAREST)
                prepared.append(scaled)
                sheet.paste(scaled.convert("RGB"), (i * nw, 0), scaled.getchannel("A"))

            master_q = sheet.quantize(colors=255, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
            q_pal = master_q.getpalette() or ([0] * 768)
            pal_rgb = [0, 255, 0] + q_pal[:255 * 3]
            if len(pal_rgb) < 768:
                pal_rgb.extend([0] * (768 - len(pal_rgb)))

            palette_entries = [
                (pal_rgb[ic * 3], pal_rgb[ic * 3 + 1], pal_rgb[ic * 3 + 2])
                for ic in range(1, 256)
            ]
            own_pal_rgba = bytearray(1024)
            for ic in range(256):
                rc, gc_v, bc = pal_rgb[ic * 3 : ic * 3 + 3]
                own_pal_rgba[ic * 4 : ic * 4 + 4] = bytes([rc, gc_v, bc, 0 if ic == 0 else 255])
            base_pal = bytes(own_pal_rgba)

            rgb_cache = {}
            def map_rgb(r: int, g: int, b: int) -> int:
                k = (r, g, b)
                if k in rgb_cache:
                    return rgb_cache[k]
                bi, bd = 1, 10**9
                for ip, (pr, pg, pb) in enumerate(palette_entries, start=1):
                    d = (r - pr) ** 2 + (g - pg) ** 2 + (b - pb) ** 2
                    if d < bd:
                        bd, bi = d, ip
                        if d == 0:
                            break
                rgb_cache[k] = bi
                return bi

            frame_names = []
            shadow_frame_names = []
            for f_i, scaled in enumerate(prepared):
                fn = f"{uid}{body_tag}{d_idx}F{f_i:02d}"
                frame_names.append(fn)

                s_px = scaled.load()
                out_p = Image.new("P", (nw, nh), 0)
                out_p.putpalette(pal_rgb)
                opx = out_p.load()
                for yy in range(nh):
                    for xx in range(nw):
                        r, g, b, a = s_px[xx, yy]
                        if a >= 128:
                            opx[xx, yy] = map_rgb(r, g, b)

                png_buf = io.BytesIO()
                out_p.save(png_buf, format="PNG")
                raw_png = png_buf.getvalue()

                max_rec_id += 1
                png_fid = max_rec_id
                new_rec = {
                    "unk1": 0, "id": png_fid, "size": len(raw_png),
                    "real_size": len(raw_png), "is_not_deleted": 1, "magic": 0,
                    "raw_block": bytearray(raw_png),
                }
                ff.record_list.append(new_rec)
                ff.active_records[png_fid] = new_rec
                ff.all_records[png_fid] = new_rec
                ff.files[f"{fn}.PNG"] = png_fid

                img_hdr = b"\x00\xff\x00" + struct.pack("<II", nw, nh) + base_pal
                img_body = (
                    struct.pack("<I", 1) + fn.encode("ascii") + b"\x00"
                    + struct.pack("<III", 1, cur_cw, cur_ch) + struct.pack("<6I", dx, dy, 0, 0, nw, nh)
                )
                blk = img_hdr + img_body
                img_off = len(img_buf)
                img_buf += blk
                records.append((
                    fn.upper(),
                    struct.pack("<I", png_fid) + fn.encode("ascii") + b"\x00" + struct.pack("<II", img_off, len(blk))
                ))

                # Отдельный кадр тени для SSTO0..7 / SMOV0..7
                sh_fn = f"{uid}{shad_tag}{d_idx}F{f_i:02d}"
                shadow_frame_names.append(sh_fn)
                raw_iso_sh_list = ((iso_shadow_slots_payload or {}).get(action_code) or {}).get(str(d_idx)) or []
                if f_i < len(raw_iso_sh_list) and raw_iso_sh_list[f_i]:
                    sh_off_x = int(shadow_offset_x) if keep_raw_pos else (int(round(foot_x - 240 * iso_scale)) + int(shadow_offset_x))
                    sh_off_y = int(shadow_offset_y) if keep_raw_pos else (int(round(foot_y - 240 * iso_scale)) + int(shadow_offset_y))
                    sh_rgba, sw, sh_h, sdx, sdy = _prepare_rendered_3d_shadow(
                        raw_iso_sh_list[f_i],
                        scale=(1.0 if keep_raw_pos else iso_scale),
                        offset_dx=sh_off_x,
                        offset_dy=sh_off_y,
                        clamp_cw=cur_cw,
                        clamp_ch=cur_ch,
                    )
                else:
                    fixed_gx = cur_cw // 2
                    fixed_gy = cur_ch // 2
                    is_fly_mode = (str(shadow_type).strip().lower() == "fly")
                    user_off_x = int(shadow_offset_x)
                    user_off_y = int(shadow_offset_y)
                    a_px = scaled.getchannel("A").load()

                    if not is_fly_mode:
                        squash_y = 0.28
                        shear_x = 0.34
                        pad_left = 8
                        pad_right = int(round(nh * shear_x)) + 8
                        sw = nw + pad_left + pad_right
                        sh_h = max(12, int(round(nh * squash_y)) + 14)
                        sh_rgba = Image.new("RGBA", (sw, sh_h), (0, 0, 0, 0))
                        sh_px = sh_rgba.load()

                        base_cx = pad_left + (nw // 2)
                        base_cy = 7
                        # Контактный контур самой модели в зоне круга (сжатый ближе к центру)
                        foot_top = int(nh * 0.72)
                        for px_x in range(nw):
                            for px_y in range(foot_top, nh):
                                if a_px[px_x, px_y] >= 128:
                                    rel_y = (px_y - foot_top) / max(1, (nh - foot_top))
                                    ex = pad_left + px_x
                                    ey = int(round(base_cy - 3 + rel_y * 6))
                                    for oy in (-1, 0, 1):
                                        for ox in (-1, 0, 1):
                                            tx, ty = ex + ox, ey + oy
                                            if 0 <= tx < sw and 0 <= ty < sh_h:
                                                if ((tx - base_cx) / 15.0) ** 2 + ((ty - base_cy) / 7.5) ** 2 <= 1.0:
                                                    sh_px[tx, ty] = (1, 0, 1, 255)

                        # Опрокидываем силуэт кадра от линии голеней (0.82 * nh), чтобы тень плотно стыковалась с ногами без зазора
                        anchor_line = int(nh * 0.82)
                        for px_x in range(nw):
                            for px_y in range(nh):
                                if a_px[px_x, px_y] >= 128:
                                    h_up = max(0, anchor_line - px_y)
                                    sx = int(round(pad_left + px_x + h_up * shear_x))
                                    sy = int(round(base_cy + h_up * squash_y))
                                    if 0 <= sx < sw and 0 <= sy < sh_h:
                                        sh_px[sx, sy] = (1, 0, 1, 255)
                                    if 0 <= sx + 1 < sw and 0 <= sy < sh_h:
                                        sh_px[sx + 1, sy] = (1, 0, 1, 255)

                        # Зашиваем внутренние 1px прогалы (прямые и диагональные мостики), сохраняя внешний контур
                        for _ in range(3):
                            bridges = []
                            for by in range(1, sh_h - 1):
                                for bx in range(1, sw - 1):
                                    if sh_px[bx, by][3] == 0:
                                        v_b = (sh_px[bx, by - 1][3] > 0 and sh_px[bx, by + 1][3] > 0)
                                        h_b = (sh_px[bx - 1, by][3] > 0 and sh_px[bx + 1, by][3] > 0)
                                        d1_b = (sh_px[bx - 1, by - 1][3] > 0 and sh_px[bx + 1, by + 1][3] > 0)
                                        d2_b = (sh_px[bx + 1, by - 1][3] > 0 and sh_px[bx - 1, by + 1][3] > 0)
                                        if v_b or h_b or d1_b or d2_b:
                                            bridges.append((bx, by))
                            if not bridges:
                                break
                            for bx, by in bridges:
                                sh_px[bx, by] = (1, 0, 1, 255)

                        sdx = max(0, min(cur_cw - sw, fixed_gx - base_cx + user_off_x))
                        sdy = max(0, min(cur_ch - sh_h, fixed_gy - base_cy + user_off_y))
                    else:
                        sw = max(4, nw - 4)
                        sh_h = max(4, int(round(nh * 0.38)))
                        sh_rgba = Image.new("RGBA", (sw, sh_h), (0, 0, 0, 0))
                        sh_px = sh_rgba.load()
                        scale_x = sw / float(max(1, nw))
                        for px_x in range(nw):
                            for px_y in range(nh):
                                if a_px[px_x, px_y] >= 128:
                                    sx = min(sw - 1, int(round(px_x * scale_x)))
                                    sy = int(round(px_y * 0.38))
                                    if 0 <= sx < sw and 0 <= sy < sh_h:
                                        sh_px[sx, sy] = (1, 0, 1, 255)
                        sdx = max(0, min(cur_cw - sw, dx + 2 + user_off_x))
                        sdy = max(0, min(cur_ch - sh_h, fixed_gy - (sh_h // 2) - 1 + user_off_y))
                sa_px = sh_rgba.getchannel("A").load()
                sh_p = Image.new("P", (sw, sh_h), 0)
                sh_p.putpalette(sh_pal_rgb)
                sopx = sh_p.load()
                for yy in range(sh_h):
                    for xx in range(sw):
                        if sa_px[xx, yy] >= 128:
                            sopx[xx, yy] = 1

                s_png_buf = io.BytesIO()
                sh_p.save(s_png_buf, format="PNG")
                s_raw_png = s_png_buf.getvalue()

                max_rec_id += 1
                s_fid = max_rec_id
                s_rec = {
                    "unk1": 0, "id": s_fid, "size": len(s_raw_png),
                    "real_size": len(s_raw_png), "is_not_deleted": 1, "magic": 0,
                    "raw_block": bytearray(s_raw_png),
                }
                ff.record_list.append(s_rec)
                ff.active_records[s_fid] = s_rec
                ff.all_records[s_fid] = s_rec
                ff.files[f"{sh_fn}.PNG"] = s_fid

                s_hdr = b"\x00\x80\x00" + struct.pack("<II", sw, sh_h) + sh_base_pal
                s_body = (
                    struct.pack("<I", 1) + sh_fn.encode("ascii") + b"\x00"
                    + struct.pack("<III", 1, cur_cw, cur_ch) + struct.pack("<6I", sdx, sdy, 0, 0, sw, sh_h)
                )
                s_blk = s_hdr + s_body
                s_off = len(img_buf)
                img_buf += s_blk
                records.append((
                    sh_fn.upper(),
                    struct.pack("<I", s_fid) + sh_fn.encode("ascii") + b"\x00" + struct.pack("<II", s_off, len(s_blk))
                ))

            use_pingpong = ((not keep_raw_pos) and action_code == "STOP" and len(frame_names) >= 3)
            seq_names = (frame_names + frame_names[-2:0:-1]) if use_pingpong else frame_names
            anim_blk = bytearray(struct.pack("<I", len(seq_names)))
            for fn in seq_names:
                anim_blk += fn.encode("ascii") + b"\x00"
            seq_off = len(anims_buf)
            anims_buf += anim_blk

            seq_title = f"{uid}{action_code}{d_idx}"
            records.append((
                seq_title.upper(),
                struct.pack("<I", 0xFFFFFFFF) + seq_title.encode("ascii") + b"\x00" + struct.pack("<II", seq_off, len(anim_blk))
            ))

            sh_seq_names = (shadow_frame_names + shadow_frame_names[-2:0:-1]) if use_pingpong else shadow_frame_names
            sh_anim_blk = bytearray(struct.pack("<I", len(sh_seq_names)))
            for sfn in sh_seq_names:
                sh_anim_blk += sfn.encode("ascii") + b"\x00"
            sh_seq_off = len(anims_buf)
            anims_buf += sh_anim_blk

            sh_seq_title = f"{uid}{shad_seq_prefix}{d_idx}"
            records.append((
                sh_seq_title.upper(),
                struct.pack("<I", 0xFFFFFFFF) + sh_seq_title.encode("ascii") + b"\x00" + struct.pack("<II", sh_seq_off, len(sh_anim_blk))
            ))

        summary.append(f"{action_code}0..7 + {shad_seq_prefix}0..7")

    records.sort(key=lambda x: x[0])
    new_idx = bytearray(struct.pack("<I", len(records)))
    for _, raw_e in records:
        new_idx += raw_e

    idx_rec["raw_block"] = new_idx
    idx_rec["size"] = len(new_idx)
    idx_rec["real_size"] = len(new_idx)
    img_rec["raw_block"] = img_buf
    img_rec["size"] = len(img_buf)
    img_rec["real_size"] = len(img_buf)
    anims_rec["raw_block"] = anims_buf
    anims_rec["size"] = len(anims_buf)
    anims_rec["real_size"] = len(anims_buf)

    ff.save(iso_path)
    del ff, idx_data, img_buf, anims_buf, records, new_idx
    gc.collect()
    return f"Успешно вшито в IsoUnit.ff для {uid}: {', '.join(summary)} (все 8 направлений)!"


def _normalize_audio_to_d2_wav(raw_bytes: bytes, filename: str = "") -> bytes:
    """Конвертирует любой загруженный WAV/OGG/MP3 в стандартный PCM 16-bit 22050Hz Mono WAV для Disciples II."""
    import wave
    import tempfile
    ext = os.path.splitext(filename.lower())[1]
    if ext == ".wav" and raw_bytes[:4] == b"RIFF":
        try:
            with wave.open(io.BytesIO(raw_bytes), "rb") as wf:
                if wf.getcomptype() == "NONE" and wf.getsampwidth() in (1, 2) and wf.getnchannels() in (1, 2):
                    return raw_bytes
        except Exception:
            pass

    import imageio_ffmpeg
    import subprocess
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    with tempfile.NamedTemporaryFile(suffix=ext or ".bin", delete=False) as tf_in:
        tf_in.write(raw_bytes)
        in_p = tf_in.name
    out_p = in_p + ".wav"
    try:
        subprocess.run(
            [ffmpeg_exe, "-y", "-i", in_p, "-acodec", "pcm_s16le", "-ar", "22050", "-ac", "1", out_p],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True
        )
        with open(out_p, "rb") as f:
            return f.read()
    finally:
        if os.path.exists(in_p):
            os.remove(in_p)
        if os.path.exists(out_p):
            os.remove(out_p)


def _parse_d2_lst_bytes(raw_bytes: bytes, lst_fname: str) -> list[str]:
    """Разбирает .LST из Battle.wdt / Midgard.wdt (бинарный c-string формат, текстовый или с длиной строки)."""
    import re
    stem = lst_fname[:-4].strip().upper() if lst_fname.strip().upper().endswith(".LST") else lst_fname.strip().upper()
    header_words = {w for w in re.split(r"[^A-Z0-9_]+", stem) if w}

    # 1. Пробуем точный бинарный формат Disciples II: <header_cstr\x00><uint32 count><item1\x00><item2\x00>...
    z0 = raw_bytes.find(b"\x00")
    if z0 != -1 and z0 + 5 <= len(raw_bytes):
        cnt = struct.unpack_from("<I", raw_bytes, z0 + 1)[0]
        if 1 <= cnt <= 64:
            p = z0 + 5
            parsed_exact = []
            ok_exact = True
            for _ in range(cnt):
                ez = raw_bytes.find(b"\x00", p)
                if ez == -1 or ez - p > 40:
                    ok_exact = False
                    break
                item = raw_bytes[p:ez].decode("ascii", errors="ignore").strip().upper()
                if item:
                    parsed_exact.append(item)
                p = ez + 1
            if ok_exact and parsed_exact:
                return parsed_exact

    # 2. Резервный разбор для нестандартных/текстовых .LST
    tokens = re.findall(rb"[A-Za-z0-9_.\-]{2,32}", raw_bytes)
    items = []
    seen = set()
    for tok in tokens:
        s = tok.decode("ascii", errors="ignore").strip().upper()
        s_stem = s[:-4] if s.endswith(".WAV") else s
        if not s_stem or s_stem == stem or s == lst_fname.strip().upper():
            continue
        if len(header_words) > 1 and not s.endswith(".WAV") and s_stem in header_words and not any(ch.isdigit() for ch in s_stem):
            continue
        if s not in seen:
            seen.add(s)
            items.append(s)
    return items


def _collect_all_lst_contents(snd_dir: Path) -> dict[str, list[str]]:
    """Собирает все .LST списки из Battle.wdt и Midgard.wdt с нормализацией имён."""
    lst_contents = {}
    if not snd_dir or not snd_dir.exists():
        return lst_contents
    for wdt_name in ("Battle.wdt", "Midgard.wdt"):
        wp = snd_dir / wdt_name
        if not wp.exists():
            continue
        try:
            wdt = cue.BattleWdtHandler(wp)
            for fname, rid in wdt.files.items():
                fn_up = fname.strip().upper()
                if fn_up.endswith(".LST") and rid in wdt.active_records:
                    rec = wdt.active_records[rid]
                    raw_b = bytes(rec["raw_block"][:rec["size"]])
                    parsed = _parse_d2_lst_bytes(raw_b, fn_up)
                    if parsed or fn_up not in lst_contents:
                        lst_contents[fn_up] = parsed
        except Exception:
            continue
    return lst_contents


def get_unit_sound_profile(target_uid: str) -> dict:
    """Читает профиль звуков юнита из Battle.wdt (.LST) и список звуков из Battle.wdb / Midgard.wdb."""
    game_dir = _get_game_dir()
    if not game_dir:
        raise RuntimeError("Не задан путь к игре.")
    snd_dir = Path(game_dir) / "Sounds"
    wdt_path = snd_dir / "Battle.wdt"
    if not wdt_path.exists():
        raise RuntimeError(f"Не найден файл {wdt_path}")

    uid = target_uid.strip().upper()
    wdt = cue.BattleWdtHandler(wdt_path)
    raw_u = wdt.units.get(uid) or {}

    entry = {
        "uid": uid,
        "attack_list": str(raw_u.get("attack_list") or "").strip().upper(),
        "hit1_list": str(raw_u.get("hit1_list") or "").strip().upper(),
        "hit2_list": str(raw_u.get("hit2_list") or "").strip().upper(),
        "damaged_list": str(raw_u.get("damaged_list") or "").strip().upper(),
        "walk_list": str(raw_u.get("walk_list") or "").strip().upper(),
        "begin_atk": raw_u.get("begin_atk", 1),
        "end_atk": raw_u.get("end_atk", 2),
        "begin_hit": raw_u.get("begin_hit", 1),
        "end_hit": raw_u.get("end_hit", 0),
    }

    wdb_sounds_set = set()
    for wdb_name in ("Battle.wdb", "Midgard.wdb", "AudioRgn.wdb"):
        wp = snd_dir / wdb_name
        if wp.exists():
            try:
                wdb = cue.MidgardWdbHandler(wp)
                for e in wdb.entries:
                    nm = e["name"].strip().upper()
                    if nm:
                        wdb_sounds_set.add(nm)
            except Exception:
                continue
    wdb_sounds = sorted(wdb_sounds_set)

    lst_contents = _collect_all_lst_contents(snd_dir)

    midgard_voices = []
    mid_path = snd_dir / "Midgard.wdb"
    if mid_path.exists():
        mwdb = cue.MidgardWdbHandler(mid_path)
        for e in mwdb.entries:
            nm = e["name"].strip().upper()
            if nm.startswith(uid):
                midgard_voices.append(nm)
        midgard_voices.sort()

    all_suggestions = sorted(set(list(lst_contents.keys()) + wdb_sounds))
    return {
        "ok": True,
        "uid": uid,
        "entry": entry,
        "lst_contents": lst_contents,
        "wdb_sounds": wdb_sounds,
        "suggestions": all_suggestions,
        "midgard_voices": midgard_voices,
    }


def save_unit_sound_profile(
    target_uid: str,
    entry_updates: dict,
    uploaded_wavs: dict | None = None,
    midgard_uploads: dict | None = None,
    midgard_deleted: list | None = None,
) -> str:
    """Сохраняет звуки в Battle.wdb / Battle.wdt и реплики лидера в Midgard.wdb."""
    game_dir = _get_game_dir()
    if not game_dir:
        raise RuntimeError("Не задан путь к игре.")
    wdt_path = Path(game_dir) / "Sounds" / "Battle.wdt"
    wdb_path = Path(game_dir) / "Sounds" / "Battle.wdb"
    mid_path = Path(game_dir) / "Sounds" / "Midgard.wdb"
    if not wdt_path.exists():
        raise RuntimeError(f"Не найден файл {wdt_path}")

    uid = target_uid.strip().upper()
    only_files = ["Sounds/Battle.wdt"]
    if uploaded_wavs and wdb_path.exists():
        only_files.append("Sounds/Battle.wdb")
    if (midgard_uploads or midgard_deleted) and mid_path.exists():
        only_files.append("Sounds/Midgard.wdb")
    root_cfg.make_snapshot(
        f"BattleStudio Звуки: {uid}",
        "Редактирование звуков и реплик (Battle.wdt / Battle.wdb / Midgard.wdb)",
        only_files=only_files,
    )

    mid_msg = ""
    if (midgard_uploads or midgard_deleted) and mid_path.exists():
        mwdb = cue.MidgardWdbHandler(mid_path)
        del_set = {str(x).strip().upper() for x in (midgard_deleted or []) if str(x).strip()}
        if del_set:
            kept = []
            for e in mwdb.entries:
                if e["name"].strip().upper() in del_set:
                    rid = e["rec_id"]
                    rec = mwdb.active_records.pop(rid, None)
                    mwdb.all_records.pop(rid, None)
                    if rec and rec in mwdb.record_list:
                        mwdb.record_list.remove(rec)
                else:
                    kept.append(e)
            mwdb.entries = kept

        max_mid_id = max(mwdb.all_records.keys()) if mwdb.all_records else 1
        added_mid = []
        for v_name_raw, file_info in (midgard_uploads or {}).items():
            v_name = str(v_name_raw).strip().upper()
            if v_name.endswith(".WAV"):
                v_name = v_name[:-4]
            v_name = v_name[:19]
            if not v_name:
                continue
            b64_str = str(file_info.get("b64", ""))
            if "," in b64_str:
                b64_str = b64_str.split(",", 1)[1]
            raw_audio = base64.b64decode(b64_str)
            wav_bytes = _normalize_audio_to_d2_wav(raw_audio, str(file_info.get("filename", "voice.wav")))

            existing = next((e for e in mwdb.entries if e["name"].strip().upper() == v_name), None)
            if existing and existing["rec_id"] in mwdb.active_records:
                rec = mwdb.active_records[existing["rec_id"]]
                rec["raw_block"] = bytearray(wav_bytes)
                rec["size"] = len(wav_bytes)
                rec["real_size"] = len(wav_bytes)
            else:
                max_mid_id += 1
                new_rec = {
                    "unk1": 0, "id": max_mid_id,
                    "size": len(wav_bytes), "real_size": len(wav_bytes),
                    "is_not_deleted": 1, "magic": 0,
                    "raw_block": bytearray(wav_bytes),
                }
                mwdb.record_list.append(new_rec)
                mwdb.active_records[max_mid_id] = new_rec
                mwdb.all_records[max_mid_id] = new_rec
                padded_name = v_name.encode("ascii")[:19].ljust(20, b"\x00")
                mwdb.entries.append({"rec_id": max_mid_id, "name": v_name, "raw_name": padded_name})
            added_mid.append(v_name)
        mwdb.save(mid_path)
        mid_msg = f" | Midgard.wdb: обновлено {len(added_mid)}, удалено {len(del_set)}"

    added_wavs = []
    if uploaded_wavs and wdb_path.exists():
        wdb = cue.MidgardWdbHandler(wdb_path)
        max_id = max(wdb.all_records.keys()) if wdb.all_records else 1
        for snd_name_raw, file_info in uploaded_wavs.items():
            snd_name = str(snd_name_raw).strip().upper()
            if snd_name.endswith(".WAV"):
                snd_name = snd_name[:-4]
            snd_name = snd_name[:19]
            if not snd_name:
                continue
            b64_str = str(file_info.get("b64", ""))
            if "," in b64_str:
                b64_str = b64_str.split(",", 1)[1]
            raw_audio = base64.b64decode(b64_str)
            wav_bytes = _normalize_audio_to_d2_wav(raw_audio, str(file_info.get("filename", "sound.wav")))

            existing = next((e for e in wdb.entries if e["name"].strip().upper() == snd_name), None)
            if existing and existing["rec_id"] in wdb.active_records:
                rec = wdb.active_records[existing["rec_id"]]
                rec["raw_block"] = bytearray(wav_bytes)
                rec["size"] = len(wav_bytes)
                rec["real_size"] = len(wav_bytes)
            else:
                max_id += 1
                new_rec = {
                    "unk1": 0, "id": max_id,
                    "size": len(wav_bytes), "real_size": len(wav_bytes),
                    "is_not_deleted": 1, "magic": 0,
                    "raw_block": bytearray(wav_bytes),
                }
                wdb.record_list.append(new_rec)
                wdb.active_records[max_id] = new_rec
                wdb.all_records[max_id] = new_rec
                padded_name = snd_name.encode("ascii")[:19].ljust(20, b"\x00")
                wdb.entries.append({"rec_id": max_id, "name": snd_name, "raw_name": padded_name})
            added_wavs.append(snd_name)
        wdb.save(wdb_path)

    wdt = cue.BattleWdtHandler(wdt_path)
    raw_id = wdt.units[uid]["raw_id"] if uid in wdt.units else wdt._encode_raw_uid(uid)
    cur = wdt.units.get(uid) or {
        "raw_id": raw_id,
        "attack_list": "", "begin_atk": 1, "end_atk": 2,
        "hit1_list": "", "begin_hit": 1, "end_hit": 0,
        "hit2_list": "", "damaged_list": "", "walk_list": "",
    }
    lst_updates = entry_updates.get("_lst_edits") or {}
    for k in ("attack_list", "hit1_list", "hit2_list", "damaged_list", "walk_list"):
        if k in entry_updates:
            val = str(entry_updates[k]).strip().upper()
            cur[k] = val
            if val and not val.endswith(".LST"):
                lst_name = f"{val[:8]}.LST"
                cur[k] = lst_name
                lst_updates[lst_name] = [val if val.endswith(".WAV") else f"{val}.WAV"]

    for lst_name_raw, wav_list in lst_updates.items():
        lst_name = str(lst_name_raw).strip().upper()
        if not lst_name.endswith(".LST"):
            lst_name += ".LST"
        clean_wavs = []
        for w in (wav_list or []):
            wu = str(w).strip().upper()
            if wu.endswith(".WAV"):
                wu = wu[:-4]
            if wu:
                clean_wavs.append(wu)
        if not clean_wavs:
            raise RuntimeError(f"Список {lst_name} пуст! Добавьте в него хотя бы один WAV перед сохранением.")
        lst_stem = lst_name[:-4].lower()
        lst_buf = bytearray(lst_stem.encode("ascii") + b"\x00" + struct.pack("<I", len(clean_wavs)))
        for wu in clean_wavs:
            lst_buf += wu.encode("ascii") + b"\x00"
        lst_body = bytes(lst_buf)
        padded_cap = max(264, len(lst_body) + 16)
        padded_block = bytearray(lst_body.ljust(padded_cap, b"\x00"))
        if lst_name in wdt.files and wdt.files[lst_name] in wdt.active_records:
            rec = wdt.active_records[wdt.files[lst_name]]
            rec["raw_block"] = padded_block
            rec["size"] = len(lst_body)
            rec["real_size"] = padded_cap
        else:
            new_fid = max(wdt.all_records.keys()) + 1
            nrec = {
                "unk1": 0, "id": new_fid,
                "size": len(lst_body), "real_size": padded_cap,
                "is_not_deleted": 1, "magic": 0,
                "raw_block": padded_block,
            }
            wdt.record_list.append(nrec)
            wdt.active_records[new_fid] = nrec
            wdt.all_records[new_fid] = nrec
            wdt.files[lst_name] = new_fid

    for k in ("begin_atk", "end_atk", "begin_hit", "end_hit"):
        if k in entry_updates:
            cur[k] = int(entry_updates[k])
    wdt.units[uid] = cur
    wdt.save(wdt_path)

    extra = f" (в Battle.wdb добавлены WAV: {', '.join(added_wavs)})" if added_wavs else ""
    return f"Звуки юнита {uid} сохранены в Battle.wdt{extra}{mid_msg}!"

def _frames_to_transparent_gif(frames: list[Image.Image], target_size: tuple[int, int], duration_ms: int = 90) -> bytes:
    """Упаковывает список RGBA-кадров в GIF с прозрачным фоном заданного размера (800x600 или 360x360)."""
    tw, th = target_size
    aligned = []
    for fr in frames:
        if fr.size == (tw, th):
            canv = fr.convert("RGBA")
        else:
            canv = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
            ox = (tw - fr.width) // 2
            oy = (th - fr.height) // 2
            canv.paste(fr.convert("RGBA"), (ox, oy))
        alpha_ch = canv.getchannel("A")
        p_canv = canv.convert("P", palette=Image.ADAPTIVE, colors=255)
        p_canv.paste(255, mask=alpha_ch.point(lambda a: 255 if a < 128 else 0))
        aligned.append(p_canv)

    out = io.BytesIO()
    if len(aligned) == 1:
        aligned[0].save(out, format="GIF", transparency=255)
    else:
        aligned[0].save(
            out, format="GIF", save_all=True, append_images=aligned[1:],
            duration=duration_ms, loop=0, transparency=255, disposal=2
        )
    return out.getvalue()


def export_unit_animations_pack(target_uid: str, domain: str = "battle") -> dict:
    """Извлекает все GIF-анимации юнита (800x600 для боя, 360x360 для ГК) в Extracted_Anims/<UID>/<domain>/."""
    import gc
    uid = target_uid.strip().upper()
    dom = "iso" if domain.strip().lower() == "iso" else "battle"
    out_dir = os.path.join(root_cfg.BASE_DIR, "Extracted_Anims", uid, dom)
    os.makedirs(out_dir, exist_ok=True)

    saved_files = []
    if dom == "battle":
        batunits_ff = _get_batunits_ff()
        if not batunits_ff or not os.path.exists(batunits_ff):
            raise RuntimeError("Не найден архив BatUnits.ff.")

        from parsers import OnTheFlyResourceManager, _render_bat_layer
        mgr = OnTheFlyResourceManager()
        mgr._index_batunits(batunits_ff)

        ff = cue.GraphicsFfHandler(Path(batunits_ff))
        idx_id = ff._find_system_file("INDEX.OPT")
        idx_d = bytes(ff.active_records[idx_id]["raw_block"][:ff.active_records[idx_id]["size"]])

        n_i = cue.read_u32(idx_d, 0)
        p_i = 4
        seq_names = []
        for _ in range(n_i):
            fid_i = cue.read_u32(idx_d, p_i)
            p_i += 4
            nm_i, p_i = cue.read_cstring(idx_d, p_i)
            p_i += 8
            up = nm_i.upper()
            if fid_i == 0xFFFFFFFF and up.startswith(uid):
                seq_names.append(up)

        for seq_up in sorted(set(seq_names)):
            tail = seq_up[len(uid):]
            action_code = tail[:4]
            layer_kind = tail[4:5]   # 'A' = графика/эффект, 'S' = тень
            layer_num = tail[5:6]    # '1' = основной, '2' = доп. эффект
            is_shadow = (layer_kind == "S")
            is_eff = (not is_shadow) and (layer_num == "2" or action_code in ("TUCH", "HEFF"))
            frames = _render_bat_layer(seq_up, mgr.bat_raw, {}, mgr.bat_slices, is_effect=is_eff)
            if not frames:
                continue
            gif_bytes = _frames_to_transparent_gif(frames, (800, 600), duration_ms=90)
            out_path = os.path.join(out_dir, f"{seq_up}.gif")
            with open(out_path, "wb") as gf:
                gf.write(gif_bytes)
            saved_files.append(f"{seq_up}.gif")

        del ff, idx_d, mgr
        gc.collect()
    else:
        iso_ff_path = _get_isounit_ff()
        if not iso_ff_path or not os.path.exists(iso_ff_path):
            raise RuntimeError("Не найден архив IsoUnit.ff.")

        from parsers import remove_magenta
        iff = cue.GraphicsFfHandler(Path(iso_ff_path))
        i_idx_id = iff._find_system_file("INDEX.OPT")
        i_img_id = iff._find_system_file("IMAGES.OPT")
        i_anm_id = iff._find_system_file("ANIMS.OPT")
        if not (i_idx_id and i_img_id and i_anm_id):
            raise RuntimeError("В IsoUnit.ff не найдены таблицы INDEX/IMAGES/ANIMS.")

        i_idx = bytes(iff.active_records[i_idx_id]["raw_block"][:iff.active_records[i_idx_id]["size"]])
        i_img = bytes(iff.active_records[i_img_id]["raw_block"][:iff.active_records[i_img_id]["size"]])
        i_anm = bytes(iff.active_records[i_anm_id]["raw_block"][:iff.active_records[i_anm_id]["size"]])

        iso_seqs = {}
        iso_frames_meta = {}
        cnt_i = cue.read_u32(i_idx, 0)
        pi = 4
        for _ in range(cnt_i):
            fid_i = cue.read_u32(i_idx, pi)
            pi += 4
            nm_i, pi = cue.read_cstring(i_idx, pi)
            off_i, _ = struct.unpack_from("<II", i_idx, pi)
            pi += 8
            up_i = nm_i.upper()
            if fid_i == 0xFFFFFFFF and up_i.startswith(uid):
                iso_seqs[up_i] = off_i
            elif fid_i != 0xFFFFFFFF:
                iso_frames_meta[up_i] = (fid_i, off_i)

        iso_atlases = {}
        def _render_iso_clean(fn_up: str, is_sh: bool = False):
            meta = iso_frames_meta.get(fn_up)
            if not meta:
                return None
            f_id, f_off = meta
            if f_id not in iff.active_records:
                return None
            akey = (f_id, is_sh)
            if akey not in iso_atlases:
                raw_p = bytes(iff.active_records[f_id]["raw_block"][:iff.active_records[f_id]["size"]])
                im_a = Image.open(io.BytesIO(raw_p)).convert("RGBA")
                if is_sh:
                    apx = im_a.load()
                    aw, ah = im_a.size
                    for yy in range(ah):
                        for xx in range(aw):
                            rr, gg, bb, aa = apx[xx, yy]
                            if (rr > 230 and bb > 230 and gg < 25) or aa == 0:
                                apx[xx, yy] = (0, 0, 0, 0)
                            else:
                                apx[xx, yy] = (1, 0, 1, 255)
                    iso_atlases[akey] = im_a
                else:
                    iso_atlases[akey] = remove_magenta(im_a, is_effect=False)
            atlas = iso_atlases[akey]

            ptr = f_off + 1035
            if ptr + 4 > len(i_img):
                return None
            sub_cnt = struct.unpack_from("<I", i_img, ptr)[0]
            ptr += 4
            for s_i in range(sub_cnt):
                sub_nm, ptr = cue.read_cstring(i_img, ptr)
                pcnt, cw_f, ch_f = struct.unpack_from("<3I", i_img, ptr)
                ptr += 12
                if sub_nm.upper() == fn_up or s_i == 0:
                    canv = Image.new("RGBA", (max(1, cw_f), max(1, ch_f)), (0, 0, 0, 0))
                    for _ in range(pcnt):
                        dx, dy, sx, sy, pw, ph = struct.unpack_from("<6I", i_img, ptr)
                        ptr += 24
                        canv.paste(atlas.crop((sx, sy, sx + pw, sy + ph)), (dx, dy))
                    if sub_nm.upper() == fn_up:
                        return canv
                else:
                    ptr += pcnt * 24
            return None

        for seq_k, seq_o in sorted(iso_seqs.items()):
            if seq_o + 4 > len(i_anm):
                continue
            tail_k = seq_k[len(uid):] if seq_k.startswith(uid) else seq_k
            is_shadow_seq = tail_k.startswith(("SSTO", "SMOV"))
            fc = cue.read_u32(i_anm, seq_o)
            sp = seq_o + 4
            frames = []
            for _ in range(fc):
                fn_s, sp = cue.read_cstring(i_anm, sp)
                f_im = _render_iso_clean(fn_s.upper(), is_sh=is_shadow_seq)
                if f_im:
                    frames.append(f_im)
            if not frames:
                continue
            gif_bytes = _frames_to_transparent_gif(frames, (360, 360), duration_ms=100)
            out_path = os.path.join(out_dir, f"{seq_k}.gif")
            with open(out_path, "wb") as gf:
                gf.write(gif_bytes)
            saved_files.append(f"{seq_k}.gif")

        del iff
        gc.collect()

    if saved_files and hasattr(os, "startfile"):
        try:
            os.startfile(out_dir)
        except Exception:
            pass

    return {
        "ok": True,
        "uid": uid,
        "domain": dom,
        "folder": out_dir,
        "count": len(saved_files),
        "files": saved_files,
    }

_CELL_MARKER_GIF_CACHE: dict[tuple[str, str], bytes] = {}


def _build_atlas_anim_gif(ff_path: Path, atlas_stem: str, duration_ms: int = 95) -> bytes | None:
    """Собирает полную анимацию маркера (внутренний слой <STEM> + анимированный контур <STEM>A) в натуральном размере 1:1."""
    if not ff_path.exists():
        return None
    cache_key = (str(ff_path), atlas_stem.upper())
    if cache_key in _CELL_MARKER_GIF_CACHE:
        return _CELL_MARKER_GIF_CACHE[cache_key]

    from parsers import remove_magenta
    ff = cue.GraphicsFfHandler(ff_path)
    idx_id = ff._find_system_file("INDEX.OPT")
    img_id = ff._find_system_file("IMAGES.OPT")
    anims_id = ff._find_system_file("ANIMS.OPT")
    if not (idx_id and img_id and anims_id):
        return None

    stem_up = atlas_stem.upper()
    matching_pngs: dict[str, int] = {}
    for fn, fid in ff.files.items():
        fn_up = fn.strip().upper()
        if fn_up in (f"{stem_up}.PNG", f"{stem_up}A.PNG") and fid in ff.active_records:
            matching_pngs[fn_up] = fid
    if not matching_pngs:
        return None

    target_fids = set(matching_pngs.values())
    idx_d = bytes(ff.active_records[idx_id]["raw_block"][:ff.active_records[idx_id]["size"]])
    img_d = bytes(ff.active_records[img_id]["raw_block"][:ff.active_records[img_id]["size"]])
    anm_d = bytes(ff.active_records[anims_id]["raw_block"][:ff.active_records[anims_id]["size"]])

    anim_offsets: dict[str, int] = {}
    frame_meta: dict[str, tuple[int, int]] = {}
    cnt = cue.read_u32(idx_d, 0)
    p = 4
    for _ in range(cnt):
        fid = cue.read_u32(idx_d, p)
        p += 4
        nm, p = cue.read_cstring(idx_d, p)
        off, _ = struct.unpack_from("<II", idx_d, p)
        p += 8
        up = nm.upper()
        if fid == 0xFFFFFFFF:
            anim_offsets[up] = off
        elif fid in target_fids:
            frame_meta[up] = (fid, off)

    if not frame_meta:
        return None

    atlases_cache: dict[int, Image.Image] = {}
    for fid in target_fids:
        raw_png = bytes(ff.active_records[fid]["raw_block"][:ff.active_records[fid]["size"]])
        atlases_cache[fid] = remove_magenta(Image.open(io.BytesIO(raw_png)), is_effect=True)

    def _extract_seq_frames(seq_names_list: list[str]) -> list[Image.Image]:
        out_list: list[Image.Image] = []
        for fn_up in seq_names_list:
            meta = frame_meta.get(fn_up)
            if not meta:
                continue
            fid, f_off = meta
            atlas_img = atlases_cache.get(fid)
            if atlas_img is None:
                continue
            ptr = f_off + 1035
            if ptr + 4 > len(img_d):
                continue
            sub_cnt = struct.unpack_from("<I", img_d, ptr)[0]
            ptr += 4
            for s_i in range(sub_cnt):
                sub_nm, ptr = cue.read_cstring(img_d, ptr)
                pcnt, cw, ch = struct.unpack_from("<3I", img_d, ptr)
                ptr += 12
                if sub_nm.upper() == fn_up or s_i == 0:
                    canv = Image.new("RGBA", (max(1, cw), max(1, ch)), (0, 0, 0, 0))
                    for _ in range(pcnt):
                        dx, dy, sx, sy, pw, ph = struct.unpack_from("<6I", img_d, ptr)
                        ptr += 24
                        canv.paste(atlas_img.crop((sx, sy, sx + pw, sy + ph)), (dx, dy))
                    if sub_nm.upper() == fn_up:
                        out_list.append(canv)
                        break
                else:
                    ptr += pcnt * 24
        return out_list

    # Разделяем последовательности на внутренний слой (<STEM>) и внешний анимированный контур (<STEM>A)
    seq_lists_by_name: dict[str, list[str]] = {}
    for seq_name, off in anim_offsets.items():
        if off + 4 > len(anm_d):
            continue
        fc = cue.read_u32(anm_d, off)
        if not (1 <= fc <= 120):
            continue
        sp = off + 4
        seq_list = []
        for _ in range(fc):
            fn_s, sp = cue.read_cstring(anm_d, sp)
            seq_list.append(fn_s.upper())
        if seq_list and any(fn in frame_meta for fn in seq_list):
            seq_lists_by_name[seq_name] = seq_list

    outer_frames = _extract_seq_frames(seq_lists_by_name.get(f"{stem_up}A", []))
    if not outer_frames:
        outer_frames = _extract_seq_frames(seq_lists_by_name.get(stem_up, []))
    if not outer_frames and seq_lists_by_name:
        longest_key = max(seq_lists_by_name.keys(), key=lambda k: len(seq_lists_by_name[k]))
        outer_frames = _extract_seq_frames(seq_lists_by_name[longest_key])

    rendered_frames = outer_frames

    if not rendered_frames:
        return None

    target_sz = rendered_frames[0].size
    gif_bytes = _frames_to_transparent_gif(rendered_frames, target_sz, duration_ms=duration_ms)
    _CELL_MARKER_GIF_CACHE[cache_key] = gif_bytes
    return gif_bytes

def _send_json(handler, obj, status=200):
    raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    handler._send_bytes(raw, "application/json; charset=utf-8", status=status)


def _save_webp_safe(frames: list[Image.Image], out_buf: io.BytesIO, duration: int = 90):
    """Сохраняет многокадровый WEBP, предварительно выравнивая размеры всех кадров."""
    if not frames:
        return
    max_w = max(max(1, fr.width) for fr in frames)
    max_h = max(max(1, fr.height) for fr in frames)
    norm_frames = []
    for fr in frames:
        rgba = fr.convert("RGBA")
        if rgba.size == (max_w, max_h):
            norm_frames.append(rgba)
        else:
            canv = Image.new("RGBA", (max_w, max_h), (0, 0, 0, 0))
            canv.paste(rgba, ((max_w - rgba.width) // 2, (max_h - rgba.height) // 2))
            norm_frames.append(canv)
    if len(norm_frames) > 1:
        norm_frames[0].save(
            out_buf, format="WEBP", save_all=True,
            append_images=norm_frames[1:], duration=duration, loop=0
        )
    else:
        norm_frames[0].save(out_buf, format="WEBP")


def handle_get(handler, path: str) -> bool:
    """Обрабатывает GET-запросы Battle Studio. Возвращает True, если маршрут обработан."""
    studio_dir = _get_studio_dir()
    batunits_ff = _get_batunits_ff()
    game_dir = _get_game_dir()

    if path.startswith("/vendor/"):
        fname = os.path.basename(path)
        fpath = os.path.join(studio_dir, "vendor", fname)
        if os.path.isfile(fpath):
            with open(fpath, "rb") as vf:
                handler._send_bytes(vf.read(), "application/javascript; charset=utf-8")
            return True

    if path.startswith("/glb_cache/"):
        fname = os.path.basename(path)
        fpath = os.path.join(studio_dir, "_glb_cache", fname)
        if os.path.isfile(fpath):
            with open(fpath, "rb") as gf:
                handler._send_bytes(gf.read(), "model/gltf-binary")
            return True

    if path.startswith("/api/unit_fly_status/"):
        uid = path.split("/")[-1].strip().upper()
        can_fly = False
        if game_dir and uid:
            dbf_dir = os.path.join(game_dir, "Globals")
            gmabi_p = os.path.join(dbf_dir, "GMabi.dbf")
            if os.path.isdir(dbf_dir):
                for fn in os.listdir(dbf_dir):
                    if fn.lower() == "gmabi.dbf":
                        gmabi_p = os.path.join(dbf_dir, fn)
                        break
            if os.path.exists(gmabi_p):
                from parsers import load_dbf_data, clean_id
                for r in load_dbf_data(gmabi_p):
                    if clean_id(r.get("UNIT_ID")).upper() == uid:
                        can_fly = True
                        break
        _send_json(handler, {"ok": True, "uid": uid, "can_fly": can_fly, "shadow_offset_y": -63 if can_fly else -10})
        return True

    if path.startswith("/api/unit_atk_len/"):
        uid = path.split("/")[-1].strip().upper()
        atk_len = 0
        if batunits_ff and os.path.exists(batunits_ff):
            ff = cue.GraphicsFfHandler(Path(batunits_ff))
            idx_id = ff._find_system_file("INDEX.OPT")
            anims_id = ff._find_system_file("ANIMS.OPT")
            idx_d = bytes(ff.active_records[idx_id]["raw_block"][:ff.active_records[idx_id]["size"]])
            anm_d = bytes(ff.active_records[anims_id]["raw_block"][:ff.active_records[anims_id]["size"]])
            n_i = cue.read_u32(idx_d, 0)
            p_i = 4
            for _ in range(n_i):
                fid_i = cue.read_u32(idx_d, p_i)
                p_i += 4
                nm_i, p_i = cue.read_cstring(idx_d, p_i)
                off_i, _ = struct.unpack_from("<II", idx_d, p_i)
                p_i += 8
                if fid_i == 0xFFFFFFFF and nm_i.upper() in (f"{uid}HMOVA2A00", f"{uid}HMOVA2D00"):
                    if off_i + 4 <= len(anm_d):
                        atk_len = max(atk_len, cue.read_u32(anm_d, off_i))
        if game_dir:
            wdt_p = Path(game_dir) / "Sounds" / "Battle.wdt"
            if wdt_p.exists():
                wdt = cue.BattleWdtHandler(wdt_p)
                if uid in wdt.units:
                    e_a = int(wdt.units[uid].get("end_atk", 0) or 0)
                    if e_a + 1 > atk_len:
                        atk_len = e_a + 1
        _send_json(handler, {"ok": True, "atk_len": atk_len})
        return True

    if path == "/api/check_iso_exe_patch":
        _send_json(handler, check_iso_exe_patch_status())
        return True

    if path.startswith("/api/scan_iso_donor/"):
        d_uid = path.split("/")[-1].strip().upper()
        _send_json(handler, {"ok": True, "donor_uid": d_uid, "layers": scan_iso_donor_effects(d_uid)})
        return True

    if path.startswith("/api/scan_donor/"):
        d_uid = path.split("/")[-1].strip().upper()
        if not (batunits_ff and os.path.exists(batunits_ff) and d_uid):
            _send_json(handler, {"ok": False, "message": "Не найден BatUnits.ff или ID донора."}, status=400)
            return True

        import gc
        from parsers import OnTheFlyResourceManager, _render_bat_layer
        mgr = OnTheFlyResourceManager()
        mgr._index_batunits(batunits_ff)

        ff = cue.GraphicsFfHandler(Path(batunits_ff))
        idx_id = ff._find_system_file("INDEX.OPT")
        anims_id = ff._find_system_file("ANIMS.OPT")
        idx_d = bytes(ff.active_records[idx_id]["raw_block"][:ff.active_records[idx_id]["size"]])
        anm_d = bytes(ff.active_records[anims_id]["raw_block"][:ff.active_records[anims_id]["size"]])

        layers = []
        n_i = cue.read_u32(idx_d, 0)
        p_i = 4
        for _ in range(n_i):
            fid_i = cue.read_u32(idx_d, p_i)
            p_i += 4
            nm_i, p_i = cue.read_cstring(idx_d, p_i)
            off_i, _ = struct.unpack_from("<II", idx_d, p_i)
            p_i += 8
            up = nm_i.upper()
            if fid_i == 0xFFFFFFFF and up.startswith(d_uid):
                tail = up[len(d_uid):]
                act_c, kind_c, num_c = tail[:4], tail[4:5], tail[5:6]
                # Эффекты юнита (A2) и эффекты попадания (TUCH/HEFF A1/A2), исключая тени (S) и основное тело (A1)
                is_eff_layer = (kind_c == "A") and (
                    (act_c in ("HMOV", "IDLE", "STIL", "HHIT") and num_c == "2")
                    or (act_c in ("TUCH", "HEFF") and num_c in ("1", "2"))
                )
                if not is_eff_layer:
                    continue
                f_cnt = cue.read_u32(anm_d, off_i) if off_i + 4 <= len(anm_d) else 0
                layer_frames = _render_bat_layer(up, mgr.bat_raw, {}, mgr.bat_slices, is_effect=True)
                data_url = ""
                if layer_frames:
                    out_buf = io.BytesIO()
                    if len(layer_frames) > 1:
                        _save_webp_safe(layer_frames, out_buf, duration=80)
                        data_url = "data:image/webp;base64," + base64.b64encode(out_buf.getvalue()).decode("ascii")
                    else:
                        layer_frames[0].save(out_buf, format="PNG")
                        data_url = "data:image/png;base64," + base64.b64encode(out_buf.getvalue()).decode("ascii")
                side_tag = "D00" if tail.endswith("D00") else ("A00" if tail.endswith("A00") else "B00")
                layers.append({
                    "seq_name": up,
                    "suffix": tail,
                    "side": side_tag,
                    "frames": f_cnt,
                    "data_url": data_url,
                })

        del ff, idx_d, anm_d, mgr
        gc.collect()
        layers.sort(key=lambda x: x["suffix"])
        _send_json(handler, {"ok": True, "donor_uid": d_uid, "layers": layers})
        return True
    if path.startswith("/api/unit_preview/"):
        t_uid = path.split("/")[-1].strip().upper()
        if not (batunits_ff and os.path.exists(batunits_ff) and t_uid):
            _send_json(handler, {"ok": False, "message": "Не найден BatUnits.ff или ID юнита."}, status=400)
            return True

        import gc
        from parsers import OnTheFlyResourceManager, _render_bat_layer
        mgr = OnTheFlyResourceManager()
        mgr._index_batunits(batunits_ff)

        all_slice_keys = sorted(mgr.bat_slices.keys())
        eff_bat_uid = t_uid

        anims = []
        for up in all_slice_keys:
            if up.startswith(eff_bat_uid):
                tail = up[len(eff_bat_uid):]
                action_code = tail[:4]
                layer_kind = tail[4:5]   # 'A' = графика/эффект, 'S' = тень
                layer_num = tail[5:6]    # '1' = основной, '2' = доп. эффект
                is_bat_shadow = (layer_kind == "S")
                f_cnt = len(mgr.bat_slices.get(up) or [])
                is_eff = (not is_bat_shadow) and (layer_num == "2" or action_code in ("TUCH", "HEFF"))
                layer_frames = _render_bat_layer(up, mgr.bat_raw, {}, mgr.bat_slices, is_effect=is_eff)
                data_url = ""
                frame_urls = []
                if layer_frames:
                    rendered_list = []
                    for lf in layer_frames:
                        if is_bat_shadow:
                            bg = Image.new("RGBA", lf.size, (190, 198, 210, 255))
                            lf_show = Image.alpha_composite(bg, lf)
                        else:
                            lf_show = lf
                        rendered_list.append(lf_show)
                        fb = io.BytesIO()
                        lf_show.save(fb, format="PNG")
                        frame_urls.append("data:image/png;base64," + base64.b64encode(fb.getvalue()).decode("ascii"))
                    u_buf = io.BytesIO()
                    if len(rendered_list) > 1:
                        _save_webp_safe(rendered_list, u_buf, duration=85)
                        data_url = "data:image/webp;base64," + base64.b64encode(u_buf.getvalue()).decode("ascii")
                    else:
                        data_url = frame_urls[0]
                if data_url:
                    anims.append({
                        "seq_name": up,
                        "suffix": tail,
                        "frames": f_cnt,
                        "data_url": data_url,
                        "frame_urls": frame_urls,
                    })

        del mgr
        gc.collect()
        anims.sort(key=lambda x: x["suffix"])

        # Считываем каждую запись глобальной карты (STOP0..7, MOVE0..7, SSTO0..7, SMOV0..7) строго по отдельности из IsoUnit.ff
        iso_anims = []
        iso_ff_path = _get_isounit_ff()
        if iso_ff_path and os.path.exists(iso_ff_path):
            from parsers import remove_magenta
            iff = cue.GraphicsFfHandler(Path(iso_ff_path))
            i_idx_id = iff._find_system_file("INDEX.OPT")
            i_img_id = iff._find_system_file("IMAGES.OPT")
            i_anm_id = iff._find_system_file("ANIMS.OPT")
            if i_idx_id and i_img_id and i_anm_id:
                i_idx = bytes(iff.active_records[i_idx_id]["raw_block"][:iff.active_records[i_idx_id]["size"]])
                i_img = bytes(iff.active_records[i_img_id]["raw_block"][:iff.active_records[i_img_id]["size"]])
                i_anm = bytes(iff.active_records[i_anm_id]["raw_block"][:iff.active_records[i_anm_id]["size"]])

                all_iso_seqs = {}
                iso_frames_meta = {}
                cnt_i = cue.read_u32(i_idx, 0)
                pi = 4
                for _ in range(cnt_i):
                    fid_i = cue.read_u32(i_idx, pi)
                    pi += 4
                    nm_i, pi = cue.read_cstring(i_idx, pi)
                    off_i, _ = struct.unpack_from("<II", i_idx, pi)
                    pi += 8
                    up_i = nm_i.upper()
                    if fid_i == 0xFFFFFFFF:
                        all_iso_seqs[up_i] = off_i
                    else:
                        iso_frames_meta[up_i] = (fid_i, off_i)

                eff_iso_uid = t_uid
                iso_seqs = {k: v for k, v in all_iso_seqs.items() if k.startswith(eff_iso_uid)}

                iso_atlases = {}
                def _render_iso_single_frame(fn_up: str, is_sh: bool = False, is_eff: bool = False):
                    meta = iso_frames_meta.get(fn_up)
                    if not meta:
                        return None
                    f_id, f_off = meta
                    if f_id not in iff.active_records:
                        return None
                    akey = (f_id, is_sh, is_eff)
                    if akey not in iso_atlases:
                        raw_p = bytes(iff.active_records[f_id]["raw_block"][:iff.active_records[f_id]["size"]])
                        im_a = Image.open(io.BytesIO(raw_p)).convert("RGBA")
                        if is_sh:
                            apx = im_a.load()
                            aw, ah = im_a.size
                            for yy in range(ah):
                                for xx in range(aw):
                                    rr, gg, bb, aa = apx[xx, yy]
                                    if (rr > 230 and bb > 230 and gg < 25) or aa == 0:
                                        apx[xx, yy] = (0, 0, 0, 0)
                                    else:
                                        apx[xx, yy] = (10, 12, 18, 165)
                            iso_atlases[akey] = im_a
                        else:
                            iso_atlases[akey] = remove_magenta(im_a, is_effect=is_eff)
                    atlas = iso_atlases[akey]

                    ptr = f_off + 1035
                    if ptr + 4 > len(i_img):
                        return None
                    sub_cnt = struct.unpack_from("<I", i_img, ptr)[0]
                    ptr += 4
                    for s_i in range(sub_cnt):
                        sub_nm, ptr = cue.read_cstring(i_img, ptr)
                        pcnt, cw_f, ch_f = struct.unpack_from("<3I", i_img, ptr)
                        ptr += 12
                        if sub_nm.upper() == fn_up or s_i == 0:
                            canv = Image.new("RGBA", (max(1, cw_f), max(1, ch_f)), (0, 0, 0, 0))
                            for _ in range(pcnt):
                                dx, dy, sx, sy, pw, ph = struct.unpack_from("<6I", i_img, ptr)
                                ptr += 24
                                canv.paste(atlas.crop((sx, sy, sx + pw, sy + ph)), (dx, dy))
                            if sub_nm.upper() == fn_up:
                                return canv
                        else:
                            ptr += pcnt * 24
                    return None

                def _read_seq_names(s_off: int) -> list[str]:
                    if s_off + 4 > len(i_anm):
                        return []
                    fc = cue.read_u32(i_anm, s_off)
                    sp = s_off + 4
                    res = []
                    for _ in range(fc):
                        fn_s, sp = cue.read_cstring(i_anm, sp)
                        res.append(fn_s.upper())
                    return res

                for seq_k, seq_o in sorted(iso_seqs.items()):
                    tail_i = seq_k[len(eff_iso_uid):]
                    if not tail_i:
                        continue
                    seq_fn_list = _read_seq_names(seq_o)
                    if not seq_fn_list:
                        continue

                    is_shadow_seq = tail_i.startswith(("SSTO", "SMOV"))
                    is_iso_eff = len(tail_i) == 5 and tail_i[:3] in ("STO", "MOV") and tail_i[3].isdigit() and int(tail_i[3]) >= 2
                    comp_frames = []
                    f_urls = []
                    for f_fn in seq_fn_list:
                        f_im = _render_iso_single_frame(f_fn, is_sh=is_shadow_seq, is_eff=is_iso_eff)
                        if not f_im:
                            continue
                        if is_shadow_seq:
                            bg_i = Image.new("RGBA", f_im.size, (190, 198, 210, 255))
                            stage_im = Image.alpha_composite(bg_i, f_im)
                        else:
                            stage_im = f_im
                        comp_frames.append(stage_im)
                        fb = io.BytesIO()
                        stage_im.save(fb, format="PNG")
                        f_urls.append("data:image/png;base64," + base64.b64encode(fb.getvalue()).decode("ascii"))

                    if comp_frames:
                        ub = io.BytesIO()
                        if len(comp_frames) > 1:
                            _save_webp_safe(comp_frames, ub, duration=100)
                            d_url = "data:image/webp;base64," + base64.b64encode(ub.getvalue()).decode("ascii")
                        else:
                            d_url = f_urls[0]
                        iso_anims.append({
                            "seq_name": seq_k,
                            "suffix": tail_i,
                            "frames": len(comp_frames),
                            "data_url": d_url,
                            "frame_urls": f_urls,
                            "is_iso": True,
                        })
            del iff
            gc.collect()

        _send_json(handler, {"ok": True, "unit_uid": t_uid, "anims": anims, "iso_anims": iso_anims})
        return True

    if path.startswith("/api/unit_sounds/"):
        q_uid = path.split("/")[-1].strip().upper()
        try:
            _send_json(handler, get_unit_sound_profile(q_uid))
        except Exception as e:
            _send_json(handler, {"ok": False, "message": str(e)}, status=400)
        return True

    if path.startswith("/api/wdb_wav/"):
        from urllib.parse import unquote
        q_name = unquote(path.split("/")[-1]).strip().upper()
        snd_dir = Path(game_dir) / "Sounds" if game_dir else None

        target_wavs = [q_name]
        if q_name.endswith(".LST") and snd_dir and snd_dir.exists():
            all_lsts = _collect_all_lst_contents(snd_dir)
            if all_lsts.get(q_name):
                target_wavs = all_lsts[q_name]

        if snd_dir and snd_dir.exists():
            cands = set()
            for tw in target_wavs:
                stem = tw[:-4] if tw.endswith(".WAV") else tw
                if stem:
                    cands.update({tw, stem, f"{stem}.WAV"})
            for wdb_name in ("Battle.wdb", "Midgard.wdb", "AudioRgn.wdb"):
                wp = snd_dir / wdb_name
                if not wp.exists():
                    continue
                try:
                    wdb = cue.MidgardWdbHandler(wp)
                    match = next((e for e in wdb.entries if e["name"].strip().upper() in cands), None)
                    if match and match["rec_id"] in wdb.active_records:
                        rec = wdb.active_records[match["rec_id"]]
                        wav_bytes = bytes(rec["raw_block"][:rec["size"]])
                        handler._send_bytes(wav_bytes, "audio/wav")
                        return True
                except Exception:
                    continue
        handler.send_error(404)
        return True

    if path.startswith("/api/cell_marker/"):
        kind = path.split("/")[-1].strip().lower()
        imgs_dir = Path(game_dir) / "Imgs" if game_dir else None
        gif_data = None
        if imgs_dir and imgs_dir.exists():
            if kind == "small":
                gif_data = _build_atlas_anim_gif(imgs_dir / "Battle.ff", "MRKSMALL")
            elif kind == "large":
                gif_data = _build_atlas_anim_gif(imgs_dir / "Battle.ff", "MRKLARGE")
            elif kind == "iso":
                gif_data = _build_atlas_anim_gif(imgs_dir / "IsoCmon.ff", "TILE_HIGHLIGHT")
        if gif_data:
            handler._send_bytes(gif_data, "image/gif")
            return True
        handler.send_error(404)
        return True

    if path.startswith("/api/export_unit_pack/"):
        parts = [p for p in path.split("/") if p]
        # parts = ["api", "export_unit_pack", "<domain>", "<uid>"]
        dom = parts[2].strip().lower() if len(parts) >= 4 else "battle"
        q_uid = parts[-1].strip().upper()
        try:
            res = export_unit_animations_pack(q_uid, domain=dom)
            _send_json(handler, res)
        except Exception as e:
            _send_json(handler, {"ok": False, "message": str(e)}, status=400)
        return True

    return False

def handle_post(handler, path: str, on_media_changed=None) -> bool:
    """Обрабатывает POST-запросы Battle Studio. Возвращает True, если маршрут обработан."""
    studio_routes = {
        "/api/convert_fbx_to_glb", "/api/save_unit_sounds", "/api/clone_midgard_voices",
        "/api/apply_full_iso_3d", "/api/apply_full_3d", "/api/transfer_effect", "/api/transfer_iso_effect",
        "/api/apply_to_unit", "/api/apply_iso_2d", "/api/delete_unit_anim",
        "/api/pick_media_file", "/api/apply_iso_exe_patch",
    }
    if path not in studio_routes:
        return False

    try:
        return _handle_post_inner(handler, path, on_media_changed)
    except Exception as exc:
        _send_json(handler, {"ok": False, "message": str(exc)}, status=400)
        return True


def _handle_post_inner(handler, path: str, on_media_changed=None) -> bool:
    content_len = int(handler.headers.get("Content-Length", 0))
    raw_body = handler.rfile.read(content_len).decode("utf-8")
    payload = json.loads(raw_body) if raw_body else {}
    if path == "/api/pick_media_file":
        import tkinter as tk
        from tkinter import filedialog
        accept_str = str(payload.get("accept") or "").lower()
        category = str(payload.get("category") or "media").strip() or "media"

        dirs_cache_file = os.path.join(_get_studio_dir(), "_bs_last_dirs.json")
        saved_dirs = {}
        if os.path.isfile(dirs_cache_file):
            try:
                with open(dirs_cache_file, "r", encoding="utf-8") as df:
                    saved_dirs = json.load(df) or {}
            except Exception:
                saved_dirs = {}

        init_dir = saved_dirs.get(category) or ""
        if not init_dir or not os.path.isdir(init_dir):
            try:
                init_dir = root_cfg.get_last_dir(category)
            except Exception:
                init_dir = _get_game_dir() or os.getcwd()
        if not init_dir or not os.path.isdir(init_dir):
            init_dir = os.getcwd()

        ftypes = []
        if ".fbx" in accept_str:
            ftypes.append(("3D модели FBX", "*.fbx"))
        if ".gif" in accept_str or ".png" in accept_str or ".jpg" in accept_str:
            ftypes.append(("Изображения и анимации", "*.gif *.png *.jpg *.jpeg *.webp"))
        if ".wav" in accept_str or ".mp3" in accept_str or ".ogg" in accept_str:
            ftypes.append(("Аудиофайлы", "*.wav *.ogg *.mp3"))
        ftypes.append(("Все файлы", "*.*"))

        tk_root = tk.Tk()
        try:
            tk_root.withdraw()
            tk_root.attributes("-topmost", True)
            chosen_path = filedialog.askopenfilename(
                title="Выберите файл",
                initialdir=init_dir,
                filetypes=ftypes,
            )
        finally:
            tk_root.destroy()

        if not chosen_path or not os.path.isfile(chosen_path):
            _send_json(handler, {"ok": False, "cancelled": True})
            return True

        chosen_dir = os.path.dirname(os.path.abspath(chosen_path))
        saved_dirs[category] = chosen_dir
        try:
            with open(dirs_cache_file, "w", encoding="utf-8") as df:
                json.dump(saved_dirs, df, ensure_ascii=False, indent=2)
        except Exception:
            pass
        try:
            root_cfg.set_last_dir(chosen_path, category)
        except Exception:
            pass
        ext = os.path.splitext(chosen_path)[1].lower()
        mime_map = {
            ".gif": "image/gif",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".webp": "image/webp",
            ".wav": "audio/wav",
            ".ogg": "audio/ogg",
            ".mp3": "audio/mpeg",
        }
        mime = mime_map.get(ext, "application/octet-stream")
        with open(chosen_path, "rb") as mf:
            b64_data = base64.b64encode(mf.read()).decode("ascii")
        _send_json(handler, {
            "ok": True,
            "filename": os.path.basename(chosen_path),
            "data_url": f"data:{mime};base64,{b64_data}",
        })
        return True
    studio_dir = _get_studio_dir()
    game_dir = _get_game_dir()

    if path == "/api/convert_fbx_to_glb":
        import hashlib
        import subprocess
        import shutil
        b64 = payload.get("file_b64", "")
        if "," in b64:
            b64 = b64.split(",", 1)[1]
        raw = base64.b64decode(b64)
        h = hashlib.sha1(raw).hexdigest()[:16]
        cache_dir = os.path.join(studio_dir, "_glb_cache")
        os.makedirs(cache_dir, exist_ok=True)
        fbx_p = os.path.join(cache_dir, f"{h}.fbx")
        glb_p = os.path.join(cache_dir, f"{h}.glb")
        if not os.path.exists(glb_p):
            with open(fbx_p, "wb") as f:
                f.write(raw)
            conv_exe = os.path.join(studio_dir, "vendor", "FBX2glTF-windows-x86_64.exe")
            if not os.path.exists(conv_exe):
                conv_exe = shutil.which("FBX2glTF-windows-x86_64.exe") or shutil.which("FBX2glTF") or ""
            if not conv_exe or not os.path.exists(conv_exe):
                _send_json(handler, {
                    "ok": False,
                    "message": "Не найден конвертер vendor/FBX2glTF-windows-x86_64.exe!"
                }, status=500)
                return True
            subprocess.run([conv_exe, "--binary", "--input", fbx_p, "--output", glb_p], check=True)
        _send_json(handler, {"ok": True, "glb_url": f"/glb_cache/{h}.glb"})
        return True

    if path == "/api/save_unit_sounds":
        uid = str(payload.get("target_uid", "G000UU9001")).strip().upper()
        msg = save_unit_sound_profile(
            target_uid=uid,
            entry_updates=payload.get("entry") or {},
            uploaded_wavs=payload.get("uploaded_wavs") or {},
            midgard_uploads=payload.get("midgard_uploads") or {},
            midgard_deleted=payload.get("midgard_deleted") or [],
        )
        if on_media_changed:
            on_media_changed()
        _send_json(handler, {"ok": True, "message": msg})
        return True

    if path == "/api/clone_midgard_voices":
        uid = str(payload.get("target_uid", "G000UU9001")).strip().upper()
        donor_uid = str(payload.get("donor_uid", "")).strip().upper()
        mid_path = Path(game_dir) / "Sounds" / "Midgard.wdb"
        if not donor_uid or not mid_path.exists():
            raise RuntimeError("Укажите ID донора и убедитесь, что Midgard.wdb существует.")
        root_cfg.make_snapshot(
            f"BattleStudio Реплики: {donor_uid} -> {uid}",
            "Копирование голосовых реплик (Midgard.wdb)",
            only_files=["Sounds/Midgard.wdb"],
        )
        mwdb = cue.MidgardWdbHandler(mid_path)
        cnt = mwdb.clone_unit(donor_uid, uid)
        mwdb.save(mid_path)
        if on_media_changed:
            on_media_changed()
        _send_json(handler, {"ok": True, "message": f"Скопировано {cnt} реплик из {donor_uid} в {uid} (Midgard.wdb)!"})
        return True

    if path == "/api/apply_full_iso_3d":
        uid = str(payload.get("target_uid", "G000UU9001")).strip().upper()
        iso_slots = payload.get("iso_slots") or {}
        if not iso_slots.get("STOP") or not iso_slots.get("MOVE"):
            _send_json(handler, {
                "ok": False,
                "message": "Ошибка: для глобальной карты необходимо загрузить оба .fbx файла (STOP и MOVE)!"
            }, status=400)
            return True
        msg = inject_iso_unit_anims_to_isounit(
            target_uid=uid,
            iso_slots_payload=iso_slots,
            iso_scale=float(payload.get("iso_scale", 0.42)),
            off_x=int(payload.get("off_x", 0)),
            off_y=int(payload.get("off_y", 0)),
            keep_raw_pos=bool(payload.get("keep_raw_pos", False)),
            shadow_type=str(payload.get("shadow_type", "ground")),
            shadow_offset_y=int(payload.get("shadow_offset_y", 0)),
            iso_shadow_slots_payload=payload.get("iso_shadow_slots"),
        )
        if on_media_changed:
            on_media_changed()
        _send_json(handler, {"ok": True, "message": msg})
        return True

    if path == "/api/apply_full_3d":
        uid = str(payload.get("target_uid", "G000UU9001")).strip().upper()
        slots_payload = payload.get("slots", {})
        if not slots_payload:
            _send_json(handler, {"ok": False, "message": "Не передано ни одной 3D-анимации."}, status=400)
            return True
        msg = inject_full_unit_anims_to_batunits(
            target_uid=uid,
            slots_payload=slots_payload,
            target_foot_x_a00=int(payload.get("foot_x", 411)),
            target_foot_y=int(payload.get("foot_y", 516)),
            scale=float(payload.get("scale", 1.0)),
            keep_raw_pos=bool(payload.get("keep_raw_pos", False)),
            shadow_slots_payload=payload.get("shadow_slots"),
        )
        if on_media_changed:
            on_media_changed()
        _send_json(handler, {"ok": True, "message": msg})
        return True

    if path == "/api/apply_iso_exe_patch":
        res = apply_iso_exe_patch()
        _send_json(handler, res)
        return True

    if path == "/api/transfer_iso_effect":
        msg = transfer_iso_effect_in_isounit(
            target_uid=str(payload.get("target_uid", "G000UU9001")),
            donor_uid=str(payload.get("donor_uid", "")),
            selected_layers=payload.get("layers"),
            hue_deg=int(payload.get("hue_deg", 0)),
            sat_pct=int(payload.get("sat_pct", 100)),
        )
        if on_media_changed:
            on_media_changed()
        _send_json(handler, {"ok": True, "message": msg})
        return True

    if path == "/api/transfer_effect":
        msg = transfer_attack_effect_in_batunits(
            target_uid=str(payload.get("target_uid", "G000UU9001")),
            donor_uid=str(payload.get("donor_uid", "")),
            caster_dx=int(payload.get("caster_dx", 0)),
            caster_dy=int(payload.get("caster_dy", 0)),
            target_dx=int(payload.get("target_dx", 0)),
            target_dy=int(payload.get("target_dy", 0)),
            selected_layers=payload.get("layers"),
            effect_placement=str(payload.get("effect_placement", "donor")),
            hue_deg=int(payload.get("hue_deg", 0)),
            sat_pct=int(payload.get("sat_pct", 100)),
        )
        if on_media_changed:
            on_media_changed()
        _send_json(handler, {"ok": True, "message": msg})
        return True

    if path == "/api/apply_to_unit":
        uid = str(payload.get("target_uid", "G000UU9001")).strip().upper()
        slots_in = payload.get("slots_2d") or {}
        req_2d = ["STIL_A00", "ATKA_A00", "HITA_A00", "STIL_D00", "ATKA_D00", "HITA_D00"]
        missing_2d = [k for k in req_2d if not slots_in.get(k)]
        if missing_2d:
            _send_json(handler, {
                "ok": False,
                "message": f"Ошибка: для 2D-набора не загружены все 6 файлов! Не хватает: {', '.join(missing_2d)}."
            }, status=400)
            return True

        transforms_in = payload.get("transforms_2d") or {}

        def _extract_slot_urls(raw_val, tf_dict=None):
            tf = tf_dict or {}
            dx = int(tf.get("dx", 0) or 0)
            dy = int(tf.get("dy", 0) or 0)
            sc = float(tf.get("scale", 1.0) or 1.0)
            need_xform = (dx != 0) or (dy != 0) or (abs(sc - 1.0) > 1e-4)

            items = raw_val if isinstance(raw_val, list) else [raw_val]
            out_u = []
            for u in items:
                if not u:
                    continue
                header, b64 = u.split(",", 1) if "," in u else ("", u)
                raw_bytes = base64.b64decode(b64)
                if "image/gif" in header.lower() or raw_bytes[:6] in (b"GIF87a", b"GIF89a"):
                    frames = extract_gif_frames_raw(raw_bytes)
                else:
                    frames = [Image.open(io.BytesIO(raw_bytes)).convert("RGBA")]
                for fr in frames:
                    if need_xform:
                        cw_f, ch_f = fr.size
                        dw = max(1, int(round(cw_f * sc)))
                        dh = max(1, int(round(ch_f * sc)))
                        px = int(round((cw_f / 2.0) - (dw / 2.0) + dx))
                        py = int(round(510.0 - 510.0 * sc + dy))
                        scaled_fr = fr if (dw == cw_f and dh == ch_f) else fr.resize((dw, dh), Image.Resampling.NEAREST)
                        canv = Image.new("RGBA", (cw_f, ch_f), (0, 0, 0, 0))
                        canv.paste(scaled_fr, (px, py))
                        fr = canv
                    buf = io.BytesIO()
                    fr.save(buf, format="PNG")
                    out_u.append("data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii"))
            return out_u

        custom_sh_in = payload.get("custom_shadows_2d") or {}
        slots_payload = {}
        shadow_slots_payload = {}
        for base_sc in ("STIL", "ATKA", "HITA"):
            slots_payload[base_sc] = {
                "A00": _extract_slot_urls(slots_in[f"{base_sc}_A00"], transforms_in.get(f"{base_sc}_A00")),
                "D00": _extract_slot_urls(slots_in[f"{base_sc}_D00"], transforms_in.get(f"{base_sc}_D00")),
            }
            sh_a = _extract_slot_urls(custom_sh_in.get(f"{base_sc}_A00")) if custom_sh_in.get(f"{base_sc}_A00") else []
            sh_d = _extract_slot_urls(custom_sh_in.get(f"{base_sc}_D00")) if custom_sh_in.get(f"{base_sc}_D00") else []
            if sh_a or sh_d:
                shadow_slots_payload[base_sc] = {"A00": sh_a, "D00": sh_d}

        msg = inject_full_unit_anims_to_batunits(
            target_uid=uid,
            slots_payload=slots_payload,
            keep_raw_pos=True,
            shadow_slots_payload=shadow_slots_payload or None,
            shadow_off_x=int(payload.get("shadow_off_x", 0)),
            shadow_off_y=int(payload.get("shadow_off_y", 0)),
        )
        if on_media_changed:
            on_media_changed()
        _send_json(handler, {"ok": True, "message": msg})
        return True

    if path == "/api/apply_iso_2d":
        uid = str(payload.get("target_uid", "G000UU9001")).strip().upper()
        iso_in = payload.get("iso_2d") or {}
        req_iso = [f"STOP_{d}" for d in range(8)] + [f"MOVE_{d}" for d in range(8)]
        missing_iso = [k for k in req_iso if not iso_in.get(k)]
        if missing_iso:
            _send_json(handler, {
                "ok": False,
                "message": f"Ошибка (Глобальная карта 2D): загружены не все 16 GIF (8 Покой + 8 Движение)! Не хватает: {', '.join(missing_iso)}."
            }, status=400)
            return True

        iso_transforms_in = payload.get("iso_transforms_2d") or {}

        def _extract_iso_urls(raw_val, tf_dict=None):
            tf = tf_dict or {}
            dx = int(tf.get("dx", 0) or 0)
            dy = int(tf.get("dy", 0) or 0)
            sc = float(tf.get("scale", 1.0) or 1.0)
            need_xform = (dx != 0) or (dy != 0) or (abs(sc - 1.0) > 1e-4)

            items = raw_val if isinstance(raw_val, list) else [raw_val]
            out_u = []
            for u in items:
                if not u:
                    continue
                header, b64 = u.split(",", 1) if "," in u else ("", u)
                raw_bytes = base64.b64decode(b64)
                if "image/gif" in header.lower() or raw_bytes[:6] in (b"GIF87a", b"GIF89a"):
                    frames = extract_gif_frames_raw(raw_bytes)
                else:
                    frames = [Image.open(io.BytesIO(raw_bytes)).convert("RGBA")]
                for fr in frames:
                    if need_xform:
                        cw_f, ch_f = fr.size
                        dw = max(1, int(round(cw_f * sc)))
                        dh = max(1, int(round(ch_f * sc)))
                        px = int(round((cw_f - dw) / 2.0 + dx))
                        py = int(round((ch_f - dh) / 2.0 + dy))
                        scaled_fr = fr if (dw == cw_f and dh == ch_f) else fr.resize((dw, dh), Image.Resampling.NEAREST)
                        canv = Image.new("RGBA", (cw_f, ch_f), (0, 0, 0, 0))
                        canv.paste(scaled_fr, (px, py))
                        fr = canv
                    buf = io.BytesIO()
                    fr.save(buf, format="PNG")
                    out_u.append("data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii"))
            return out_u

        custom_iso_sh_in = payload.get("custom_iso_shadows_2d") or {}
        iso_payload = {"STOP": {}, "MOVE": {}}
        iso_sh_payload = {"STOP": {}, "MOVE": {}}
        has_any_iso_sh = False
        for d in range(8):
            iso_payload["STOP"][str(d)] = _extract_iso_urls(iso_in[f"STOP_{d}"], iso_transforms_in.get(f"STOP_{d}"))
            iso_payload["MOVE"][str(d)] = _extract_iso_urls(iso_in[f"MOVE_{d}"], iso_transforms_in.get(f"MOVE_{d}"))
            if custom_iso_sh_in.get(f"STOP_{d}"):
                iso_sh_payload["STOP"][str(d)] = _extract_iso_urls(custom_iso_sh_in[f"STOP_{d}"])
                has_any_iso_sh = True
            if custom_iso_sh_in.get(f"MOVE_{d}"):
                iso_sh_payload["MOVE"][str(d)] = _extract_iso_urls(custom_iso_sh_in[f"MOVE_{d}"])
                has_any_iso_sh = True

        msg = inject_iso_unit_anims_to_isounit(
            target_uid=uid,
            iso_slots_payload=iso_payload,
            keep_raw_pos=True,
            shadow_type=str(payload.get("shadow_type", "ground")),
            shadow_offset_x=int(payload.get("shadow_offset_x", 0)),
            shadow_offset_y=int(payload.get("shadow_offset_y", 0)),
            iso_shadow_slots_payload=iso_sh_payload if has_any_iso_sh else None,
        )
        if on_media_changed:
            on_media_changed()
        _send_json(handler, {"ok": True, "message": msg})
        return True

    if path == "/api/delete_unit_anim":
        uid = str(payload.get("target_uid", "")).strip().upper()
        seq_name = str(payload.get("seq_name", "")).strip().upper()
        domain = str(payload.get("domain", "battle")).strip().lower()
        msg = delete_unit_animation_seq(target_uid=uid, seq_name=seq_name, domain=domain)
        if on_media_changed:
            on_media_changed()
        _send_json(handler, {"ok": True, "message": msg})
        return True

    return False
