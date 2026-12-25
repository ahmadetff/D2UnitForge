import io
import os
import re
import struct
from pathlib import Path
import dbf
from PIL import Image, ImageDraw
import clone_unit_everywhere as cw
import config as root_cfg
from parsers import clean_id, load_dbf_data

RACE_TO_CAPITAL = {
    "G000RR0000": "HUMAN",
    "G000RR0001": "DWARF",
    "G000RR0002": "HERETIC",
    "G000RR0003": "UNDEAD",
    "G000RR0005": "ELF",
}

BRANCH_TO_NUM = {
    "FIGHTER": 0,
    "ARCHER": 1,
    "MAGE": 2,
    "SUPPORT": 3,
}

RACE_CODE = {
    "HUMAN": "H",
    "DWARF": "M",
    "HERETIC": "E",
    "UNDEAD": "U",
    "ELF": "F",
}

RACE_PREFIX_CAP = {
    "HUMAN": "EMP",
    "DWARF": "DW",
    "HERETIC": "HE",
    "UNDEAD": "UN",
    "ELF": "EL",
}

RACE_LORDS = {
    "HUMAN": ["g000lr0001", "g000lr0002", "g000lr0003"],
    "DWARF": ["g000lr0004", "g000lr0005", "g000lr0006"],
    "HERETIC": ["g000lr0007", "g000lr0008", "g000lr0009"],
    "UNDEAD": ["g000lr0010", "g000lr0011", "g000lr0012"],
    "ELF": ["g000lr0016", "g000lr0017", "g000lr0018"],
}


def _upsert_dbf_row(table, id_col: str, id_val: str, row_data: dict):
    target_low = str(id_val).strip().lower()
    for rec in table:
        if str(rec[id_col]).strip().lower() == target_low:
            if dbf.is_deleted(rec):
                dbf.undelete(rec)
            dbf.write(rec, **row_data)
            return
    table.append(row_data)


def _get_zero_vanilla_ids() -> set[str]:
    zero_dir = Path(root_cfg.GAME_DIR) / "D2UnitForge_Backups" / "0000_INITIAL_ZERO" / "Globals"
    ids = set()
    for fn in ("Gunits.dbf", "Gbuild.DBF", "Tglobal.dbf"):
        p = zero_dir / fn
        if p.is_file():
            for r in load_dbf_data(str(p)):
                first_val = clean_id(next(iter(r.values()), "")).lower()
                if first_val:
                    ids.add(first_val)
    return ids


def _next_free_id(existing_ids: set[str], prefix: str, start_num: int = 123) -> str:
    p_low = prefix.lower()
    vanilla = _get_zero_vanilla_ids()
    for num in range(start_num, 10000):
        cand = f"{p_low}{num:04d}"
        if cand not in existing_ids and cand not in vanilla:
            existing_ids.add(cand)
            return cand
    raise RuntimeError(f"Исчерпан лимит ID для {prefix}")
def _quantize_preserving_palette(rgba_img: Image.Image, orig_img: Image.Image) -> bytes:
    """Сохраняет PNG с оригинальной 8-битной палитрой окна строительства."""
    buf = io.BytesIO()
    if orig_img.mode == "P":
        pal_ref = orig_img.convert("P")
        res_p = rgba_img.convert("RGB").quantize(palette=pal_ref, dither=Image.Dither.NONE)
        res_p.save(buf, format="PNG")
    else:
        rgba_img.convert("RGB").quantize(colors=256, method=Image.Quantize.FASTOCTREE).save(buf, format="PNG")
    return buf.getvalue()


def _parse_dlg_branch(dlg_path: Path, race_up: str, branch_up: str) -> dict:
    rc = RACE_CODE.get(race_up, "H")
    if not dlg_path.is_file():
        return {"ok": False, "message": f"Не найден файл {dlg_path}"}

    txt = dlg_path.read_text(encoding="cp1251", errors="ignore")
    b_prefix = "OTHER" if branch_up == "SUPPORT" else branch_up
    m = re.search(
        rf"DIALOG\s+(DLG_{re.escape(rc)}_(?:{re.escape(branch_up)}|{re.escape(b_prefix)})[A-Z0-9_]*)\s*,([^\r\n]+)\r?\nBEGIN([\s\S]*?)\r?\nEND",
        txt,
        flags=re.IGNORECASE,
    )
    if not m:
        return {"ok": False, "message": f"Блок DLG_{rc}_{branch_up} не найден в Interf.dlg"}

    dlg_name = m.group(1).strip().upper()
    hdr_parts = [x.strip() for x in m.group(2).split(",")]
    sprite_name = hdr_parts[4].upper() if len(hdr_parts) > 4 and hdr_parts[4].strip() else dlg_name
    body = m.group(3)

    imgs, txts = {}, {}
    for line in body.splitlines():
        s = line.strip()
        im_m = re.match(r"^IMAGE\s+IMG_(\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)", s, flags=re.I)
        if im_m:
            idx = int(im_m.group(1))
            imgs[idx] = {"idx": idx, "x": int(im_m.group(2)), "y": int(im_m.group(3)), "x2": int(im_m.group(4)), "y2": int(im_m.group(5))}
            continue
        tx_m = re.match(r"^TEXT\s+TXT_(\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*,(.*)$", s, flags=re.I)
        if tx_m:
            idx = int(tx_m.group(1))
            txts[idx] = {"idx": idx, "x": int(tx_m.group(2)), "y": int(tx_m.group(3)), "x2": int(tx_m.group(4)), "y2": int(tx_m.group(5))}

    slots = []
    for idx in sorted(imgs.keys()):
        im = imgs[idx]
        tx = txts.get(idx)
        slots.append({
            "slot_idx": idx,
            "build_id": f"g000bb{idx:04d}",
            "x": im["x"], "y": im["y"],
            "w": max(24, im["x2"] - im["x"]), "h": max(24, im["y2"] - im["y"]),
            "tx": tx["x"] if tx else im["x"] - 10, "ty": tx["y"] if tx else im["y"] + 82,
            "tw": max(40, (tx["x2"] - tx["x"]) if tx else 98), "th": max(16, (tx["y2"] - tx["y"]) if tx else 22),
        })
    return {"ok": True, "dlg_name": dlg_name, "sprite_name": sprite_name, "slots": slots}


