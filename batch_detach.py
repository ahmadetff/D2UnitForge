import base64
import struct
import argparse
from operator import itemgetter
from pathlib import Path

import dbf
import config as root_cfg
from parsers import clean_id, load_dbf_data, parse_events_ff
import clone_unit_everywhere as cue


def _build_chain(start_uid: str, unit_by_id: dict) -> list[str]:
    """Строит строгую прямую цепочку BASE_UNIT от ближайшего донора к корню."""
    chain = []
    visited = set()
    cur = start_uid.upper()
    while cur and cur != "G000000000" and cur not in visited:
        visited.add(cur)
        chain.append(cur)
        row = unit_by_id.get(cur)
        cur = clean_id(row.get("BASE_UNIT")).upper() if row else ""
    return chain


def _get_events_index_names(ev_ff: cue.GraphicsFfHandler) -> set[str]:
    """Возвращает все UNIT_ID, прописанные в -INDEX.OPT внутри Events.ff."""
    idx_id = ev_ff._find_system_file("INDEX.OPT")
    if not idx_id:
        return set()
    idx_rec = ev_ff.active_records[idx_id]
    idx_data = bytes(idx_rec["raw_block"][:idx_rec["size"]])
    count, _ = struct.unpack_from("<II", idx_data, 0)
    names = set()
    p = 8
    for _ in range(count):
        if p >= len(idx_data):
            break
        ne = idx_data.find(b"\x00", p)
        if ne == -1:
            break
        names.add(idx_data[p:ne].decode("ascii", errors="ignore").upper())
        p = ne + 1 + 12
    return names


def _find_ff_donor(ff: cue.GraphicsFfHandler, candidates: list[str]) -> str:
    for uid in candidates:
        u = uid.upper()
        if not u or u == "G000000000":
            continue
        pref = ff._resolve_donor_prefix(u)
        if any(fn.startswith(pref) for fn in ff.files):
            return u
    return ""


def _sort_events_index_like_d2re(ev_ff: cue.GraphicsFfHandler):
    """Сортирует -INDEX.OPT побайтово по raw_name (как D2ResExplorer) с переносом own_fid."""
    idx_id = ev_ff._find_system_file("INDEX.OPT")
    if not idx_id:
        return
    idx_rec = ev_ff.active_records[idx_id]
    idx_data = bytes(idx_rec["raw_block"][:idx_rec["size"]])
    count, first_fid = struct.unpack_from("<II", idx_data, 0)

    recs = []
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
        recs.append({"raw_name": rn, "a": a, "b": b, "c": c})

    if not recs:
        return

    for i, r in enumerate(recs):
        r["own_fid"] = first_fid if i == 0 else recs[i - 1]["c"]

    recs.sort(key=lambda x: x["raw_name"])
    head_rec = next(iter(recs))
    new_idx = bytearray(struct.pack("<II", len(recs), head_rec["own_fid"]))
    for i, r in enumerate(recs):
        new_idx += r["raw_name"] + b"\x00"
        if i < len(recs) - 1:
            new_idx += struct.pack("<III", r["a"], r["b"], recs[i + 1]["own_fid"])
        else:
            new_idx += struct.pack("<II", r["a"], r["b"])

    idx_rec["raw_block"] = new_idx
    idx_rec["size"] = len(new_idx)
    idx_rec["real_size"] = len(new_idx)


