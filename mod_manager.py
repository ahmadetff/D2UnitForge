import os
import re
import json
import shutil
import struct
import zipfile
from datetime import datetime
import dbf
import config as root_cfg

MODS_DIR = os.path.join(root_cfg.BASE_DIR, "MODS")


def ensure_mods_dir():
    os.makedirs(MODS_DIR, exist_ok=True)
    return MODS_DIR


def _clean_id(val):
    return str(val or "").strip()


def _files_differ(path_a, path_b):
    if not os.path.exists(path_a) or not os.path.exists(path_b):
        return True
    if os.path.getsize(path_a) != os.path.getsize(path_b):
        return True
    with open(path_a, "rb") as fa, open(path_b, "rb") as fb:
        while True:
            ca = fa.read(65536)
            cb = fb.read(65536)
            if ca != cb:
                return True
            if not ca:
                return False


def _read_dbf_records_with_types(dbf_path):
    if not os.path.exists(dbf_path):
        return []
    table = dbf.Table(dbf_path, codepage="cp866", ignore_memos=True)
    table.open(mode=dbf.READ_ONLY)
    fields = list(table.field_names)
    rows = []
    for rec in table:
        if dbf.is_deleted(rec):
            continue
        item = {}
        for fn in fields:
            val = rec[fn]
            item[fn] = val.rstrip(" \x00") if isinstance(val, str) else val
        rows.append(item)
    table.close()
    return rows


def _is_custom_9000_id(id_str):
    m = re.match(r"^[A-Z]\d{3}[A-Z]{2}(\d{4})$", id_str.upper())
    return bool(m and int(m.group(1)) >= 9001)


def _extract_dbf_delta(zero_dir, game_root):
    delta = {}
    dbf_specs = [
        ("Gunits.dbf", "UNIT_ID"),
        ("Gattacks.dbf", "ATT_ID"),
        ("Tglobal.dbf", "TXT_ID"),
        ("GDynUpgr.DBF", "UPGRADE_ID"),
        ("Gimmu.dbf", "IMMU_ID"),
        ("GimmuC.dbf", "IMMU_ID"),
        ("GMabi.dbf", "UNIT_ID"),
        ("GLabi.dbf", "UNIT_ID"),
        ("Gtransf.dbf", "ATTACK_ID"),
        ("Gbuild.DBF", "BUILD_ID"),
        ("GRace.dbf", "RACE_ID"),
    ]
    for fname, key_col in dbf_specs:
        cur_f = root_cfg._find_case_insensitive_file(os.path.join(game_root, "Globals"), fname)
        if not cur_f:
            continue
        cur_rows = _read_dbf_records_with_types(cur_f)
        zero_f = root_cfg._find_case_insensitive_file(os.path.join(zero_dir, "Globals"), fname) if zero_dir else None

        zero_by_key = {}
        if zero_f:
            for zr in _read_dbf_records_with_types(zero_f):
                zk = _clean_id(zr.get(key_col)).upper()
                if zk:
                    zero_by_key.setdefault(zk, []).append(zr)

        changed_rows = []
        for cr in cur_rows:
            ck = _clean_id(cr.get(key_col)).upper()
            if not ck:
                continue
            # Любой кастомный ID (9001+) всегда включаем в дельту мода
            if _is_custom_9000_id(ck):
                changed_rows.append(cr)
                continue
            if zero_f:
                z_list = zero_by_key.get(ck)
                if not z_list or cr not in z_list:
                    changed_rows.append(cr)

        if changed_rows:
            delta[fname] = {"key": key_col, "rows": changed_rows}
    return delta