def get_build_tree_layout(race_key: str, branch_key: str) -> dict:
    game_dir = Path(root_cfg.GAME_DIR)
    race_up = RACE_TO_CAPITAL.get(race_key.upper(), race_key.upper())
    br_up = branch_key.upper()
    parsed = _parse_dlg_branch(game_dir / "Interf" / "Interf.dlg", race_up, br_up)
    if not parsed.get("ok"):
        return parsed

    bg_w, bg_h = 640, 480
    ff_path = game_dir / "Interf" / "Interf.ff"
    if ff_path.is_file():
        h = cw.GraphicsFfHandler(ff_path)
        fid = h.files.get(f"{parsed['sprite_name']}.PNG")
        if fid and fid in h.active_records:
            raw_b = bytes(h.active_records[fid]["raw_block"][:h.active_records[fid]["size"]])
            with Image.open(io.BytesIO(raw_b)) as im:
                bg_w, bg_h = im.size

    return {
        "ok": True, "race": race_up, "branch": br_up,
        "dlg_name": parsed["dlg_name"], "sprite_name": parsed["sprite_name"],
        "bg_url": f"/api/interf_sprite/{parsed['sprite_name']}",
        "bg_w": bg_w, "bg_h": bg_h, "slots": parsed["slots"],
    }


def get_interf_sprite_png(sprite_name: str) -> bytes | None:
    ff_path = Path(root_cfg.GAME_DIR) / "Interf" / "Interf.ff"
    if not ff_path.is_file():
        return None
    h = cw.GraphicsFfHandler(ff_path)
    fid = h.files.get(f"{sprite_name.strip().upper()}.PNG")
    if not fid or fid not in h.active_records:
        return None
    raw_b = bytes(h.active_records[fid]["raw_block"][:h.active_records[fid]["size"]])
    with Image.open(io.BytesIO(raw_b)) as im:
        out = io.BytesIO()
        im.convert("RGBA").save(out, format="PNG")
        return out.getvalue()
def _clone_icon_in_iconbld_ff(iconbld_path: Path, pairs: list[tuple[str, str]]):
    """Клонирует все PNG-варианты иконок построек (включая $1) через GraphicsFfHandler."""
    if not iconbld_path.is_file() or not pairs:
        return
    h = cw.GraphicsFfHandler(iconbld_path)
    max_uid = max(h.all_records.keys())
    changed = False
    for donor_bid, target_bid in pairs:
        d_pref = donor_bid.strip().upper()
        t_pref = target_bid.strip().upper()
        matching_keys = [fn for fn in h.files.keys() if fn == f"{d_pref}.PNG" or fn.startswith(f"{d_pref}$")]
        if not matching_keys:
            fallback_fn = next((fn for fn in h.files.keys() if fn.startswith("G000BB") and fn.endswith(".PNG")), None)
            if fallback_fn:
                matching_keys = [fallback_fn]
        for d_fn in matching_keys:
            d_fid = h.files.get(d_fn)
            if not d_fid or d_fid not in h.active_records:
                continue
            suffix = d_fn[len(d_pref):] if d_fn.startswith(d_pref) else ".PNG"
            t_fn = f"{t_pref}{suffix}"
            src_rec = h.active_records[d_fid]
            png_copy = bytearray(src_rec["raw_block"][:src_rec["size"]])
            if t_fn in h.files and h.files[t_fn] in h.active_records:
                t_rec = h.active_records[h.files[t_fn]]
                t_rec["raw_block"] = png_copy
                t_rec["size"] = len(png_copy)
                t_rec["real_size"] = len(png_copy)
            else:
                max_uid += 1
                new_rec = {
                    "unk1": 0, "id": max_uid, "size": len(png_copy), "real_size": len(png_copy),
                    "is_not_deleted": 1, "magic": 0, "raw_block": png_copy,
                }
                h.record_list.append(new_rec)
                h.active_records[max_uid] = new_rec
                h.all_records[max_uid] = new_rec
                h.files[t_fn] = max_uid
            changed = True
    if changed:
        h.save(iconbld_path)


def _write_custom_icons_to_iconbld_ff(iconbld_path: Path, custom_icons: list[tuple[str, str]]):
    """Записывает пользовательские PNG-иконки (<BUILD_ID>.PNG) напрямую в IconBld.ff."""
    import base64
    if not iconbld_path.is_file() or not custom_icons:
        return
    h = cw.GraphicsFfHandler(iconbld_path)
    ref_mode = "RGB"
    ref_size = None
    ref_fn = next((fn for fn in h.files.keys() if fn.startswith("G000BB") and fn.endswith(".PNG")), None)
    if ref_fn and h.files[ref_fn] in h.active_records:
        r_rec = h.active_records[h.files[ref_fn]]
        with Image.open(io.BytesIO(bytes(r_rec["raw_block"][:r_rec["size"]]))) as ref_im:
            ref_mode = ref_im.mode
            ref_size = ref_im.size

    max_uid = max(h.all_records.keys())
    changed = False
    for target_bid, data_uri in custom_icons:
        if not data_uri or "," not in data_uri:
            continue
        raw_png = base64.b64decode(data_uri.split(",", 1)[1])
        with Image.open(io.BytesIO(raw_png)) as src_im:
            rgba = src_im.convert("RGBA")
            if ref_size and rgba.size != ref_size:
                rgba = rgba.resize(ref_size, Image.Resampling.LANCZOS)
            bg = Image.new("RGBA", rgba.size, (0, 0, 0, 255))
            comp = Image.alpha_composite(bg, rgba)
            out_buf = io.BytesIO()
            if ref_mode == "P":
                comp.convert("RGB").quantize(colors=256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE).save(out_buf, format="PNG")
            else:
                comp.convert("RGB").save(out_buf, format="PNG")
            png_bytes = bytearray(out_buf.getvalue())

        t_up = target_bid.strip().upper()
        for t_fn in (f"{t_up}.PNG",):
            if t_fn in h.files and h.files[t_fn] in h.active_records:
                rec = h.active_records[h.files[t_fn]]
                rec["raw_block"] = png_bytes
                rec["size"] = len(png_bytes)
                rec["real_size"] = len(png_bytes)
            else:
                max_uid += 1
                new_rec = {
                    "unk1": 0, "id": max_uid, "size": len(png_bytes), "real_size": len(png_bytes),
                    "is_not_deleted": 1, "magic": 0, "raw_block": png_bytes,
                }
                h.record_list.append(new_rec)
                h.active_records[max_uid] = new_rec
                h.all_records[max_uid] = new_rec
                h.files[t_fn] = max_uid
            changed = True
    if changed:
        h.save(iconbld_path)


