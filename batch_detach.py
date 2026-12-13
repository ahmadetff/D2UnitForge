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

    def _get_anim_index_prefs(ff_obj) -> set[str]:
        if not ff_obj:
            return set()
        res_p = set()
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
                    fid_i = cue.read_u32(idx_data, p)
                    p += 4
                    nm, p = cue.read_cstring(idx_data, p)
                    p += 8
                    if fid_i == 0xFFFFFFFF and len(nm) >= 10:
                        res_p.add(nm[:10].upper())
        return res_p

    ev_index_names = _get_events_index_names(ev_ff) if ev_ff else set()
    ev_exact = {n[:10] for n in ev_index_names if len(n) >= 10} | ({fn[:10] for fn in ev_ff.files if len(fn) >= 10} if ev_ff else set())
    fc_exact = {fn[:10] for fn in faces_ff.files if len(fn) >= 10} if faces_ff else set()
    bt_exact = _get_anim_index_prefs(bat_ff)
    is_exact = _get_anim_index_prefs(iso_ff)
    wb_file_prefs = {e["name"].upper()[:10] for e in wdb.entries if len(e["name"]) >= 10} if wdb else set()

    units_by_exact_name: dict[str, list[str]] = {}
    units_by_attack: dict[str, list[str]] = {}
    for u_code, u_row in sorted(unit_by_id.items()):
        if not u_code or u_code == "G000000000":
            continue
        raw_nm = txt_by_id.get(clean_id(u_row.get("NAME_TXT")).upper(), "").strip()
        if raw_nm and not raw_nm.lower().startswith("unknown"):
            units_by_exact_name.setdefault(raw_nm.lower(), []).append(u_code)
        atk1 = clean_id(u_row.get("ATTACK_ID")).upper()
        if atk1 and atk1 != "G000000000" and (u_code in bt_exact or u_code in ev_exact):
            units_by_attack.setdefault(atk1, []).append(u_code)

    # Включаем в работу как юнитов с BASE_UNIT != G000000000, так и «сиротских» модовых юнитов (как G000UU8207) без своих спрайтов
    work_uids: dict[str, str] = dict(base_unit_dict)
    for u_code, u_row in unit_by_id.items():
        if u_code in work_uids or not u_code or u_code == "G000000000":
            continue
        if u_code not in bt_exact or u_code not in ev_exact:
            work_uids[u_code] = ""

    tasks = []
    for uid, base_u in work_uids.items():
        row = unit_by_id[uid]
        uname = txt_by_id.get(clean_id(row.get("NAME_TXT")).upper(), uid)
        is_leader = (int(row.get("UNIT_CAT") or 0) == 2)

        # Приоритет 1: строгая прямая цепочка BASE_UNIT из Gunits.dbf
        chain = _build_chain(base_u, unit_by_id) if base_u else []

        # Приоритет 2: 100% точное совпадение полного имени в Tglobal.dbf (например, Сквайр 0001 <-> 5201)
        exact_key = uname.strip().lower()
        if exact_key and not exact_key.startswith("unknown"):
            for twin_u in units_by_exact_name.get(exact_key, []):
                if twin_u != uid and twin_u not in chain:
                    chain.append(twin_u)
                    for sub_b in _build_chain(twin_u, unit_by_id):
                        if sub_b != uid and sub_b not in chain:
                            chain.append(sub_b)

        # Приоритет 3 (только если цепочка пуста): донор по общей основной атаке или PREV_ID (для модовых юнитов без BASE_UNIT)
        if not chain:
            atk1 = clean_id(row.get("ATTACK_ID")).upper()
            for atk_donor in units_by_attack.get(atk1, []):
                if atk_donor != uid and atk_donor not in chain:
                    chain.append(atk_donor)
            prev_u = clean_id(row.get("PREV_ID")).upper()
            if prev_u and prev_u != "G000000000" and prev_u != uid and prev_u not in chain:
                chain.append(prev_u)

        cands = [c for c in chain if c != uid]

        # Если у юнита в оригинале был BASE_UNIT, в D2 приоритет портрета/лица принадлежит именно BASE_UNIT (у uid могла быть заглушка шаблона)
        base_ev_donor = next((c for c in cands if c in ev_exact), "") if base_u else ""
        base_fc_donor = next((c for c in cands if c in fc_exact), "") if base_u else ""

        def _resolve_in_set(cand_u: str, pool: set[str]) -> str:
            if cand_u in pool:
                return cand_u
            if len(cand_u) >= 10 and cand_u.startswith("G00") and cand_u[3] in "0123":
                tail_u = cand_u[4:]
                for g_idx in ("0", "1", "2", "3"):
                    alt_u = f"G00{g_idx}{tail_u}"
                    if alt_u in pool:
                        return alt_u
            return ""

        ev_own = (uid in ev_exact) and not base_ev_donor
        fc_own = (uid in fc_exact) and not base_fc_donor
        bt_own = uid in bt_exact
        is_own = uid in is_exact

        def _has_valid_wdt_sounds(u_code: str) -> bool:
            if not wdt or u_code not in wdt.units:
                return False
            ue = wdt.units[u_code]
            return any(str(ue.get(k) or "").strip() for k in ("attack_list", "hit1_list", "hit2_list", "damaged_list", "walk_list"))

        ev_d = base_ev_donor if base_ev_donor else ("" if ev_own else next((r for c in cands if (r := _resolve_in_set(c, ev_exact))), ""))
        fc_d = base_fc_donor if base_fc_donor else ("" if fc_own else next((r for c in cands if (r := _resolve_in_set(c, fc_exact))), ""))
        bt_d = "" if bt_own else next((r for c in cands if (r := _resolve_in_set(c, bt_exact))), "")
        is_d = "" if is_own else (next((r for c in cands if (r := _resolve_in_set(c, is_exact))), "") if is_leader else "")
        wd_d = "" if _has_valid_wdt_sounds(uid) else next((c for c in cands if _has_valid_wdt_sounds(c)), "")
        wb_d = "" if (uid in wb_file_prefs) else (next((c for c in cands if c in wb_file_prefs), "") if is_leader else "")

        if uid not in base_unit_dict and not any((ev_d, fc_d, bt_d, is_d, wd_d, wb_d)):
            continue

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

        idx_rec = ff.active_records[idx_id]
        anims_rec = ff.active_records[anims_id]
        idx_data = bytes(idx_rec["raw_block"][:idx_rec["size"]])
        anims_buf = bytearray(anims_rec["raw_block"][:anims_rec["size"]])

        # Собираем только реальные последовательности (fid == 0xFFFFFFFF) из INDEX.OPT
        existing_prefs = set()
        count = cue.read_u32(idx_data, 0)
        parsed_idx = []
        p = 4
        for _ in range(count):
            start = p
            fid = cue.read_u32(idx_data, p)
            p += 4
            name, p = cue.read_cstring(idx_data, p)
            anim_off, seq = struct.unpack_from("<II", idx_data, p)
            p += 8
            up_n = name.upper()
            if fid == 0xFFFFFFFF and len(up_n) >= 10:
                existing_prefs.add(up_n[:10])
            parsed_idx.append((start, p, fid, name, up_n, anim_off, seq))

        donor_to_targets: dict[str, list[str]] = {}
        all_targets: set[str] = set()
        for d_raw, t_raw in pairs:
            d_u, t_u = d_raw.upper(), t_raw.upper()
            if t_u in existing_prefs:
                continue
            real_d = d_u if d_u in existing_prefs else next(
                (cand for cand in ([d_u] + [f"G00{g}{d_u[4:]}" for g in range(4)]) if cand in existing_prefs),
                ""
            )
            if not real_d:
                continue
            all_targets.add(t_u)
            if t_u not in donor_to_targets.setdefault(real_d, []):
                donor_to_targets[real_d].append(t_u)

        if not donor_to_targets:
            return 0

        # Удаляем старые висячие файлы целей без записей в INDEX.OPT и копируем файлы доноров
        for k_old in [k for k in ff.files if k[:10].upper() in all_targets]:
            del ff.files[k_old]
        files_items = list(ff.files.items())
        for fname, fid in files_items:
            p10 = fname[:10].upper()
            if p10 in donor_to_targets:
                suffix = fname[10:]
                for tp in donor_to_targets[p10]:
                    ff.files[tp + suffix] = fid

        records = []
        cloned_cnt = 0
        for start, end_p, fid, name, up_n, anim_off, seq in parsed_idx:
            p10 = up_n[:10]
            if p10 not in all_targets:
                records.append((up_n, bytes(idx_data[start:end_p])))
            if p10 in donor_to_targets and fid == 0xFFFFFFFF:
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
                # Сначала добираем недостающие слоты и кадры удара по цепочке BASE_UNIT
                for cand in t["chain"]:
                    c_entry = wdt.units.get(cand)
                    if not c_entry:
                        continue
                    for col in ("attack_list", "hit1_list", "hit2_list", "damaged_list", "walk_list"):
                        if not str(u_entry.get(col) or "").strip() and str(c_entry.get(col) or "").strip():
                            u_entry[col] = c_entry[col]
                    if int(u_entry.get("begin_atk") or 0) == 0 and int(c_entry.get("begin_atk") or 0) > 0:
                        u_entry["begin_atk"] = c_entry["begin_atk"]
                        u_entry["end_atk"] = c_entry["end_atk"]
                    if int(u_entry.get("begin_hit") or 0) == 0 and int(c_entry.get("begin_hit") or 0) > 0:
                        u_entry["begin_hit"] = c_entry["begin_hit"]
                        u_entry["end_hit"] = c_entry["end_hit"]

                req = ("attack_list", "hit1_list", "hit2_list", "damaged_list") if t["is_leader"] else ("attack_list", "hit1_list", "hit2_list")
                first = next((u_entry[c] for c in req if str(u_entry.get(c) or "").strip()), "")
                if first:
                    for col in req:
                        if not str(u_entry.get(col) or "").strip():
                            u_entry[col] = first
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