def _write_mqdb_sorted_rec0(handler: cue.MqdbBase, out_path: Path):
    """Сохраняет MQDB-архив с точным размером rec0 (кратно 1024) и сортировкой по смещению (как D2ResExplorer)."""
    if cue.REC_INDEX_ID in handler.active_records:
        act_cnt = sum(1 for r in handler.record_list if r["is_not_deleted"] == 1 and r["id"] != cue.REC_INDEX_ID)
        del_cnt = sum(1 for r in handler.record_list if r["is_not_deleted"] != 1)
        needed_size = 20 + act_cnt * 16 + 4 + del_cnt * 16
        table_cap = max(1024, ((needed_size + 1023) // 1024) * 1024)
        rec0 = handler.active_records[cue.REC_INDEX_ID]
        if rec0["size"] != table_cap:
            rec0["raw_block"] = bytearray(table_cap)
            rec0["real_size"] = table_cap
            rec0["size"] = table_cap

    pos = 28
    rec0_offset = 0
    active_entries = []
    deleted_entries = []

    for rec in handler.record_list:
        if rec["is_not_deleted"] == 1:
            if rec["id"] == cue.REC_INDEX_ID:
                rec0_offset = pos
            else:
                active_entries.append((rec["id"], rec["size"], rec["real_size"], pos))
        else:
            deleted_entries.append((rec["id"], rec["size"], rec["real_size"], pos))
        pos += 28 + rec["real_size"]

    if rec0_offset > 0:
        struct.pack_into("<i", handler.header, 24, rec0_offset + 28)

    if cue.REC_INDEX_ID in handler.active_records:
        active_entries.sort(key=itemgetter(3))
        deleted_entries.sort(key=itemgetter(3))

        rec0 = handler.active_records[cue.REC_INDEX_ID]
        table_cap = rec0["size"]
        buf = bytearray(b"\xcd" * table_cap)
        struct.pack_into("<iiiii", buf, 0, len(active_entries) + 1, 0, table_cap, table_cap, rec0_offset)

        off = 20
        for r_id, r_size, r_real, r_pos in active_entries:
            struct.pack_into("<iiii", buf, off, r_id, r_size, r_real, r_pos)
            off += 16

        struct.pack_into("<i", buf, off, len(deleted_entries))
        off += 4
        for r_id, r_size, r_real, r_pos in deleted_entries:
            struct.pack_into("<iiii", buf, off, r_id, r_size, r_real, r_pos)
            off += 16

        rec0["raw_block"][:table_cap] = buf

    out_buf = bytearray(handler.header)
    for rec in handler.record_list:
        out_buf += b"MQRC" + struct.pack(
            "<iiiiii", rec["unk1"], rec["id"], rec["size"],
            rec["real_size"], rec["is_not_deleted"], rec["magic"]
        ) + rec["raw_block"]
    out_path.write_bytes(out_buf)
def _save_ff_clean(ff: cue.GraphicsFfHandler, out_path: Path):
    sorted_files = sorted(ff.files.items(), key=itemgetter(0))
    fl_buf = bytearray(struct.pack("<I", len(sorted_files)))
    for name, fid in sorted_files:
        fl_buf += cue.pack_fixed_string(name, 256) + struct.pack("<i", fid)

    fl_rec = ff.active_records[cue.REC_FF_CAT_ID]
    fl_rec["raw_block"] = fl_buf
    fl_rec["size"] = len(fl_buf)
    fl_rec["real_size"] = len(fl_buf)
    _write_mqdb_sorted_rec0(ff, out_path)


def _save_wdt_clean(wdt: cue.BattleWdtHandler, out_path: Path):
    sorted_units = sorted(wdt.units.values(), key=itemgetter("raw_id"))
    snd_buf = bytearray(struct.pack("<i", len(sorted_units)))
    ids_buf = bytearray(struct.pack("<i", len(sorted_units)))

    for u in sorted_units:
        ids_buf += struct.pack("<i", u["raw_id"])
        rec = bytearray(192)
        struct.pack_into("<i", rec, 0, u["raw_id"])
        rec[4:37] = cue.pack_fixed_string(u["attack_list"], 33)
        struct.pack_into("<ii", rec, 40, u["begin_atk"], u["end_atk"])
        rec[48:81] = cue.pack_fixed_string(u["hit1_list"], 33)
        struct.pack_into("<ii", rec, 84, u["begin_hit"], u["end_hit"])
        rec[92:125] = cue.pack_fixed_string(u["hit2_list"], 33)
        rec[125:158] = cue.pack_fixed_string(u["damaged_list"], 33)
        rec[158:191] = cue.pack_fixed_string(u["walk_list"], 33)
        snd_buf += rec

    wdt._relocate_file("SNDINFO.DAT", bytes(snd_buf))
    if "LSTIDS.DAT" in wdt.files:
        wdt._relocate_file("LSTIDS.DAT", bytes(ids_buf))

    dir_buf = bytearray(struct.pack("<i", len(wdt.files)))
    for fname, rec_id in wdt.files.items():
        dir_buf += cue.pack_fixed_string(fname, 256) + struct.pack("<i", rec_id)

    dir_rec = wdt.active_records[cue.REC_FF_CAT_ID]
    dir_rec["raw_block"] = dir_buf
    dir_rec["size"] = len(dir_buf)
    dir_rec["real_size"] = len(dir_buf)
    _write_mqdb_sorted_rec0(wdt, out_path)


def _save_wdb_clean(wdb: cue.MidgardWdbHandler, out_path: Path):
    cat_buf = bytearray(wdb.cat_header)
    for entry in wdb.entries:
        cat_buf += struct.pack("<i", entry["rec_id"]) + entry["raw_name"]

    cat_rec = wdb.active_records[cue.REC_WDB_CAT_ID]
    cat_rec["raw_block"] = cat_buf
    cat_rec["size"] = len(cat_buf)
    cat_rec["real_size"] = len(cat_buf)
    _write_mqdb_sorted_rec0(wdb, out_path)
def run_detach_all_base_units(game_dir: str, dry_run: bool = False):
    root = Path(game_dir).resolve()
    gunits_path = root / "Globals" / "Gunits.dbf"
    tglobal_path = root / "Globals" / "Tglobal.dbf"
    if not gunits_path.exists():
        print(f"[ОШИБКА] Не найден файл {gunits_path}")
        return

    root_cfg.init_paths(str(root))
    gunits_rows = load_dbf_data(str(gunits_path))
    tglobal_rows = load_dbf_data(str(tglobal_path)) if tglobal_path.exists() else []

    txt_by_id = {
        clean_id(r.get("TXT_ID")).upper(): str(r.get("TEXT", "")).strip()
        for r in tglobal_rows
        if clean_id(r.get("TXT_ID"))
    }
    unit_by_id = {
        clean_id(r.get("UNIT_ID")).upper(): r
        for r in gunits_rows
        if clean_id(r.get("UNIT_ID"))
    }

    # 1. Словарь ТОЛЬКО для записей, где BASE_UNIT != G000000000
    base_unit_dict: dict[str, str] = {}
    for r in gunits_rows:
        uid = clean_id(r.get("UNIT_ID")).upper()
        base_u = clean_id(r.get("BASE_UNIT")).upper()
        if not uid or uid == "G000000000":
            continue
        if base_u and base_u != "G000000000" and base_u != uid:
            base_unit_dict[uid] = base_u

    print(f"Всего юнитов в Gunits.dbf: {len(unit_by_id)}")
    print(f"В словаре (BASE_UNIT != G000000000): {len(base_unit_dict)}")
    if not base_unit_dict:
        print("Словарь пуст — у всех юнитов уже нет внешних ссылок BASE_UNIT.")
        return {"detached": 0, "backup_created": False}

    ev_path = root / "Imgs" / "Events.ff"
    faces_path = root / "Imgs" / "Faces.ff"
    bat_path = root / "Imgs" / "BatUnits.ff"
    iso_path = root / "Imgs" / "ISOUnit.ff"
    wdt_path = root / "Sounds" / "Battle.wdt"
    wdb_path = root / "Sounds" / "Midgard.wdb"

    ev_ff = cue.GraphicsFfHandler(ev_path) if ev_path.exists() else None
    faces_ff = cue.GraphicsFfHandler(faces_path) if faces_path.exists() else None
    bat_ff = cue.GraphicsFfHandler(bat_path) if bat_path.exists() else None
    iso_ff = cue.GraphicsFfHandler(iso_path) if iso_path.exists() else None
    wdt = cue.BattleWdtHandler(wdt_path) if wdt_path.exists() else None
    wdb = cue.MidgardWdbHandler(wdb_path) if wdb_path.exists() else None

    def _uid_key(u: str) -> str:
        return u[4:] if (len(u) >= 10 and u.startswith("G") and u[1:4].isdigit()) else u

    def _get_anim_index_prefs(ff_obj) -> set[str]:
        if not ff_obj:
            return set()
        res_p = {fn[:10] for fn in ff_obj.files if len(fn) >= 10}
        idx_id = ff_obj._find_system_file("INDEX.OPT")
        if idx_id and idx_id in ff_obj.active_records:
            idx_rec = ff_obj.active_records[idx_id]
            idx_data = bytes(idx_rec["raw_block"][:idx_rec["size"]])
            if len(idx_data) >= 4:
                cnt = cue.read_u32(idx_data, 0)
                p = 4
                for _ in range(cnt):
                    if p + 4 > len(idx_data):
                        break
                    p += 4
                    nm, p = cue.read_cstring(idx_data, p)
                    p += 8
                    if len(nm) >= 10:
                        res_p.add(nm[:10].upper())
        return res_p

    ev_index_names = _get_events_index_names(ev_ff) if ev_ff else set()
    ev_exact = {n[:10] for n in ev_index_names if len(n) >= 10} | ({fn[:10] for fn in ev_ff.files if len(fn) >= 10} if ev_ff else set())
    fc_exact = {fn[:10] for fn in faces_ff.files if len(fn) >= 10} if faces_ff else set()
    bt_exact = _get_anim_index_prefs(bat_ff)
    is_exact = _get_anim_index_prefs(iso_ff)

    ev_own_keys = {_uid_key(u) for u in ev_exact}
    fc_own_keys = {_uid_key(u) for u in fc_exact}
    bt_own_keys = {_uid_key(u) for u in bt_exact}
    is_own_keys = {_uid_key(u) for u in is_exact}
    wb_file_prefs = {e["name"].upper()[:10] for e in wdb.entries if len(e["name"]) >= 10} if wdb else set()

    tasks = []
    for uid, base_u in base_unit_dict.items():
        row = unit_by_id[uid]
        uname = txt_by_id.get(clean_id(row.get("NAME_TXT")).upper(), uid)
        is_leader = (int(row.get("UNIT_CAT") or 0) == 2)

        chain = _build_chain(base_u, unit_by_id)
        cands = [c for c in chain if c != uid]

        # Проверяем наличие ИМЕННО точного ID (G070UU0002), чтобы не спутать с ванильным G000UU0002!
        ev_own = uid in ev_exact
        fc_own = uid in fc_exact
        bt_own = uid in bt_exact
        is_own = uid in is_exact

        ev_d = "" if ev_own else next((c for c in cands if c in ev_exact or _uid_key(c) in ev_own_keys), "")
        fc_d = "" if fc_own else next((c for c in cands if c in fc_exact or _uid_key(c) in fc_own_keys), "")
        bt_d = "" if bt_own else next((c for c in cands if c in bt_exact or _uid_key(c) in bt_own_keys), "")
        is_d = "" if is_own else (next((c for c in cands if c in is_exact or _uid_key(c) in is_own_keys), "") if is_leader else "")
        wd_d = "" if (wdt and uid in wdt.units) else next((c for c in cands if wdt and c in wdt.units), "")
        wb_d = "" if (uid in wb_file_prefs) else (next((c for c in cands if c in wb_file_prefs), "") if is_leader else "")

        tasks.append({
            "uid": uid,
            "name": uname,
            "base_u": base_u,
            "is_leader": is_leader,
            "chain": chain,
            "ev": ev_d,
            "face": fc_d,
            "bat": bt_d,
            "iso": is_d,
            "wdt": wd_d,
            "wdb": wb_d,
        })

    if dry_run:
        for t in tasks[:20]:
            role = "ЛИДЕР" if t["is_leader"] else "СОЛДАТ"
            print(f"  {t['uid']} ({t['name']}, {role}) <- {t['base_u']} | ev={t['ev']}, face={t['face']}, bat={t['bat']}, wdt={t['wdt']}")
        print(f"[DRY-RUN] Всего к обработке: {len(tasks)}")
        return

    b_dir = root_cfg.ensure_pre_detach_backup(
        str(root),
        details_text=f"Состояние до авто-разделения {len(tasks)} юнитов (BASE_UNIT → g000000000)",
    )
    print(f"Защищённый бэкап готов: {b_dir}")

    # 2. Пакетное клонирование в памяти с уникальными PNG и чистыми дескрипторами -IMAGES.OPT
    if ev_ff:
        ev_tasks = [t for t in tasks if t["ev"] and t["ev"] != t["uid"]]
        idx_id = ev_ff._find_system_file("INDEX.OPT")
        img_id = ev_ff._find_system_file("IMAGES.OPT")
        if idx_id and img_id and ev_tasks:
            idx_rec = ev_ff.active_records[idx_id]
            img_rec = ev_ff.active_records[img_id]
            idx_data = bytes(idx_rec["raw_block"][:idx_rec["size"]])
            img_buf = bytearray(img_rec["raw_block"][:img_rec["size"]])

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
                records.append({
                    "name": rn.decode("ascii", errors="ignore").upper(),
                    "raw_name": rn,
                    "a": a, "b": b, "c": c
                })

            for i, r in enumerate(records):
                r["own_fid"] = first_fid if i == 0 else records[i - 1]["c"]

            rec_by_name = {r["name"]: r for r in records}
            rec_by_tail = {r["name"][4:]: r for r in records if len(r["name"]) >= 10}
            max_id = max(ev_ff.all_records.keys())
            cnt = 0

            for t in ev_tasks:
                d_uid = t["ev"].upper()
                t_uid = t["uid"].upper()
                donor_rec = rec_by_name.get(d_uid) or (rec_by_tail.get(d_uid[4:]) if len(d_uid) >= 10 else None)
                if not donor_rec:
                    continue

                donor_png_fid = donor_rec["own_fid"]
                src_png_rec = ev_ff.all_records.get(donor_png_fid)
                if not src_png_rec:
                    continue

                png_name = f"{t_uid}.PNG"
                if png_name in ev_ff.files and ev_ff.files[png_name] != donor_png_fid:
                    target_fid = ev_ff.files[png_name]
                else:
                    max_id += 1
                    target_fid = max_id

                raw_png = bytes(src_png_rec["raw_block"][:src_png_rec["size"]])
                new_png_rec = {
                    "unk1": 0, "id": target_fid, "size": len(raw_png), "real_size": len(raw_png),
                    "is_not_deleted": 1, "magic": 0, "raw_block": bytearray(raw_png)
                }
                if target_fid in ev_ff.active_records:
                    ev_ff.record_list.remove(ev_ff.active_records[target_fid])
                ev_ff.record_list.append(new_png_rec)
                ev_ff.active_records[target_fid] = new_png_rec
                ev_ff.all_records[target_fid] = new_png_rec
                ev_ff.files[png_name] = target_fid

                d_a, d_b = donor_rec["a"], donor_rec["b"]
                desc_src = bytes(img_buf[d_a : d_a + d_b])
                old_name_end = desc_src.find(b"\x00", 1039)
                if old_name_end != -1 and old_name_end - 1039 <= 60:
                    desc_new = desc_src[:1039] + t_uid.encode("ascii") + b"\x00" + desc_src[old_name_end + 1:]
                else:
                    desc_new = desc_src

                new_a = len(img_buf)
                new_b = len(desc_new)
                img_buf.extend(desc_new)

                if t_uid in rec_by_name:
                    ex = rec_by_name[t_uid]
                    ex["a"] = new_a
                    ex["b"] = new_b
                    ex["own_fid"] = target_fid
                else:
                    new_entry = {
                        "name": t_uid,
                        "raw_name": t_uid.encode("ascii"),
                        "a": new_a,
                        "b": new_b,
                        "c": None,
                        "own_fid": target_fid,
                    }
                    records.append(new_entry)
                    rec_by_name[t_uid] = new_entry

                cnt += 1

            records.sort(key=lambda x: x["raw_name"].upper())
            head_rec = next(iter(records))
            new_idx = bytearray(struct.pack("<II", len(records), head_rec["own_fid"]))
            for i, r in enumerate(records):
                new_idx += r["raw_name"] + b"\x00"
                if i < len(records) - 1:
                    new_idx += struct.pack("<III", r["a"], r["b"], records[i + 1]["own_fid"])
                else:
                    new_idx += struct.pack("<II", r["a"], r["b"])

            idx_rec["raw_block"] = new_idx
            idx_rec["size"] = len(new_idx)
            idx_rec["real_size"] = len(new_idx)

            img_rec["raw_block"] = img_buf
            img_rec["size"] = len(img_buf)
            img_rec["real_size"] = len(img_buf)

            _save_ff_clean(ev_ff, ev_path)
            print(f"[Events.ff] Склонировано с уникальными PNG и чистыми дескрипторами: {cnt}")

    if faces_ff:
        fc_tasks = [t for t in tasks if t["face"] and t["face"] != t["uid"]]
        cnt = sum(faces_ff.clone_unit(t["face"], t["uid"]) for t in fc_tasks)
        _save_ff_clean(faces_ff, faces_path)
        print(f"[Faces.ff] Склонировано и отсортировано: {cnt}")

    def _batch_clone_anim(ff: cue.GraphicsFfHandler, pairs: list[tuple[str, str]]) -> int:
        if not pairs:
            return 0
        idx_id = ff._find_system_file("INDEX.OPT")
        anims_id = ff._find_system_file("ANIMS.OPT")
        if not (idx_id and anims_id):
            return 0
        mod_prefs = ff._all_mod_prefixes()
        donor_to_targets: dict[str, list[str]] = {}
        all_targets: set[str] = set()
        for d_raw, t_raw in pairs:
            d_u, t_u = d_raw.upper(), t_raw.upper()
            real_d = ff._resolve_donor_prefix(d_u)
            all_targets.add(t_u)
            donor_to_targets.setdefault(real_d, []).append(t_u)
            if len(t_u) >= 4 and t_u.startswith("G") and t_u[1:4].isdigit():
                for gp in mod_prefs:
                    tp = gp + t_u[4:]
                    if tp not in all_targets and tp not in {k[:10] for k in ff.files}:
                        all_targets.add(tp)
                        donor_to_targets.setdefault(real_d, []).append(tp)

        files_items = list(ff.files.items())
        for fname, fid in files_items:
            p10 = fname[:10]
            if p10 in donor_to_targets:
                suffix = fname[10:]
                for tp in donor_to_targets[p10]:
                    ff.files[tp + suffix] = fid

        idx_rec = ff.active_records[idx_id]
        anims_rec = ff.active_records[anims_id]
        idx_data = bytes(idx_rec["raw_block"][:idx_rec["size"]])
        anims_buf = bytearray(anims_rec["raw_block"][:anims_rec["size"]])

        count = cue.read_u32(idx_data, 0)
        records = []
        cloned_cnt = 0
        p = 4
        for _ in range(count):
            start = p
            fid = cue.read_u32(idx_data, p)
            p += 4
            name, p = cue.read_cstring(idx_data, p)
            anim_off, seq = struct.unpack_from("<II", idx_data, p)
            p += 8
            up_n = name.upper()
            p10 = up_n[:10]
            if p10 not in all_targets:
                records.append((up_n, bytes(idx_data[start:p])))
            if p10 in donor_to_targets:
                g_ptr = anim_off
                g_count = cue.read_u32(anims_buf, g_ptr)
                g_ptr += 4
                frames = []
                for _ in range(g_count):
                    f_name, g_ptr = cue.read_cstring(anims_buf, g_ptr)
                    frames.append(f_name)
                suffix = name[10:]
                for tp in donor_to_targets[p10]:
                    new_name = tp + suffix
                    new_anim_off = len(anims_buf)
                    anims_buf += struct.pack("<I", len(frames))
                    for f in frames:
                        anims_buf += f.encode("ascii") + b"\x00"
                    raw_entry = struct.pack("<I", fid) + new_name.encode("ascii") + b"\x00" + struct.pack("<II", new_anim_off, seq)
                    records.append((new_name.upper(), raw_entry))
                    cloned_cnt += 1

        records.sort(key=itemgetter(0))
        new_idx = bytearray(struct.pack("<I", len(records)))
        for _, raw_entry in records:
            new_idx += raw_entry

        idx_rec["raw_block"] = new_idx
        idx_rec["size"] = len(new_idx)
        idx_rec["real_size"] = len(new_idx)
        anims_rec["raw_block"] = anims_buf
        anims_rec["size"] = len(anims_buf)
        anims_rec["real_size"] = len(anims_buf)
        return cloned_cnt

    if bat_ff:
        bt_pairs = [(t["bat"], t["uid"]) for t in tasks if t["bat"] and t["bat"] != t["uid"]]
        cnt = _batch_clone_anim(bat_ff, bt_pairs)
        _save_ff_clean(bat_ff, bat_path)
        print(f"[BatUnits.ff] Склонировано: {cnt}", flush=True)

    if iso_ff:
        is_pairs = [(t["iso"], t["uid"]) for t in tasks if t["is_leader"] and t["iso"] and t["iso"] != t["uid"]]
        cnt = _batch_clone_anim(iso_ff, is_pairs)
        _save_ff_clean(iso_ff, iso_path)
        print(f"[ISOUnit.ff] Склонировано (лидеры): {cnt}", flush=True)

    if wdt:
        for t in tasks:
            if t["wdt"] and t["wdt"] != t["uid"]:
                wdt.clone_unit(t["wdt"], t["uid"], fallback_donors=t["chain"])
            u_entry = wdt.units.get(t["uid"])
            if u_entry:
                req = ("attack_list", "hit1_list", "hit2_list", "damaged_list") if t["is_leader"] else ("attack_list", "hit1_list", "hit2_list")
                first = next((u_entry[c] for c in req if u_entry.get(c)), "")
                if first:
                    for col in req:
                        if not u_entry.get(col):
                            u_entry[col] = first
                if t["is_leader"] and not u_entry.get("walk_list"):
                    for cand in t["chain"]:
                        w_val = (wdt.units.get(cand) or {}).get("walk_list", "")
                        if w_val:
                            u_entry["walk_list"] = w_val
                            break
        _save_wdt_clean(wdt, wdt_path)
        print(f"[Battle.wdt] Обновлено юнитов: {len(tasks)}")

    if wdb:
        wb_tasks = [t for t in tasks if t["is_leader"] and t["wdb"] and t["wdb"] != t["uid"]]
        cnt = sum(wdb.clone_unit(t["wdb"], t["uid"]) for t in wb_tasks)
        _save_wdb_clean(wdb, wdb_path)
        print(f"[Midgard.wdb] Склонировано реплик лидеров: {cnt}")

    # 3. Записываем BASE_UNIT = g000000000 только юнитам из словаря
    target_set = {uid.lower() for uid in base_unit_dict.keys()}
    t_units = dbf.Table(str(gunits_path), codepage="cp866")
    t_units.open(mode=dbf.READ_WRITE)
    for rec in t_units:
        if dbf.is_deleted(rec):
            continue
        if str(rec["UNIT_ID"]).strip().lower() in target_set:
            dbf.write(rec, BASE_UNIT="g000000000")
    t_units.close()
    root_cfg.ensure_dbf_integrity(str(gunits_path))
    print(f"[Gunits.dbf] Отвязано юнитов (BASE_UNIT -> g000000000): {len(target_set)}")
    print("\n✅ Готово!")
    return {"detached": len(target_set), "backup_created": bool(b_dir)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Пакетная отвязка BASE_UNIT с сортировкой индексов как в D2ResExplorer.")
    parser.add_argument("--game-dir", default=root_cfg.GAME_DIR, help="Путь к папке Disciples 2")
    parser.add_argument("--dry-run", action="store_true", help="Предпросмотр плана")
    args = parser.parse_args()

    run_detach_all_base_units(args.game_dir, dry_run=args.dry_run)