def _add_building_to_capital_ff_and_dat(game_dir: Path, race_up: str, pairs: list[tuple[str, str]]):
    """Клонирует спрайт в Capital.ff с сортировкой INDEX.OPT и прописывает в Capital.dat."""
    if not pairs:
        return
    cap_ff = game_dir / "Imgs" / "Capital.ff"
    cap_dat = game_dir / "Imgs" / "Capital.dat"
    if not (cap_ff.is_file() and cap_dat.is_file()):
        return

    txt = cap_dat.read_text(encoding="cp1251", errors="ignore")
    sec_m = re.search(rf"(\[{re.escape(race_up)}\][\s\S]*?)(?=\r?\n\[[A-Z]+\]|\Z)", txt)
    if not sec_m:
        return
    sec = sec_m.group(1)
    r_pref = RACE_PREFIX_CAP.get(race_up, "EMP")

    h = cw.GraphicsFfHandler(cap_ff)
    idx_fid = h._find_system_file("INDEX.OPT")
    opt_fid = h._find_system_file("IMAGES.OPT")
    if not (idx_fid and opt_fid):
        return

    idx_rec = h.active_records[idx_fid]
    opt_rec = h.active_records[opt_fid]
    idx_data = bytes(idx_rec["raw_block"][:idx_rec["size"]])
    opt_buf = bytearray(opt_rec["raw_block"][:opt_rec["size"]])

    count, first_fid = struct.unpack_from("<II", idx_data, 0)
    records = []
    p = 8
    for _ in range(count):
        ne = idx_data.find(b"\x00", p)
        if ne == -1:
            break
        rn = idx_data[p:ne]
        p = ne + 1
        if p + 12 <= len(idx_data):
            a, b, c_id = struct.unpack_from("<III", idx_data, p)
            p += 12
        else:
            a, b = struct.unpack_from("<II", idx_data, p)
            c_id = None
            p += 8
        records.append({"name": rn.decode("ascii", errors="ignore").upper(), "raw_name": rn, "a": a, "b": b, "c": c_id})

    for i, r in enumerate(records):
        r["own_fid"] = first_fid if i == 0 else records[i - 1]["c"]
    max_uid = max(h.all_records.keys())
    ff_changed = False

    for donor_bid, target_bid in pairs:
        d_up = donor_bid.strip().upper()
        t_up = target_bid.strip().upper()
        if t_up in sec.upper():
            continue

        donor_layer_m = re.search(rf"^LAYER_\d+={re.escape(d_up)},([A-Z0-9_]+),([^\r\n]+)$", sec, flags=re.M | re.I)
        if not donor_layer_m:
            donor_layer_m = re.search(r"^LAYER_\d+=G000BB\d{4},([A-Z0-9_]+),([^\r\n]+)$", sec, flags=re.M | re.I)
        if not donor_layer_m:
            continue

        donor_spr = donor_layer_m.group(1).strip().upper()
        rest_params = donor_layer_m.group(2).strip()
        target_spr = f"{r_pref}_B{t_up[-4:]}"

        donor_png_fid = h.files.get(f"{donor_spr}.PNG")
        donor_idx_rec = next((r for r in records if r["name"] == donor_spr), None)
        if donor_png_fid and donor_idx_rec and donor_png_fid in h.active_records:
            src_png = h.active_records[donor_png_fid]
            png_copy = bytearray(src_png["raw_block"][:src_png["size"]])
            max_uid += 1
            new_png_rec = {
                "unk1": 0, "id": max_uid, "size": len(png_copy), "real_size": len(png_copy),
                "is_not_deleted": 1, "magic": 0, "raw_block": png_copy,
            }
            h.record_list.append(new_png_rec)
            h.active_records[max_uid] = new_png_rec
            h.all_records[max_uid] = new_png_rec
            h.files[f"{target_spr}.PNG"] = max_uid

            desc_bytes = bytearray(opt_buf[donor_idx_rec["a"] : donor_idx_rec["a"] + donor_idx_rec["b"]])
            desc_bytes = desc_bytes.replace(donor_spr.encode("ascii") + b"\x00", target_spr.encode("ascii") + b"\x00")
            new_a = len(opt_buf)
            opt_buf.extend(desc_bytes)

            records = [r for r in records if r["name"] != target_spr]
            records.append({
                "name": target_spr, "raw_name": target_spr.encode("ascii"),
                "a": new_a, "b": len(desc_bytes), "c": None, "own_fid": max_uid,
            })
            ff_changed = True
            use_spr = target_spr
        else:
            use_spr = donor_spr

        li_nums = [int(x) for x in re.findall(r"^LAYERINFO_(\d+)=", sec, flags=re.M)]
        next_li = (max(li_nums) + 1) if li_nums else 25
        sec = re.sub(r"(LayerInfoCount\s*=\s*)(\d+)", lambda m: f"{m.group(1)}{int(m.group(2)) + 1}", sec, count=1)
        sec = re.sub(r"(\r?\n)(LayerCount\s*=)", lambda m: f"\nLAYERINFO_{next_li:02d}=0,{t_up},{m.group(1)}{m.group(2)}", sec, count=1)

        l_nums = [int(x) for x in re.findall(r"^LAYER_(\d+)=", sec, flags=re.M)]
        next_l = (max(l_nums) + 1) if l_nums else 501
        sec = re.sub(r"(LayerCount\s*=\s*)(\d+)", lambda m: f"{m.group(1)}{int(m.group(2)) + 1}", sec, count=1)
        sec = sec.rstrip("\r\n") + f"\nLAYER_{next_l}={t_up},{use_spr},{rest_params}\n"

    if ff_changed:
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
        opt_rec["raw_block"] = opt_buf
        opt_rec["size"] = len(opt_buf)
        opt_rec["real_size"] = len(opt_buf)
        h.save(cap_ff)

    cap_dat.write_text(txt.replace(sec_m.group(1), sec, 1), encoding="cp1251", errors="ignore")