def run_repair_and_redetach(game_dir: str) -> dict:
    """
    Восстанавливает BASE_UNIT из эталонного бэкапа (0001_PRE_AUTODETACH или 0000_INITIAL_ZERO),
    не затрагивая никакие другие поля DBF, возвращает исходные BatUnits.ff, ISOUnit.ff, Battle.wdt, Midgard.wdb
    с сохранением добавленных позже юнитов (например, G000UU9001+) и перезапускает исправленный авто-детач.
    """
    root = Path(game_dir).resolve()
    root_cfg.init_paths(str(root))
    backups_dir = root / "D2UnitForge_Backups"

    ref_dir = None
    for cand_name in ("0000_INITIAL_ZERO", "0001_PRE_AUTODETACH"):
        p = backups_dir / cand_name
        if (p / "Globals" / "Gunits.dbf").exists():
            ref_dir = p
            break
    if not ref_dir:
        raise RuntimeError("Не найден эталонный бэкап (0001_PRE_AUTODETACH или 0000_INITIAL_ZERO).")

    print(f"[REPAIR] Используется эталон: {ref_dir.name}")
    root_cfg.make_snapshot(
        "Перед повторным авто-детачем (фикс)",
        f"Автоснимок перед восстановлением BASE_UNIT и звуков/анимаций из {ref_dir.name}",
    )

    ref_gunits = ref_dir / "Globals" / "Gunits.dbf"
    cur_gunits = root / "Globals" / "Gunits.dbf"
    if not cur_gunits.exists():
        raise RuntimeError(f"Не найден файл {cur_gunits}")

    # 1. Читаем эталонные BASE_UNIT
    ref_rows = load_dbf_data(str(ref_gunits))
    ref_base_map: dict[str, str] = {}
    for r in ref_rows:
        uid = clean_id(r.get("UNIT_ID")).upper()
        bu = clean_id(r.get("BASE_UNIT")).upper()
        if uid and uid != "G000000000" and bu and bu != "G000000000" and bu != uid:
            ref_base_map[uid] = bu

    # 2. Восстанавливаем ТОЛЬКО поле BASE_UNIT в текущем Gunits.dbf (не трогая остальные поля)
    restored_dbf_cnt = 0
    t_units = dbf.Table(str(cur_gunits), codepage="cp866")
    t_units.open(mode=dbf.READ_WRITE)
    for rec in t_units:
        if dbf.is_deleted(rec):
            continue
        uid_up = str(rec["UNIT_ID"]).strip().upper()
        cur_bu = str(rec["BASE_UNIT"]).strip().upper()
        if uid_up in ref_base_map and (not cur_bu or cur_bu == "G000000000"):
            dbf.write(rec, BASE_UNIT=ref_base_map[uid_up].lower())
            restored_dbf_cnt += 1
    t_units.close()
    root_cfg.ensure_dbf_integrity(str(cur_gunits))
    print(f"[REPAIR] Восстановлено BASE_UNIT в Gunits.dbf: {restored_dbf_cnt}")

    # 3. Определяем ID юнитов, добавленных пользователем после эталона (например, G000UU9001+)
    ref_uid_set = {clean_id(r.get("UNIT_ID")).upper() for r in ref_rows if clean_id(r.get("UNIT_ID"))}
    cur_rows = load_dbf_data(str(cur_gunits))
    custom_uids = {
        clean_id(r.get("UNIT_ID")).upper()
        for r in cur_rows
        if clean_id(r.get("UNIT_ID")) and clean_id(r.get("UNIT_ID")).upper() not in ref_uid_set
    }
    if custom_uids:
        print(f"[REPAIR] Обнаружены новые юниты пользователя (будут сохранены): {sorted(custom_uids)}")

    # 4. Восстанавливаем исходные звуки и анимации из эталона с переносом новых юнитов пользователя
    ref_wdt_p = ref_dir / "Sounds" / "Battle.wdt"
    cur_wdt_p = root / "Sounds" / "Battle.wdt"
    if ref_wdt_p.exists() and cur_wdt_p.exists():
        cur_wdt = cue.BattleWdtHandler(cur_wdt_p)
        ref_wdt = cue.BattleWdtHandler(ref_wdt_p)
        for cu in custom_uids:
            if cu in cur_wdt.units and cu not in ref_wdt.units:
                ref_wdt.units[cu] = dict(cur_wdt.units[cu])
        _save_wdt_clean(ref_wdt, cur_wdt_p)
        print("[REPAIR] Battle.wdt восстановлен из эталона.")

    ref_wdb_p = ref_dir / "Sounds" / "Midgard.wdb"
    cur_wdb_p = root / "Sounds" / "Midgard.wdb"
    if ref_wdb_p.exists() and cur_wdb_p.exists():
        cur_wdb = cue.MidgardWdbHandler(cur_wdb_p)
        ref_wdb = cue.MidgardWdbHandler(ref_wdb_p)
        ref_names = {e["name"].strip().upper() for e in ref_wdb.entries}
        max_wdb_id = max(ref_wdb.all_records.keys()) if ref_wdb.all_records else 1
        for e in cur_wdb.entries:
            nm_up = e["name"].strip().upper()
            if nm_up not in ref_names and any(nm_up.startswith(cu) for cu in custom_uids):
                src_r = cur_wdb.active_records.get(e["rec_id"])
                if src_r:
                    max_wdb_id += 1
                    raw_b = bytes(src_r["raw_block"][:src_r["size"]])
                    new_r = {
                        "unk1": 0, "id": max_wdb_id, "size": len(raw_b), "real_size": len(raw_b),
                        "is_not_deleted": 1, "magic": 0, "raw_block": bytearray(raw_b)
                    }
                    ref_wdb.record_list.append(new_r)
                    ref_wdb.active_records[max_wdb_id] = new_r
                    ref_wdb.all_records[max_wdb_id] = new_r
                    ref_wdb.entries.append({"rec_id": max_wdb_id, "name": e["name"], "raw_name": e["raw_name"]})
        _save_wdb_clean(ref_wdb, cur_wdb_p)
        print("[REPAIR] Midgard.wdb восстановлен из эталона.")

    for ff_name in ("Events.ff", "Faces.ff", "BatUnits.ff", "ISOUnit.ff"):
        ref_ff_p = ref_dir / "Imgs" / ff_name
        cur_ff_p = root / "Imgs" / ff_name
        if ref_ff_p.exists() and cur_ff_p.exists():
            if not custom_uids:
                cur_ff_p.write_bytes(ref_ff_p.read_bytes())
                print(f"[REPAIR] {ff_name} восстановлен из эталона.")
            else:
                cur_ff = cue.GraphicsFfHandler(cur_ff_p)
                ref_ff = cue.GraphicsFfHandler(ref_ff_p)
                has_custom_in_ff = any(
                    any(fn.startswith(cu) for cu in custom_uids)
                    for fn in cur_ff.files
                )
                if not has_custom_in_ff:
                    cur_ff_p.write_bytes(ref_ff_p.read_bytes())
                    print(f"[REPAIR] {ff_name} восстановлен из эталона.")
                else:
                    # Переносим ресурсы новых юнитов из текущего архива в эталонный
                    max_fid = max(ref_ff.all_records.keys()) if ref_ff.all_records else 1
                    fid_map: dict[int, int] = {}
                    for fn, old_fid in cur_ff.files.items():
                        if any(fn.startswith(cu) for cu in custom_uids) and fn not in ref_ff.files:
                            if old_fid not in fid_map:
                                src_r = cur_ff.active_records.get(old_fid)
                                if src_r:
                                    max_fid += 1
                                    raw_b = bytes(src_r["raw_block"][:src_r["size"]])
                                    new_r = {
                                        "unk1": 0, "id": max_fid, "size": len(raw_b), "real_size": len(raw_b),
                                        "is_not_deleted": 1, "magic": 0, "raw_block": bytearray(raw_b)
                                    }
                                    ref_ff.record_list.append(new_r)
                                    ref_ff.active_records[max_fid] = new_r
                                    ref_ff.all_records[max_fid] = new_r
                                    fid_map[old_fid] = max_fid
                            if old_fid in fid_map:
                                ref_ff.files[fn] = fid_map[old_fid]
                    _save_ff_clean(ref_ff, cur_ff_p)
                    print(f"[REPAIR] {ff_name} восстановлен из эталона с сохранением новых юнитов.")

    # 5. Запускаем исправленный авто-детач
    res = run_detach_all_base_units(str(root), dry_run=False) or {}
    res["repaired_base_units"] = restored_dbf_cnt
    res["ref_backup"] = ref_dir.name
    return res


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Пакетная отвязка BASE_UNIT с сортировкой индексов как в D2ResExplorer.")
    parser.add_argument("--game-dir", default=root_cfg.GAME_DIR, help="Путь к папке Disciples 2")
    parser.add_argument("--dry-run", action="store_true", help="Предпросмотр плана")
    parser.add_argument("--repair", action="store_true", help="Восстановить BASE_UNIT и звуки/анимации из эталона и перепрогнать детач")
    args = parser.parse_args()

    if args.repair:
        run_repair_and_redetach(args.game_dir)
    else:
        run_detach_all_base_units(args.game_dir, dry_run=args.dry_run)