def create_mod_package(mod_name, author="", description="", game_root=None):
    ensure_mods_dir()
    game_root = os.path.normpath(game_root) if game_root else root_cfg.GAME_DIR
    zero_dir = root_cfg.ensure_zero_backup(game_root)

    clean_title = mod_name.strip() or f"CustomMod_{datetime.now().strftime('%Y%m%d_%H%M')}"
    safe_slug = "".join(c if c.isalnum() or c in ("_", "-", " ") else "_" for c in clean_title).strip().replace(" ", "_")
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    zip_filename = f"{safe_slug}_{ts}.zip"
    zip_path = os.path.join(MODS_DIR, zip_filename)

    print("Формируем таблицу дельты DBF для умного слияния...")
    dbf_delta = _extract_dbf_delta(zero_dir, game_root)
    has_custom_units = any(
        _is_custom_9000_id(_clean_id(r.get("UNIT_ID")).upper())
        for r in dbf_delta.get("Gunits.dbf", {}).get("rows", [])
    )

    print(f"Сканируем изменённые файлы для мода «{clean_title}»...")
    changed_files = []
    for sub_dir, fname in root_cfg.TRACKED_GAME_FILES:
        cur_file = root_cfg._find_case_insensitive_file(os.path.join(game_root, sub_dir), fname)
        if not cur_file or not os.path.isfile(cur_file):
            continue
        zero_file = root_cfg._find_case_insensitive_file(os.path.join(zero_dir, sub_dir), fname) if zero_dir else None
        force_media = (has_custom_units and sub_dir in ("Imgs", "Sounds"))
        if force_media or not zero_file or _files_differ(cur_file, zero_file):
            changed_files.append((sub_dir, os.path.basename(cur_file), cur_file))

    if not changed_files and not dbf_delta:
        return False, "Изменений по сравнению с нулевым бэкапом не найдено — нечего упаковывать в мод."

    manifest = {
        "name": clean_title,
        "author": author.strip() or "Автор не указан",
        "description": description.strip(),
        "created_at": datetime.now().strftime("%d.%m.%Y %H:%M:%S"),
        "files_count": len(changed_files),
        "files": [f"{sd}/{fn}" for sd, fn, _ in changed_files],
    }

    print(f"Упаковываем {len(changed_files)} файлов в архив {zip_filename}...")
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.writestr("mod_manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        zf.writestr("mod_delta.json", json.dumps(dbf_delta, ensure_ascii=False, indent=2))
        for sub_dir, real_name, full_path in changed_files:
            zf.write(full_path, arcname=f"files/{sub_dir}/{real_name}")

    print(f"Мод успешно сохранён: MODS\\{zip_filename}")
    return True, f"Мод «{clean_title}» успешно создан!\nФайл: MODS\\{zip_filename}"


def list_mods():
    ensure_mods_dir()
    mods = []
    for fn in sorted(os.listdir(MODS_DIR), reverse=True):
        if not fn.lower().endswith(".zip"):
            continue
        full_p = os.path.join(MODS_DIR, fn)
        size_mb = round(os.path.getsize(full_p) / (1024 * 1024), 2)
        info = {
            "filename": fn,
            "name": fn[:-4],
            "author": "Неизвестно",
            "description": "",
            "created_at": datetime.fromtimestamp(os.path.getmtime(full_p)).strftime("%d.%m.%Y %H:%M"),
            "size_mb": size_mb,
            "has_delta": False,
        }
        try:
            with zipfile.ZipFile(full_p, "r") as zf:
                names = zf.namelist()
                info["has_delta"] = "mod_delta.json" in names
                if "mod_manifest.json" in names:
                    m = json.loads(zf.read("mod_manifest.json").decode("utf-8"))
                    info.update({
                        "name": m.get("name", info["name"]),
                        "author": m.get("author", info["author"]),
                        "description": m.get("description", ""),
                        "created_at": m.get("created_at", info["created_at"]),
                    })
        except Exception:
            pass
        mods.append(info)
    return mods


def delete_mod_file(filename):
    ensure_mods_dir()
    safe_name = os.path.basename(filename)
    target = os.path.join(MODS_DIR, safe_name)
    if os.path.isfile(target):
        os.remove(target)
        return True, f"Архив мода {safe_name} удалён."
    return False, "Файл мода не найден."
def _next_free_prefixed_id(existing_ids, prefix, start_num=9001):
    used_nums = set()
    plen = len(prefix)
    for eid in existing_ids:
        u = eid.upper()
        if u.startswith(prefix) and len(u) == 10:
            tail = u[plen:]
            if tail.isdigit():
                used_nums.add(int(tail))
    cand = start_num
    while cand in used_nums:
        cand += 1
    return f"{prefix}{cand:0{10 - plen}d}"


def _transfer_ff_unit_between_archives(src_ff_path, dst_ff_path, old_uid, new_uid):
    from pathlib import Path
    import clone_unit_everywhere as cue

    src_ff = cue.GraphicsFfHandler(Path(src_ff_path))
    dst_ff = cue.GraphicsFfHandler(Path(dst_ff_path))

    d_pref = old_uid.upper()
    t_pref = new_uid.upper()

    # 1. Анимационные архивы (BatUnits.ff, ISOUnit.ff)
    s_idx_id = src_ff._find_system_file("INDEX.OPT")
    s_ani_id = src_ff._find_system_file("ANIMS.OPT")
    d_idx_id = dst_ff._find_system_file("INDEX.OPT")
    d_ani_id = dst_ff._find_system_file("ANIMS.OPT")

    if s_idx_id and s_ani_id and d_idx_id and d_ani_id:
        pref_pairs = [(d_pref, t_pref)]
        if d_pref.startswith("G000") and t_pref.startswith("G000"):
            for gp in ("G001", "G002", "G003"):
                pref_pairs.append((gp + d_pref[4:], gp + t_pref[4:]))

        def _remap_anim_prefix(s_upper):
            for dp, tp in pref_pairs:
                if s_upper.startswith(dp):
                    return tp + s_upper[len(dp):]
            return None

        cloned_png_fids = {}
        max_id = max(dst_ff.all_records.keys())
        for name, old_fid in src_ff.files.items():
            new_name = _remap_anim_prefix(name)
            if new_name and old_fid in src_ff.all_records:
                max_id += 1
                raw_img = bytes(src_ff.all_records[old_fid]["raw_block"][:src_ff.all_records[old_fid]["size"]])
                new_rec = {
                    "unk1": 0, "id": max_id, "size": len(raw_img), "real_size": len(raw_img),
                    "is_not_deleted": 1, "magic": 0, "raw_block": bytearray(raw_img)
                }
                dst_ff.record_list.append(new_rec)
                dst_ff.active_records[max_id] = new_rec
                dst_ff.all_records[max_id] = new_rec
                dst_ff.files[new_name] = max_id
                cloned_png_fids[old_fid] = max_id

        s_idx_data = bytes(src_ff.active_records[s_idx_id]["raw_block"][:src_ff.active_records[s_idx_id]["size"]])
        s_ani_buf = bytes(src_ff.active_records[s_ani_id]["raw_block"][:src_ff.active_records[s_ani_id]["size"]])

        d_idx_rec = dst_ff.active_records[d_idx_id]
        d_ani_rec = dst_ff.active_records[d_ani_id]
        d_idx_data = bytes(d_idx_rec["raw_block"][:d_idx_rec["size"]])
        d_ani_buf = bytearray(d_ani_rec["raw_block"][:d_ani_rec["size"]])

        d_cnt = cue.read_u32(d_idx_data, 0)
        records = []
        p = 4
        for _ in range(d_cnt):
            start = p
            p += 4
            name, p = cue.read_cstring(d_idx_data, p)
            p += 8
            if not any(name.upper().startswith(tp) for _, tp in pref_pairs):
                records.append((name.upper(), bytes(d_idx_data[start:p])))

        s_fid_to_name = {f_id: f_name for f_name, f_id in src_ff.files.items()}
        s_cnt = cue.read_u32(s_idx_data, 0)
        p = 4
        added = 0
        for _ in range(s_cnt):
            fid = cue.read_u32(s_idx_data, p)
            p += 4
            name, p = cue.read_cstring(s_idx_data, p)
            anim_off, seq = struct.unpack_from("<II", s_idx_data, p)
            p += 8
            new_name = _remap_anim_prefix(name.upper())
            if new_name:
                if fid != 0xFFFFFFFF and fid not in cloned_png_fids and fid in src_ff.all_records:
                    max_id += 1
                    raw_img = bytes(src_ff.all_records[fid]["raw_block"][:src_ff.all_records[fid]["size"]])
                    new_rec = {
                        "unk1": 0, "id": max_id, "size": len(raw_img), "real_size": len(raw_img),
                        "is_not_deleted": 1, "magic": 0, "raw_block": bytearray(raw_img)
                    }
                    dst_ff.record_list.append(new_rec)
                    dst_ff.active_records[max_id] = new_rec
                    dst_ff.all_records[max_id] = new_rec
                    orig_fname = s_fid_to_name.get(fid, f"{new_name}.PNG")
                    dst_fname = _remap_anim_prefix(orig_fname) or f"{t_pref}_{max_id}.PNG"
                    dst_ff.files[dst_fname] = max_id
                    cloned_png_fids[fid] = max_id

                g_ptr = anim_off
                g_count = cue.read_u32(s_ani_buf, g_ptr)
                g_ptr += 4
                frames = []
                for _ in range(g_count):
                    f_name, g_ptr = cue.read_cstring(s_ani_buf, g_ptr)
                    frames.append(f_name)

                new_anim_off = len(d_ani_buf)
                d_ani_buf += struct.pack("<I", len(frames))
                for f in frames:
                    d_ani_buf += f.encode("ascii") + b"\x00"

                target_fid = cloned_png_fids.get(fid, fid)
                raw_entry = struct.pack("<I", target_fid) + new_name.encode("ascii") + b"\x00" + struct.pack("<II", new_anim_off, seq)
                records.append((new_name, raw_entry))
                added += 1

        if added > 0:
            records.sort(key=lambda x: x[0])
            new_idx = bytearray(struct.pack("<I", len(records)))
            for _, raw_e in records:
                new_idx += raw_e
            d_idx_rec["raw_block"] = new_idx
            d_idx_rec["size"] = len(new_idx)
            d_idx_rec["real_size"] = len(new_idx)
            d_ani_rec["raw_block"] = d_ani_buf
            d_ani_rec["size"] = len(d_ani_buf)
            d_ani_rec["real_size"] = len(d_ani_buf)
            dst_ff.save(Path(dst_ff_path))
            return added
        return 0

    # 2. Атлас больших портретов (Events.ff: -INDEX.OPT + -IMAGES.OPT)
    s_ev_idx = src_ff._find_system_file("INDEX.OPT")
    s_ev_img = src_ff._find_system_file("IMAGES.OPT")
    d_ev_idx = dst_ff._find_system_file("INDEX.OPT")
    d_ev_img = dst_ff._find_system_file("IMAGES.OPT")

    if s_ev_idx and s_ev_img and d_ev_idx and d_ev_img:
        max_id = max(dst_ff.all_records.keys())
        new_png_fid = None
        for name, old_fid in src_ff.files.items():
            if name.startswith(d_pref) and old_fid in src_ff.all_records:
                new_name = t_pref + name[len(d_pref):]
                max_id += 1
                raw_img = bytes(src_ff.all_records[old_fid]["raw_block"][:src_ff.all_records[old_fid]["size"]])
                new_rec = {
                    "unk1": 0, "id": max_id, "size": len(raw_img), "real_size": len(raw_img),
                    "is_not_deleted": 1, "magic": 0, "raw_block": bytearray(raw_img)
                }
                dst_ff.record_list.append(new_rec)
                dst_ff.active_records[max_id] = new_rec
                dst_ff.all_records[max_id] = new_rec
                dst_ff.files[new_name] = max_id
                if new_name.endswith(".PNG"):
                    new_png_fid = max_id

        if new_png_fid is None:
            return 0

        s_img_buf = bytes(src_ff.active_records[s_ev_img]["raw_block"][:src_ff.active_records[s_ev_img]["size"]])
        s_idx_data = bytes(src_ff.active_records[s_ev_idx]["raw_block"][:src_ff.active_records[s_ev_idx]["size"]])
        s_cnt, _ = struct.unpack_from("<II", s_idx_data, 0)
        p = 8
        donor_desc_len = None
        for _ in range(s_cnt):
            if p >= len(s_idx_data):
                break
            ne = s_idx_data.find(b"\x00", p)
            rname = s_idx_data[p:ne].decode("ascii", errors="ignore").upper()
            p = ne + 1
            if p + 12 <= len(s_idx_data):
                _, b_len, _ = struct.unpack_from("<III", s_idx_data, p)
                p += 12
            else:
                _, b_len = struct.unpack_from("<II", s_idx_data, p)
                p += 8
            if rname == d_pref:
                donor_desc_len = b_len
                break

        donor_bytes = d_pref.encode("ascii") + b"\x00"
        pos_in_img = s_img_buf.find(donor_bytes)
        if pos_in_img == -1 or not donor_desc_len:
            return 0

        desc_target = bytearray(s_img_buf[pos_in_img - 1039 : pos_in_img - 1039 + donor_desc_len])
        target_bytes = t_pref.encode("ascii") + b"\x00"
        desc_target[1039 : 1039 + len(target_bytes)] = target_bytes

        d_idx_rec = dst_ff.active_records[d_ev_idx]
        d_img_rec = dst_ff.active_records[d_ev_img]
        d_idx_data = bytes(d_idx_rec["raw_block"][:d_idx_rec["size"]])
        d_img_buf = bytearray(d_img_rec["raw_block"][:d_img_rec["size"]])

        new_a = len(d_img_buf)
        d_img_buf.extend(desc_target)

        count, first_fid = struct.unpack_from("<II", d_idx_data, 0)
        records = []
        p = 8
        for _ in range(count):
            if p >= len(d_idx_data):
                break
            ne = d_idx_data.find(b"\x00", p)
            raw_n = d_idx_data[p:ne]
            p = ne + 1
            if p + 12 <= len(d_idx_data):
                a, b, c = struct.unpack_from("<III", d_idx_data, p)
                p += 12
            else:
                a, b = struct.unpack_from("<II", d_idx_data, p)
                c = None
                p += 8
            records.append({"name": raw_n.decode("ascii", errors="ignore").upper(), "raw_name": raw_n, "a": a, "b": b, "c": c})

        ex_i = next((i for i, r in enumerate(records) if r["name"] == t_pref), None)
        if ex_i is not None and ex_i > 0:
            records[ex_i - 1]["c"] = new_png_fid
            records[ex_i]["a"] = new_a
            records[ex_i]["b"] = donor_desc_len
        else:
            t_raw = t_pref.encode("ascii")
            ins_i = next((i for i, r in enumerate(records) if r["raw_name"].upper() > t_raw), len(records))
            if ins_i > 0:
                old_c = records[ins_i - 1]["c"]
                records[ins_i - 1]["c"] = new_png_fid
                records.insert(ins_i, {"name": t_pref, "raw_name": t_raw, "a": new_a, "b": donor_desc_len, "c": old_c})

        new_idx = bytearray(struct.pack("<II", len(records), first_fid))
        for i, r in enumerate(records):
            new_idx += r["raw_name"] + b"\x00"
            if i < len(records) - 1:
                new_idx += struct.pack("<III", r["a"], r["b"], r["c"])
            else:
                new_idx += struct.pack("<II", r["a"], r["b"])

        d_idx_rec["raw_block"] = new_idx
        d_idx_rec["size"] = len(new_idx)
        d_idx_rec["real_size"] = len(new_idx)
        d_img_rec["raw_block"] = d_img_buf
        d_img_rec["size"] = len(d_img_buf)
        d_img_rec["real_size"] = len(d_img_buf)
        dst_ff.save(Path(dst_ff_path))
        return 1

    # 3. Обычные портреты (Faces.ff)
    max_id = max(dst_ff.all_records.keys())
    copied = 0
    for name, old_fid in src_ff.files.items():
        if name.startswith(d_pref) and old_fid in src_ff.all_records:
            new_name = t_pref + name[len(d_pref):]
            max_id += 1
            raw_img = bytes(src_ff.all_records[old_fid]["raw_block"][:src_ff.all_records[old_fid]["size"]])
            new_rec = {
                "unk1": 0, "id": max_id, "size": len(raw_img), "real_size": len(raw_img),
                "is_not_deleted": 1, "magic": 0, "raw_block": bytearray(raw_img)
            }
            dst_ff.record_list.append(new_rec)
            dst_ff.active_records[max_id] = new_rec
            dst_ff.all_records[max_id] = new_rec
            dst_ff.files[new_name] = max_id
            copied += 1
    if copied > 0:
        dst_ff.save(Path(dst_ff_path))
    return copied


def _remap_ff_and_wdb_media(zf, game_root, uid_map):
    if not uid_map:
        return
    import tempfile
    from pathlib import Path
    import clone_unit_everywhere as cue

    with tempfile.TemporaryDirectory() as tmp_dir:
        zf.extractall(tmp_dir)
        mod_imgs = os.path.join(tmp_dir, "files", "Imgs")
        mod_snds = os.path.join(tmp_dir, "files", "Sounds")
        dst_imgs = os.path.join(game_root, "Imgs")
        dst_snds = os.path.join(game_root, "Sounds")

        for old_uid, new_uid in uid_map.items():
            print(f"Переносим ресурсы юнита {old_uid} -> {new_uid}...")
            for ff_name in ("Events.ff", "BatUnits.ff", "ISOUnit.ff", "Faces.ff"):
                src_ff = root_cfg._find_case_insensitive_file(mod_imgs, ff_name)
                dst_ff = root_cfg._find_case_insensitive_file(dst_imgs, ff_name)
                if not src_ff or not dst_ff:
                    continue
                cnt = _transfer_ff_unit_between_archives(src_ff, dst_ff, old_uid, new_uid)
                print(f"  [{ff_name}] перенесено записей: {cnt}")

            src_wdt = root_cfg._find_case_insensitive_file(mod_snds, "Battle.wdt")
            dst_wdt = root_cfg._find_case_insensitive_file(dst_snds, "Battle.wdt")
            if src_wdt and dst_wdt:
                s_wdt = cue.BattleWdtHandler(Path(src_wdt))
                d_wdt = cue.BattleWdtHandler(Path(dst_wdt))
                d_uid = old_uid.upper()
                t_uid = new_uid.upper()
                if d_uid in s_wdt.units:
                    donor = s_wdt.units[d_uid]
                    hex_part = int(t_uid.replace("G000UU", ""), 16)
                    raw_id = d_wdt.units[t_uid]["raw_id"] if t_uid in d_wdt.units else (d_wdt.unit_prefix_mask | (hex_part & 0xFFFF))
                    d_wdt.units[t_uid] = {**donor, "raw_id": raw_id}
                    d_wdt.save(Path(dst_wdt))
                    print("  [Battle.wdt] боевые звуки перенесены: OK")

            src_wdb = root_cfg._find_case_insensitive_file(mod_snds, "Midgard.wdb")
            dst_wdb = root_cfg._find_case_insensitive_file(dst_snds, "Midgard.wdb")
            if src_wdb and dst_wdb:
                s_wdb = cue.MidgardWdbHandler(Path(src_wdb))
                d_wdb = cue.MidgardWdbHandler(Path(dst_wdb))
                d_pref = old_uid.upper()
                t_pref = new_uid.upper()
                donor_items = [e for e in s_wdb.entries if e["name"].upper().startswith(d_pref)]
                if donor_items:
                    d_wdb.entries = [e for e in d_wdb.entries if not e["name"].upper().startswith(t_pref)]
                    max_id = max(d_wdb.all_records.keys())
                    for item in donor_items:
                        src_rec = s_wdb.all_records.get(item["rec_id"])
                        if not src_rec:
                            continue
                        max_id += 1
                        new_name = t_pref + item["name"][len(d_pref):]
                        raw_audio = bytes(src_rec["raw_block"][:src_rec["size"]])
                        new_rec = {
                            "unk1": 0, "id": max_id, "size": len(raw_audio), "real_size": len(raw_audio),
                            "is_not_deleted": 1, "magic": 0, "raw_block": bytearray(raw_audio)
                        }
                        d_wdb.record_list.append(new_rec)
                        d_wdb.active_records[max_id] = new_rec
                        d_wdb.all_records[max_id] = new_rec
                        padded = new_name.encode("ascii")[:19].ljust(20, b"\x00")
                        d_wdb.entries.append({"rec_id": max_id, "name": new_name, "raw_name": padded})
                    d_wdb.save(Path(dst_wdb))
                    print(f"  [Midgard.wdb] перенесено реплик: {len(donor_items)}")


def install_mod_package(filename, mode="merge", game_root=None):
    ensure_mods_dir()
    game_root = os.path.normpath(game_root) if game_root else root_cfg.GAME_DIR
    zip_path = os.path.join(MODS_DIR, os.path.basename(filename))
    if not os.path.isfile(zip_path):
        return False, "Архив мода не найден в папке MODS."

    root_cfg.ensure_zero_backup(game_root)
    mode_label = "Чистая установка мода" if mode == "clean" else "Слияние мода"
    print(f"Создаём бэкап перед операцией «{mode_label}»...")
    snap = root_cfg.make_snapshot(mode_label, os.path.basename(filename))

    with zipfile.ZipFile(zip_path, "r") as zf:
        names = zf.namelist()

        if mode == "clean":
            print("Выполняем чистую установку файлов мода в папку игры...")
            replaced = 0
            for member in names:
                if not member.startswith("files/") or member.endswith("/"):
                    continue
                rel = member[len("files/"):]
                if "/" not in rel:
                    continue
                sub_dir, fname = rel.split("/", 1)
                dst_folder = os.path.join(game_root, sub_dir)
                os.makedirs(dst_folder, exist_ok=True)
                existing = root_cfg._find_case_insensitive_file(dst_folder, fname)
                dst_path = existing if existing else os.path.join(dst_folder, fname)
                with open(dst_path, "wb") as out_f:
                    out_f.write(zf.read(member))
                if sub_dir.lower() == "globals":
                    root_cfg.ensure_dbf_integrity(dst_path)
                else:
                    orig_f = dst_path + ".orig"
                    if os.path.exists(orig_f):
                        os.remove(orig_f)
                replaced += 1
            return True, f"Чистая установка мода завершена! Обновлено файлов: {replaced}.\nСоздан бэкап: {snap['folder']}"

        if "mod_delta.json" not in names:
            return False, "В этом архиве отсутствует таблица слияния mod_delta.json. Используйте «Чистую установку»."

        print("Читаем дельту DBF из архива мода...")
        delta = json.loads(zf.read("mod_delta.json").decode("utf-8"))
        id_remap = {}

        prefix_rules = [
            ("Tglobal.dbf", "TXT_ID", "X000TG"),
            ("Gattacks.dbf", "ATT_ID", "G000AA"),
            ("GDynUpgr.DBF", "UPGRADE_ID", "G000DU"),
            ("Gunits.dbf", "UNIT_ID", "G000UU"),
        ]
        for dbf_name, key_col, def_pref in prefix_rules:
            sec = delta.get(dbf_name)
            if not sec:
                continue
            dst_f = root_cfg._find_case_insensitive_file(os.path.join(game_root, "Globals"), dbf_name)
            if not dst_f:
                continue
            existing_rows = _read_dbf_records_with_types(dst_f)
            existing_ids = {_clean_id(r.get(key_col)).upper() for r in existing_rows if _clean_id(r.get(key_col))}

            for row in sec.get("rows", []):
                old_id = _clean_id(row.get(key_col)).upper()
                if not old_id or old_id == "G000000000":
                    continue
                m = re.match(r"^([A-Z]\d{3}[A-Z]{2})(\d{4})$", old_id)
                if m and int(m.group(2)) >= 9001 and old_id in existing_ids:
                    new_id = _next_free_prefixed_id(existing_ids, m.group(1), 9001)
                    id_remap[old_id] = new_id
                    existing_ids.add(new_id)
                else:
                    existing_ids.add(old_id)

        fk_columns = {
            "NAME_TXT", "DESC_TXT", "ABIL_TXT", "BASE_UNIT", "ATTACK_ID", "ATTACK2_ID", "PREV_ID",
            "DYN_UPG1", "DYN_UPG2", "ALT_ATTACK", "UNIT_ID", "ATT_ID", "TXT_ID", "UPGRADE_ID"
        }
        merged_count = 0
        for dbf_name, sec in delta.items():
            key_col = sec["key"]
            rows_to_merge = sec.get("rows", [])
            if not rows_to_merge:
                continue
            dst_f = root_cfg._find_case_insensitive_file(os.path.join(game_root, "Globals"), dbf_name)
            if not dst_f:
                continue

            print(f"Слияние таблицы {dbf_name} ({len(rows_to_merge)} записей)...")
            table = dbf.Table(dst_f, codepage="cp866", ignore_memos=True)
            table.open(mode=dbf.READ_WRITE)
            t_fields = set(table.field_names)

            multi_key = dbf_name.lower() in ("gimmu.dbf", "gimmuc.dbf", "gmabi.dbf", "glabi.dbf", "gtransf.dbf")
            existing_by_key = {}
            if not multi_key:
                for rec in table:
                    if not dbf.is_deleted(rec):
                        kv = _clean_id(rec[key_col]).upper()
                        if kv:
                            existing_by_key[kv] = rec

            for raw_row in rows_to_merge:
                remapped_row = {}
                for k, v in raw_row.items():
                    if k not in t_fields:
                        continue
                    if isinstance(v, str) and k.upper() in fk_columns:
                        vu = v.strip().upper()
                        remapped_row[k] = id_remap.get(vu, v)
                    else:
                        remapped_row[k] = v

                new_key = _clean_id(remapped_row.get(key_col)).upper()
                if not multi_key and new_key in existing_by_key:
                    rec = existing_by_key[new_key]
                    with rec:
                        for fk, fv in remapped_row.items():
                            try:
                                rec[fk] = fv
                            except Exception:
                                pass
                else:
                    table.append(remapped_row)
                merged_count += 1

            table.close()
            root_cfg.ensure_dbf_integrity(dst_f)

        all_custom_uids = {}
        for row in delta.get("Gunits.dbf", {}).get("rows", []):
            orig_u = _clean_id(row.get("UNIT_ID")).upper()
            if not orig_u or orig_u == "G000000000":
                continue
            final_u = id_remap.get(orig_u, orig_u)
            base_u = _clean_id(row.get("BASE_UNIT")).upper()
            is_9001 = _is_custom_9000_id(orig_u)
            has_own_media = (base_u == orig_u)
            if is_9001 or has_own_media:
                all_custom_uids[orig_u] = final_u

        if all_custom_uids:
            print(f"Переносим графику и озвучку для {len(all_custom_uids)} юнитов...")
            _remap_ff_and_wdb_media(zf, game_root, all_custom_uids)

        remap_note = f"\nПереназначено занятых ID: {len(id_remap)}" if id_remap else ""
        return True, f"Слияние мода успешно завершено! Объединено записей: {merged_count}.{remap_note}\nСоздан бэкап: {snap['folder']}"