def save_build_tree_layout(payload: dict | None = None, **kwargs) -> tuple[bool, str]:
    data = dict(payload) if isinstance(payload, dict) else {}
    data.update(kwargs)
    race_key = str(data.get("race", "")).strip().upper()
    branch_key = str(data.get("branch_key") or data.get("branch") or "").strip().upper()
    slots = data.get("slots") or []
    deleted_bids = data.get("deleted_bids") or []
    edges = data.get("edges") or []

    race_up = RACE_TO_CAPITAL.get(race_key, race_key)
    br_up = branch_key.upper()
    race_id = next((k for k, v in RACE_TO_CAPITAL.items() if v == race_up), "g000rr0000").lower()
    branch_num = BRANCH_TO_NUM.get(br_up, 0)
    game_dir = Path(root_cfg.GAME_DIR)
    dbf_dir, imgs_dir, interf_dir = game_dir / "Globals", game_dir / "Imgs", game_dir / "Interf"
    dlg_path, ff_path = interf_dir / "Interf.dlg", interf_dir / "Interf.ff"
    iconbld_path = imgs_dir / "IconBld.ff"
    gbuild_path, gbuilist_path = dbf_dir / "Gbuild.DBF", dbf_dir / "GbuiList.dbf"
    gunits_path, tglobal_path = dbf_dir / "Gunits.dbf", dbf_dir / "Tglobal.dbf"

    parsed = _parse_dlg_branch(dlg_path, race_up, br_up)
    if not parsed.get("ok"):
        return {"ok": False, "message": parsed.get("message", "Ошибка разбора Interf.dlg")}

    dlg_name, sprite_name = parsed["dlg_name"], parsed["sprite_name"]
    orig_slots_by_idx = {s["slot_idx"]: s for s in parsed["slots"]}

    root_cfg.init_paths(str(game_dir))
    snap = root_cfg.make_snapshot(f"Конструктор дерева ({race_up})", f"Ветка {sprite_name}")

    existing_bids = {clean_id(r.get("BUILD_ID")).lower() for r in load_dbf_data(str(gbuild_path)) if clean_id(r.get("BUILD_ID"))}
    existing_tids = {clean_id(r.get("TXT_ID")).lower() for r in load_dbf_data(str(tglobal_path)) if clean_id(r.get("TXT_ID"))}

    del_set = {str(x).strip().lower() for x in deleted_bids if str(x).strip()}
    icon_pairs_to_clone, new_bids_created = [], []
    id_remap = {}

    for sl in slots:
        raw_bid = str(sl.get("build_id", "")).strip().lower()
        if not raw_bid or raw_bid == "new" or raw_bid.startswith("new_") or sl.get("is_new"):
            new_bid = _next_free_id(existing_bids, "g000bb", 123)
            if raw_bid:
                id_remap[raw_bid] = new_bid
            sl["build_id"], sl["slot_idx"] = new_bid, int(new_bid[-4:])
            new_bids_created.append(new_bid)
        else:
            sl["build_id"] = raw_bid
            m_num = re.search(r"(\d+)$", raw_bid)
            if m_num:
                sl["slot_idx"] = int(m_num.group(1))

    # Переводим все ссылки req (например, "new_1") и доноров иконок на реальные g000bbXXXX
    for sl in slots:
        raw_req = str(sl.get("req") or "").strip().lower()
        if raw_req in id_remap:
            sl["req"] = id_remap[raw_req]
        if sl["build_id"] in new_bids_created:
            donor_b = str(sl.get("donor_icon") or sl.get("donor_bid") or sl.get("req") or "g000bb0001").strip().lower()
            if donor_b in id_remap:
                donor_b = id_remap[donor_b]
            icon_pairs_to_clone.append((donor_b if donor_b and donor_b != "g000000000" else "g000bb0001", sl["build_id"]))

    gb_pre_map = {
        clean_id(r.get("BUILD_ID")).lower(): r
        for r in load_dbf_data(str(gbuild_path))
        if clean_id(r.get("BUILD_ID"))
    }
    for sl in slots:
        db_b = gb_pre_map.get(sl["build_id"])
        if db_b:
            if "level" not in sl or sl.get("level") is None:
                sl["level"] = int(db_b.get("LEVEL") or 1)
            if "req" not in sl or sl.get("req") is None:
                sl["req"] = clean_id(db_b.get("REQUIRED")).lower()

    slots_by_bid = {sl["build_id"]: sl for sl in slots}
    for sl in slots:
        rb = str(sl.get("req") or "").strip().lower()
        if rb in slots_by_bid and int(slots_by_bid[rb].get("level") or 1) >= 5:
            parent_title = str(slots_by_bid[rb].get("title") or rb.upper()).strip()
            return {"ok": False, "message": f"Ограничение игры: максимальный уровень здания — T5! Нельзя вести ветку дальше от «{parent_title}» (T5)."}

    # В Disciples 2 стартовые постройки боевой ветки начинаются с T2 (REQUIRED = g000000000)
    if br_up != "SPECIAL":
        for sl in slots:
            cur_req = str(sl.get("req") or "").strip().lower()
            if (not cur_req or cur_req == "g000000000" or cur_req in del_set) and int(sl.get("level") or 1) < 2:
                sl["level"] = 2


    for _ in range(6):
        for sl in slots:
            rb = str(sl.get("req") or "").strip().lower()
            if rb in slots_by_bid:
                p_lvl = int(slots_by_bid[rb].get("level") or 1)
                if p_lvl >= 5:
                    parent_title = str(slots_by_bid[rb].get("title") or rb.upper()).strip()
                    return {"ok": False, "message": f"Ограничение игры: максимальный уровень здания — T5! Нельзя вести ветку дальше от «{parent_title}» (T5)."}
                if int(sl.get("level") or 1) <= p_lvl:
                    sl["level"] = p_lvl + 1

    t_gb = dbf.Table(str(gbuild_path), codepage="cp866")
    t_gb.open(mode=dbf.READ_WRITE)
    b_by_id = {str(r["BUILD_ID"]).strip().lower(): r for r in t_gb if not dbf.is_deleted(r)}
    t_tg = dbf.Table(str(tglobal_path), codepage="cp866")
    t_tg.open(mode=dbf.READ_WRITE)

    for sl in slots:
        bid = sl["build_id"]
        req_bid = str(sl.get("req") or "g000000000").strip().lower() or "g000000000"
        if req_bid in del_set:
            req_bid = "g000000000"
        cost_str = f"g{max(0, min(9999, int(sl.get('gold') or 0))):04d}:r0000:y0000:e0000:w0000"
        level = max(1, min(5, int(sl.get("level") or 1)))
        title, desc = str(sl.get("title") or bid.upper()).strip(), str(sl.get("desc") or "").strip()

        if bid in b_by_id:
            rec = b_by_id[bid]
            ntid, dtid = str(rec["NAME_TXT"]).strip().lower(), str(rec["DESC_TXT"]).strip().lower()
            dbf.write(rec, REQUIRED=req_bid, COST=cost_str, LEVEL=level)
            if ntid and ntid != "x000000000":
                _upsert_dbf_row(t_tg, "TXT_ID", ntid, {"TXT_ID": ntid, "TEXT": title, "VERIFIED": False, "CONTEXT": ""})
            if desc and dtid and dtid != "x000000000":
                _upsert_dbf_row(t_tg, "TXT_ID", dtid, {"TXT_ID": dtid, "TEXT": desc, "VERIFIED": False, "CONTEXT": ""})
        else:
            ntid, dtid = _next_free_id(existing_tids, "x000tg", 9001), _next_free_id(existing_tids, "x000tg", 9001)
            _upsert_dbf_row(t_tg, "TXT_ID", ntid, {"TXT_ID": ntid, "TEXT": title, "VERIFIED": False, "CONTEXT": ""})
            _upsert_dbf_row(t_tg, "TXT_ID", dtid, {"TXT_ID": dtid, "TEXT": desc, "VERIFIED": False, "CONTEXT": ""})
            row_data = {f: next(iter(b_by_id.values()))[f] for f in t_gb.field_names}
            row_data.update({
                "BUILD_ID": bid, "NAME_TXT": ntid, "DESC_TXT": dtid, "REQUIRED": req_bid,
                "COST": cost_str, "LEVEL": level, "CATEGORY": 3, "BRANCH": branch_num,
                "PIC_1": "", "FRAME_1": None, "FRAME_2": None, "POS_X": None, "POS_Y": None,
                "POS_CX": None, "POS_CY": None, "POS_Z": None, "COMMENTS": f"Custom {bid.upper()}",
            })
            _upsert_dbf_row(t_gb, "BUILD_ID", bid, row_data)

    if del_set:
        vanilla_bids = _get_zero_vanilla_ids()
        for rec_del in t_gb:
            if not dbf.is_deleted(rec_del):
                b_del_id = str(rec_del["BUILD_ID"]).strip().lower()
                if b_del_id in del_set and b_del_id not in vanilla_bids:
                    dbf.delete(rec_del)

    t_tg.close()
    t_gb.close()
    root_cfg.ensure_dbf_integrity(str(tglobal_path))
    root_cfg.ensure_dbf_integrity(str(gbuild_path))

    if gbuilist_path.is_file() and (new_bids_created or del_set):
        t_bl = dbf.Table(str(gbuilist_path), codepage="cp866")
        t_bl.open(mode=dbf.READ_WRITE)
        if del_set:
            for r_bl in t_bl:
                if not dbf.is_deleted(r_bl) and str(r_bl["BUILD_ID"]).strip().lower() in del_set:
                    dbf.delete(r_bl)
        if new_bids_created:
            lords = RACE_LORDS.get(race_up, ["g000lr0001", "g000lr0002", "g000lr0003"])
            existing_pairs = {(str(r["LORD_ID"]).strip().lower(), str(r["BUILD_ID"]).strip().lower()) for r in t_bl if not dbf.is_deleted(r)}
            for nbid in new_bids_created:
                for lid in lords:
                    if (lid, nbid) not in existing_pairs:
                        t_bl.append({"LORD_ID": lid, "BUILD_ID": nbid})
        t_bl.close()
        root_cfg.ensure_dbf_integrity(str(gbuilist_path))

    if del_set:
        t_un_clean = dbf.Table(str(gunits_path), codepage="cp866")
        t_un_clean.open(mode=dbf.READ_WRITE)
        for rec_uc in t_un_clean:
            if dbf.is_deleted(rec_uc):
                continue
            enr_v = str(rec_uc["ENROLL_B"]).strip().lower()
            upg_v = str(rec_uc["UPGRADE_B"]).strip().lower()
            upd_fields = {}
            if enr_v in del_set:
                upd_fields["ENROLL_B"] = "g000000000"
            if upg_v in del_set:
                upd_fields["UPGRADE_B"] = "g000000000"
                upd_fields["PREV_ID"] = "g000000000"
            if upd_fields:
                dbf.write(rec_uc, **upd_fields)
        t_un_clean.close()
        root_cfg.ensure_dbf_integrity(str(gunits_path))

    RACE_SUBRACE_NUM = {"HUMAN": 1, "UNDEAD": 2, "HERETIC": 3, "DWARF": 4, "ELF": 14}
    target_subrace = RACE_SUBRACE_NUM.get(race_up, 1)

    # Проверяем, не назначен ли один и тот же юнит в несколько построек или в постройку другой ветки
    import sys as _sys
    app_mod = _sys.modules.get("app") or _sys.modules.get("__main__")
    gunits_pre = load_dbf_data(str(gunits_path))
    pre_by_id = {clean_id(r.get("UNIT_ID")).lower(): r for r in gunits_pre}
    seen_in_slots = set()
    for sl in slots:
        uid_chk = str(sl.get("unit_id") or "").strip().lower()
        if not uid_chk or uid_chk not in pre_by_id:
            continue
        if uid_chk in seen_in_slots:
            return {"ok": False, "message": f"Юнит {uid_chk.upper()} назначен сразу в несколько построек! Для каждой постройки нужен отдельный юнит или его клон."}
        seen_in_slots.add(uid_chk)
        u_chk_row = pre_by_id[uid_chk]
        cur_enr = clean_id(u_chk_row.get("ENROLL_B")).lower()
        cur_upg = clean_id(u_chk_row.get("UPGRADE_B")).lower()
        occupied_bid = cur_enr if (cur_enr and cur_enr != "g000000000") else (cur_upg if (cur_upg and cur_upg != "g000000000") else "")
        if occupied_bid and occupied_bid != sl["build_id"] and occupied_bid not in del_set:
            return {"ok": False, "message": f"Юнит {uid_chk.upper()} уже закреплён за постройкой {occupied_bid.upper()}! Выберите свободного юнита или создайте клона."}

    # Проверяем совпадение размера юнитов (1 клетка / 2 клетки) в цепочке эволюции
    for sl in slots:
        u_cur_id = str(sl.get("unit_id") or "").strip().lower()
        rb = str(sl.get("req") or "").strip().lower()
        if u_cur_id in pre_by_id and rb in slots_by_bid:
            u_par_id = str(slots_by_bid[rb].get("unit_id") or "").strip().lower()
            if u_par_id in pre_by_id:
                cur_small = bool(pre_by_id[u_cur_id].get("SIZE_SMALL"))
                par_small = bool(pre_by_id[u_par_id].get("SIZE_SMALL"))
                if cur_small != par_small:
                    return {"ok": False, "message": f"Несовместимый размер юнитов в ветке: «{sl.get('title') or sl['build_id']}» ({'1 кл.' if cur_small else '2 кл.'}) не может развиваться из «{slots_by_bid[rb].get('title') or rb}» ({'1 кл.' if par_small else '2 кл.'})."}
    for sl in slots:
        uid_raw = str(sl.get("unit_id") or "").strip().lower()
        if not uid_raw or uid_raw not in pre_by_id:
            continue
        u_row = pre_by_id[uid_raw]
        u_race = clean_id(u_row.get("RACE_ID")).lower()
        b_lvl = max(1, min(5, int(sl.get("level") or 1)))
        if (u_race != race_id or int(u_row.get("LEVEL") or 1) != b_lvl) and hasattr(app_mod, "create_leveled_unit_clone"):
            ok_c, new_uid_up = app_mod.create_leveled_unit_clone(uid_raw.upper(), b_lvl)
            if ok_c and new_uid_up:
                sl["unit_id"] = new_uid_up.lower()

    # 1. Для СУЩЕСТВУЮЩИХ зданий вызываем штатную apply_building_unit_change из app.py, если юнит поменялся
    gunits_cur = load_dbf_data(str(gunits_path))
    cur_by_id = {clean_id(r.get("UNIT_ID")).lower(): r for r in gunits_cur}
    existing_slot_uids = []
    for sl in slots:
        bid = sl["build_id"]
        uid = str(sl.get("unit_id") or "").strip().lower()
        if bid in new_bids_created or not uid or uid not in cur_by_id:
            continue
        existing_slot_uids.append(uid)
        r_u = cur_by_id[uid]
        already_here = (clean_id(r_u.get("ENROLL_B")).lower() == bid or clean_id(r_u.get("UPGRADE_B")).lower() == bid)
        if not already_here and hasattr(app_mod, "apply_building_unit_change"):
            app_mod.apply_building_unit_change(bid.upper(), uid.upper())

    if existing_slot_uids:
        t_un_ex = dbf.Table(str(gunits_path), codepage="cp866")
        t_un_ex.open(mode=dbf.READ_WRITE)
        for rec_u in t_un_ex:
            if not dbf.is_deleted(rec_u) and str(rec_u["UNIT_ID"]).strip().lower() in existing_slot_uids:
                dbf.write(rec_u, RACE_ID=race_id, SUBRACE=target_subrace)
        t_un_ex.close()
        root_cfg.ensure_dbf_integrity(str(gunits_path))

    # 2. Для НОВЫХ зданий привязываем юнита в Gunits.dbf с гарантией LEVEL > родителя
    t_un = dbf.Table(str(gunits_path), codepage="cp866")
    t_un.open(mode=dbf.READ_WRITE)
    u_by_id = {str(r["UNIT_ID"]).strip().lower(): r for r in t_un if not dbf.is_deleted(r)}
    slot_unit_map = {}
    for sl in slots:
        b_key = sl["build_id"]
        u_cand = str(sl.get("unit_id") or "").strip().lower()
        if u_cand in u_by_id:
            slot_unit_map[b_key] = u_cand
        else:
            db_u = next(
                (
                    uid_k for uid_k, r_db in u_by_id.items()
                    if str(r_db["ENROLL_B"]).strip().lower() == b_key or str(r_db["UPGRADE_B"]).strip().lower() == b_key
                ),
                "",
            )
            if db_u:
                slot_unit_map[b_key] = db_u

    # Находим базового T1-юнита этой ветки (нанимаемого без постройки в столице)
    base_t1_uid = next(
        (
            uk for uk, ru in u_by_id.items()
            if str(ru["RACE_ID"]).strip().lower() == race_id
            and int(ru["BRANCH"] if ru["BRANCH"] is not None else -1) == branch_num
            and int(ru["LEVEL"] or 0) == 1
            and int(ru["UNIT_CAT"] or 0) == 0
            and str(ru["PREV_ID"]).strip().lower() in ("", "g000000000")
            and str(ru["ENROLL_B"]).strip().lower() in ("", "g000000000")
            and str(ru["UPGRADE_B"]).strip().lower() in ("", "g000000000")
        ),
        "",
    )
    if not base_t1_uid:
        for sl_ex in slots:
            if sl_ex["build_id"] not in new_bids_created:
                u_ex = slot_unit_map.get(sl_ex["build_id"], "")
                if u_ex and u_ex in u_by_id:
                    cand_prev = str(u_by_id[u_ex]["PREV_ID"]).strip().lower()
                    if cand_prev and cand_prev != "g000000000" and cand_prev in u_by_id:
                        base_t1_uid = cand_prev
                        break

    for sl in slots:
        bid = sl["build_id"]
        if bid not in new_bids_created and bid < "g000bb0123":
            continue
        uid = slot_unit_map.get(bid, "")
        if not uid:
            continue
        rec_u = u_by_id[uid]
        b_lvl = max(1, min(5, int(sl.get("level") or 1)))
        req_bid = str(sl.get("req") or "").strip().lower()
        if not req_bid or req_bid == "g000000000" or req_bid in del_set:
            if br_up != "SPECIAL" and base_t1_uid and base_t1_uid != uid:
                dbf.write(rec_u, RACE_ID=race_id, SUBRACE=target_subrace, BRANCH=branch_num, LEVEL=max(2, b_lvl), ENROLL_B="g000000000", UPGRADE_B=bid, PREV_ID=base_t1_uid)
            else:
                dbf.write(rec_u, RACE_ID=race_id, SUBRACE=target_subrace, BRANCH=branch_num, LEVEL=b_lvl, ENROLL_B=bid, UPGRADE_B="g000000000", PREV_ID="g000000000")
        else:
            p_uid = slot_unit_map.get(req_bid, "")
            p_lvl = int(u_by_id[p_uid]["LEVEL"] or 1) if p_uid in u_by_id else (b_lvl - 1)
            final_u_lvl = max(b_lvl, p_lvl + 1)
            dbf.write(rec_u, RACE_ID=race_id, SUBRACE=target_subrace, BRANCH=branch_num, LEVEL=final_u_lvl, ENROLL_B="g000000000", UPGRADE_B=bid, PREV_ID=(p_uid if p_uid and p_uid != uid else "g000000000"))

    t_un.close()
    root_cfg.ensure_dbf_integrity(str(gunits_path))

    if icon_pairs_to_clone:
        _clone_icon_in_iconbld_ff(iconbld_path, icon_pairs_to_clone)
    custom_icons_list = [
        (sl["build_id"], str(sl.get("custom_icon_b64") or ""))
        for sl in slots
        if str(sl.get("custom_icon_b64") or "").startswith("data:image/")
    ]
    if custom_icons_list:
        _write_custom_icons_to_iconbld_ff(iconbld_path, custom_icons_list)

    if dlg_path.is_file():
        dlg_txt = dlg_path.read_text(encoding="cp1251", errors="ignore")
        m = re.search(rf"(DIALOG\s+{re.escape(dlg_name)}\b[^\r\n]*\r?\nBEGIN\r?\n)([\s\S]*?)(\r?\nEND)", dlg_txt, flags=re.I)
        if m:
            active_idxs = {sl["slot_idx"] for sl in slots}
            kept_lines = [
                ln for ln in m.group(2).splitlines()
                if not (re.match(r"^\s*(?:IMAGE\s+IMG_|TEXT\s+TXT_)(\d+)\b", ln, flags=re.I) and int(re.match(r"^\s*(?:IMAGE\s+IMG_|TEXT\s+TXT_)(\d+)\b", ln, flags=re.I).group(1)) not in active_idxs)
            ]
            img_lines, txt_lines = [], []
            other_lines = [
                ln for ln in kept_lines
                if not re.match(r"^\s*(?:IMAGE\s+IMG_|TEXT\s+TXT_)\d+\b", ln, flags=re.I)
            ]
            for sl in slots:
                idx, x, y = sl["slot_idx"], int(sl["x"]), int(sl["y"])
                x2, y2 = x + int(sl.get("w", 77)), y + int(sl.get("h", 74))
                tx, ty = int(sl.get("tx", x - 13)), int(sl.get("ty", y + 80))
                tx2, ty2 = tx + int(sl.get("tw", 100)), ty + int(sl.get("th", 16))
                img_lines.append(f"\tIMAGE\tIMG_{idx},{x},{y},{x2},{y2},,\"\"")
                txt_lines.append(f"\tTEXT\tTXT_{idx},{tx},{ty},{tx2},{ty2},\\hC;\\vC;,\"\",\"\"")
            kept_lines = other_lines + img_lines + txt_lines
            dlg_path.write_text(dlg_txt.replace(m.group(0), m.group(1) + "\n" + "\n".join(kept_lines) + "\n" + m.group(3), 1), encoding="cp1251", errors="ignore")

    if ff_path.is_file():
        h_if = cw.GraphicsFfHandler(ff_path)
        rc = RACE_CODE.get(race_up, "H")
        cb_dir = Path(__file__).resolve().parent / "CapitalBuilding"
        bg_p = cb_dir / f"build_bg_{rc}.png"
        fr_p = cb_dir / f"buildframe_{rc}.png"
        br_p = cb_dir / "buildframe_branch.png"

        def _render_tree_bg(target_size):
            canvas = Image.open(bg_p).convert("RGBA").resize(target_size, Image.Resampling.LANCZOS) if bg_p.is_file() else Image.new("RGBA", target_size, (0, 0, 0, 255))
            branches_list = data.get("branches") or edges
            if br_p.is_file() and branches_list:
                br_tile = Image.open(br_p).convert("RGBA")
                br_mirror = Image.new("RGBA", (br_tile.width, br_tile.height * 2), (0, 0, 0, 0))
                br_mirror.paste(br_tile, (0, 0))
                br_mirror.paste(br_tile.transpose(Image.Transpose.FLIP_TOP_BOTTOM), (0, br_tile.height))
                slot_by_b = {sl["build_id"].lower(): sl for sl in slots}
                import math
                for br in branches_list:
                    if "x1" in br and "y1" in br and "x2" in br and "y2" in br:
                        x1, y1, x2, y2 = float(br["x1"]), float(br["y1"]), float(br["x2"]), float(br["y2"])
                    else:
                        sf, st = slot_by_b.get(str(br.get("from", "")).lower()), slot_by_b.get(str(br.get("to", "")).lower())
                        if not (sf and st):
                            continue
                        x1, y1 = float(sf["x"]) + 39, float(sf["y"]) + 68
                        x2, y2 = float(st["x"]) + 39, float(st["y"]) + 18
                    dx, dy = x2 - x1, y2 - y1
                    length = max(4, int(round(math.hypot(dx, dy))))
                    strip = Image.new("RGBA", (br_mirror.width, length), (0, 0, 0, 0))
                    for yy in range(0, length, br_mirror.height):
                        strip.paste(br_mirror, (0, yy))
                    ang = -(math.degrees(math.atan2(dy, dx)) - 90.0)
                    rot = strip.rotate(ang, expand=True, resample=Image.Resampling.BICUBIC)
                    mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
                    canvas.alpha_composite(rot, (int(round(mx - rot.width / 2.0)), int(round(my - rot.height / 2.0))))
            if fr_p.is_file():
                fr_im = Image.open(fr_p).convert("RGBA")
                for sl in slots:
                    canvas.alpha_composite(fr_im, (int(sl["x"]) - 24, int(sl["y"]) - 22))
            return canvas

        fid = h_if.files.get(f"{sprite_name}.PNG")
        if fid and fid in h_if.active_records:
            rec_if = h_if.active_records[fid]
            orig_bytes = bytes(rec_if["raw_block"][:rec_if["size"]])
            with Image.open(io.BytesIO(orig_bytes)) as orig_im:
                png_bytes = _quantize_preserving_palette(_render_tree_bg(orig_im.size), orig_im)
                rec_if["raw_block"], rec_if["size"], rec_if["real_size"] = bytearray(png_bytes), len(png_bytes), len(png_bytes)
                h_if.save(ff_path)
        else:
            idx_fid = h_if._find_system_file("INDEX.OPT")
            opt_fid = h_if._find_system_file("IMAGES.OPT")
            if idx_fid and opt_fid:
                idx_b = bytes(h_if.active_records[idx_fid]["raw_block"][:h_if.active_records[idx_fid]["size"]])
                opt_b = bytes(h_if.active_records[opt_fid]["raw_block"][:h_if.active_records[opt_fid]["size"]])
                icnt = struct.unpack_from("<I", idx_b, 0)[0]
                ip = 4
                for _ in range(icnt):
                    if ip + 4 > len(idx_b):
                        break
                    p_uid = struct.unpack_from("<I", idx_b, ip)[0]
                    ip += 4
                    end = idx_b.find(b"\x00", ip)
                    rname = idx_b[ip:end].decode("ascii", errors="ignore").upper()
                    ip = end + 1
                    off, _ = struct.unpack_from("<II", idx_b, ip)
                    ip += 8
                    if rname == sprite_name.upper() and p_uid in h_if.active_records:
                        ptr = off + 1035
                        fcnt = struct.unpack_from("<I", opt_b, ptr)[0]
                        ptr += 4
                        for _ in range(fcnt):
                            fe = opt_b.find(b"\x00", ptr)
                            fn = opt_b[ptr:fe].decode("ascii", errors="ignore").upper()
                            ptr = fe + 1
                            pcnt, canv_w, canv_h = struct.unpack_from("<III", opt_b, ptr)
                            ptr += 12
                            if fn == rname:
                                new_bg = _render_tree_bg((canv_w, canv_h))
                                atl_rec = h_if.active_records[p_uid]
                                atl_raw = bytes(atl_rec["raw_block"][:atl_rec["size"]])
                                with Image.open(io.BytesIO(atl_raw)) as orig_atl:
                                    atl_rgba = orig_atl.convert("RGBA")
                                    for _ in range(pcnt):
                                        dx, dy, sx, sy, w_p, h_p = struct.unpack_from("<6I", opt_b, ptr)
                                        ptr += 24
                                        atl_rgba.paste(new_bg.crop((dx, dy, dx + w_p, dy + h_p)), (sx, sy))
                                    atl_bytes = _quantize_preserving_palette(atl_rgba, orig_atl)
                                    atl_rec["raw_block"], atl_rec["size"], atl_rec["real_size"] = bytearray(atl_bytes), len(atl_bytes), len(atl_bytes)
                                    h_if.save(ff_path)
                                break
                            ptr += pcnt * 24
                        break

    return {"ok": True, "message": f"Ветка {sprite_name} сохранена! Бэкап: {snap['folder']}"}

def _file_to_data_uri(p: Path) -> str:
    import base64
    if not p.is_file():
        return ""
    return "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode("ascii")


def get_build_tree_assets() -> dict:
    """Загружает рамки, фоны и соединитель веток из локальной папки CapitalBuilding."""
    cb_dir = Path(__file__).resolve().parent / "CapitalBuilding"
    frames, bgs = {}, {}
    for race_up, rc in RACE_CODE.items():
        frames[race_up] = _file_to_data_uri(cb_dir / f"buildframe_{rc}.png")
        bgs[race_up] = _file_to_data_uri(cb_dir / f"build_bg_{rc}.png")
    branch_v = _file_to_data_uri(cb_dir / "buildframe_branch.png")
    bld_icon_frame = _file_to_data_uri(cb_dir / "bld_frame.PNG") or _file_to_data_uri(cb_dir / "bld_frame.png")
    return {"frames": frames, "bgs": bgs, "branch_v": branch_v, "bld_icon_frame": bld_icon_frame}
