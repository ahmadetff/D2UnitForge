import os
import shutil
import io
import sys
import json
import struct
import base64
import threading
import subprocess
import webbrowser
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn
from urllib.parse import urlparse

import dbf
from PIL import Image
from config import *
import config as root_cfg
import mod_manager
import clone_unit_everywhere as clone_everywhere_mod
import custom_reaches
import custom_immunities
import custom_unit_modifs
import custom_attack_params
import portrait_studio
import battle_studio
import csv_sync
import updater
import unit_diff_guard
import batch_detach
import mqrc_rebuilder
import lua_mod_parser
import diagnostics
import plugin_loader

diagnostics.install_global_hooks(root_cfg.BASE_DIR)

from parsers import (
    OnTheFlyResourceManager,
    clean_id,
    load_dbf_data,
    remove_magenta,
    image_cache,
    frame_cache,
    gif_cache,
    parse_capital_icons_ff,
)
from capital_builder import build_capitals_html


class FastResourceManager(OnTheFlyResourceManager):
    """Индексатор ресурсов с точной распаковкой байтов по запросу."""

    def __init__(self):
        super().__init__()
        self.events_raw = {}
        self.portraits_map = {}
        self.bat_raw = {}
        self.bat_slices = {}
        self.voices_raw = {}
        self.cap_icons_raw = {}
        for attr_name in dir(self):
            if not attr_name.startswith("__"):
                val = getattr(self, attr_name, None)
                if isinstance(val, dict):
                    setattr(self, attr_name, {})
                elif isinstance(val, list):
                    setattr(self, attr_name, [])

    def build_indexes(self):
        print("Индексируем архивы ресурсов (on-the-fly)...")
        self._index_events(EVENTS_FF)
        self._index_batunits(BATUNITS_FF)
        self._index_voices(MIDGARD_WDB)
        cap_b64 = parse_capital_icons_ff(ISOANIM_FF)
        for race_id, data_uri in cap_b64.items():
            if "," in data_uri:
                self.cap_icons_raw[race_id] = base64.b64decode(data_uri.split(",", 1)[1])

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
        if idx_data:
            p = 8
            rec_count, = struct.unpack_from("<I", idx_data, 0)
            for _ in range(rec_count):
                name_end = idx_data.find(b"\x00", p)
                if name_end == -1 or name_end + 13 > len(idx_data):
                    break
                name = idx_data[p:name_end].decode("ascii", errors="ignore").upper()
                p = name_end + 1
                a, b, c = struct.unpack_from("<III", idx_data, p)
                p += 12
                idx_records.append({"name": name, "a": a, "b": b, "c": c})
            idx_records.sort(key=lambda x: x["name"])

        for i, rec in enumerate(idx_records):
            if i == 0:
                continue
            png_uid, desc_a, desc_b = idx_records[i - 1]["c"], rec["a"], rec["b"]
            if png_uid in self.events_raw and desc_b > 0 and desc_a + desc_b <= len(opt_data):
                self.portraits_map[rec["name"]] = ("slice", png_uid, opt_data[desc_a:desc_a + desc_b])

        for u, fname in uid_to_name.items():
            if fname.endswith(".PNG") and u in self.events_raw:
                key = fname[:-4]
                if key not in self.portraits_map:
                    self.portraits_map[key] = ("raw", self.events_raw[u])
    def _index_voices(self, filepath):
        import re
        blocks = self._read_mqrc_blocks(filepath)
        cat_data = blocks.get(1, b"")
        candidates = {}
        for m in re.finditer(rb"G\d{3}UU[0-9A-Za-z_]+", cat_data, flags=re.IGNORECASE):
            idx = m.start()
            if idx < 4:
                continue
            wav_uid, = struct.unpack_from("<I", cat_data, idx - 4)
            full_id = m.group(0).decode("ascii", errors="ignore").upper()
            if len(full_id) >= 10 and wav_uid in blocks and blocks[wav_uid].startswith(b"RIFF"):
                candidates.setdefault(full_id[:10], []).append((full_id, blocks[wav_uid]))
        for unit_id, wav_list in candidates.items():
            wav_list.sort(key=lambda it: (0 if ("ACK1" in it[0] or "SEL" in it[0]) else (1 if "ACK" in it[0] else 2), it[0]))
            self.voices_raw[unit_id] = wav_list[0][1]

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
        return super().find_best_battle_key(target_uid)

    def get_battle_media(self, key):
        raw_fn = getattr(OnTheFlyResourceManager.get_battle_media, "__wrapped__", None)
        if raw_fn:
            return raw_fn(self, key)
        return super().get_battle_media(key)


import builtins
from datetime import datetime

PROGRESS_STATE = {
    "active": False,
    "title": "Выполняется операция...",
    "logs": [],
}


def set_progress(active, title="Выполняется операция...", clear_logs=False):
    PROGRESS_STATE["active"] = active
    if title:
        PROGRESS_STATE["title"] = title
    if clear_logs:
        PROGRESS_STATE["logs"] = []


_orig_print = builtins.print


def _tracked_print(*args, **kwargs):
    msg = " ".join(str(a) for a in args).strip()
    if msg:
        diagnostics.log_line(msg)
        ts = datetime.now().strftime("%H:%M:%S")
        PROGRESS_STATE["logs"].append(f"[{ts}] {msg}")
        if len(PROGRESS_STATE["logs"]) > 40:
            PROGRESS_STATE["logs"] = PROGRESS_STATE["logs"][-40:]
    if _orig_print and getattr(sys, "stdout", None) is not None:
        try:
            _orig_print(*args, **kwargs)
        except Exception:
            pass


builtins.print = _tracked_print

RES = FastResourceManager()
UNITS_CACHE = []
ALL_ATTACKS_CACHE = []

def build_units_metadata():
    """Быстро читает только DBF и сопоставляет ID медиа-ключей без рендера картинок."""
    global UNITS_CACHE
    print("Загружаем базы данных (DBF)...")
    gunits = load_dbf_data(GUNITS_DBF)
    gattacks = load_dbf_data(GATTACKS_DBF)
    tglobal = load_dbf_data(TGLOBAL_DBF)
    txt_map = {clean_id(r.get("TXT_ID")): str(r.get("TEXT", "")).strip() for r in tglobal if clean_id(r.get("TXT_ID"))}
    attack_map = {clean_id(atk.get("ATT_ID")): atk for atk in gattacks if clean_id(atk.get("ATT_ID"))}
    lattr = load_dbf_data(os.path.join(DBF_DIR, "LAttR.dbf"))
    gdynupgr = load_dbf_data(os.path.join(DBF_DIR, "GDynUpgr.DBF"))
    dyn_map = {clean_id(r.get("UPGRADE_ID")).upper(): r for r in gdynupgr if clean_id(r.get("UPGRADE_ID"))}
    gmabi_rows = load_dbf_data(os.path.join(DBF_DIR, "GMabi.dbf"))
    flying_units = set()
    for r in gmabi_rows:
        u_fly = clean_id(r.get("UNIT_ID")).upper()
        if u_fly:
            flying_units.add(u_fly)

    gtransf_rows = load_dbf_data(os.path.join(DBF_DIR, "Gtransf.dbf"))
    transf_by_att = {}
    for r in gtransf_rows:
        a_key = clean_id(r.get("ATTACK_ID")).upper()
        t_val = clean_id(r.get("TRANSF_ID")).upper()
        if a_key and t_val and t_val != "G000000000":
            transf_by_att.setdefault(a_key, []).append(t_val)

    immu_reg = custom_immunities.get_immunity_registry(DBF_DIR)
    source_names = dict(immu_reg["sources"])
    immu_loaded = custom_immunities.load_unit_immunities(DBF_DIR, immu_reg)
    modif_reg = custom_unit_modifs.get_unit_modif_registry(DBF_DIR)

    reach_reg = custom_reaches.get_reach_registry(DBF_DIR, force_reload=True)
    reach_names = dict(reach_reg["names"])
    reach_targets = dict(reach_reg["targets"])
    for r in lattr:
        rid = r.get("ID")
        t_ref = clean_id(r.get("NAME_TXT"))
        if rid is not None and t_ref in txt_map and rid not in reach_names:
            reach_names[rid] = txt_map[t_ref]

    global ALL_ATTACKS_CACHE
    all_atks = []
    for aid, atk in attack_map.items():
        aname = txt_map.get(clean_id(atk.get("NAME_TXT")), f"Атака {aid}")
        pwr = int(atk.get("POWER")) if atk.get("POWER") is not None else 100
        dmg = int(atk.get("QTY_DAM") or 0)
        heal = int(atk.get("QTY_HEAL") or 0)
        rch = int(atk.get("REACH") or 3)
        src = int(atk.get("SOURCE") or 0)
        all_atks.append({
            "id": aid.upper(),
            "name": aname,
            "power_num": pwr,
            "val_label": "Лечение" if heal > 0 else "Урон",
            "val_num": heal if heal > 0 else dmg,
            "source_id": src,
            "source": source_names.get(src, "Оружие"),
            "initiative": int(atk.get("INITIATIVE") or 50),
            "reach_id": rch,
            "reach": reach_names.get(rch, f"Неизвестно ({rch})"),
            "targets": reach_targets.get(rch, 6 if rch == 1 else 1),
            "atk_class": int(atk.get("CLASS") or 1),
            "atk_level": int(atk.get("LEVEL") or 1),
            "infinite": bool(atk.get("INFINITE") in (True, "T", 1)),
            "crit_hit": bool(atk.get("CRIT_HIT") in (True, "T", "t", 1)),
            "alt_attack": clean_id(atk.get("ALT_ATTACK")).upper() or "G000000000",
            "ward1": str(atk.get("WARD1") or "").strip().upper(),
            "ward2": str(atk.get("WARD2") or "").strip().upper(),
            "ward3": str(atk.get("WARD3") or "").strip().upper(),
            "ward4": str(atk.get("WARD4") or "").strip().upper(),
            "transf_units": transf_by_att.get(aid.upper(), []),
            **custom_attack_params.extract_ext_attack_fields(atk),
        })
    all_atks.sort(key=lambda x: x["name"])
    ALL_ATTACKS_CACHE = all_atks
    units_sorted = sorted(gunits, key=lambda x: str(x.get("UNIT_ID", "")))
    name_txt_to_uid = {}
    attack_to_unit = {}
    for u in units_sorted:
        u_id = clean_id(u.get("UNIT_ID")).upper()
        n_ref = clean_id(u.get("NAME_TXT")).upper()
        a_id = clean_id(u.get("ATTACK_ID")).upper()
        if u_id in RES.portraits_map:
            if n_ref:
                name_txt_to_uid.setdefault(n_ref, u_id)
            if a_id and a_id != "G000000000":
                attack_to_unit.setdefault(a_id, u_id)

    zero_vanilla_ids = _get_zero_vanilla_ids()
    units_data = []
    for unit in units_sorted:
        uid = clean_id(unit.get("UNIT_ID")).upper()
        if not uid:
            continue

        name_ref = clean_id(unit.get("NAME_TXT"))
        desc_ref = clean_id(unit.get("DESC_TXT"))
        base_uid = clean_id(unit.get("BASE_UNIT")).upper()
        prev_uid = clean_id(unit.get("PREV_ID")).upper()
        atk1_uid = clean_id(unit.get("ATTACK_ID")).upper()
        donor_by_atk = attack_to_unit.get(atk1_uid)

        port_key = ""
        for cand in (uid, base_uid):
            if cand and cand != "G000000000" and cand in RES.portraits_map:
                port_key = cand
                break

        bat_key = None
        for cand in (uid, base_uid):
            if cand and cand != "G000000000":
                bat_key = RES.find_best_battle_key(cand)
                if bat_key:
                    break

        xp_next = unit.get("XP_NEXT")
        xp_str = f"0 / {xp_next}" if xp_next and int(xp_next) > 0 else "Макс."
        immu_src_l = immu_loaded["src_immu_labels"].get(uid) or (immu_loaded["src_immu_labels"].get(base_uid) if base_uid else None) or []
        immu_cls_l = immu_loaded["cls_immu_labels"].get(uid) or (immu_loaded["cls_immu_labels"].get(base_uid) if base_uid else None) or []
        ward_src_l = immu_loaded["src_ward_labels"].get(uid) or (immu_loaded["src_ward_labels"].get(base_uid) if base_uid else None) or []
        ward_cls_l = immu_loaded["cls_ward_labels"].get(uid) or (immu_loaded["cls_ward_labels"].get(base_uid) if base_uid else None) or []
        immu_list = immu_src_l + immu_cls_l
        ward_list = ward_src_l + ward_cls_l

        stats = {
            "Уровень": unit.get("LEVEL", 1),
            "Опыт": xp_str,
            "ОЗ": unit.get("HIT_POINT", 0),
            "Броня": unit.get("ARMOR") or 0,
            "Иммунитет": ", ".join(dict.fromkeys(immu_list)) if immu_list else "Нет",
            "Стойкость": ", ".join(dict.fromkeys(ward_list)) if ward_list else "Нет",
        }

        attacks = []
        for atk_id_raw in [unit.get("ATTACK_ID"), unit.get("ATTACK2_ID")]:
            atk_id = clean_id(atk_id_raw)
            if atk_id and atk_id in attack_map:
                atk = attack_map[atk_id]
                atk_name = txt_map.get(clean_id(atk.get("NAME_TXT")), f"Атака {atk_id}")
                alt_aid = clean_id(atk.get("ALT_ATTACK")).upper() or "G000000000"
                alt_atk_row = attack_map.get(alt_aid.lower()) or attack_map.get(alt_aid)
                alt_atk_name = txt_map.get(clean_id(alt_atk_row.get("NAME_TXT")), "") if alt_atk_row else ""
                alt_attack_data = None
                if alt_atk_row:
                    a_heal = alt_atk_row.get("QTY_HEAL")
                    a_dmg = alt_atk_row.get("QTY_DAM")
                    a_is_heal = bool(a_heal and str(a_heal) not in ("0", "None", ""))
                    alt_attack_data = {
                        "id": alt_aid,
                        "name": alt_atk_name,
                        "power_num": int(alt_atk_row.get("POWER")) if alt_atk_row.get("POWER") is not None else 100,
                        "val_label": "Лечение" if a_is_heal else "Урон",
                        "val_num": int(a_heal if a_is_heal else (a_dmg or 0)),
                        "source_id": int(alt_atk_row.get("SOURCE") or 0),
                        "initiative": int(alt_atk_row.get("INITIATIVE") or 50),
                        "reach_id": int(alt_atk_row.get("REACH") or 3),
                        "atk_class": int(alt_atk_row.get("CLASS") or 1),
                        "atk_level": int(alt_atk_row.get("LEVEL") or 1),
                        "infinite": bool(alt_atk_row.get("INFINITE") in (True, "T", "t", 1)),
                        "crit_hit": bool(alt_atk_row.get("CRIT_HIT") in (True, "T", "t", 1)),
                        "ward1": str(alt_atk_row.get("WARD1") or "").strip().upper(),
                        "ward2": str(alt_atk_row.get("WARD2") or "").strip().upper(),
                        "ward3": str(alt_atk_row.get("WARD3") or "").strip().upper(),
                        "ward4": str(alt_atk_row.get("WARD4") or "").strip().upper(),
                        "transf_units": transf_by_att.get(alt_aid, []),
                        **custom_attack_params.extract_ext_attack_fields(alt_atk_row),
                    }
                power = atk.get("POWER")
                dmg = atk.get("QTY_DAM")
                heal = atk.get("QTY_HEAL")
                reach_id = atk.get("REACH")
                val_label = "Лечение" if (heal and str(heal) not in ("0", "None", "")) else "Урон"
                val_num = heal if val_label == "Лечение" else (dmg if dmg and str(dmg) not in ("0", "None", "") else 0)
                src_num = int(atk.get("SOURCE") or 0)
                rch_num = int(reach_id or 3)
                attacks.append({
                    "id": atk_id.upper(),
                    "name": atk_name,
                    "accuracy": f"{power}%" if power is not None else "100%",
                    "power_num": int(power) if power is not None else 100,
                    "val_label": val_label,
                    "val_num": int(val_num or 0),
                    "source_id": src_num,
                    "source": source_names.get(src_num, "Оружие"),
                    "initiative": int(atk.get("INITIATIVE") or 0),
                    "reach_id": rch_num,
                    "reach": reach_names.get(rch_num, f"Неизвестно ({rch_num})"),
                    "targets": reach_targets.get(rch_num, 6 if rch_num == 1 else 1),
                    "atk_class": int(atk.get("CLASS") or 1),
                    "atk_level": int(atk.get("LEVEL") or 1),
                    "infinite": bool(atk.get("INFINITE") in (True, "T", "t", 1)),
                    "crit_hit": bool(atk.get("CRIT_HIT") in (True, "T", "t", 1)),
                    "alt_attack": alt_aid,
                    "alt_attack_name": alt_atk_name,
                    "alt_attack_data": alt_attack_data,
                    "ward1": str(atk.get("WARD1") or "").strip().upper(),
                    "ward2": str(atk.get("WARD2") or "").strip().upper(),
                    "ward3": str(atk.get("WARD3") or "").strip().upper(),
                    "ward4": str(atk.get("WARD4") or "").strip().upper(),
                    "transf_units": transf_by_att.get(atk_id.upper(), []),
                    **custom_attack_params.extract_ext_attack_fields(atk),
                })

        upg1_id = clean_id(unit.get("DYN_UPG1")).upper()
        upg2_id = clean_id(unit.get("DYN_UPG2")).upper()
        upg_lv = unit.get("DYN_UPG_LV") or 10
        u1 = dyn_map.get(upg1_id, {})
        u2 = dyn_map.get(upg2_id, {})

        def fmt_dyn(col, sfx=""):
            v1 = u1.get(col) or 0
            v2 = u2.get(col) or 0
            if v1 == 0 and v2 == 0:
                return ""
            s1 = f"{'+' if v1 > 0 else ''}{v1}{sfx}"
            s2 = f"{'+' if v2 > 0 else ''}{v2}{sfx}"
            return f"{s1}/ур." if (v1 == v2 or not u2) else f"до {upg_lv} ур.: {s1}, после: {s2}"

        dyn_upgr = {}
        for lbl, col, sfx in [
            ("ОЗ", "HIT_POINT", ""), ("Броня", "ARMOR", ""), ("Опыт", "XP_NEXT", ""),
            ("Точность", "POWER", "%"), ("Урон", "DAMAGE", ""), ("Лечение", "HEAL", ""),
            ("Инициатива", "INITIATIVE", ""), ("Лидерство", "LEADERSHIP", ""), ("Очки движения", "MOVE", ""),
        ]:
            t = fmt_dyn(col, sfx)
            if t:
                dyn_upgr[lbl] = t

        u_cat_val = int(unit.get("UNIT_CAT") or 0)
        is_leader = (u_cat_val == 2)
        has_map_stats = (u_cat_val in (1, 2, 4, 5))
        leader_stats = {
            "Лидерство": unit.get("LEADERSHIP") or 0,
            "Очки движения": unit.get("MOVE") or 0,
            "Обзор": unit.get("SCOUT") or 0,
        } if has_map_stats else {}

        def _parse_cda_dict(u_rec):
            if not u_rec:
                return {}
            res_c = {}
            for k in ("HIT_POINT", "ARMOR", "POWER", "DAMAGE", "INITIATIVE", "HEAL", "MOVE", "XP_NEXT", "XP_KILLED", "REVIVE_C", "HEAL_C", "TRAINING_C"):
                v = u_rec.get(k)
                if isinstance(v, str) and ":" in v:
                    res_c[k] = _parse_gold_cost(v)
                else:
                    res_c[k] = int(v or 0)
            return res_c

        raw_dbf = {
            "UNIT_CAT": int(unit.get("UNIT_CAT") or 0),
            "BRANCH": int(unit.get("BRANCH") or 0),
            "SUBRACE": int(unit.get("SUBRACE") or 0),
            "DEATH_ANIM": int(unit.get("DEATH_ANIM") or 0),
            "SIZE_SMALL": bool(unit.get("SIZE_SMALL") in (True, "T", 1)),
            "REGEN": int(unit.get("REGEN") or 0),
            "ATCK_TWICE": bool(unit.get("ATCK_TWICE") in (True, "T", 1)),
            "WATER_ONLY": bool(unit.get("WATER_ONLY") in (True, "T", 1)),
            "CAN_FLY": (uid in flying_units),
            "XP_KILLED": int(unit.get("XP_KILLED") or 0),
            "ENROLL_GOLD": _parse_gold_cost(unit.get("ENROLL_C")),
            "REVIVE_GOLD": _parse_gold_cost(unit.get("REVIVE_C")),
            "HEAL_GOLD": _parse_gold_cost(unit.get("HEAL_C")),
            "TRAIN_GOLD": _parse_gold_cost(unit.get("TRAINING_C")),
            "DYN_UPG1": upg1_id or "G000000000",
            "DYN_UPG2": upg2_id or "G000000000",
            "DYN_UPG_LV": int(unit.get("DYN_UPG_LV") or 0),
            "CDA1": _parse_cda_dict(u1),
            "CDA2": _parse_cda_dict(u2),
            "LEADER_CAT": "None" if unit.get("LEADER_CAT") is None else str(unit.get("LEADER_CAT")),
            "port_donor": port_key or uid,
            "bat_donor": (bat_key[:10] if bat_key else uid),
            "voice_donor": uid if uid in RES.voices_raw else "",
        }

        units_data.append({
            "id": uid,
            "name": txt_map.get(name_ref, f"Unknown ({name_ref})"),
            "desc": txt_map.get(desc_ref, "Описание отсутствует."),
            "race": clean_id(unit.get("RACE_ID")).upper(),
            "is_leader": is_leader,
            "is_user_added": (bool(zero_vanilla_ids) and uid.lower() not in zero_vanilla_ids),
            "portrait": f"/api/portrait/{port_key}" if port_key else "",
            "battle_anim": f"/api/battle/{bat_key}" if bat_key else "",
            "voice": f"/api/voice/{uid}" if uid in RES.voices_raw else "",
            "stats": stats,
            "xp_next_num": int(xp_next or 0),
            "immu_map": immu_loaded["src_raw"].get(uid) or (immu_loaded["src_raw"].get(base_uid) if base_uid else {}) or {},
            "immu_class_map": immu_loaded["cls_raw"].get(uid) or (immu_loaded["cls_raw"].get(base_uid) if base_uid else {}) or {},
            "unit_modifs": (
                modif_reg["unit_slots"].get(uid)
                or (modif_reg["unit_slots"].get(base_uid) if base_uid else None)
                or ["", "", "", "", "", ""]
            ),
            "unit_modif_descs": [
                modif_reg["modifs"][m]["desc"]
                for m in (
                    modif_reg["unit_slots"].get(uid)
                    or (modif_reg["unit_slots"].get(base_uid) if base_uid else None)
                    or []
                )
                if m and m in modif_reg["modifs"]
            ],
            "attacks": attacks,
            "leader_stats": leader_stats,
            "dyn_upgr": dyn_upgr,
            "raw_dbf": raw_dbf,
        })

    UNITS_CACHE = units_data
    print(f"Готово! Проиндексировано юнитов: {len(UNITS_CACHE)}")


def extract_race_themes_from_events():
    """Извлекает цвета прямо из встроенных 256-цветных палитр (IMAGES.OPT) портретов в Lords.ff."""
    import colorsys

    lords_ff = os.path.join(IMGS_DIR, "Lords.ff")
    if not os.path.exists(lords_ff):
        return {}

    blocks = RES._read_mqrc_blocks(lords_ff)
    if not blocks:
        return {}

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
    if not idx_data or not opt_data:
        return {}

    p = 8
    rec_count, = struct.unpack_from("<I", idx_data, 0)
    idx_records = []
    for _ in range(rec_count):
        name_end = idx_data.find(b"\x00", p)
        if name_end == -1 or name_end + 13 > len(idx_data):
            break
        name = idx_data[p:name_end].decode("ascii", errors="ignore").upper()
        p = name_end + 1
        a, b, c = struct.unpack_from("<III", idx_data, p)
        p += 12
        idx_records.append({"name": name, "a": a, "b": b})
    idx_records.sort(key=lambda x: x["name"])

    lords_slices = {
        rec["name"]: opt_data[rec["a"]:rec["a"] + rec["b"]]
        for rec in idx_records
        if rec["b"] >= 1035 and rec["a"] + rec["b"] <= len(opt_data)
    }

    race_specs = [
        ("empire",  "👑 Империя (Lords.ff)",         "LORDHUL03"),
        ("clans",   "🪓 Горные Кланы (Lords.ff)",    "LORDDWL04"),
        ("legions", "🔥 Легионы Проклятых (Lords.ff)", "LORDHEL01"),
        ("undead",  "💀 Орды Нежити (Lords.ff)",     "LORDUNL01"),
        ("elves",   "🌿 Эльфийский Союз (Lords.ff)", "LORDELL01"),
        ("steel",   "⚔️ Нейтралы (Lords.ff)",        "LORDNEL01"),
    ]

    def _to_hex(rgb):
        return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"

    def _scale_val(rgb, target_v, sat_mult=1.0):
        h, s, v = colorsys.rgb_to_hsv(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)
        r, g, b = colorsys.hsv_to_rgb(h, min(1.0, s * sat_mult), min(1.0, max(0.0, target_v)))
        return (int(round(r * 255)), int(round(g * 255)), int(round(b * 255)))

    themes_out = {}
    for key, title, lord_key in race_specs:
        desc_bytes = lords_slices.get(lord_key.upper())
        if not desc_bytes:
            continue

        pal_bytes = desc_bytes[11:1035]
        pal_colors = []
        for i in range(1, 256):
            r, g, b = pal_bytes[i * 4], pal_bytes[i * 4 + 1], pal_bytes[i * 4 + 2]
            if (r == 255 and g == 0 and b == 255) or (r < 6 and g < 6 and b < 6):
                continue
            pal_colors.append((r, g, b))

        if not pal_colors:
            continue

        unique_rgb = list(dict.fromkeys(pal_colors))
        hsv_list = []
        for rgb in unique_rgb:
            h, s, v = colorsys.rgb_to_hsv(rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)
            hsv_list.append((rgb, h, s, v))

        dark_cands = [x for x in hsv_list if 0.05 <= x[3] <= 0.35 and x[2] >= 0.15] or hsv_list
        dark_cands.sort(key=lambda x: (x[3], -x[2]))
        base_dark = dark_cands[0][0]

        acc_cands = [x for x in hsv_list if x[3] >= 0.38 and x[2] >= 0.25] or hsv_list
        acc_cands.sort(key=lambda x: -(x[2] * 0.65 + x[3] * 0.35))
        acc1_rgb, acc1_h, acc1_s, acc1_v = acc_cands[0]
        if acc1_v < 0.68:
            acc1_rgb = _scale_val(acc1_rgb, 0.85, 1.1)

        def _hue_dist(h1, h2):
            d = abs(h1 - h2)
            return min(d, 1.0 - d)

        acc2_cands = [x for x in acc_cands[1:] if _hue_dist(x[1], acc1_h) >= 0.14] or acc_cands[1:] or [acc_cands[0]]
        acc2_cands.sort(key=lambda x: -(_hue_dist(x[1], acc1_h) * 0.7 + x[2] * 0.3))
        acc2_rgb, _, _, acc2_v = acc2_cands[0]
        if acc2_v < 0.68:
            acc2_rgb = _scale_val(acc2_rgb, 0.85, 1.05)

        themes_out[key] = {
            "name": title,
            "bgRadial": _to_hex(_scale_val(base_dark, 0.14, 0.85)),
            "bgDeep": _to_hex(_scale_val(base_dark, 0.06, 0.80)),
            "panelBg": _to_hex(_scale_val(base_dark, 0.11, 0.85)),
            "cardBg": _to_hex(_scale_val(base_dark, 0.16, 0.85)),
            "cardBg2": _to_hex(_scale_val(base_dark, 0.10, 0.80)),
            "inputBg": _to_hex(_scale_val(base_dark, 0.07, 0.80)),
            "borderDim": _to_hex(_scale_val(base_dark, 0.30, 0.75)),
            "accent": _to_hex(acc1_rgb),
            "accentRgb": f"{acc1_rgb[0]}, {acc1_rgb[1]}, {acc1_rgb[2]}",
            "accent2": _to_hex(acc2_rgb),
            "accent2Rgb": f"{acc2_rgb[0]}, {acc2_rgb[1]}, {acc2_rgb[2]}",
            "textMain": "#e6e8ee",
            "textMuted": "#8b92a0",
        }

    return themes_out


class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True


class UnitForgeHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _send_bytes(self, content, content_type, status=200):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        if "text/html" in content_type or "application/json" in content_type or "image/gif" in content_type:
            self.send_header("Cache-Control", "no-store, must-revalidate")
        else:
            self.send_header("Cache-Control", "max-age=3600")
        self.end_headers()
        self.wfile.write(content)

    def _resolve_web_asset(self, filename):
        candidates = [
            os.path.join(os.path.dirname(os.path.abspath(__file__)), filename),
            os.path.join(root_cfg.BASE_DIR, filename),
            os.path.join(os.getcwd(), filename),
        ]
        for p in candidates:
            if os.path.isfile(p):
                return p
        return candidates[0]

    def do_GET(self):
        try:
            self._dispatch_get()
        except Exception as exc:
            self._handle_post_error(exc)

    def _dispatch_get(self):
        path = urlparse(self.path).path

        if path == "/api/plugins":
            payload = json.dumps({"ok": True, "plugins": plugin_loader.PLUGIN_CTX.all_plugins}, ensure_ascii=False).encode("utf-8")
            self._send_bytes(payload, "application/json; charset=utf-8")
            return

        if path in plugin_loader.PLUGIN_CTX.get_routes:
            return plugin_loader.PLUGIN_CTX.get_routes[path](self)

        if path == "/" or path == "/index.html":
            with open(self._resolve_web_asset("template.html"), "r", encoding="utf-8") as f:
                html_out = plugin_loader.apply_plugin_ui(f.read())
            self._send_bytes(html_out.encode("utf-8"), "text/html; charset=utf-8")
            return

        if path == "/Disciples2_Capitals.html":
            with open(self._resolve_web_asset("capital_template.html"), "r", encoding="utf-8") as f:
                html_out = plugin_loader.apply_plugin_ui(f.read())
            self._send_bytes(html_out.encode("utf-8"), "text/html; charset=utf-8")
            return

        if path in ("/portrait_studio.js", "/battle_studio.js", "/themes.js"):
            with open(self._resolve_web_asset(path.lstrip("/")), "rb") as f:
                self._send_bytes(f.read(), "application/javascript; charset=utf-8")
            return

        if path in ("/vendor/three.min.js", "/vendor/three.js", "/vendor/GLTFLoader.js"):
            v_file = self._resolve_web_asset(path.lstrip("/").replace("/", os.sep))
            if os.path.isfile(v_file):
                with open(v_file, "rb") as f:
                    self._send_bytes(f.read(), "application/javascript; charset=utf-8")
                return

        if path == "/api/race_palettes":
            payload = json.dumps(extract_race_themes_from_events(), ensure_ascii=False).encode("utf-8")
            self._send_bytes(payload, "application/json; charset=utf-8")
            return

        if path == "/api/portrait_frames":
            payload = json.dumps(portrait_studio.get_frames_list(), ensure_ascii=False).encode("utf-8")
            self._send_bytes(payload, "application/json; charset=utf-8")
            return

        if path == "/api/ui_theme":
            theme_path = os.path.join(root_cfg.BASE_DIR, "ui_theme.json")
            theme_key = "empire"
            snow_enabled = True
            if os.path.isfile(theme_path):
                try:
                    with open(theme_path, "r", encoding="utf-8") as f:
                        saved = json.load(f)
                    if isinstance(saved, dict):
                        if saved.get("theme"):
                            theme_key = str(saved["theme"])
                        if isinstance(saved.get("snow"), bool):
                            snow_enabled = saved["snow"]
                except Exception:
                    pass
            self._send_bytes(json.dumps({"ok": True, "theme": theme_key, "snow": snow_enabled}, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
            return

        if path == "/api/dock_layout":
            layout_path = os.path.join(root_cfg.BASE_DIR, "bs_dock_layout.json")
            data = {"ok": True, "layout": None}
            if os.path.isfile(layout_path):
                try:
                    with open(layout_path, "r", encoding="utf-8") as f:
                        saved = json.load(f)
                    if isinstance(saved, dict):
                        data.update(saved)
                except Exception:
                    pass
            self._send_bytes(json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
            return

        if battle_studio.handle_get(self, path):
            return

        if path == "/api/export_csv":
            from urllib.parse import parse_qs
            import tkinter as tk
            from tkinter import filedialog
            qs = parse_qs(urlparse(self.path).query)
            raw_t = qs.get("tables", ["Gunits,GDynUpgr,Gattacks"])[0]
            tables = [t.strip() for t in raw_t.split(",") if t.strip()]

            tk_root = tk.Tk()
            tk_root.withdraw()
            tk_root.attributes("-topmost", True)
            save_path = filedialog.asksaveasfilename(
                title="Сохранить архив с CSV-таблицами",
                initialdir=root_cfg.get_last_dir("csv"),
                initialfile="D2_Balance_CSV.zip",
                defaultextension=".zip",
                filetypes=[("ZIP архив", "*.zip")],
            )
            tk_root.destroy()

            if not save_path:
                resp = json.dumps({"ok": False, "message": "cancelled"}, ensure_ascii=False).encode("utf-8")
                self._send_bytes(resp, "application/json; charset=utf-8")
                return

            root_cfg.set_last_dir(save_path, "csv")
            zip_bytes = csv_sync.export_tables_zip(tables)
            with open(save_path, "wb") as zf_out:
                zf_out.write(zip_bytes)
            resp = json.dumps({"ok": True, "message": f"Архив CSV успешно сохранён:\n{save_path}"}, ensure_ascii=False).encode("utf-8")
            self._send_bytes(resp, "application/json; charset=utf-8")
            return

        if path == "/api/units":
            self._send_bytes(json.dumps(UNITS_CACHE, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
            return

        if path == "/api/attacks":
            self._send_bytes(json.dumps(ALL_ATTACKS_CACHE, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
            return

        if path == "/api/reaches":
            payload = json.dumps(custom_reaches.get_reach_ui_options(DBF_DIR), ensure_ascii=False).encode("utf-8")
            self._send_bytes(payload, "application/json; charset=utf-8")
            return

        if path == "/api/immunities":
            reg = custom_immunities.get_immunity_registry(DBF_DIR)
            payload = json.dumps({
                "has_gimmuc": reg["has_gimmuc"],
                "sources": reg["source_options"],
                "classes": reg["class_options"],
            }, ensure_ascii=False).encode("utf-8")
            self._send_bytes(payload, "application/json; charset=utf-8")
            return

        if path == "/api/unit_modifs":
            mreg = custom_unit_modifs.get_unit_modif_registry(DBF_DIR)
            lua_info = lua_mod_parser.scan_game_lua_scripts(root_cfg.GAME_DIR)
            payload = json.dumps({
                "has_gumodif": mreg["has_gumodif"],
                "options": mreg["options"],
                "has_scripts": lua_info.get("has_scripts", False),
                "modif_script_map": lua_info.get("modif_script_map", {}),
            }, ensure_ascii=False).encode("utf-8")
            self._send_bytes(payload, "application/json; charset=utf-8")
            return

        if path == "/api/lua_scripts":
            from urllib.parse import parse_qs
            qs = parse_qs(urlparse(self.path).query)
            modif_id = qs.get("modif_id", [""])[0]
            data = lua_mod_parser.scan_game_lua_scripts(root_cfg.GAME_DIR, filter_modif_id=modif_id)
            self._send_bytes(json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
            return

        if path == "/api/ext_attack_cols":
            ext_info = custom_attack_params.get_attack_ext_info(DBF_DIR)
            payload = json.dumps(ext_info, ensure_ascii=False).encode("utf-8")
            self._send_bytes(payload, "application/json; charset=utf-8")
            return

        if path == "/api/check_updates":
            upd_info = updater.check_for_updates()
            payload = json.dumps(upd_info, ensure_ascii=False).encode("utf-8")
            self._send_bytes(payload, "application/json; charset=utf-8")
            return

        if path == "/api/orphan_assets":
            import parsers as parsers_mod
            used_faces = set()
            used_bats = set()
            used_voices = set()
            for u in UNITS_CACHE:
                uid = str(u.get("id", "")).upper()
                raw = u.get("raw_dbf") or {}
                base_u = str(raw.get("BASE_UNIT", "")).upper()
                if base_u == "G000000000":
                    base_u = ""
                used_faces.add(str(raw.get("port_donor") or base_u or uid).upper())
                used_bats.add(str(raw.get("bat_donor") or base_u or uid).upper())
                used_voices.add(str(raw.get("voice_donor") or base_u or uid).upper())

            orphan_faces = sorted([
                k for k in RES.portraits_map.keys()
                if len(k) == 10 and k.startswith("G") and "UU" in k and k not in used_faces
            ])
            orphan_bat_prefs = sorted({
                k[:10] for k in RES.bat_slices.keys()
                if len(k) >= 10 and k.startswith("G") and "UU" in k and k[:10] not in used_bats
            })
            orphan_voices = sorted([
                k for k in RES.voices_raw.keys()
                if len(k) == 10 and k.startswith("G") and "UU" in k and k not in used_voices
            ])
            payload = json.dumps({
                "faces": orphan_faces,
                "battles": orphan_bat_prefs,
                "voices": orphan_voices,
            }, ensure_ascii=False).encode("utf-8")
            self._send_bytes(payload, "application/json; charset=utf-8")
            return

        if path == "/api/game_dir":
            is_valid = os.path.exists(os.path.join(root_cfg.GAME_DIR, "Globals", "Gunits.dbf"))
            warn_flag_path = os.path.join(root_cfg.BASE_DIR, ".d2uf_hide_warn")
            data = json.dumps({
                "game_dir": root_cfg.GAME_DIR,
                "valid": is_valid,
                "hide_startup_warn": os.path.exists(warn_flag_path),
            }, ensure_ascii=False).encode("utf-8")
            self._send_bytes(data, "application/json; charset=utf-8")
            return

        if path == "/api/progress":
            data = json.dumps(PROGRESS_STATE, ensure_ascii=False).encode("utf-8")
            self._send_bytes(data, "application/json; charset=utf-8")
            return

        if path == "/api/backups":
            backups = root_cfg.list_game_backups(root_cfg.GAME_DIR)
            data = json.dumps({"backups": backups, "game_dir": root_cfg.GAME_DIR}, ensure_ascii=False).encode("utf-8")
            self._send_bytes(data, "application/json; charset=utf-8")
            return

        if path == "/api/validate_db":
            report = validate_database_integrity()
            data = json.dumps(report, ensure_ascii=False).encode("utf-8")
            self._send_bytes(data, "application/json; charset=utf-8")
            return

        if path == "/api/mods":
            mods = mod_manager.list_mods()
            data = json.dumps({"mods": mods, "mods_dir": mod_manager.MODS_DIR}, ensure_ascii=False).encode("utf-8")
            self._send_bytes(data, "application/json; charset=utf-8")
            return

        if path == "/api/capitals_meta":
            from parsers import parse_capitals_data
            cap_data = parse_capitals_data(lazy_media=True)
            self._send_bytes(json.dumps(cap_data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
            return

        if path.startswith("/api/capital_sprite/"):
            from urllib.parse import unquote
            from parsers import _get_cached_capital_sprites
            spr_key = unquote(path[len("/api/capital_sprite/"):]).upper()
            sprites_map = _get_cached_capital_sprites()
            render_fn = sprites_map.get("_render")
            if render_fn:
                media = render_fn(spr_key)
                if media:
                    mime_type, img_bytes = media
                    return self._send_bytes(img_bytes, mime_type)
            return self.send_error(404)

        if path.startswith("/api/bld_icon/"):
            from urllib.parse import unquote
            from parsers import _get_cached_bld_icons
            icon_key = unquote(path[len("/api/bld_icon/"):]).upper()
            uri = _get_cached_bld_icons().get(icon_key)
            if uri and "," in uri:
                raw_png = base64.b64decode(uri.split(",", 1)[1])
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(raw_png)))
                self.send_header("Cache-Control", "no-store, must-revalidate")
                self.end_headers()
                self.wfile.write(raw_png)
                return
            return self.send_error(404)

        if path == "/api/capital_icons":
            icons_map = {r: f"/api/capital_icon/{r}" for r in RES.cap_icons_raw}
            self._send_bytes(json.dumps(icons_map).encode("utf-8"), "application/json; charset=utf-8")
            return

        if path.startswith("/api/capital_icon/"):
            gif_data = RES.cap_icons_raw.get(path.split("/")[-1].upper())
            return self._send_bytes(gif_data, "image/gif") if gif_data else self.send_error(404)

        if path.startswith("/api/portrait/"):
            png_data = RES.get_portrait_png(path.split("/")[-1].upper())
            return self._send_bytes(png_data, "image/png") if png_data else self.send_error(404)

        if path.startswith("/api/battle/"):
            raw_bkey = path.split("/")[-1].upper()
            b_key = RES.find_best_battle_key(raw_bkey) if len(raw_bkey) == 10 else raw_bkey
            media = RES.get_battle_media(b_key or raw_bkey)
            if media:
                self._send_bytes(media[1], media[0])
            else:
                self.send_error(404)
            return

        if path.startswith("/api/voice/"):
            wav_data = RES.voices_raw.get(path.split("/")[-1].upper())
            return self._send_bytes(wav_data, "audio/wav") if wav_data else self.send_error(404)

        self.send_error(404)

    def _handle_post_error(self, exc):
        import traceback
        tb_str = traceback.format_exc()
        diagnostics.record_exception(f"{self.command} {self.path}", exc, tb_str)
        _orig_print(tb_str)
        set_progress(False)
        if isinstance(exc, PermissionError) or getattr(exc, "errno", None) == 13 or "Permission denied" in str(exc):
            msg = "Доступ к файлам игры заблокирован!\n\nЗакройте игру (Discipl2.exe) и редактор карт (ScenEdit.exe) перед сохранением или восстановлением файлов."
            status = 423
        else:
            msg = f"{exc}\n\n{tb_str.splitlines()[-3] if len(tb_str.splitlines()) >= 3 else ''}"
            status = 500
        err = json.dumps({"ok": False, "message": msg}, ensure_ascii=False).encode("utf-8")
        self._send_bytes(err, "application/json; charset=utf-8", status=status)

    def do_POST(self):
        try:
            self._dispatch_post()
        except Exception as exc:
            self._handle_post_error(exc)

    def _dispatch_post(self):
        global RES
        path = urlparse(self.path).path

        if path == "/api/plugins/toggle":
            payload = plugin_loader.PLUGIN_CTX.read_json(self)
            items = plugin_loader.toggle_plugin_state(str(payload.get("file", "")), bool(payload.get("enabled", True)))
            return plugin_loader.PLUGIN_CTX.send_json(self, {"ok": True, "plugins": items})

        if path == "/api/plugins/reload":
            plugin_loader.load_all_plugins()
            return plugin_loader.PLUGIN_CTX.send_json(self, {"ok": True, "plugins": plugin_loader.PLUGIN_CTX.all_plugins})

        if path in plugin_loader.PLUGIN_CTX.post_routes:
            return plugin_loader.PLUGIN_CTX.post_routes[path](self)

        def _on_studio_media_changed():
            global RES
            image_cache.clear()
            frame_cache.clear()
            gif_cache.clear()
            RES.bat_raw.clear()
            RES.bat_slices.clear()
            RES.voices_raw.clear()
            if hasattr(RES.get_battle_media, "cache_clear"):
                RES.get_battle_media.cache_clear()
            RES._index_batunits(BATUNITS_FF)
            RES._index_voices(MIDGARD_WDB)
            build_units_metadata()

        if path == "/api/ui_theme":
            content_len = int(self.headers.get("Content-Length", 0))
            raw_body = self.rfile.read(content_len).decode("utf-8") if content_len > 0 else "{}"
            payload = json.loads(raw_body)
            theme_path = os.path.join(root_cfg.BASE_DIR, "ui_theme.json")
            snow_val = payload.get("snow")
            data = {
                "theme": str(payload.get("theme", "empire")),
                "snow": snow_val if isinstance(snow_val, bool) else True,
            }
            with open(theme_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            self._send_bytes(b'{"ok":true}', "application/json; charset=utf-8")
            return

        if path == "/api/dock_layout":
            content_len = int(self.headers.get("Content-Length", 0))
            raw_body = self.rfile.read(content_len).decode("utf-8") if content_len > 0 else "{}"
            payload = json.loads(raw_body)
            layout_path = os.path.join(root_cfg.BASE_DIR, "bs_dock_layout.json")
            with open(layout_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            self._send_bytes(b'{"ok":true}', "application/json; charset=utf-8")
            return

        if battle_studio.handle_post(self, path, on_media_changed=_on_studio_media_changed):
            return

        if path == "/api/change_building_unit":
            try:
                content_len = int(self.headers.get("Content-Length", 0))
                raw_body = self.rfile.read(content_len).decode("utf-8")
                payload = json.loads(raw_body)
                bid = str(payload.get("bid", "")).strip().upper()
                target_uid = str(payload.get("target_uid", "")).strip().upper()
                new_uid = str(payload.get("new_uid", "")).strip().upper()
                auto_clone = bool(payload.get("auto_clone", False))
                target_level = int(payload.get("target_level") or 1)
                custom_name = str(payload.get("custom_name", "")).strip()

                if auto_clone:
                    ok_c, res_uid_or_msg = create_leveled_unit_clone(new_uid, target_level, custom_name)
                    if not ok_c:
                        resp = json.dumps({"ok": False, "message": res_uid_or_msg}, ensure_ascii=False).encode("utf-8")
                        self._send_bytes(resp, "application/json; charset=utf-8", status=400)
                        return
                    new_uid = res_uid_or_msg

                ok, msg = apply_building_unit_change(bid, new_uid, target_uid)
                resp = json.dumps({"ok": ok, "message": msg}, ensure_ascii=False).encode("utf-8")
                self._send_bytes(resp, "application/json; charset=utf-8", status=200 if ok else 400)
            except Exception as exc:
                self._handle_post_error(exc)
            return

        if path == "/api/edit_building_text":
            try:
                content_len = int(self.headers.get("Content-Length", 0))
                raw_body = self.rfile.read(content_len).decode("utf-8")
                payload = json.loads(raw_body)
                bid = str(payload.get("bid", "")).strip().upper()
                new_title = str(payload.get("title", "")).strip()
                new_desc = str(payload.get("desc", "")).strip()
                icon_b64 = str(payload.get("icon_b64", "")).strip()
                ok, msg = apply_building_text_change(bid, new_title, new_desc)
                if ok and icon_b64.startswith("data:image/"):
                    import build_tree_editor as bte
                    import parsers as parsers_mod
                    from pathlib import Path
                    bte._write_custom_icons_to_iconbld_ff(Path(IMGS_DIR) / "IconBld.ff", [(bid, icon_b64)])
                    parsers_mod.CAPITAL_MEDIA_CACHE["bld_path"] = ""
                    build_capitals_html()
                resp = json.dumps({"ok": ok, "message": msg}, ensure_ascii=False).encode("utf-8")
                self._send_bytes(resp, "application/json; charset=utf-8", status=200 if ok else 400)
            except Exception as exc:
                self._handle_post_error(exc)
            return

        if path == "/api/save_build_tree":
            try:
                import importlib, build_tree_editor as bte
                importlib.reload(bte)
                content_len = int(self.headers.get("Content-Length", 0))
                raw_body = self.rfile.read(content_len).decode("utf-8")
                payload = json.loads(raw_body)
                root_cfg.init_paths(os.path.dirname(DBF_DIR))
                res = bte.save_build_tree_layout(
                    race=payload.get("race", ""),
                    branch_key=payload.get("branch", ""),
                    slots=payload.get("slots", []),
                    branches=payload.get("branches", []),
                    deleted_bids=payload.get("deleted_bids", []),
                )
                if res.get("ok"):
                    import parsers as parsers_mod
                    parsers_mod.CAPITAL_MEDIA_CACHE["bld_path"] = ""
                    build_units_metadata()
                    build_capitals_html()
                    plugin_loader.PLUGIN_CTX.emit("on_tree_saved", race=payload.get("race", ""), branch=payload.get("branch", ""))
                resp = json.dumps(res, ensure_ascii=False).encode("utf-8")
                self._send_bytes(resp, "application/json; charset=utf-8", status=200 if res.get("ok") else 400)
            except Exception as exc:
                self._handle_post_error(exc)
            return

        if path == "/api/change_race_leader":
            try:
                content_len = int(self.headers.get("Content-Length", 0))
                raw_body = self.rfile.read(content_len).decode("utf-8")
                payload = json.loads(raw_body)
                race_id = str(payload.get("race_id", "")).strip().upper()
                slot_field = str(payload.get("field", "")).strip().upper()
                old_uid = str(payload.get("old_uid", "")).strip().upper()
                new_uid = str(payload.get("new_uid", "")).strip().upper()
                auto_clone = bool(payload.get("auto_clone", False))
                custom_name = str(payload.get("custom_name", "")).strip()
                ok, msg = apply_race_leader_change(race_id, slot_field, old_uid, new_uid, auto_clone, custom_name)
                resp = json.dumps({"ok": ok, "message": msg}, ensure_ascii=False).encode("utf-8")
                self._send_bytes(resp, "application/json; charset=utf-8", status=200 if ok else 400)
            except Exception as exc:
                self._handle_post_error(exc)
            return

        if path == "/api/change_race_guardian":
            try:
                content_len = int(self.headers.get("Content-Length", 0))
                raw_body = self.rfile.read(content_len).decode("utf-8")
                payload = json.loads(raw_body)
                race_id = str(payload.get("race_id", "")).strip().upper()
                old_uid = str(payload.get("old_uid", "")).strip().upper()
                new_uid = str(payload.get("new_uid", "")).strip().upper()
                auto_clone = bool(payload.get("auto_clone", True))
                custom_name = str(payload.get("custom_name", "")).strip()
                ok, msg = apply_race_guardian_change(race_id, old_uid, new_uid, auto_clone, custom_name)
                resp = json.dumps({"ok": ok, "message": msg}, ensure_ascii=False).encode("utf-8")
                self._send_bytes(resp, "application/json; charset=utf-8", status=200 if ok else 400)
            except Exception as exc:
                self._handle_post_error(exc)
            return

        if path == "/api/save_unit":
            try:
                content_len = int(self.headers.get("Content-Length", 0))
                raw_body = self.rfile.read(content_len).decode("utf-8")
                payload = json.loads(raw_body)
                ok, msg, final_uid = save_edited_unit(payload)
                resp = json.dumps({"ok": ok, "message": msg, "unit_id": final_uid}, ensure_ascii=False).encode("utf-8")
                self._send_bytes(resp, "application/json; charset=utf-8", status=200 if ok else 400)
            except Exception as exc:
                self._handle_post_error(exc)
            return

        if path == "/api/delete_unit":
            try:
                content_len = int(self.headers.get("Content-Length", 0))
                raw_body = self.rfile.read(content_len).decode("utf-8")
                payload = json.loads(raw_body)
                uid = str(payload.get("unit_id", "")).strip().upper()
                ok, msg = delete_custom_unit(uid)
                resp = json.dumps({"ok": ok, "message": msg}, ensure_ascii=False).encode("utf-8")
                self._send_bytes(resp, "application/json; charset=utf-8", status=200 if ok else 400)
            except Exception as exc:
                self._handle_post_error(exc)
            return

        if path == "/api/hide_startup_warn":
            warn_flag_path = os.path.join(root_cfg.BASE_DIR, ".d2uf_hide_warn")
            with open(warn_flag_path, "w", encoding="utf-8") as wf:
                wf.write("1")
            self._send_bytes(b'{"ok":true}', "application/json; charset=utf-8")
            return

        if path == "/api/select_game_dir":
            try:
                ok, msg, new_dir = select_and_apply_game_dir()
                resp = json.dumps({"ok": ok, "message": msg, "game_dir": new_dir}, ensure_ascii=False).encode("utf-8")
                self._send_bytes(resp, "application/json; charset=utf-8", status=200 if ok else 400)
            except Exception as exc:
                self._handle_post_error(exc)
            return

        if path == "/api/launch_exe":
            try:
                content_len = int(self.headers.get("Content-Length", 0))
                raw_body = self.rfile.read(content_len).decode("utf-8")
                payload = json.loads(raw_body)
                target_exe = str(payload.get("exe", "")).strip()
                ok, msg = launch_game_executable(target_exe)
                resp = json.dumps({"ok": ok, "message": msg}, ensure_ascii=False).encode("utf-8")
                self._send_bytes(resp, "application/json; charset=utf-8", status=200 if ok else 400)
            except Exception as exc:
                self._handle_post_error(exc)
            return

        if path == "/api/restore_backup":
            try:
                content_len = int(self.headers.get("Content-Length", 0))
                raw_body = self.rfile.read(content_len).decode("utf-8")
                payload = json.loads(raw_body)
                folder = str(payload.get("folder", "")).strip()
                ok, msg = perform_backup_restore(folder)
                resp = json.dumps({"ok": ok, "message": msg}, ensure_ascii=False).encode("utf-8")
                self._send_bytes(resp, "application/json; charset=utf-8", status=200 if ok else 400)
            except Exception as exc:
                self._handle_post_error(exc)
            return

        if path == "/api/repair_detach":
            try:
                set_progress(True, "Повторный авто-детач (фикс звуков и анимаций)...", clear_logs=True)
                try:
                    res = batch_detach.run_repair_and_redetach(root_cfg.GAME_DIR)
                    for attr_c in ("_iso_mtime", "_wdt_mtime", "_mid_mtime"):
                        if hasattr(validate_database_integrity, attr_c):
                            setattr(validate_database_integrity, attr_c, 0)
                    image_cache.clear()
                    frame_cache.clear()
                    gif_cache.clear()
                    RES.portraits_map.clear()
                    RES.events_raw.clear()
                    RES.bat_raw.clear()
                    RES.bat_slices.clear()
                    RES.voices_raw.clear()
                    if hasattr(RES.get_battle_media, "cache_clear"):
                        RES.get_battle_media.cache_clear()
                    RES.build_indexes()
                    build_units_metadata()
                finally:
                    set_progress(False)
                resp = json.dumps({"ok": True, "result": res}, ensure_ascii=False).encode("utf-8")
                self._send_bytes(resp, "application/json; charset=utf-8", status=200)
            except Exception as exc:
                self._handle_post_error(exc)
            return

        if path == "/api/rebuild_archives":
            try:
                set_progress(True, "Пересборка и дефрагментация архивов (.ff / .wdt / .wdb)...", clear_logs=True)
                try:
                    root_cfg.init_paths(root_cfg.GAME_DIR)
                    print("Создаём страховочный бэкап перед пересборкой архивов...")
                    snap = root_cfg.make_snapshot("Дефрагментация архивов", "Чистая пересборка Events, Faces, BatUnits, ISOUnit, Battle.wdt, Midgard.wdb")
                    res_list = mqrc_rebuilder.rebuild_all_game_archives(root_cfg.GAME_DIR)
                    image_cache.clear()
                    frame_cache.clear()
                    gif_cache.clear()
                    RES.portraits_map.clear()
                    RES.events_raw.clear()
                    RES.bat_raw.clear()
                    RES.bat_slices.clear()
                    RES.voices_raw.clear()
                    if hasattr(RES.get_battle_media, "cache_clear"):
                        RES.get_battle_media.cache_clear()
                    RES.build_indexes()
                    build_units_metadata()
                finally:
                    set_progress(False)
                resp = json.dumps({"ok": True, "backup": snap.get("folder", ""), "results": res_list}, ensure_ascii=False).encode("utf-8")
                self._send_bytes(resp, "application/json; charset=utf-8", status=200)
            except Exception as exc:
                self._handle_post_error(exc)
            return

        if path == "/api/create_mod":
            try:
                content_len = int(self.headers.get("Content-Length", 0))
                raw_body = self.rfile.read(content_len).decode("utf-8")
                payload = json.loads(raw_body)
                set_progress(True, "Упаковка изменений в архив мода...", clear_logs=True)
                try:
                    ok, msg = mod_manager.create_mod_package(
                        payload.get("name", ""),
                        payload.get("author", ""),
                        payload.get("description", ""),
                        root_cfg.GAME_DIR,
                    )
                finally:
                    set_progress(False)
                resp = json.dumps({"ok": ok, "message": msg}, ensure_ascii=False).encode("utf-8")
                self._send_bytes(resp, "application/json; charset=utf-8", status=200 if ok else 400)
            except Exception as exc:
                self._handle_post_error(exc)
            return

        if path == "/api/install_mod":
            try:
                content_len = int(self.headers.get("Content-Length", 0))
                raw_body = self.rfile.read(content_len).decode("utf-8")
                payload = json.loads(raw_body)
                fname = str(payload.get("filename", "")).strip()
                mode = str(payload.get("mode", "merge")).strip()
                ok, msg = perform_mod_install(fname, mode)
                resp = json.dumps({"ok": ok, "message": msg}, ensure_ascii=False).encode("utf-8")
                self._send_bytes(resp, "application/json; charset=utf-8", status=200 if ok else 400)
            except Exception as exc:
                self._handle_post_error(exc)
            return

        if path == "/api/delete_mod":
            try:
                content_len = int(self.headers.get("Content-Length", 0))
                raw_body = self.rfile.read(content_len).decode("utf-8")
                payload = json.loads(raw_body)
                ok, msg = mod_manager.delete_mod_file(str(payload.get("filename", "")))
                resp = json.dumps({"ok": ok, "message": msg}, ensure_ascii=False).encode("utf-8")
                self._send_bytes(resp, "application/json; charset=utf-8", status=200 if ok else 400)
            except Exception as exc:
                self._handle_post_error(exc)
            return

        if path == "/api/save_custom_portrait":
            try:
                content_len = int(self.headers.get("Content-Length", 0))
                raw_body = self.rfile.read(content_len).decode("utf-8")
                payload = json.loads(raw_body)
                set_progress(True, "Импорт кастомного портрета (Events.ff + Faces.ff)...", clear_logs=True)
                try:
                    ok, msg, final_uid = portrait_studio.save_custom_portrait(payload)
                    if ok:
                        import parsers as parsers_mod
                        parsers_mod.CAPITAL_MEDIA_CACHE["face_path"] = ""
                        image_cache.clear()
                        RES.portraits_map.clear()
                        RES.events_raw.clear()
                        RES._index_events(EVENTS_FF)
                        build_units_metadata()
                finally:
                    set_progress(False)
                resp = json.dumps({"ok": ok, "message": msg, "unit_id": final_uid}, ensure_ascii=False).encode("utf-8")
                self._send_bytes(resp, "application/json; charset=utf-8", status=200 if ok else 400)
            except Exception as exc:
                self._handle_post_error(exc)
            return

        if path == "/api/import_csv":
            try:
                content_len = int(self.headers.get("Content-Length", 0))
                raw_body = self.rfile.read(content_len).decode("utf-8")
                payload = json.loads(raw_body)
                dry_run = bool(payload.get("dry_run", True))
                files_list = payload.get("files") or []
                if not dry_run:
                    set_progress(True, "Массовый импорт баланса из CSV в DBF...", clear_logs=True)
                try:
                    res = csv_sync.process_csv_files(files_list, dry_run=dry_run)
                    if not dry_run and res.get("ok"):
                        import parsers as parsers_mod
                        parsers_mod.CAPITAL_MEDIA_CACHE["cap_path"] = ""
                        parsers_mod.CAPITAL_MEDIA_CACHE["bld_path"] = ""
                        build_units_metadata()
                finally:
                    if not dry_run:
                        set_progress(False)
                resp = json.dumps(res, ensure_ascii=False).encode("utf-8")
                self._send_bytes(resp, "application/json; charset=utf-8", status=200 if res.get("ok") else 400)
            except Exception as exc:
                self._handle_post_error(exc)
            return

        if path == "/api/save_lua_script":
            try:
                content_len = int(self.headers.get("Content-Length", 0))
                raw_body = self.rfile.read(content_len).decode("utf-8")
                payload = json.loads(raw_body)
                desc_edit = payload.get("desc_edit")
                ok, msg = lua_mod_parser.save_lua_script_edits(
                    root_cfg.GAME_DIR,
                    payload.get("rel_path", ""),
                    payload.get("edits") or [],
                    desc_edit,
                )
                if ok and isinstance(desc_edit, dict) and desc_edit.get("text") != desc_edit.get("orig_text"):
                    build_units_metadata()
                resp = json.dumps({"ok": ok, "message": msg}, ensure_ascii=False).encode("utf-8")
                self._send_bytes(resp, "application/json; charset=utf-8", status=200 if ok else 400)
            except Exception as exc:
                self._handle_post_error(exc)
            return

        if path == "/api/report_client_error":
            content_len = int(self.headers.get("Content-Length", 0))
            raw_body = self.rfile.read(content_len).decode("utf-8") if content_len > 0 else "{}"
            diagnostics.record_client_error(json.loads(raw_body))
            self._send_bytes(b'{"ok":true}', "application/json; charset=utf-8")
            return

        if path == "/api/export_diagnostics":
            import tkinter as tk
            from tkinter import filedialog
            zip_name, zip_bytes = diagnostics.build_diagnostic_bundle(root_cfg, len(UNITS_CACHE))
            tk_root = tk.Tk()
            tk_root.withdraw()
            tk_root.attributes("-topmost", True)
            save_path = filedialog.asksaveasfilename(
                title="Сохранить диагностический отчёт об ошибке",
                initialdir=root_cfg.BASE_DIR,
                initialfile=zip_name,
                defaultextension=".zip",
                filetypes=[("ZIP архив отчёта", "*.zip")],
            )
            tk_root.destroy()
            if not save_path:
                self._send_bytes(json.dumps({"ok": False, "message": "cancelled"}).encode("utf-8"), "application/json; charset=utf-8")
                return
            with open(save_path, "wb") as zf_out:
                zf_out.write(zip_bytes)
            resp = json.dumps({"ok": True, "message": f"Отчёт сохранён:\n{save_path}\n\nПрикрепите этот ZIP-файл к сообщению об ошибке."}, ensure_ascii=False).encode("utf-8")
            self._send_bytes(resp, "application/json; charset=utf-8")
            return

        if path == "/api/apply_update":
            try:
                content_len = int(self.headers.get("Content-Length", 0))
                raw_body = self.rfile.read(content_len).decode("utf-8")
                payload = json.loads(raw_body)
                dl_url = str(payload.get("download_url", "")).strip()
                asset_name = str(payload.get("asset_name", "")).strip()
                set_progress(True, "Скачивание и установка обновления с GitHub...", clear_logs=True)
                try:
                    ok, msg = updater.download_and_apply_update(dl_url, asset_name)
                finally:
                    set_progress(False)
                resp = json.dumps({"ok": ok, "message": msg}, ensure_ascii=False).encode("utf-8")
                self._send_bytes(resp, "application/json; charset=utf-8", status=200 if ok else 400)
                if ok and msg == "RESTART_REQUIRED":
                    threading.Timer(0.6, lambda: os._exit(0)).start()
            except Exception as exc:
                self._handle_post_error(exc)
            return

        self.send_error(404)

def _patch_dbf_bytes(filepath, transform_fn):
    """Безопасно модифицирует записи DBF на уровне байтов, не нарушая заголовок и маркеры 0x0D/0x1A."""
    with open(filepath, "rb") as f:
        buf = bytearray(f.read())

    num_records = struct.unpack_from("<I", buf, 4)[0]
    header_len = struct.unpack_from("<H", buf, 8)[0]
    record_len = struct.unpack_from("<H", buf, 10)[0]

    fields = {}
    pos = 32
    offset_in_rec = 1
    while pos + 32 <= header_len and buf[pos] != 0x0D:
        fname = buf[pos:pos + 11].split(b"\x00")[0].decode("ascii", errors="ignore").upper()
        flen = buf[pos + 16]
        fields[fname] = (offset_in_rec, flen)
        offset_in_rec += flen
        pos += 32

    def read_str(rec_idx, fname):
        off, ln = fields[fname]
        start = header_len + rec_idx * record_len + off
        return buf[start:start + ln].decode("cp866", errors="ignore").strip().upper()

    def write_str(rec_idx, fname, val):
        off, ln = fields[fname]
        start = header_len + rec_idx * record_len + off
        raw = val.lower().encode("cp866", errors="ignore")[:ln].ljust(ln, b" ")
        buf[start:start + ln] = raw

    def read_int(rec_idx, fname):
        off, ln = fields[fname]
        start = header_len + rec_idx * record_len + off
        s = buf[start:start + ln].decode("ascii", errors="ignore").strip()
        return int(s) if s.isdigit() else 0

    active_rows = [i for i in range(num_records) if buf[header_len + i * record_len] != 0x2A]
    res = transform_fn(active_rows, fields, read_str, write_str, read_int)

    if header_len > 0 and header_len - 1 < len(buf):
        buf[header_len - 1] = 0x0D
    if not buf.endswith(b"\x1a"):
        buf.append(0x1A)

    with open(filepath, "wb") as f:
        f.write(buf)
    return res


def _upsert_dbf_row(table, id_col, id_val, row_data):
    """Если в таблице есть отключённая (deleted) запись с таким ID — включает её и перезаписывает, иначе добавляет новую."""
    target_low = str(id_val).strip().lower()
    for rec in table:
        if str(rec[id_col]).strip().lower() == target_low:
            if dbf.is_deleted(rec):
                dbf.undelete(rec)
            dbf.write(rec, **row_data)
            return
    table.append(row_data)


def _next_free_dbf_id(existing_ids, prefix, start_num=9000):
    p_low = prefix.lower()
    vanilla_ids = _get_zero_vanilla_ids()

    prefixes = [p_low]
    if len(p_low) == 6 and p_low[1:4].isdigit():
        head_ch, tail_tag = p_low[0], p_low[4:6]
        for idx in range(1, 1000):
            prefixes.append(f"{head_ch}{idx:03d}{tail_tag}")

    for cur_p in prefixes:
        ranges = [(9001, 10000), (1, 9001)] if cur_p == p_low else [(1, 10000)]
        for r_start, r_end in ranges:
            for num in range(r_start, r_end):
                cand = f"{cur_p}{num:04d}"
                if cand not in existing_ids and cand not in vanilla_ids:
                    existing_ids.add(cand)
                    return cand

    raise RuntimeError(f"Исчерпан лимит 10-байтовых ID для префикса {prefix}")


def _parse_gold_cost(cost_str):
    s = str(cost_str or "").strip()
    if s.startswith("g") and len(s) >= 5 and s[1:5].isdigit():
        return int(s[1:5])
    return 0


def _format_gold_cost(gold_val, orig_str=""):
    s = str(orig_str or "").strip()
    g = max(0, min(9999, int(gold_val)))
    if len(s) >= 5 and s.startswith("g"):
        return f"g{g:04d}" + s[5:]
    return f"g{g:04d}:r0000:y0000:e0000:w0000"


def create_leveled_unit_clone(donor_uid, target_level, custom_name=""):
    """Создаёт копию солдата на основе донора с авто-прокачкой характеристик по GDynUpgr.DBF."""
    d_uid = donor_uid.strip().lower()
    gunits_rows = load_dbf_data(GUNITS_DBF)
    donor_row = next((r for r in gunits_rows if clean_id(r.get("UNIT_ID")).lower() == d_uid), None)
    if not donor_row:
        return False, f"Донор {donor_uid} не найден в Gunits.dbf."

    src_level = int(donor_row.get("LEVEL") or 1)
    target_level = max(1, min(10, int(target_level)))
    delta = target_level - src_level

    gdyn_rows = load_dbf_data(os.path.join(DBF_DIR, "GDynUpgr.DBF"))
    dyn_map = {clean_id(r.get("UPGRADE_ID")).lower(): r for r in gdyn_rows if clean_id(r.get("UPGRADE_ID"))}
    u1 = dyn_map.get(clean_id(donor_row.get("DYN_UPG1")).lower(), {})
    u2 = dyn_map.get(clean_id(donor_row.get("DYN_UPG2")).lower(), {}) or u1
    upg_lv = int(donor_row.get("DYN_UPG_LV") or 10)

    def calc_bonus(col):
        if delta == 0:
            return 0
        total = 0
        step = 1 if delta > 0 else -1
        for lv in range(src_level + step, target_level + step, step):
            ref = u1 if lv <= upg_lv else u2
            raw_val = ref.get(col)
            if isinstance(raw_val, str) and ":" in raw_val:
                num_val = _parse_gold_cost(raw_val)
            else:
                try:
                    num_val = int(raw_val or 0)
                except (ValueError, TypeError):
                    num_val = 0
            total += num_val * step
        return total

    tglobal_rows = load_dbf_data(TGLOBAL_DBF)
    txt_map = {clean_id(r.get("TXT_ID")).lower(): str(r.get("TEXT", "")).strip() for r in tglobal_rows if clean_id(r.get("TXT_ID"))}
    existing_txt_ids = set(txt_map.keys())
    existing_unit_ids = {clean_id(r.get("UNIT_ID")).lower() for r in gunits_rows if clean_id(r.get("UNIT_ID"))}

    gattacks_rows = load_dbf_data(GATTACKS_DBF)
    existing_att_ids = {clean_id(r.get("ATT_ID")).lower() for r in gattacks_rows if clean_id(r.get("ATT_ID"))}

    base_name = custom_name if custom_name else txt_map.get(clean_id(donor_row.get("NAME_TXT")).lower(), donor_uid)
    base_desc = txt_map.get(clean_id(donor_row.get("DESC_TXT")).lower(), "")

    new_name_txt = _next_free_dbf_id(existing_txt_ids, "x000tg")
    new_desc_txt = _next_free_dbf_id(existing_txt_ids, "x000tg")
    new_unit_id = _next_free_dbf_id(existing_unit_ids, "g000uu")

    root_cfg.init_paths(os.path.dirname(DBF_DIR))

    # 1. Записываем имя и описание в Tglobal.dbf
    t_glob = dbf.Table(TGLOBAL_DBF, codepage="cp866")
    t_glob.open(mode=dbf.READ_WRITE)
    _upsert_dbf_row(t_glob, "TXT_ID", new_name_txt, {"TXT_ID": new_name_txt, "TEXT": base_name, "VERIFIED": False, "CONTEXT": ""})
    _upsert_dbf_row(t_glob, "TXT_ID", new_desc_txt, {"TXT_ID": new_desc_txt, "TEXT": base_desc, "VERIFIED": False, "CONTEXT": ""})
    t_glob.close()
    root_cfg.ensure_dbf_integrity(TGLOBAL_DBF)

    # 2. Если у юнита растут статы атак — клонируем атаки с прибавкой
    dmg_bonus = calc_bonus("DAMAGE")
    heal_bonus = calc_bonus("HEAL")
    pow_bonus = calc_bonus("POWER")
    init_bonus = calc_bonus("INITIATIVE")

    def clone_attack_if_needed(att_id_raw):
        aid = clean_id(att_id_raw).lower()
        if not aid or aid == "g000000000":
            return "g000000000"
        if dmg_bonus == 0 and heal_bonus == 0 and pow_bonus == 0 and init_bonus == 0:
            return aid
        t_att = dbf.Table(GATTACKS_DBF, codepage="cp866")
        t_att.open(mode=dbf.READ_WRITE)
        src_rec = next((r for r in t_att if not dbf.is_deleted(r) and str(r["ATT_ID"]).strip().lower() == aid), None)
        if not src_rec:
            t_att.close()
            return aid
        new_aid = _next_free_dbf_id(existing_att_ids, "g000aa")
        att_data = {f: src_rec[f] for f in t_att.field_names}
        att_data["ATT_ID"] = new_aid
        if int(att_data.get("QTY_DAM") or 0) > 0:
            att_data["QTY_DAM"] = max(1, min(300, int(att_data["QTY_DAM"]) + dmg_bonus))
        if int(att_data.get("QTY_HEAL") or 0) > 0:
            att_data["QTY_HEAL"] = max(1, min(300, int(att_data["QTY_HEAL"]) + heal_bonus))
        if att_data.get("POWER") is not None:
            att_data["POWER"] = max(10, min(100, int(att_data["POWER"]) + pow_bonus))
        if att_data.get("INITIATIVE") is not None:
            att_data["INITIATIVE"] = max(1, min(99, int(att_data["INITIATIVE"]) + init_bonus))
        _upsert_dbf_row(t_att, "ATT_ID", new_aid, att_data)
        t_att.close()
        root_cfg.ensure_dbf_integrity(GATTACKS_DBF)
        return new_aid

    new_att1 = clone_attack_if_needed(donor_row.get("ATTACK_ID"))
    new_att2 = clone_attack_if_needed(donor_row.get("ATTACK2_ID"))

    # 3. Создаём новую запись юнита в Gunits.dbf
    t_units = dbf.Table(GUNITS_DBF, codepage="cp866")
    t_units.open(mode=dbf.READ_WRITE)
    src_u_rec = next((r for r in t_units if not dbf.is_deleted(r) and str(r["UNIT_ID"]).strip().lower() == d_uid), None)
    unit_data = {f: src_u_rec[f] for f in t_units.field_names}

    old_hp = max(1, int(unit_data.get("HIT_POINT") or 1))
    new_hp = max(1, min(9999, old_hp + calc_bonus("HIT_POINT")))
    new_armor = max(0, min(90, int(unit_data.get("ARMOR") or 0) + calc_bonus("ARMOR")))
    hp_ratio = new_hp / old_hp

    old_xp_next = int(unit_data.get("XP_NEXT") or 0)
    new_xp_next = max(50, min(9999, old_xp_next + calc_bonus("XP_NEXT"))) if old_xp_next > 0 else old_xp_next
    old_xp_kill = int(unit_data.get("XP_KILLED") or 0)
    xp_k_bonus = calc_bonus("XP_KILLED")
    new_xp_kill = max(10, min(9999, old_xp_kill + xp_k_bonus)) if xp_k_bonus != 0 else max(10, int(old_xp_kill * hp_ratio))

    old_gold = _parse_gold_cost(unit_data.get("ENROLL_C"))
    new_gold = max(10, int(old_gold * hp_ratio)) if old_gold > 0 else 0

    rev_gold = _parse_gold_cost(unit_data.get("REVIVE_C"))
    rev_bonus = calc_bonus("REVIVE_C")
    new_rev_gold = max(10, rev_gold + rev_bonus) if rev_bonus != 0 else (max(10, int(rev_gold * hp_ratio)) if rev_gold > 0 else 0)

    heal_gold = _parse_gold_cost(unit_data.get("HEAL_C"))
    heal_c_bonus = calc_bonus("HEAL_C")
    new_heal_gold = max(5, heal_gold + heal_c_bonus) if heal_c_bonus != 0 else (max(5, int(heal_gold * hp_ratio)) if heal_gold > 0 else 0)

    donor_base = clean_id(unit_data.get("BASE_UNIT")).upper()
    donor_fallback = donor_base if (donor_base and donor_base != "G000000000") else d_uid.upper()

    unit_data.update({
        "UNIT_ID": new_unit_id,
        "NAME_TXT": new_name_txt,
        "DESC_TXT": new_desc_txt,
        "BASE_UNIT": "g000000000",
        "LEVEL": target_level,
        "HIT_POINT": new_hp,
        "ARMOR": new_armor,
        "XP_NEXT": new_xp_next,
        "XP_KILLED": new_xp_kill,
        "ENROLL_C": _format_gold_cost(new_gold, unit_data.get("ENROLL_C")) if old_gold > 0 else unit_data.get("ENROLL_C"),
        "REVIVE_C": _format_gold_cost(new_rev_gold, unit_data.get("REVIVE_C")) if rev_gold > 0 else unit_data.get("REVIVE_C"),
        "HEAL_C": _format_gold_cost(new_heal_gold, unit_data.get("HEAL_C")) if heal_gold > 0 else unit_data.get("HEAL_C"),
        "ATTACK_ID": new_att1,
        "ATTACK2_ID": new_att2,
        "PREV_ID": "g000000000",
        "UPGRADE_B": "g000000000",
        "ENROLL_B": "g000000000",
    })
    _upsert_dbf_row(t_units, "UNIT_ID", new_unit_id, unit_data)
    t_units.close()
    root_cfg.ensure_dbf_integrity(GUNITS_DBF)

    # 4. Копируем иммунитеты/стойкости донора в Gimmu.dbf (и GimmuC.dbf, если есть)
    for immu_name in ("Gimmu.dbf", "GimmuC.dbf"):
        immu_path = os.path.join(DBF_DIR, immu_name)
        if os.path.exists(immu_path):
            t_im = dbf.Table(immu_path, codepage="cp866")
            t_im.open(mode=dbf.READ_WRITE)
            to_copy = [{f: r[f] for f in t_im.field_names} for r in t_im if not dbf.is_deleted(r) and str(r["UNIT_ID"]).strip().lower() == d_uid]
            for item in to_copy:
                item["UNIT_ID"] = new_unit_id
                t_im.append(item)
            t_im.close()
            if to_copy:
                root_cfg.ensure_dbf_integrity(immu_path)

    # 5. Сразу клонируем графику и звуки на new_unit_id, чтобы юнит был полностью независимым без BASE_UNIT
    global RES
    game_root = os.path.dirname(DBF_DIR)
    resolved = _resolve_donor_assets(gunits_rows, d_uid.upper(), donor_fallback, is_leader=False)
    clone_everywhere_mod.clone_unit_everywhere(game_root, [{
        "target": new_unit_id.upper(),
        "sound": resolved["sound_wdt"],
        "sound_fallbacks": resolved["sound_fallbacks"],
        "battle": resolved["battle"],
        "face": resolved["face"],
    }])
    image_cache.clear()
    frame_cache.clear()
    gif_cache.clear()
    if hasattr(RES.get_battle_media, "cache_clear"):
        RES.get_battle_media.cache_clear()
    RES = FastResourceManager()
    RES.build_indexes()

    return True, new_unit_id.upper()


def apply_building_unit_change(bid, new_uid, target_uid=""):
    """Точная копия проверенного алгоритма замены в ветке из balance_tab.py."""
    if not new_uid or (not bid and not target_uid):
        return False, "Не указан ID здания или юнита."

    old_id = bid.lower()
    t_uid = target_uid.lower()
    new_id = new_uid.lower()

    root_cfg.init_paths(os.path.dirname(DBF_DIR))
    snap = root_cfg.make_snapshot("Редактирование дерева прогресса", f"Здание {bid}: {target_uid.upper() or 'слот'} → {new_id.upper()}")

    table = dbf.Table(GUNITS_DBF, codepage="cp866")
    table.open(mode=dbf.READ_WRITE)
    all_recs = [r for r in table if not dbf.is_deleted(r)]

    if t_uid:
        old_rec = next((r for r in all_recs if str(r["UNIT_ID"]).strip().lower() == t_uid), None)
    else:
        old_rec = next(
            (
                r for r in all_recs
                if str(r["UPGRADE_B"]).strip().lower() == old_id
                or str(r["ENROLL_B"]).strip().lower() == old_id
            ),
            None,
        )
    new_rec = next((r for r in all_recs if str(r["UNIT_ID"]).strip().lower() == new_id), None)

    if not old_rec or not new_rec:
        table.close()
        return False, "Не найден текущий или выбранный юнит в Gunits.dbf."

    new_cat = int(new_rec["UNIT_CAT"] if new_rec["UNIT_CAT"] is not None else -1)
    new_lcat = new_rec["LEADER_CAT"]
    has_lcat = (new_lcat is not None and str(new_lcat).strip() not in ("", "0", "None"))
    if new_cat != 0 or has_lcat:
        table.close()
        return False, "Защита от вылета: в ветку прокачки можно ставить только обычных солдат (без категории)!"

    old_is_small = old_rec["SIZE_SMALL"] in (True, "T", 1)
    new_is_small = new_rec["SIZE_SMALL"] in (True, "T", 1)
    if old_is_small != new_is_small:
        table.close()
        size_lbl = "1 клетку (малого)" if old_is_small else "2 клетки (большого)"
        return False, f"Защита от вылета: в это здание можно поставить только юнита на {size_lbl}!"

    real_old_id = str(old_rec["UNIT_ID"]).strip().lower()
    if real_old_id == new_id:
        table.close()
        return True, "Этот юнит уже назначен в данное здание."

    # Проверяем, не закреплён ли уже выбранный юнит за другим зданием столицы
    busy_build_uids = {
        str(r["PREV_ID"]).strip().lower()
        for r in all_recs
        if str(r["PREV_ID"]).strip().lower() not in ("", "g000000000")
    }
    gbuild_rows = load_dbf_data(os.path.join(DBF_DIR, "Gbuild.DBF"))
    for br in gbuild_rows:
        bu = clean_id(br.get("UNIT_ID")).lower()
        if bu and bu != "g000000000":
            busy_build_uids.add(bu)
    if new_id in busy_build_uids:
        table.close()
        return False, f"Юнит {new_id.upper()} уже закреплён за другой постройкой! Выберите другого юнита или создайте его клона."

    old_race = str(old_rec["RACE_ID"]).strip()
    old_subrace = old_rec["SUBRACE"]
    old_level = old_rec["LEVEL"]
    old_prev = str(old_rec["PREV_ID"]).strip()
    old_upgrade = str(old_rec["UPGRADE_B"]).strip()
    old_enroll = str(old_rec["ENROLL_B"]).strip()
    old_branch = old_rec["BRANCH"]
    old_revive = str(old_rec["REVIVE_C"]).strip()
    old_cost = str(old_rec["ENROLL_C"]).strip()

    dbf.write(
        new_rec,
        RACE_ID=old_race,
        SUBRACE=old_subrace,
        LEVEL=old_level,
        PREV_ID=old_prev,
        UPGRADE_B=old_upgrade,
        ENROLL_B=old_enroll,
        BRANCH=old_branch,
        UNIT_CAT=old_rec["UNIT_CAT"],
        ENROLL_C=old_cost,
        REVIVE_C=old_revive,
    )

    dbf.write(old_rec, PREV_ID="g000000000", UPGRADE_B="g000000000", ENROLL_B="g000000000", LEVEL=1)

    for r in all_recs:
        if str(r["PREV_ID"]).strip().lower() == real_old_id:
            dbf.write(r, PREV_ID=new_id)

    table.close()
    root_cfg.ensure_dbf_integrity(GUNITS_DBF)

    grace_path = os.path.join(DBF_DIR, "GRace.dbf")
    if os.path.exists(grace_path):
        table_grace = dbf.Table(grace_path, codepage="cp866")
        table_grace.open(mode=dbf.READ_WRITE)
        for record in table_grace:
            if dbf.is_deleted(record):
                continue
            for field in table_grace.field_names:
                if field != "RACE_ID":
                    val = str(record[field]).strip().lower()
                    if val == new_id:
                        dbf.write(record, **{field: "g000000000"})
                    elif val == real_old_id:
                        dbf.write(record, **{field: new_id})
        table_grace.close()
        root_cfg.ensure_dbf_integrity(grace_path)

    build_units_metadata()
    build_capitals_html()
    return True, f"Ветка прокачки обновлена! Бэкап: {snap['folder']}"


def _find_working_uid_in_archive(archive_path, candidate_uids):
    """Возвращает первый UID из candidate_uids, для которого в архиве есть рабочие ресурсы."""
    if not archive_path or not os.path.exists(archive_path):
        return ""
    try:
        if os.path.basename(archive_path).lower() == "batunits.ff":
            for uid in candidate_uids:
                u = str(uid or "").strip().upper()
                if u and u != "G000000000" and RES.find_best_battle_key(u):
                    return u

        if archive_path.lower().endswith(".wdt"):
            from pathlib import Path
            wdt = clone_everywhere_mod.BattleWdtHandler(Path(archive_path))
            for uid in candidate_uids:
                u = str(uid or "").strip().upper()
                if u and u != "G000000000" and u in wdt.units:
                    return u
            return ""

        with open(archive_path, "rb") as f:
            raw_upper = f.read().upper()
        for uid in candidate_uids:
            u = str(uid or "").strip().upper()
            if u and u != "G000000000" and u.encode("ascii") in raw_upper:
                return u
    except Exception:
        pass
    return ""


def _resolve_donor_assets(gunits_rows, preferred_uid, fallback_uid="", is_leader=False, race_id=""):
    """Подбирает реально существующие в архивах ID доноров для iso, battle, face, battle_wdt и midgard_wdb."""
    u_pref = str(preferred_uid or "").strip().upper()
    u_fall = str(fallback_uid or "").strip().upper()

    tglobal_rows = load_dbf_data(TGLOBAL_DBF)
    txt_by_id = {
        clean_id(r.get("TXT_ID")).upper(): str(r.get("TEXT", "")).strip()
        for r in tglobal_rows
        if clean_id(r.get("TXT_ID"))
    }

    def _get_chain(start_u):
        chain = []
        cur = start_u
        visited = set()
        while cur and cur != "G000000000" and cur not in visited:
            visited.add(cur)
            chain.append(cur)
            row = next((r for r in gunits_rows if clean_id(r.get("UNIT_ID")).upper() == cur), None)
            cur = clean_id(row.get("BASE_UNIT")).upper() if row else ""
        return chain

    cands = _get_chain(u_pref)
    for x in _get_chain(u_fall):
        if x not in cands:
            cands.append(x)

    # Ищем всех юнитов с точно таким же текстовым именем в Tglobal.dbf (не по TXT_ID, а по самой строке TEXT)
    target_texts = set()
    for cid in list(cands):
        row = next((r for r in gunits_rows if clean_id(r.get("UNIT_ID")).upper() == cid), None)
        if row:
            n_tid = clean_id(row.get("NAME_TXT")).upper()
            raw_txt = txt_by_id.get(n_tid, "").strip().lower()
            if raw_txt:
                target_texts.add(raw_txt)

    if target_texts:
        for r in gunits_rows:
            other_uid = clean_id(r.get("UNIT_ID")).upper()
            if not other_uid or other_uid == "G000000000" or other_uid in cands:
                continue
            other_tid = clean_id(r.get("NAME_TXT")).upper()
            other_txt = txt_by_id.get(other_tid, "").strip().lower()
            if other_txt and other_txt in target_texts:
                cands.append(other_uid)
                for b_sub in _get_chain(other_uid):
                    if b_sub not in cands:
                        cands.append(b_sub)

    if is_leader:
        race_fallbacks = {
            "G000RR0000": "G000UU0007",
            "G000RR0001": "G000UU0051",
            "G000RR0002": "G000UU0030",
            "G000RR0003": "G000UU0073",
            "G000RR0005": "G000UU8007",
        }
        rf = race_fallbacks.get(str(race_id or "").upper(), "G000UU0007")
        if rf not in cands:
            cands.append(rf)
        if "G000UU0007" not in cands:
            cands.append("G000UU0007")

    first_cand = next(iter(cands), "")
    iso_u = _find_working_uid_in_archive(ISOUNIT_FF, cands) or first_cand or "G000UU0007"
    bat_u = _find_working_uid_in_archive(BATUNITS_FF, cands) or first_cand or "G000UU0001"
    face_u = _find_working_uid_in_archive(FACES_FF, cands) or first_cand or "G000UU0001"
    wdt_u = _find_working_uid_in_archive(os.path.join(os.path.dirname(IMGS_DIR), "Sounds", "Battle.wdt"), cands) or first_cand
    wdb_u = _find_working_uid_in_archive(MIDGARD_WDB, cands) or first_cand
    return {
        "iso": iso_u,
        "battle": bat_u,
        "face": face_u,
        "sound_wdt": wdt_u,
        "sound_wdb": wdb_u,
        "sound_fallbacks": cands,
    }


def apply_race_leader_change(race_id, slot_field, old_uid, new_uid, auto_clone=False, custom_name=""):
    """Заменяет одного из 4 лидеров расы в GRace.dbf и переносит способности лидера в GLabi.dbf."""
    if not race_id or slot_field not in ("LEADER_1", "LEADER_2", "LEADER_3", "LEADER_4") or not new_uid:
        return False, "Некорректные параметры замены лидера."

    gunits_rows = load_dbf_data(GUNITS_DBF)
    src_row = next((r for r in gunits_rows if clean_id(r.get("UNIT_ID")).upper() == new_uid), None)
    if not src_row:
        return False, f"Юнит {new_uid} не найден в Gunits.dbf."
    if int(src_row.get("UNIT_CAT") or 0) != 2:
        return False, "В слот лидера столицы можно поставить только юнита категории «2 - Лидер/Герой»!"
    if src_row.get("WATER_ONLY") in (True, "T", "t", 1):
        return False, "Водного лидера (WATER_ONLY) нельзя назначить лидером столицы — это приведёт к вылету игры!"

    if not auto_clone:
        grace_rows = load_dbf_data(os.path.join(DBF_DIR, "GRace.dbf"))
        for gr in grace_rows:
            for lf in ("LEADER_1", "LEADER_2", "LEADER_3", "LEADER_4"):
                if clean_id(gr.get(lf)).upper() == new_uid:
                    return False, f"Лидер {new_uid} уже присутствует в найме столицы! Выберите другого лидера."

    root_cfg.init_paths(os.path.dirname(DBF_DIR))
    set_progress(True, "Замена лидера столицы (GRace + GLabi)...", clear_logs=True)
    snap = root_cfg.make_snapshot("Замена лидера столицы", f"{race_id} [{slot_field}]: {old_uid} → {new_uid}")

    try:
        final_uid = new_uid.lower()

        if auto_clone:
            tglobal_rows = load_dbf_data(TGLOBAL_DBF)
            txt_map = {clean_id(r.get("TXT_ID")).lower(): str(r.get("TEXT", "")).strip() for r in tglobal_rows if clean_id(r.get("TXT_ID"))}
            existing_txt_ids = set(txt_map.keys())
            existing_unit_ids = {clean_id(r.get("UNIT_ID")).lower() for r in gunits_rows if clean_id(r.get("UNIT_ID"))}

            clone_title = custom_name if custom_name else txt_map.get(clean_id(src_row.get("NAME_TXT")).lower(), new_uid)
            clone_desc = txt_map.get(clean_id(src_row.get("DESC_TXT")).lower(), "")

            new_name_txt = _next_free_dbf_id(existing_txt_ids, "x000tg")
            new_desc_txt = _next_free_dbf_id(existing_txt_ids, "x000tg")
            final_uid = _next_free_dbf_id(existing_unit_ids, "g000uu")

            t_glob = dbf.Table(TGLOBAL_DBF, codepage="cp866")
            t_glob.open(mode=dbf.READ_WRITE)
            _upsert_dbf_row(t_glob, "TXT_ID", new_name_txt, {"TXT_ID": new_name_txt, "TEXT": clone_title, "VERIFIED": False, "CONTEXT": ""})
            _upsert_dbf_row(t_glob, "TXT_ID", new_desc_txt, {"TXT_ID": new_desc_txt, "TEXT": clone_desc, "VERIFIED": False, "CONTEXT": ""})
            t_glob.close()
            root_cfg.ensure_dbf_integrity(TGLOBAL_DBF)

            t_units = dbf.Table(GUNITS_DBF, codepage="cp866")
            t_units.open(mode=dbf.READ_WRITE)
            u_rec = next((r for r in t_units if not dbf.is_deleted(r) and str(r["UNIT_ID"]).strip().lower() == new_uid.lower()), None)
            u_data = {f: u_rec[f] for f in t_units.field_names}

            # Гарантируем валидные LEADER_CAT, ABIL_TXT, MOVE, SCOUT и LEADERSHIP для лидера столицы
            lcat_val = int(u_data.get("LEADER_CAT") or 0)
            if lcat_val not in (1, 2, 3, 4):
                lcat_val = 1
            abil_val = clean_id(u_data.get("ABIL_TXT")).lower()
            if not abil_val or abil_val == "g000000000":
                donor_ldr = next(
                    (
                        r for r in gunits_rows
                        if int(r.get("UNIT_CAT") or 0) == 2
                        and int(r.get("LEADER_CAT") or 0) == lcat_val
                        and clean_id(r.get("ABIL_TXT")).lower() not in ("", "g000000000")
                    ),
                    None,
                )
                abil_val = clean_id(donor_ldr.get("ABIL_TXT")).lower() if donor_ldr else "x000tg0013"

            is_small_l = bool(u_data.get("SIZE_SMALL") in (True, "T", 1))
            min_lead_l = 1 if is_small_l else 2

            u_data.update({
                "UNIT_ID": final_uid,
                "NAME_TXT": new_name_txt,
                "DESC_TXT": new_desc_txt,
                "ABIL_TXT": abil_val,
                "RACE_ID": race_id.lower(),
                "BASE_UNIT": "g000000000",
                "LEVEL": 1,
                "UNIT_CAT": 2,
                "LEADER_CAT": lcat_val,
                "BRANCH": 5,
                "LEADERSHIP": max(min_lead_l, int(u_data.get("LEADERSHIP") or 3)),
                "MOVE": max(1, int(u_data.get("MOVE") or 20)),
                "SCOUT": max(0, int(u_data.get("SCOUT") or 4)),
            })
            _upsert_dbf_row(t_units, "UNIT_ID", final_uid, u_data)
            t_units.close()
            root_cfg.ensure_dbf_integrity(GUNITS_DBF)

            resolved = _resolve_donor_assets(gunits_rows, new_uid.upper(), "", is_leader=True, race_id=race_id)
            game_root = os.path.dirname(DBF_DIR)
            clone_everywhere_mod.clone_unit_everywhere(game_root, [{
                "target": final_uid.upper(),
                "sound": resolved["sound_wdt"],
                "sound_wdb": resolved["sound_wdb"],
                "sound_fallbacks": resolved["sound_fallbacks"],
                "iso": resolved["iso"],
                "battle": resolved["battle"],
                "face": resolved["face"],
            }])
        else:
            t_units = dbf.Table(GUNITS_DBF, codepage="cp866")
            t_units.open(mode=dbf.READ_WRITE)
            u_rec = next((r for r in t_units if not dbf.is_deleted(r) and str(r["UNIT_ID"]).strip().lower() == final_uid), None)
            if u_rec:
                dbf.write(u_rec, RACE_ID=race_id.lower(), BRANCH=5)
            t_units.close()
            root_cfg.ensure_dbf_integrity(GUNITS_DBF)

        grace_path = os.path.join(DBF_DIR, "GRace.dbf")
        if not os.path.exists(grace_path):
            return False, "Файл GRace.dbf не найден."
        t_gr = dbf.Table(grace_path, codepage="cp866")
        t_gr.open(mode=dbf.READ_WRITE)
        updated_grace = False
        for rec in t_gr:
            if dbf.is_deleted(rec):
                continue
            if str(rec["RACE_ID"]).strip().upper() == race_id:
                dbf.write(rec, **{slot_field: final_uid})
                updated_grace = True
                break
        t_gr.close()
        root_cfg.ensure_dbf_integrity(grace_path)
        if not updated_grace:
            return False, f"Раса {race_id} не найдена в GRace.dbf."

        glabi_path = None
        for fn in os.listdir(DBF_DIR):
            if fn.lower() == "glabi.dbf":
                glabi_path = os.path.join(DBF_DIR, fn)
                break
        if glabi_path and os.path.exists(glabi_path) and old_uid and old_uid != "G000000000":
            old_low = old_uid.lower()
            if old_low != final_uid:
                t_gl = dbf.Table(glabi_path, codepage="cp866")
                t_gl.open(mode=dbf.READ_WRITE)
                has_del = False
                for rec in t_gl:
                    if not dbf.is_deleted(rec) and str(rec["UNIT_ID"]).strip().lower() == final_uid:
                        dbf.delete(rec)
                        has_del = True
                if has_del:
                    t_gl.pack()
                perks_to_copy = [
                    {fn: rec[fn] for fn in t_gl.field_names}
                    for rec in t_gl
                    if not dbf.is_deleted(rec) and str(rec["UNIT_ID"]).strip().lower() == old_low
                ]
                if not perks_to_copy:
                    fallback_ldr = next(
                        (
                            clean_id(r.get("UNIT_ID")).lower()
                            for r in gunits_rows
                            if int(r.get("UNIT_CAT") or 0) == 2
                            and clean_id(r.get("RACE_ID")).upper() == race_id
                        ),
                        "g000uu0007",
                    )
                    perks_to_copy = [
                        {fn: rec[fn] for fn in t_gl.field_names}
                        for rec in t_gl
                        if not dbf.is_deleted(rec) and str(rec["UNIT_ID"]).strip().lower() == fallback_ldr
                    ]
                seen_abilities = set()
                abi_col = next((fn for fn in t_gl.field_names if fn.upper() in ("L_ABILITY", "ABILITY_ID", "ABI_ID")), None)
                for perk_row in perks_to_copy:
                    # Пропускаем пустые записи и дубликаты в L_ABILITY, иначе игра вылетает
                    if abi_col:
                        abi_val = str(perk_row.get(abi_col) or "").strip().upper()
                        if not abi_val or abi_val in ("NONE", "G000000000") or abi_val in seen_abilities:
                            continue
                        seen_abilities.add(abi_val)
                    else:
                        non_empty = [str(v).strip() for k, v in perk_row.items() if k.upper() != "UNIT_ID" and v is not None and str(v).strip() != ""]
                        if not non_empty:
                            continue
                    perk_row["UNIT_ID"] = final_uid
                    t_gl.append(perk_row)
                t_gl.close()
                root_cfg.ensure_dbf_integrity(glabi_path)

        import parsers as parsers_mod
        parsers_mod.CAPITAL_MEDIA_CACHE["face_path"] = ""
        image_cache.clear()
        RES.portraits_map.clear()
        RES.events_raw.clear()
        RES.bat_raw.clear()
        RES.bat_slices.clear()
        RES.voices_raw.clear()
        if hasattr(RES.get_battle_media, "cache_clear"): RES.get_battle_media.cache_clear()
        RES.build_indexes()
        build_units_metadata()
        return True, f"Лидер столицы обновлён ({final_uid.upper()})! Бэкап: {snap['folder']}"
    finally:
        set_progress(False)


def apply_race_guardian_change(race_id, old_uid, new_uid, auto_clone=True, custom_name=""):
    """Заменяет Стража столицы (GUARDIAN) в GRace.dbf с проверкой классов атак (20, 21, 22) и безопасной настройкой Gunits.dbf."""
    if not race_id or not new_uid:
        return False, "Некорректные параметры замены стража столицы."

    gunits_rows = load_dbf_data(GUNITS_DBF)
    src_row = next((r for r in gunits_rows if clean_id(r.get("UNIT_ID")).upper() == new_uid), None)
    if not src_row:
        return False, f"Юнит {new_uid} не найден в Gunits.dbf."

    src_cat = int(src_row.get("UNIT_CAT") or 0)
    if src_cat == 2:
        return False, "Защита от вылета: лидера/героя нельзя назначить Стражем столицы!"
    if src_row.get("WATER_ONLY") in (True, "T", "t", 1):
        return False, "Водного юнита (WATER_ONLY) нельзя назначить Стражем столицы!"

    # Проверка классов атак (запрет классов 20, 21, 22 в основной, второй и ALT_ATTACK)
    gattacks_rows = load_dbf_data(GATTACKS_DBF)
    att_by_id = {clean_id(r.get("ATT_ID")).upper(): r for r in gattacks_rows if clean_id(r.get("ATT_ID"))}
    for col in ("ATTACK_ID", "ATTACK2_ID"):
        aid = clean_id(src_row.get(col)).upper()
        if not aid or aid == "G000000000":
            continue
        a_row = att_by_id.get(aid, {})
        c_num = int(a_row.get("CLASS") or 1)
        alt_id = clean_id(a_row.get("ALT_ATTACK")).upper()
        alt_cls = int(att_by_id.get(alt_id, {}).get("CLASS") or 1) if (alt_id and alt_id != "G000000000") else 1
        if c_num in (20, 21, 22) or alt_cls in (20, 21, 22):
            return False, f"Защита от вылета: у юнита {new_uid} обнаружена атака класса двойника/превращения (20, 21 или 22) — такого юнита нельзя ставить Стражем столицы!"

    if not auto_clone:
        has_tree_links = (
            clean_id(src_row.get("ENROLL_B")).upper() not in ("", "G000000000")
            or clean_id(src_row.get("UPGRADE_B")).upper() not in ("", "G000000000")
            or clean_id(src_row.get("PREV_ID")).upper() not in ("", "G000000000")
            or any(clean_id(r.get("PREV_ID")).upper() == new_uid for r in gunits_rows)
        )
        if has_tree_links:
            return False, f"Юнит {new_uid} привязан к ветке найма или эволюции столицы! Включите галочку «Создать нового клона»."

    root_cfg.init_paths(os.path.dirname(DBF_DIR))
    set_progress(True, "Замена Стража столицы (GRace + Gunits)...", clear_logs=True)
    snap = root_cfg.make_snapshot("Замена Стража столицы", f"{race_id} [GUARDIAN]: {old_uid} → {new_uid}")

    try:
        race_subrace_map = {
            "G000RR0000": 1,   # Люди
            "G000RR0003": 2,   # Нежить
            "G000RR0002": 3,   # Проклятые
            "G000RR0001": 4,   # Кланы
            "G000RR0005": 14,  # Эльфы
        }
        old_guard_row = next((r for r in gunits_rows if clean_id(r.get("UNIT_ID")).upper() == old_uid), {})
        fallback_subrace = race_subrace_map.get(race_id.upper(), 1)
        guard_subrace = int(old_guard_row.get("SUBRACE") if old_guard_row.get("SUBRACE") not in (None, 0) else fallback_subrace)
        guard_neg = int(old_guard_row.get("NEGOTIATE") if old_guard_row.get("NEGOTIATE") is not None else 70)

        donor_base = clean_id(src_row.get("BASE_UNIT")).lower()
        gfx_base = donor_base if (donor_base and donor_base != "g000000000") else new_uid.lower()

        final_uid = new_uid.lower()
        t_units = dbf.Table(GUNITS_DBF, codepage="cp866")
        t_units.open(mode=dbf.READ_WRITE)
        src_rec = next((r for r in t_units if not dbf.is_deleted(r) and str(r["UNIT_ID"]).strip().lower() == new_uid.lower()), None)

        if auto_clone:
            tglobal_rows = load_dbf_data(TGLOBAL_DBF)
            txt_map = {clean_id(r.get("TXT_ID")).lower(): str(r.get("TEXT", "")).strip() for r in tglobal_rows if clean_id(r.get("TXT_ID"))}
            existing_txt_ids = set(txt_map.keys())
            existing_unit_ids = {clean_id(r.get("UNIT_ID")).lower() for r in gunits_rows if clean_id(r.get("UNIT_ID"))}

            clone_title = custom_name if custom_name else txt_map.get(clean_id(src_row.get("NAME_TXT")).lower(), new_uid)
            clone_desc = txt_map.get(clean_id(src_row.get("DESC_TXT")).lower(), "")

            new_name_txt = _next_free_dbf_id(existing_txt_ids, "x000tg")
            new_desc_txt = _next_free_dbf_id(existing_txt_ids, "x000tg")
            final_uid = _next_free_dbf_id(existing_unit_ids, "g000uu")

            t_glob = dbf.Table(TGLOBAL_DBF, codepage="cp866")
            t_glob.open(mode=dbf.READ_WRITE)
            _upsert_dbf_row(t_glob, "TXT_ID", new_name_txt, {"TXT_ID": new_name_txt, "TEXT": clone_title, "VERIFIED": False, "CONTEXT": ""})
            _upsert_dbf_row(t_glob, "TXT_ID", new_desc_txt, {"TXT_ID": new_desc_txt, "TEXT": clone_desc, "VERIFIED": False, "CONTEXT": ""})
            t_glob.close()
            root_cfg.ensure_dbf_integrity(TGLOBAL_DBF)

            u_data = {f: src_rec[f] for f in t_units.field_names}
            u_data.update({
                "UNIT_ID": final_uid,
                "NAME_TXT": new_name_txt,
                "DESC_TXT": new_desc_txt,
                "RACE_ID": race_id.lower(),
                "SUBRACE": guard_subrace,
                "BRANCH": 5,
                "BASE_UNIT": gfx_base,
                "UNIT_CAT": 8,
                "NEGOTIATE": guard_neg,
                "PREV_ID": "g000000000",
                "UPGRADE_B": "g000000000",
                "ENROLL_B": "g000000000",
                "MOVE": 0,
                "SCOUT": None,
                "LEADERSHIP": None,
                "LEADER_CAT": None,
            })
            _upsert_dbf_row(t_units, "UNIT_ID", final_uid, u_data)
            t_units.close()
            root_cfg.ensure_dbf_integrity(GUNITS_DBF)

            for immu_name in ("Gimmu.dbf", "GimmuC.dbf"):
                immu_path = os.path.join(DBF_DIR, immu_name)
                if os.path.exists(immu_path):
                    t_im = dbf.Table(immu_path, codepage="cp866")
                    t_im.open(mode=dbf.READ_WRITE)
                    to_copy = [{f: r[f] for f in t_im.field_names} for r in t_im if not dbf.is_deleted(r) and str(r["UNIT_ID"]).strip().lower() == new_uid.lower()]
                    for item in to_copy:
                        item["UNIT_ID"] = final_uid
                        t_im.append(item)
                    t_im.close()
                    if to_copy:
                        root_cfg.ensure_dbf_integrity(immu_path)
        else:
            dbf.write(
                src_rec,
                RACE_ID=race_id.lower(),
                SUBRACE=guard_subrace,
                BRANCH=5,
                BASE_UNIT=gfx_base,
                UNIT_CAT=8,
                NEGOTIATE=guard_neg,
                PREV_ID="g000000000",
                UPGRADE_B="g000000000",
                ENROLL_B="g000000000",
                MOVE=0,
                SCOUT=None,
                LEADERSHIP=None,
                LEADER_CAT=None,
            )
            t_units.close()
            root_cfg.ensure_dbf_integrity(GUNITS_DBF)

        grace_path = os.path.join(DBF_DIR, "GRace.dbf")
        if not os.path.exists(grace_path):
            return False, "Файл GRace.dbf не найден."
        t_gr = dbf.Table(grace_path, codepage="cp866")
        t_gr.open(mode=dbf.READ_WRITE)
        updated_grace = False
        active_guardians = set()
        for rec in t_gr:
            if dbf.is_deleted(rec):
                continue
            if str(rec["RACE_ID"]).strip().upper() == race_id:
                dbf.write(rec, GUARDIAN=final_uid)
                updated_grace = True
                active_guardians.add(final_uid)
            else:
                g_other = str(rec["GUARDIAN"]).strip().lower()
                if g_other and g_other != "g000000000":
                    active_guardians.add(g_other)
        t_gr.close()
        root_cfg.ensure_dbf_integrity(grace_path)
        if not updated_grace:
            return False, f"Раса {race_id} не найдена в GRace.dbf."

        # Возвращаем снятому стражу (old_uid) UNIT_CAT=0 и BRANCH=0, чтобы он снова был виден в редакторе карт
        old_low = old_uid.lower()
        if old_low and old_low != "g000000000" and old_low != final_uid and old_low not in active_guardians:
            t_u_old = dbf.Table(GUNITS_DBF, codepage="cp866")
            t_u_old.open(mode=dbf.READ_WRITE)
            old_rec = next((r for r in t_u_old if not dbf.is_deleted(r) and str(r["UNIT_ID"]).strip().lower() == old_low), None)
            if old_rec and int(old_rec["UNIT_CAT"] or 0) == 8:
                dbf.write(old_rec, UNIT_CAT=0, BRANCH=0)
            t_u_old.close()
            root_cfg.ensure_dbf_integrity(GUNITS_DBF)

        build_units_metadata()
        build_capitals_html()
        return True, f"Страж столицы обновлён ({final_uid.upper()})! Бэкап: {snap['folder']}"
    finally:
        set_progress(False)


def apply_building_text_change(bid, new_title, new_desc):
    """Безопасно обновляет название и описание постройки в Tglobal.dbf."""
    if not bid or not new_title:
        return False, "Название здания не может быть пустым."

    gbuild_rows = load_dbf_data(GBUILD_DBF)
    bld_rec = next((r for r in gbuild_rows if clean_id(r.get("BUILD_ID")).upper() == bid), None)
    if not bld_rec:
        return False, f"Постройка {bid} не найдена в Gbuild.dbf."

    name_txt_id = clean_id(bld_rec.get("NAME_TXT")).lower()
    desc_txt_id = clean_id(bld_rec.get("DESC_TXT")).lower()

    root_cfg.init_paths(os.path.dirname(DBF_DIR))
    snap = root_cfg.make_snapshot("Редактирование здания столицы", f"{bid}: «{new_title}»")

    t_glob = dbf.Table(TGLOBAL_DBF, codepage="cp866")
    t_glob.open(mode=dbf.READ_WRITE)
    updated_name = False
    updated_desc = False
    for rec in t_glob:
        if dbf.is_deleted(rec):
            continue
        tid = str(rec["TXT_ID"]).strip().lower()
        if tid == name_txt_id:
            dbf.write(rec, TEXT=new_title)
            updated_name = True
        elif tid == desc_txt_id:
            dbf.write(rec, TEXT=new_desc)
            updated_desc = True
        if updated_name and updated_desc:
            break
    t_glob.close()
    root_cfg.ensure_dbf_integrity(TGLOBAL_DBF)

    build_units_metadata()
    build_capitals_html()
    return True, f"Текст постройки сохранён! Бэкап: {snap['folder']}"


def save_edited_unit(payload):
    """Сохраняет все изменения юнита: mode='overwrite' (оригинал) или mode='clone' (клон)."""
    global RES
    payload = plugin_loader.PLUGIN_CTX.apply_filters("on_before_unit_save", payload)
    mode = payload.get("mode", "clone")
    src_uid = str(payload.get("unit_id", "")).strip().lower()
    new_name = str(payload.get("name", "")).strip()
    new_desc = str(payload.get("desc", "")).strip()
    new_level = max(1, min(10, int(payload.get("level") or 1)))
    new_xp_next = max(0, min(99999, int(payload.get("xp_next") or 0)))
    new_hp = max(1, min(9999, int(payload.get("hp") or 1)))
    new_armor = max(0, min(90, int(payload.get("armor") or 0)))
    immu_map_in = payload.get("immu_map") or {}
    leader_in = payload.get("leader_stats") or {}
    attacks_in = payload.get("attacks") or []
    adv_dbf = payload.get("adv_dbf") or {}
    cap_ctx = payload.get("capital_context")

    if not src_uid or not new_name:
        return False, "Не указан ID или имя юнита.", ""

    gunits_rows = load_dbf_data(GUNITS_DBF)
    src_row = next((r for r in gunits_rows if clean_id(r.get("UNIT_ID")).lower() == src_uid), None)
    if not src_row:
        return False, f"Юнит {src_uid.upper()} не найден в базе.", ""

    root_cfg.init_paths(os.path.dirname(DBF_DIR))
    is_brand_new = bool(payload.get("is_new_unit"))
    if mode == "overwrite":
        action_label = "Правка характеристик юнита"
        action_desc = f"«{new_name}» ({src_uid.upper()})"
    elif is_brand_new:
        action_label = "Создание нового юнита"
        action_desc = f"«{new_name}» (база: {src_uid.upper()})"
    else:
        action_label = "Клонирование юнита"
        action_desc = f"«{new_name}» (клон от {src_uid.upper()})"
    tglobal_rows = load_dbf_data(TGLOBAL_DBF)
    txt_by_id = {clean_id(r.get("TXT_ID")).lower(): str(r.get("TEXT", "")).strip() for r in tglobal_rows if clean_id(r.get("TXT_ID"))}
    existing_txt_ids = set(txt_by_id.keys())
    existing_unit_ids = {clean_id(r.get("UNIT_ID")).lower() for r in gunits_rows if clean_id(r.get("UNIT_ID"))}
    gattacks_rows = load_dbf_data(GATTACKS_DBF)
    existing_att_ids = {clean_id(r.get("ATT_ID")).lower() for r in gattacks_rows if clean_id(r.get("ATT_ID"))}

    cur_cached_unit = next((u for u in UNITS_CACHE if u["id"].lower() == src_uid), None)
    diff_plan = None
    if mode == "overwrite":
        diff_plan = unit_diff_guard.build_overwrite_diff_plan(
            DBF_DIR,
            src_uid,
            src_row,
            payload,
            cur_cached_unit,
            txt_by_id,
            gattacks_rows,
            gunits_rows,
            resolve_donors_fn=_resolve_donor_assets,
        )
        if not diff_plan["has_any_change"]:
            return True, f"Изменений не обнаружено ({src_uid.upper()}) — файлы игры не перезаписывались.", src_uid.upper()
        if not diff_plan["changed_media"]:
            payload["assets"] = None

    only_dbf_changed = (mode == "overwrite" and not (diff_plan and diff_plan["changed_media"]))
    affected_files = diff_plan.get("affected_files") if (mode == "overwrite" and diff_plan) else None
    set_progress(True, f"Сохранение юнита «{new_name}»...", clear_logs=True)
    if diff_plan and diff_plan.get("reasons"):
        print("Обнаружены изменения: " + ", ".join(diff_plan["reasons"]))
    print(f"Создаём резервную копию ({action_label})...")
    snap = root_cfg.make_snapshot(action_label, action_desc, dbf_only=only_dbf_changed, only_files=affected_files)

    # 1. Тексты (Tglobal.dbf) — открываем на запись только если имя или описание реально изменились
    other_rows = [r for r in gunits_rows if clean_id(r.get("UNIT_ID")).lower() != src_uid]
    shared_name_tids = {clean_id(r.get("NAME_TXT")).lower() for r in other_rows}
    shared_desc_tids = {clean_id(r.get("DESC_TXT")).lower() for r in other_rows}

    if mode == "overwrite":
        n_tid = clean_id(src_row.get("NAME_TXT")).lower()
        d_tid = clean_id(src_row.get("DESC_TXT")).lower()
        name_changed = (txt_by_id.get(n_tid, "") != new_name)
        desc_changed = (txt_by_id.get(d_tid, "") != new_desc)
        if name_changed or desc_changed:
            t_glob = dbf.Table(TGLOBAL_DBF, codepage="cp866")
            t_glob.open(mode=dbf.READ_WRITE)
            if name_changed:
                if not n_tid or n_tid == "x000000000" or n_tid in shared_name_tids:
                    n_tid = _next_free_dbf_id(existing_txt_ids, "x000tg")
                    _upsert_dbf_row(t_glob, "TXT_ID", n_tid, {"TXT_ID": n_tid, "TEXT": new_name, "VERIFIED": False, "CONTEXT": ""})
                else:
                    for rec in t_glob:
                        if not dbf.is_deleted(rec) and str(rec["TXT_ID"]).strip().lower() == n_tid:
                            dbf.write(rec, TEXT=new_name)
                            break
            if desc_changed:
                if not d_tid or d_tid == "x000000000" or d_tid in shared_desc_tids:
                    d_tid = _next_free_dbf_id(existing_txt_ids, "x000tg")
                    _upsert_dbf_row(t_glob, "TXT_ID", d_tid, {"TXT_ID": d_tid, "TEXT": new_desc, "VERIFIED": False, "CONTEXT": ""})
                else:
                    for rec in t_glob:
                        if not dbf.is_deleted(rec) and str(rec["TXT_ID"]).strip().lower() == d_tid:
                            dbf.write(rec, TEXT=new_desc)
                            break
            t_glob.close()
            root_cfg.ensure_dbf_integrity(TGLOBAL_DBF)
    else:
        t_glob = dbf.Table(TGLOBAL_DBF, codepage="cp866")
        t_glob.open(mode=dbf.READ_WRITE)
        n_tid = _next_free_dbf_id(existing_txt_ids, "x000tg")
        d_tid = _next_free_dbf_id(existing_txt_ids, "x000tg")
        _upsert_dbf_row(t_glob, "TXT_ID", n_tid, {"TXT_ID": n_tid, "TEXT": new_name, "VERIFIED": False, "CONTEXT": ""})
        _upsert_dbf_row(t_glob, "TXT_ID", d_tid, {"TXT_ID": d_tid, "TEXT": new_desc, "VERIFIED": False, "CONTEXT": ""})
        t_glob.close()
        root_cfg.ensure_dbf_integrity(TGLOBAL_DBF)

    # 2. Атаки (Gattacks.dbf) — если атаку используют другие юниты, создаём персональную копию
    shared_attack_ids = set()
    for r in other_rows:
        for ac in ("ATTACK_ID", "ATTACK2_ID"):
            av = clean_id(r.get(ac)).lower()
            if av and av != "g000000000":
                shared_attack_ids.add(av)

    final_att_ids = ["g000000000", "g000000000"]
    for i_def, a_def in enumerate(attacks_in[:2]):
        if isinstance(a_def, dict):
            def_id = clean_id(a_def.get("id")).lower()
            if def_id and def_id != "g000000000":
                final_att_ids[i_def] = def_id
    need_write_attacks = (mode != "overwrite" or bool(diff_plan and diff_plan["need_gattacks"]))
    if need_write_attacks:
        final_att_ids = ["g000000000", "g000000000"]
        t_att = dbf.Table(GATTACKS_DBF, codepage="cp866")
        t_att.open(mode=dbf.READ_WRITE)
        att_recs = [r for r in t_att if not dbf.is_deleted(r)]
    else:
        t_att = None
        att_recs = []
    for idx, a_edit in enumerate(attacks_in[:2] if need_write_attacks else []):
        if not isinstance(a_edit, dict):
            continue
        orig_aid = str(a_edit.get("id") or "").strip().lower()
        if not orig_aid or orig_aid == "g000000000":
            continue
        src_a = next((r for r in att_recs if str(r["ATT_ID"]).strip().lower() == orig_aid), None)
        if not src_a:
            continue
        new_pwr = max(1, min(100, int(a_edit.get("power_num") or 80)))
        new_val = max(0, min(300, int(a_edit.get("val_num") or 0)))
        init_source_edit = attacks_in[0] if (idx == 1 and isinstance(attacks_in[0], dict)) else a_edit
        new_init = max(1, min(99, int(init_source_edit.get("initiative") or 50)))
        new_src = max(0, min(7, int(a_edit.get("source_id") if a_edit.get("source_id") is not None else (src_a["SOURCE"] or 0))))
        rch_source_edit = attacks_in[0] if (idx == 1 and isinstance(attacks_in[0], dict)) else a_edit
        raw_rch_val = rch_source_edit.get("reach_id") if rch_source_edit.get("reach_id") is not None else (src_a["REACH"] or 3)
        new_rch = custom_reaches.sanitize_reach_id(DBF_DIR, raw_rch_val, fallback=3)
        is_heal = (a_edit.get("val_label") == "Лечение")
        has_alt_edit = (idx == 0 and isinstance(a_edit.get("alt_attack_data"), dict))
        can_edit_in_place = (mode == "overwrite" and orig_aid not in shared_attack_ids and not has_alt_edit)

        if can_edit_in_place:
            ow_fields = {
                "POWER": new_pwr,
                "INITIATIVE": new_init,
                "SOURCE": new_src,
                "REACH": new_rch,
                "QTY_HEAL": new_val if is_heal else 0,
                "QTY_DAM": 0 if is_heal else new_val,
            }
            custom_atk_name = str(a_edit.get("name") or "").strip()
            if custom_atk_name:
                a_ntid = clean_id(src_a["NAME_TXT"]).lower()
                t_g2 = dbf.Table(TGLOBAL_DBF, codepage="cp866")
                t_g2.open(mode=dbf.READ_WRITE)
                if a_ntid and a_ntid != "x000000000":
                    for r_g in t_g2:
                        if not dbf.is_deleted(r_g) and str(r_g["TXT_ID"]).strip().lower() == a_ntid:
                            dbf.write(r_g, TEXT=custom_atk_name)
                            break
                else:
                    a_ntid = _next_free_dbf_id(existing_txt_ids, "x000tg")
                    _upsert_dbf_row(t_g2, "TXT_ID", a_ntid, {"TXT_ID": a_ntid, "TEXT": custom_atk_name, "VERIFIED": False, "CONTEXT": ""})
                    ow_fields["NAME_TXT"] = a_ntid
                t_g2.close()
                root_cfg.ensure_dbf_integrity(TGLOBAL_DBF)

            if "CLASS" in t_att.field_names and "atk_class" in a_edit:
                c_num = int(a_edit["atk_class"] or 1)
                ow_fields["CLASS"] = c_num
                if c_num in (6, 8, 14, 16, 17, 19, 20, 21, 24):
                    ow_fields["POWER"] = 100
                if c_num in (17, 21, 22) and int(ow_fields.get("REACH") or 3) not in (1, 2):
                    ow_fields["REACH"] = 2
                if c_num in (6, 14):
                    ow_fields["QTY_HEAL"] = new_val
                    ow_fields["QTY_DAM"] = 0
                elif c_num in (1, 2, 12, 13, 15, 23, 25):
                    ow_fields["QTY_DAM"] = new_val
                    ow_fields["QTY_HEAL"] = 0
                else:
                    ow_fields["QTY_DAM"] = 0
                    ow_fields["QTY_HEAL"] = 0

            if "LEVEL" in t_att.field_names:
                cur_c_ow = int(ow_fields.get("CLASS") if "CLASS" in ow_fields else (src_a["CLASS"] or 1))
                if cur_c_ow == 11:
                    ow_fields["LEVEL"] = 1
                elif "atk_level" in a_edit:
                    max_lv = 2 if cur_c_ow == 10 else 4
                    ow_fields["LEVEL"] = max(1, min(max_lv, int(a_edit["atk_level"] or 1)))

            if "INFINITE" in t_att.field_names and "infinite" in a_edit:
                ow_fields["INFINITE"] = bool(a_edit.get("infinite"))

            if "CRIT_HIT" in t_att.field_names and "crit_hit" in a_edit:
                ow_fields["CRIT_HIT"] = bool(a_edit.get("crit_hit"))

            cur_c_ow = int(ow_fields.get("CLASS") if "CLASS" in ow_fields else (src_a["CLASS"] or 1))
            if cur_c_ow != 24:
                for w_col in ("WARD1", "WARD2", "WARD3", "WARD4"):
                    if w_col in t_att.field_names:
                        ow_fields[w_col] = ""
                if "QTY_WARDS" in t_att.field_names:
                    ow_fields["QTY_WARDS"] = 0
            elif any(k in a_edit for k in ("ward1", "ward2", "ward3", "ward4")):
                legacy_ward_map_ow = {
                    "FIRE": "g000um0016", "WATER": "g000um0005", "AIR": "g000um0001",
                    "EARTH": "g000um0010", "DEATH": "g000um0018", "MIND": "g000um0011",
                }
                packed_w = []
                for wk in ("ward1", "ward2", "ward3", "ward4"):
                    rw = str(a_edit.get(wk) or "").strip()
                    if rw and rw.upper() != "G000000000":
                        packed_w.append(legacy_ward_map_ow.get(rw.upper(), rw.lower()))
                for wi, wc in enumerate(("WARD1", "WARD2", "WARD3", "WARD4")):
                    if wc in t_att.field_names:
                        ow_fields[wc] = packed_w[wi] if wi < len(packed_w) else ""
                if "QTY_WARDS" in t_att.field_names:
                    ow_fields["QTY_WARDS"] = len(packed_w)

            if "ALT_ATTACK" in t_att.field_names and idx == 0 and "alt_attack" in a_edit:
                alt_v_ow = str(a_edit.get("alt_attack") or "").strip().lower()
                ow_fields["ALT_ATTACK"] = alt_v_ow if (alt_v_ow and alt_v_ow != "g000000000") else "g000000000"

            dbf.write(src_a, **ow_fields)
            att_cols_up = {f.upper() for f in t_att.field_names}
            custom_attack_params.apply_ext_attack_fields_to_record(src_a, a_edit, att_cols_up)
            final_att_ids[idx] = orig_aid

            if cur_c_ow in (17, 21, 22) and "transf_units" in a_edit:
                t_is_small = bool(adv_dbf["SIZE_SMALL"]) if (adv_dbf and "SIZE_SMALL" in adv_dbf and adv_dbf["SIZE_SMALL"] is not None) else bool(src_row.get("SIZE_SMALL") in (True, "T", 1))
                nl_size_map = {
                    clean_id(r.get("UNIT_ID")).lower(): bool(r.get("SIZE_SMALL") in (True, "T", 1))
                    for r in gunits_rows
                    if int(r.get("UNIT_CAT") or 0) != 2
                }
                raw_t_ow = [
                    str(u).strip().lower()
                    for u in (a_edit.get("transf_units") or [])
                    if str(u).strip().lower() in nl_size_map
                    and str(u).strip().upper() != "G000000000"
                    and (cur_c_ow != 21 or nl_size_map[str(u).strip().lower()] == t_is_small)
                ]
                raw_t_ow = list(dict.fromkeys(raw_t_ow))
                if cur_c_ow == 21 and len(raw_t_ow) > 1:
                    raw_t_ow = raw_t_ow[:1]
                elif cur_c_ow == 22 and len(raw_t_ow) > 2:
                    raw_t_ow = raw_t_ow[:2]
                gtransf_path = os.path.join(DBF_DIR, "Gtransf.dbf")
                if os.path.exists(gtransf_path):
                    t_tr = dbf.Table(gtransf_path, codepage="cp866")
                    t_tr.open(mode=dbf.READ_WRITE)
                    had_del = False
                    for rec in t_tr:
                        if str(rec["ATTACK_ID"]).strip().lower() == orig_aid:
                            dbf.delete(rec)
                            had_del = True
                    if had_del:
                        t_tr.pack()
                    for tu in raw_t_ow:
                        t_tr.append({"ATTACK_ID": orig_aid, "TRANSF_ID": tu})
                    t_tr.close()
                    root_cfg.ensure_dbf_integrity(gtransf_path)
        else:
            new_aid = _next_free_dbf_id(existing_att_ids, "g000aa")
            att_data = {f: src_a[f] for f in t_att.field_names}
            att_data["ATT_ID"] = new_aid
            att_data["POWER"] = new_pwr
            att_data["INITIATIVE"] = new_init
            att_data["SOURCE"] = new_src
            att_data["REACH"] = new_rch
            att_data["QTY_HEAL"] = new_val if is_heal else 0
            att_data["QTY_DAM"] = 0 if is_heal else new_val

            custom_atk_name = str(a_edit.get("name") or "").strip()
            if custom_atk_name:
                atk_txt_id = _next_free_dbf_id(existing_txt_ids, "x000tg")
                t_g2 = dbf.Table(TGLOBAL_DBF, codepage="cp866")
                t_g2.open(mode=dbf.READ_WRITE)
                _upsert_dbf_row(t_g2, "TXT_ID", atk_txt_id, {"TXT_ID": atk_txt_id, "TEXT": custom_atk_name, "VERIFIED": False, "CONTEXT": ""})
                t_g2.close()
                root_cfg.ensure_dbf_integrity(TGLOBAL_DBF)
                att_data["NAME_TXT"] = atk_txt_id

            if "CLASS" in att_data and "atk_class" in a_edit:
                c_num = int(a_edit["atk_class"] or 1)
                att_data["CLASS"] = c_num
                if c_num in (6, 8, 14, 16, 17, 19, 20, 21, 24):
                    att_data["POWER"] = 100
                if c_num in (17, 21, 22) and int(att_data.get("REACH") or 3) not in (1, 2):
                    att_data["REACH"] = 2
                if c_num in (6, 14):
                    att_data["QTY_HEAL"] = new_val
                    att_data["QTY_DAM"] = 0
                elif c_num in (1, 2, 12, 13, 15, 23, 25):
                    att_data["QTY_DAM"] = new_val
                    att_data["QTY_HEAL"] = 0
                else:
                    att_data["QTY_DAM"] = 0
                    att_data["QTY_HEAL"] = 0
            if "LEVEL" in att_data:
                if int(att_data.get("CLASS") or 1) == 11:
                    att_data["LEVEL"] = 1
                elif "atk_level" in a_edit:
                    max_lv = 2 if int(att_data.get("CLASS") or 1) == 10 else 4
                    att_data["LEVEL"] = max(1, min(max_lv, int(a_edit["atk_level"] or 1)))
            if "INFINITE" in att_data:
                att_data["INFINITE"] = bool(a_edit.get("infinite")) if "infinite" in a_edit else bool(src_a["INFINITE"] in (True, "T", 1))
            if "CRIT_HIT" in att_data:
                att_data["CRIT_HIT"] = bool(a_edit.get("crit_hit")) if "crit_hit" in a_edit else bool(src_a["CRIT_HIT"] in (True, "T", 1))

            if "ALT_ATTACK" in att_data:
                if idx == 1:
                    att_data["ALT_ATTACK"] = "g000000000"
                else:
                    alt_v = str(a_edit.get("alt_attack") or "").strip().lower()
                    alt_obj = a_edit.get("alt_attack_data")
                    custom_alt_name = str((alt_obj.get("name") if isinstance(alt_obj, dict) else "") or a_edit.get("alt_attack_name") or "").strip()
                    if alt_v and alt_v != "g000000000":
                        src_alt_rec = next((r for r in att_recs if str(r["ATT_ID"]).strip().lower() == alt_v), None)
                        if src_alt_rec and (isinstance(alt_obj, dict) or custom_alt_name):
                            new_alt_aid = _next_free_dbf_id(existing_att_ids, "g000aa")
                            alt_data = {f: src_alt_rec[f] for f in t_att.field_names}
                            alt_data["ATT_ID"] = new_alt_aid
                            alt_data["ALT_ATTACK"] = "g000000000"
                            if isinstance(alt_obj, dict):
                                alt_pwr = max(1, min(100, int(alt_obj.get("power_num") if alt_obj.get("power_num") is not None else 80)))
                                alt_val = max(0, min(300, int(alt_obj.get("val_num") if alt_obj.get("val_num") is not None else 0)))
                                alt_init = new_init
                                alt_src = max(0, min(7, int(alt_obj.get("source_id") if alt_obj.get("source_id") is not None else (src_alt_rec["SOURCE"] or 0))))
                                raw_alt_rch = alt_obj.get("reach_id") if alt_obj.get("reach_id") is not None else (src_alt_rec["REACH"] or 3)
                                alt_rch = custom_reaches.sanitize_reach_id(DBF_DIR, raw_alt_rch, fallback=3)
                                alt_cls = int(alt_obj.get("atk_class") or src_alt_rec["CLASS"] or 1)
                                if alt_cls in (17, 21, 22) and alt_rch not in (1, 2):
                                    alt_rch = 2
                                alt_data["POWER"] = 100 if alt_cls in (6, 8, 14, 16, 17, 19, 20, 21, 24) else alt_pwr
                                alt_data["INITIATIVE"] = alt_init
                                alt_data["SOURCE"] = alt_src
                                alt_data["REACH"] = alt_rch
                                alt_data["CLASS"] = alt_cls
                                if "LEVEL" in alt_data:
                                    if alt_cls == 11:
                                        alt_data["LEVEL"] = 1
                                    elif "atk_level" in alt_obj:
                                        max_alt_lv = 2 if alt_cls == 10 else 4
                                        alt_data["LEVEL"] = max(1, min(max_alt_lv, int(alt_obj["atk_level"] or 1)))
                                if alt_cls in (6, 14):
                                    alt_data["QTY_HEAL"] = alt_val
                                    alt_data["QTY_DAM"] = 0
                                elif alt_cls in (1, 2, 12, 13, 15, 23, 25):
                                    alt_data["QTY_DAM"] = alt_val
                                    alt_data["QTY_HEAL"] = 0
                                else:
                                    alt_data["QTY_DAM"] = 0
                                    alt_data["QTY_HEAL"] = 0
                                alt_data["INFINITE"] = bool(alt_obj.get("infinite"))
                                if alt_cls != 24:
                                    for wc in ("WARD1", "WARD2", "WARD3", "WARD4"):
                                        if wc in alt_data:
                                            alt_data[wc] = ""
                                    if "QTY_WARDS" in alt_data:
                                        alt_data["QTY_WARDS"] = 0
                                elif any(k in alt_obj for k in ("ward1", "ward2", "ward3", "ward4")):
                                    p_wards = []
                                    for wk in ("ward1", "ward2", "ward3", "ward4"):
                                        rw = str(alt_obj.get(wk) or "").strip()
                                        if rw and rw.upper() != "G000000000":
                                            p_wards.append(rw.lower())
                                    for wi, wc in enumerate(("WARD1", "WARD2", "WARD3", "WARD4")):
                                        if wc in alt_data:
                                            alt_data[wc] = p_wards[wi] if wi < len(p_wards) else ""
                                    if "QTY_WARDS" in alt_data:
                                        alt_data["QTY_WARDS"] = len(p_wards)
                            else:
                                alt_data["INFINITE"] = bool(src_alt_rec["INFINITE"] in (True, "T", 1))
                            if isinstance(alt_obj, dict) and "crit_hit" in alt_obj:
                                alt_data["CRIT_HIT"] = bool(alt_obj.get("crit_hit"))
                            else:
                                alt_data["CRIT_HIT"] = bool(src_alt_rec["CRIT_HIT"] in (True, "T", 1))

                            if custom_alt_name:
                                alt_txt_id = _next_free_dbf_id(existing_txt_ids, "x000tg")
                                t_g_alt = dbf.Table(TGLOBAL_DBF, codepage="cp866")
                                t_g_alt.open(mode=dbf.READ_WRITE)
                                _upsert_dbf_row(t_g_alt, "TXT_ID", alt_txt_id, {"TXT_ID": alt_txt_id, "TEXT": custom_alt_name, "VERIFIED": False, "CONTEXT": ""})
                                t_g_alt.close()
                                root_cfg.ensure_dbf_integrity(TGLOBAL_DBF)
                                alt_data["NAME_TXT"] = alt_txt_id

                            _upsert_dbf_row(t_att, "ATT_ID", new_alt_aid, alt_data)
                            if isinstance(alt_obj, dict):
                                att_cols_up = {f.upper() for f in t_att.field_names}
                                for rec_a in t_att:
                                    if str(rec_a["ATT_ID"]).strip().lower() == new_alt_aid:
                                        custom_attack_params.apply_ext_attack_fields_to_record(rec_a, alt_obj, att_cols_up)
                                        break
                            alt_v = new_alt_aid

                            # Если у альтернативной атаки класс 17, 21 или 22 — сохраняем её список юнитов в Gtransf.dbf
                            if isinstance(alt_obj, dict) and int(alt_data.get("CLASS") or 1) in (17, 21, 22) and "transf_units" in alt_obj:
                                non_ldr_ids = {
                                    clean_id(r.get("UNIT_ID")).lower()
                                    for r in gunits_rows
                                    if int(r.get("UNIT_CAT") or 0) != 2
                                }
                                raw_alt_t = [
                                    str(u).strip().lower()
                                    for u in (alt_obj.get("transf_units") or [])
                                    if str(u).strip().lower() in non_ldr_ids and str(u).strip().upper() != "G000000000"
                                ]
                                alt_cls_num = int(alt_data.get("CLASS") or 1)
                                if alt_cls_num == 21:
                                    target_is_small_alt = bool(adv_dbf["SIZE_SMALL"]) if (adv_dbf and "SIZE_SMALL" in adv_dbf and adv_dbf["SIZE_SMALL"] is not None) else bool(src_row.get("SIZE_SMALL") in (True, "T", 1))
                                    size_lookup_alt = {
                                        clean_id(r.get("UNIT_ID")).lower(): bool(r.get("SIZE_SMALL") in (True, "T", 1))
                                        for r in gunits_rows
                                    }
                                    raw_alt_t = [u for u in raw_alt_t if size_lookup_alt.get(u) == target_is_small_alt][:1]
                                elif alt_cls_num == 22 and len(raw_alt_t) > 2:
                                    raw_alt_t = raw_alt_t[:2]
                                gtransf_path = os.path.join(DBF_DIR, "Gtransf.dbf")
                                if os.path.exists(gtransf_path):
                                    t_tr_alt = dbf.Table(gtransf_path, codepage="cp866")
                                    t_tr_alt.open(mode=dbf.READ_WRITE)
                                    for tu in raw_alt_t:
                                        t_tr_alt.append({"ATTACK_ID": new_alt_aid, "TRANSF_ID": tu})
                                    t_tr_alt.close()
                                    root_cfg.ensure_dbf_integrity(gtransf_path)
                        att_data["ALT_ATTACK"] = alt_v
                    else:
                        att_data["ALT_ATTACK"] = "g000000000"
            legacy_ward_map = {
                "FIRE": "g000um0016",
                "WATER": "g000um0005",
                "AIR": "g000um0001",
                "EARTH": "g000um0010",
                "DEATH": "g000um0018",
                "MIND": "g000um0011",
            }
            if int(att_data.get("CLASS") or 1) != 24:
                for w_col in ("WARD1", "WARD2", "WARD3", "WARD4"):
                    if w_col in att_data:
                        att_data[w_col] = ""
                if "QTY_WARDS" in att_data:
                    att_data["QTY_WARDS"] = 0
            elif any(k in a_edit for k in ("ward1", "ward2", "ward3", "ward4")):
                packed_wards = []
                for w_key in ("ward1", "ward2", "ward3", "ward4"):
                    raw_w = str(a_edit.get(w_key) or "").strip()
                    if not raw_w or raw_w.upper() == "G000000000":
                        continue
                    mapped_w = legacy_ward_map.get(raw_w.upper(), raw_w.lower())
                    packed_wards.append(mapped_w)
                for w_idx, w_col in enumerate(("WARD1", "WARD2", "WARD3", "WARD4")):
                    if w_col in att_data:
                        att_data[w_col] = packed_wards[w_idx] if w_idx < len(packed_wards) else ""
                if "QTY_WARDS" in att_data:
                    att_data["QTY_WARDS"] = len(packed_wards)

            _upsert_dbf_row(t_att, "ATT_ID", new_aid, att_data)
            att_cols_up = {f.upper() for f in t_att.field_names}
            for rec_a in t_att:
                if str(rec_a["ATT_ID"]).strip().lower() == new_aid:
                    custom_attack_params.apply_ext_attack_fields_to_record(rec_a, a_edit, att_cols_up)
                    break
            final_att_ids[idx] = new_aid

            # Если класс атаки 17 (Призыв), 21 (Превратить себя) или 22 (Превратить другого) — пишем в Gtransf.dbf
            cur_cls = int(att_data.get("CLASS") or 1)
            if cur_cls in (17, 21, 22) and "transf_units" not in a_edit:
                gtransf_path = os.path.join(DBF_DIR, "Gtransf.dbf")
                if os.path.exists(gtransf_path):
                    t_tr = dbf.Table(gtransf_path, codepage="cp866")
                    t_tr.open(mode=dbf.READ_WRITE)
                    all_tr_recs = list(t_tr)
                    inherited_t = list(dict.fromkeys([
                        str(rec["TRANSF_ID"]).strip().lower()
                        for rec in all_tr_recs
                        if not dbf.is_deleted(rec)
                        and str(rec["ATTACK_ID"]).strip().lower() == orig_aid
                        and str(rec["TRANSF_ID"]).strip().lower() not in ("", "g000000000")
                    ]))
                    if cur_cls == 21:
                        inherited_t = inherited_t[:1]
                    elif cur_cls == 22:
                        inherited_t = inherited_t[:2]
                    for tu in inherited_t:
                        t_tr.append({"ATTACK_ID": new_aid, "TRANSF_ID": tu})
                    t_tr.close()
                    root_cfg.ensure_dbf_integrity(gtransf_path)
            elif cur_cls in (17, 21, 22) and "transf_units" in a_edit:
                target_is_small = bool(adv_dbf["SIZE_SMALL"]) if (adv_dbf and "SIZE_SMALL" in adv_dbf and adv_dbf["SIZE_SMALL"] is not None) else bool(src_row.get("SIZE_SMALL") in (True, "T", 1))
                non_leader_size_map = {
                    clean_id(r.get("UNIT_ID")).lower(): bool(r.get("SIZE_SMALL") in (True, "T", 1))
                    for r in gunits_rows
                    if int(r.get("UNIT_CAT") or 0) != 2
                }
                raw_t_list = [
                    str(u).strip().lower()
                    for u in (a_edit.get("transf_units") or [])
                    if str(u).strip().lower() in non_leader_size_map
                    and str(u).strip().upper() != "G000000000"
                    and (cur_cls != 21 or non_leader_size_map[str(u).strip().lower()] == target_is_small)
                ]
                raw_t_list = list(dict.fromkeys(raw_t_list))
                if cur_cls == 21 and len(raw_t_list) > 1:
                    raw_t_list = raw_t_list[:1]
                elif cur_cls == 22 and len(raw_t_list) > 2:
                    raw_t_list = raw_t_list[:2]
                gtransf_path = os.path.join(DBF_DIR, "Gtransf.dbf")
                if os.path.exists(gtransf_path):
                    t_tr = dbf.Table(gtransf_path, codepage="cp866")
                    t_tr.open(mode=dbf.READ_WRITE)
                    had_tr_del = False
                    for rec in t_tr:
                        if str(rec["ATTACK_ID"]).strip().lower() == new_aid:
                            dbf.delete(rec)
                            had_tr_del = True
                    if had_tr_del:
                        t_tr.pack()
                    for tu in raw_t_list:
                        t_tr.append({"ATTACK_ID": new_aid, "TRANSF_ID": tu})
                    t_tr.close()
                    root_cfg.ensure_dbf_integrity(gtransf_path)
    if t_att is not None:
        t_att.close()
        root_cfg.ensure_dbf_integrity(GATTACKS_DBF)

    # 3. Запись юнита (Gunits.dbf) — открываем таблицу на запись только если Gunits.dbf реально меняется
    need_write_gunits = (mode != "overwrite" or need_write_attacks or not diff_plan or bool(diff_plan.get("need_gunits")))
    if need_write_gunits:
        t_units = dbf.Table(GUNITS_DBF, codepage="cp866")
        t_units.open(mode=dbf.READ_WRITE)
        src_u_rec = next((r for r in t_units if not dbf.is_deleted(r) and str(r["UNIT_ID"]).strip().lower() == src_uid), None)
    else:
        t_units = None
        src_u_rec = src_row
    target_ucat = int(adv_dbf["UNIT_CAT"]) if (adv_dbf and "UNIT_CAT" in adv_dbf and adv_dbf["UNIT_CAT"] is not None) else int(src_u_rec["UNIT_CAT"] or 0)
    is_leader = (target_ucat == 2)
    has_map_stats = (target_ucat in (1, 2, 4, 5))

    if target_ucat == 8:
        att_by_id = {clean_id(r.get("ATT_ID")).lower(): r for r in gattacks_rows if clean_id(r.get("ATT_ID"))}
        for a_chk in attacks_in[:2]:
            if not isinstance(a_chk, dict):
                continue
            aid_chk = str(a_chk.get("id") or "").strip().lower()
            if not aid_chk or aid_chk == "g000000000":
                continue
            db_a = att_by_id.get(aid_chk, {})
            real_cls = int(a_chk["atk_class"]) if ("atk_class" in a_chk and a_chk["atk_class"] is not None) else int(db_a.get("CLASS") or 1)
            alt_aid_chk = str(a_chk.get("alt_attack") or db_a.get("ALT_ATTACK") or "").strip().lower()
            alt_db_a = att_by_id.get(alt_aid_chk, {}) if (alt_aid_chk and alt_aid_chk != "g000000000") else {}
            alt_obj_chk = a_chk.get("alt_attack_data") if isinstance(a_chk.get("alt_attack_data"), dict) else {}
            alt_cls = int(alt_obj_chk["atk_class"]) if ("atk_class" in alt_obj_chk and alt_obj_chk["atk_class"] is not None) else int(alt_db_a.get("CLASS") or 1)
            if real_cls in (20, 21, 22) or alt_cls in (20, 21, 22):
                if t_units is not None:
                    t_units.close()
                set_progress(False)
                return False, "Стражу столицы нельзя назначать атаки двойника и превращения (классы 20, 21 и 22) — это вызывает вылет при осаде столицы.", ""

    leader_updates = {}
    if has_map_stats and leader_in:
        if "leadership" in leader_in:
            leader_updates["LEADERSHIP"] = max(1, min(6, int(leader_in["leadership"] if leader_in["leadership"] is not None else 1)))
        if "move" in leader_in:
            leader_updates["MOVE"] = max(1, min(99, int(leader_in["move"] if leader_in["move"] is not None else 20)))
        if "scout" in leader_in:
            leader_updates["SCOUT"] = max(0, min(99, int(leader_in["scout"] if leader_in["scout"] is not None else 4)))

    if mode == "overwrite":
        orig_cat = int(src_u_rec["UNIT_CAT"] or 0)
        orig_small = bool(src_u_rec["SIZE_SMALL"] in (True, "T", 1))
        new_small = bool(adv_dbf["SIZE_SMALL"]) if (adv_dbf and "SIZE_SMALL" in adv_dbf and adv_dbf["SIZE_SMALL"] is not None) else orig_small

        has_tree_links = (
            clean_id(src_u_rec["ENROLL_B"]).lower() not in ("", "g000000000")
            or clean_id(src_u_rec["UPGRADE_B"]).lower() not in ("", "g000000000")
            or clean_id(src_u_rec["PREV_ID"]).lower() not in ("", "g000000000")
            or any(clean_id(r.get("PREV_ID")).lower() == src_uid for r in other_rows)
        )
        in_grace_leaders = False
        grace_rows_chk = load_dbf_data(os.path.join(DBF_DIR, "GRace.dbf"))
        for gr in grace_rows_chk:
            if any(clean_id(gr.get(lf)).lower() == src_uid for lf in ("LEADER_1", "LEADER_2", "LEADER_3", "LEADER_4")):
                in_grace_leaders = True
                break

        if target_ucat != orig_cat and (has_tree_links or in_grace_leaders):
            if t_units is not None:
                t_units.close()
            set_progress(False)
            return False, "Нельзя менять категорию (Солдат ↔ Лидер) у юнита, привязанного к столице или найму героев!\n\nИспользуйте режим «Записать как нового клона».", ""

        if new_small != orig_small and has_tree_links:
            if t_units is not None:
                t_units.close()
            set_progress(False)
            return False, "Нельзя менять размер юнита (1 ↔ 2 клетки) у бойца из ветки эволюции столицы!\n\nИспользуйте режим «Записать как нового клона».", ""

        if target_ucat == 8 and any(int(a.get("atk_class") or 1) in (20, 21, 22) for a in attacks_in if isinstance(a, dict)):
            if t_units is not None:
                t_units.close()
            set_progress(False)
            return False, "Стражу столицы нельзя назначать атаки двойника и превращения (классы 20, 21 и 22) — это вызовет вылет игры.", ""

        final_uid = src_uid
        gunits_cols = set(t_units.field_names) if t_units is not None else set(src_u_rec.keys())
        extra_ow_fields = {}
        if adv_dbf and t_units is not None:
            if adv_dbf.get("RACE_ID"):
                extra_ow_fields["RACE_ID"] = str(adv_dbf["RACE_ID"]).strip().lower()
            for int_col in ("UNIT_CAT", "BRANCH", "SUBRACE", "DEATH_ANIM", "REGEN", "XP_KILLED"):
                if int_col in adv_dbf and adv_dbf[int_col] is not None and int_col in gunits_cols:
                    extra_ow_fields[int_col] = int(adv_dbf[int_col])
            if "DYN_UPG_LV" in adv_dbf and adv_dbf["DYN_UPG_LV"] is not None and "DYN_UPG_LV" in gunits_cols:
                dyn_lv_val = int(adv_dbf["DYN_UPG_LV"])
                if dyn_lv_val > 0:
                    extra_ow_fields["DYN_UPG_LV"] = max(2, min(98, dyn_lv_val))
            for bool_col in ("SIZE_SMALL", "ATCK_TWICE", "WATER_ONLY"):
                if bool_col in adv_dbf and adv_dbf[bool_col] is not None and bool_col in gunits_cols:
                    extra_ow_fields[bool_col] = bool(adv_dbf[bool_col])
            for cost_col, gold_key in [("ENROLL_C", "ENROLL_GOLD"), ("REVIVE_C", "REVIVE_GOLD"), ("HEAL_C", "HEAL_GOLD"), ("TRAINING_C", "TRAIN_GOLD")]:
                if gold_key in adv_dbf and cost_col in gunits_cols:
                    g_num = int(adv_dbf[gold_key] or 0)
                    extra_ow_fields[cost_col] = f"g{max(0, min(9999, g_num)):04d}:r0000:y0000:e0000:w0000"
            if not adv_dbf.get("cda_manual"):
                for field_name in ("DYN_UPG1", "DYN_UPG2"):
                    if field_name in adv_dbf and field_name in gunits_cols:
                        preset_id = str(adv_dbf.get(field_name) or "").strip().lower()
                        extra_ow_fields[field_name] = preset_id if preset_id else "g000000000"
            else:
                gdyn_path = os.path.join(DBF_DIR, "GDynUpgr.DBF")
                gdyn_all = load_dbf_data(gdyn_path)
                existing_dyn_ids = {clean_id(r.get("UPGRADE_ID")).lower() for r in gdyn_all if clean_id(r.get("UPGRADE_ID"))}
                t_dyn = dbf.Table(gdyn_path, codepage="cp866")
                t_dyn.open(mode=dbf.READ_WRITE)
                dyn_recs = list(t_dyn)
                for field_name, cda_dict in [("DYN_UPG1", adv_dbf.get("CDA1") or {}), ("DYN_UPG2", adv_dbf.get("CDA2") or {})]:
                    if dyn_recs and field_name in gunits_cols:
                        new_du_id = _next_free_dbf_id(existing_dyn_ids, "g000du")
                        du_data = {f: dyn_recs[0][f] for f in t_dyn.field_names}
                        du_data["UPGRADE_ID"] = new_du_id
                        for col_k, val_v in cda_dict.items():
                            if col_k not in du_data:
                                continue
                            num_v = int(val_v or 0)
                            if col_k in ("REVIVE_C", "HEAL_C", "TRAINING_C"):
                                du_data[col_k] = f"g{max(0, min(9999, num_v)):04d}:r0000:y0000:e0000:w0000"
                            else:
                                du_data[col_k] = num_v
                        _upsert_dbf_row(t_dyn, "UPGRADE_ID", new_du_id, du_data)
                        extra_ow_fields[field_name] = new_du_id
                t_dyn.close()
                root_cfg.ensure_dbf_integrity(gdyn_path)
            u_cat_ow = int(extra_ow_fields.get("UNIT_CAT", src_u_rec["UNIT_CAT"] or 0))
            if "LEADER_CAT" in adv_dbf:
                lcat_raw = str(adv_dbf.get("LEADER_CAT", "None")).strip()
                extra_ow_fields["LEADER_CAT"] = None if lcat_raw in ("", "None", "0") else int(lcat_raw)
            if u_cat_ow in (1, 2, 4, 5):
                if adv_dbf.get("CAN_FLY"):
                    extra_ow_fields["WATER_ONLY"] = False
                extra_ow_fields["MOVE"] = max(1, int(leader_updates.get("MOVE") if "MOVE" in leader_updates else (adv_dbf.get("MOVE") or src_u_rec["MOVE"] or 20)))
                extra_ow_fields["SCOUT"] = max(0, int(leader_updates.get("SCOUT") if "SCOUT" in leader_updates else (adv_dbf.get("SCOUT") if adv_dbf.get("SCOUT") is not None else (src_u_rec["SCOUT"] if src_u_rec["SCOUT"] is not None else 4))))
                extra_ow_fields["LEADERSHIP"] = max(1, int(leader_updates.get("LEADERSHIP") if "LEADERSHIP" in leader_updates else (adv_dbf.get("LEADERSHIP") or src_u_rec["LEADERSHIP"] or 1)))
            elif u_cat_ow != orig_cat:
                extra_ow_fields.update({"MOVE": 0, "SCOUT": None, "LEADERSHIP": None, "LEADER_CAT": None})

        if need_write_gunits:
            upd = {
                "NAME_TXT": n_tid,
                "DESC_TXT": d_tid,
                "LEVEL": new_level,
                "XP_NEXT": new_xp_next if new_xp_next > 0 else src_u_rec["XP_NEXT"],
                "HIT_POINT": new_hp,
                "ARMOR": new_armor,
                "ATTACK_ID": final_att_ids[0],
                "ATTACK2_ID": final_att_ids[1],
                **leader_updates,
                **extra_ow_fields,
            }
            dbf.write(src_u_rec, **upd)
    else:
        final_uid = _next_free_dbf_id(existing_unit_ids, "g000uu")
        unit_data = {f: src_u_rec[f] for f in t_units.field_names}
        gfx_base = "g000000000"
        extra_unit_fields = {}
        if adv_dbf:
            if adv_dbf.get("RACE_ID"):
                extra_unit_fields["RACE_ID"] = str(adv_dbf["RACE_ID"]).strip().lower()
            for int_col in ("UNIT_CAT", "BRANCH", "SUBRACE", "DEATH_ANIM", "REGEN", "XP_KILLED"):
                if int_col in adv_dbf and adv_dbf[int_col] is not None and int_col in unit_data:
                    extra_unit_fields[int_col] = int(adv_dbf[int_col])
            if "DYN_UPG_LV" in adv_dbf and adv_dbf["DYN_UPG_LV"] is not None and "DYN_UPG_LV" in unit_data:
                dyn_lv_val = int(adv_dbf["DYN_UPG_LV"])
                if dyn_lv_val > 0:
                    extra_unit_fields["DYN_UPG_LV"] = max(2, min(98, dyn_lv_val))
            for bool_col in ("SIZE_SMALL", "ATCK_TWICE", "WATER_ONLY"):
                if bool_col in adv_dbf and adv_dbf[bool_col] is not None and bool_col in unit_data:
                    extra_unit_fields[bool_col] = bool(adv_dbf[bool_col])
            for cost_col, gold_key in [("ENROLL_C", "ENROLL_GOLD"), ("REVIVE_C", "REVIVE_GOLD"), ("HEAL_C", "HEAL_GOLD"), ("TRAINING_C", "TRAIN_GOLD")]:
                if gold_key in adv_dbf and cost_col in unit_data:
                    g_num = int(adv_dbf[gold_key] or 0)
                    extra_unit_fields[cost_col] = f"g{max(0, min(9999, g_num)):04d}:r0000:y0000:e0000:w0000"

            u_cat = int(extra_unit_fields.get("UNIT_CAT", unit_data.get("UNIT_CAT") or 0))
            if "LEADER_CAT" in adv_dbf:
                lcat_raw = str(adv_dbf.get("LEADER_CAT", "None")).strip()
                extra_unit_fields["LEADER_CAT"] = None if lcat_raw in ("", "None", "0") else int(lcat_raw)
            if u_cat in (1, 2, 4, 5):
                if adv_dbf.get("CAN_FLY"):
                    extra_unit_fields["WATER_ONLY"] = False
                extra_unit_fields["MOVE"] = max(1, int(leader_updates.get("MOVE") if "MOVE" in leader_updates else (adv_dbf.get("MOVE") or unit_data.get("MOVE") or 20)))
                extra_unit_fields["SCOUT"] = max(0, int(leader_updates.get("SCOUT") if "SCOUT" in leader_updates else (adv_dbf.get("SCOUT") if adv_dbf.get("SCOUT") is not None else (unit_data.get("SCOUT") if unit_data.get("SCOUT") is not None else 4))))
                extra_unit_fields["LEADERSHIP"] = max(1, int(leader_updates.get("LEADERSHIP") if "LEADERSHIP" in leader_updates else (adv_dbf.get("LEADERSHIP") or unit_data.get("LEADERSHIP") or 1)))
                if u_cat == 2:
                    lcat_int = extra_unit_fields.get("LEADER_CAT") or 1
                    cur_abil = clean_id(unit_data.get("ABIL_TXT")).lower()
                    if not cur_abil or cur_abil == "g000000000":
                        donor_ldr = next(
                            (
                                r for r in gunits_rows
                                if int(r.get("UNIT_CAT") or 0) == 2
                                and int(r.get("LEADER_CAT") or 0) == lcat_int
                                and clean_id(r.get("ABIL_TXT")).lower() not in ("", "g000000000")
                            ),
                            None,
                        )
                        if donor_ldr:
                            extra_unit_fields["ABIL_TXT"] = clean_id(donor_ldr.get("ABIL_TXT")).lower()
                        elif "x000tg0013" in existing_txt_ids:
                            extra_unit_fields["ABIL_TXT"] = "x000tg0013"
            elif u_cat != int(unit_data.get("UNIT_CAT") or 0):
                extra_unit_fields.update({"MOVE": 0, "SCOUT": None, "LEADERSHIP": None, "LEADER_CAT": None})
                # У лидера обязательно должен быть заполнен ABIL_TXT, иначе игра вылетает

            # Обработка CDA (GDynUpgr.DBF)
            if not adv_dbf.get("cda_manual"):
                for field_name in ("DYN_UPG1", "DYN_UPG2"):
                    if field_name in adv_dbf:
                        preset_id = str(adv_dbf.get(field_name) or "").strip().lower()
                        extra_unit_fields[field_name] = preset_id if preset_id else "g000000000"
            else:
                gdyn_path = os.path.join(DBF_DIR, "GDynUpgr.DBF")
                gdyn_all = load_dbf_data(gdyn_path)
                existing_dyn_ids = {clean_id(r.get("UPGRADE_ID")).lower() for r in gdyn_all if clean_id(r.get("UPGRADE_ID"))}
                t_dyn = dbf.Table(gdyn_path, codepage="cp866")
                t_dyn.open(mode=dbf.READ_WRITE)
                dyn_recs = list(t_dyn)
                for field_name, cda_dict in [("DYN_UPG1", adv_dbf.get("CDA1") or {}), ("DYN_UPG2", adv_dbf.get("CDA2") or {})]:
                    if dyn_recs:
                        new_du_id = _next_free_dbf_id(existing_dyn_ids, "g000du")
                        du_data = {f: dyn_recs[0][f] for f in t_dyn.field_names}
                        du_data["UPGRADE_ID"] = new_du_id
                        for col_k, val_v in cda_dict.items():
                            if col_k not in du_data:
                                continue
                            num_v = int(val_v or 0)
                            if col_k in ("REVIVE_C", "HEAL_C", "TRAINING_C"):
                                du_data[col_k] = f"g{max(0, min(9999, num_v)):04d}:r0000:y0000:e0000:w0000"
                            else:
                                du_data[col_k] = num_v
                        _upsert_dbf_row(t_dyn, "UPGRADE_ID", new_du_id, du_data)
                        extra_unit_fields[field_name] = new_du_id
                t_dyn.close()
                root_cfg.ensure_dbf_integrity(gdyn_path)

        unit_data.update({
            "UNIT_ID": final_uid,
            "NAME_TXT": n_tid,
            "DESC_TXT": d_tid,
            "BASE_UNIT": gfx_base,
            "LEVEL": 1,
            "XP_NEXT": new_xp_next if new_xp_next > 0 else unit_data.get("XP_NEXT"),
            "HIT_POINT": new_hp,
            "ARMOR": new_armor,
            "ATTACK_ID": final_att_ids[0],
            "ATTACK2_ID": final_att_ids[1],
            "PREV_ID": "g000000000",
            "UPGRADE_B": "g000000000",
            "ENROLL_B": "g000000000",
            **leader_updates,
            **extra_unit_fields,
        })
        if int(unit_data.get("UNIT_CAT") or 0) == 2:
            is_leader = True
        _upsert_dbf_row(t_units, "UNIT_ID", final_uid, unit_data)
    if t_units is not None:
        t_units.close()
        root_cfg.ensure_dbf_integrity(GUNITS_DBF)

    # 3.5. Замена/клонирование графики (.ff) и звуков (.wdt/.wdb) для клона или оригинала
    custom_assets = (diff_plan["changed_media"] if (mode == "overwrite" and diff_plan) else payload.get("assets")) or None
    if custom_assets or mode == "clone":
        game_root = os.path.dirname(DBF_DIR)
        donor_fallback = (clean_id(src_row.get("BASE_UNIT")).upper() or src_uid.upper())
        if donor_fallback == "G000000000":
            donor_fallback = src_uid.upper()

        if mode == "overwrite":
            # Если на src_uid ссылаются другие юниты через BASE_UNIT — сохраняем им старую графику на резервный ID
            dependents = [
                r for r in other_rows
                if clean_id(r.get("BASE_UNIT")).lower() == src_uid
            ]
            if dependents:
                orig_iso = _resolve_donor_assets(gunits_rows, donor_fallback, src_uid.upper(), is_leader=True)
                orig_bat = _resolve_donor_assets(gunits_rows, donor_fallback, src_uid.upper(), is_leader=False)
                orig_face = _resolve_donor_assets(gunits_rows, donor_fallback, src_uid.upper(), is_leader=False)
                dep_items = []
                dep_ids = set()
                for d_row in dependents:
                    d_real_uid = clean_id(d_row.get("UNIT_ID")).upper()
                    if not d_real_uid or d_real_uid == "G000000000":
                        continue
                    d_is_ldr = (int(d_row.get("UNIT_CAT") or 0) == 2)
                    orig_snd = _resolve_donor_assets(gunits_rows, d_real_uid, src_uid.upper(), is_leader=d_is_ldr)
                    dep_ids.add(d_real_uid.lower())
                    dep_items.append({
                        "target": d_real_uid,
                        "sound": orig_snd["sound_wdt"],
                        "sound_wdb": orig_snd["sound_wdb"],
                        "sound_fallbacks": orig_snd["sound_fallbacks"],
                        "iso": orig_iso["iso"],
                        "battle": orig_bat["battle"],
                        "face": orig_face["face"],
                    })
                if dep_items:
                    clone_everywhere_mod.clone_unit_everywhere(game_root, dep_items)
                    t_u_dep = dbf.Table(GUNITS_DBF, codepage="cp866")
                    t_u_dep.open(mode=dbf.READ_WRITE)
                    for r_dep in t_u_dep:
                        if dbf.is_deleted(r_dep):
                            continue
                        cur_du = str(r_dep["UNIT_ID"]).strip().lower()
                        if cur_du in dep_ids and "BASE_UNIT" in t_u_dep.field_names:
                            dbf.write(r_dep, BASE_UNIT=cur_du)
                    t_u_dep.close()
                    root_cfg.ensure_dbf_integrity(GUNITS_DBF)

            t_u_gfx = dbf.Table(GUNITS_DBF, codepage="cp866")
            t_u_gfx.open(mode=dbf.READ_WRITE)
            rec_gfx = next((r for r in t_u_gfx if not dbf.is_deleted(r) and str(r["UNIT_ID"]).strip().lower() == final_uid), None)
            if rec_gfx and "BASE_UNIT" in t_u_gfx.field_names:
                dbf.write(rec_gfx, BASE_UNIT="g000000000")
            t_u_gfx.close()
            root_cfg.ensure_dbf_integrity(GUNITS_DBF)

        assets_cfg = custom_assets or {
            "sound": src_uid.upper(),
            "iso": donor_fallback,
            "battle": donor_fallback,
            "face": donor_fallback,
        }
        cur_race_id = str(adv_dbf.get("RACE_ID") or src_row.get("RACE_ID") or "")
        want_iso = bool(assets_cfg.get("iso"))
        want_bat = bool(assets_cfg.get("battle"))
        want_face = bool(assets_cfg.get("face"))
        want_snd = bool(assets_cfg.get("sound"))

        res_iso = _resolve_donor_assets(gunits_rows, assets_cfg["iso"], donor_fallback, is_leader=is_leader, race_id=cur_race_id) if want_iso else {"iso": ""}
        res_bat = _resolve_donor_assets(gunits_rows, assets_cfg["battle"], donor_fallback, is_leader=is_leader) if want_bat else {"battle": ""}
        res_face = _resolve_donor_assets(gunits_rows, assets_cfg["face"], donor_fallback, is_leader=is_leader) if want_face else {"face": ""}
        res_snd = _resolve_donor_assets(gunits_rows, str(assets_cfg["sound"]).upper(), donor_fallback, is_leader=is_leader) if want_snd else {"sound_wdt": "", "sound_wdb": "", "sound_fallbacks": []}

        tasks_to_run = []
        if mode == "overwrite" and not is_brand_new:
            t_up = src_uid.upper()
            f_don = str(res_face["face"] or "").upper()
            b_don = str(res_bat["battle"] or "").upper()
            i_don = str(res_iso["iso"] or "").upper()
            s_don = str(res_snd["sound_wdt"] or "").upper()
            need_preserve = (f_don and f_don != t_up) or (b_don and b_don != t_up) or (i_don and i_don != t_up) or (s_don and s_don != t_up)
            if need_preserve:
                existing_pool = {clean_id(r.get("UNIT_ID")).upper() for r in gunits_rows} | {k.upper() for k in RES.portraits_map.keys()}
                reserve_uid = next((f"G000UU{n:04d}" for n in range(8901, 8999) if f"G000UU{n:04d}" not in existing_pool), None)
                if reserve_uid:
                    tasks_to_run.append({
                        "target": reserve_uid,
                        "face": t_up if (f_don and f_don != t_up) else None,
                        "battle": t_up if (b_don and b_don != t_up) else None,
                        "iso": t_up if (is_leader and i_don and i_don != t_up) else None,
                        "sound": t_up if (s_don and s_don != t_up) else None,
                        "sound_wdb": t_up if (is_leader and s_don and s_don != t_up) else None,
                    })

        clone_item = {
            "target": final_uid.upper(),
            "sound": res_snd["sound_wdt"] if want_snd else None,
            "sound_wdb": res_snd["sound_wdb"] if (want_snd and is_leader) else None,
            "sound_fallbacks": res_snd["sound_fallbacks"] if want_snd else [],
            "iso": res_iso["iso"] if (want_iso and is_leader) else None,
            "battle": res_bat["battle"] if want_bat else None,
            "face": res_face["face"] if want_face else None,
        }
        tasks_to_run.append(clone_item)
        clone_everywhere_mod.clone_unit_everywhere(game_root, tasks_to_run)
        plugin_loader.PLUGIN_CTX.emit("on_after_clone_assets", unit_id=final_uid.upper(), tasks=tasks_to_run, mode=mode)

        # Полностью пересоздаём менеджер ресурсов и очищаем все глобальные кэши parsers.py
        image_cache.clear()
        frame_cache.clear()
        gif_cache.clear()
        if hasattr(RES.get_battle_media, "cache_clear"):
            RES.get_battle_media.cache_clear()
        RES = FastResourceManager()
        RES.build_indexes()

    # 4. Запись иммунитетов и стойкостей в Gimmu.dbf и GimmuC.dbf (только при реальных изменениях)
    immu_class_map_in = payload.get("immu_class_map")
    cur_cached_u = next((u for u in UNITS_CACHE if u["id"].lower() == final_uid), None)
    norm_new_src = {int(k): int(v) for k, v in (immu_map_in or {}).items() if int(v or 1) in (2, 3)}
    norm_old_src = {int(k): int(v) for k, v in ((cur_cached_u or {}).get("immu_map") or {}).items() if int(v or 1) in (2, 3)}
    norm_new_cls = {int(k): int(v) for k, v in (immu_class_map_in or {}).items() if int(v or 1) in (2, 3)} if immu_class_map_in is not None else None
    norm_old_cls = {int(k): int(v) for k, v in ((cur_cached_u or {}).get("immu_class_map") or {}).items() if int(v or 1) in (2, 3)}
    if mode != "overwrite" or norm_new_src != norm_old_src or (norm_new_cls is not None and norm_new_cls != norm_old_cls):
        custom_immunities.save_unit_immunities(DBF_DIR, final_uid, immu_map_in, immu_class_map_in)

    # 4.1. Запись пассивных модификаторов в GUmodif.dbf (только если слоты изменились)
    if "unit_modifs" in payload:
        new_modifs_norm = [(str(x or "").strip().upper() if str(x or "").strip().upper() != "G000000000" else "") for x in (payload.get("unit_modifs") or [])][:6]
        while len(new_modifs_norm) < 6:
            new_modifs_norm.append("")
        old_modifs_norm = [(str(x or "").strip().upper() if str(x or "").strip().upper() != "G000000000" else "") for x in ((cur_cached_u or {}).get("unit_modifs") or [])][:6]
        while len(old_modifs_norm) < 6:
            old_modifs_norm.append("")
        if mode != "overwrite" or new_modifs_norm != old_modifs_norm:
            custom_unit_modifs.save_unit_modifs(DBF_DIR, final_uid, new_modifs_norm)

    # 4.5. Запись способности «Полёт» в GMabi.dbf (только если состояние полёта изменилось)
    gmabi_path = None
    for fn in os.listdir(DBF_DIR):
        if fn.lower() == "gmabi.dbf":
            gmabi_path = os.path.join(DBF_DIR, fn)
            break
    if gmabi_path and os.path.exists(gmabi_path):
        can_fly = bool(adv_dbf.get("CAN_FLY")) if adv_dbf else False
        if not is_leader:
            can_fly = False
        old_can_fly = bool(((cur_cached_u or {}).get("raw_dbf") or {}).get("CAN_FLY")) if cur_cached_u else False
        if mode != "overwrite" or can_fly != old_can_fly:
            t_gm = dbf.Table(gmabi_path, codepage="cp866")
            t_gm.open(mode=dbf.READ_WRITE)
            had_changes = False
            for rec in t_gm:
                if not dbf.is_deleted(rec) and str(rec["UNIT_ID"]).strip().lower() == final_uid:
                    dbf.delete(rec)
                    had_changes = True
            if had_changes:
                t_gm.pack()
            if can_fly:
                for m_val in (0, 1, 3):
                    t_gm.append({"UNIT_ID": final_uid, "M_ABILITY": m_val})
            t_gm.close()
            root_cfg.ensure_dbf_integrity(gmabi_path)

    # 5. Если редактирование вызвано из ветки столицы — сразу ставим юнита в здание
    if cap_ctx and cap_ctx.get("bid"):
        ok_b, msg_b = apply_building_unit_change(
            str(cap_ctx.get("bid", "")).upper(),
            final_uid.upper(),
            str(cap_ctx.get("target_uid", "")).upper(),
        )
        set_progress(False)
        return ok_b, msg_b, final_uid.upper()

    build_units_metadata()
    set_progress(False)
    plugin_loader.PLUGIN_CTX.emit("on_unit_saved", unit_id=final_uid.upper(), mode=mode, payload=payload)
    return True, f"Юнит успешно сохранён ({final_uid.upper()})! Бэкап: {snap['folder']}", final_uid.upper()


_ZERO_VANILLA_IDS_CACHE = {"dir": "", "ids": set()}


def _get_zero_vanilla_ids():
    zero_dir = os.path.join(root_cfg.GAME_DIR, "D2UnitForge_Backups", "0000_INITIAL_ZERO", "Globals")
    if _ZERO_VANILLA_IDS_CACHE["dir"] == zero_dir and _ZERO_VANILLA_IDS_CACHE["ids"]:
        return _ZERO_VANILLA_IDS_CACHE["ids"]
    ids = set()
    for fn in ("Gunits.dbf", "Gattacks.dbf", "Tglobal.dbf", "GDynUpgr.DBF"):
        p = os.path.join(zero_dir, fn)
        if os.path.exists(p):
            for r in load_dbf_data(p):
                first_val = clean_id(next(iter(r.values()), "")).lower()
                if first_val:
                    ids.add(first_val)
    _ZERO_VANILLA_IDS_CACHE["dir"] = zero_dir
    _ZERO_VANILLA_IDS_CACHE["ids"] = ids
    return ids


def _is_custom_9001_id(id_str, prefix):
    s = str(id_str or "").strip().lower()
    p = prefix.lower()
    if len(s) != 10 or len(p) != 6:
        return False
    if s[0] != p[0] or s[4:6] != p[4:6] or not s[1:4].isdigit():
        return False
    tail = s[6:10]
    if not (tail.isdigit() and int(tail) >= 1):
        return False
    return s not in _get_zero_vanilla_ids()


def delete_custom_unit(uid):
    """Безопасно удаляет пользовательского юнита (G000UU9001+) из всех DBF без риска повредить .ff-архивы."""
    t_uid = uid.strip().lower()
    if not _is_custom_9001_id(t_uid, "g000uu"):
        return False, "Защита: удалять можно только пользовательских юнитов с ID G000UU9001 и выше!"

    gunits_rows = load_dbf_data(GUNITS_DBF)
    target_row = next((r for r in gunits_rows if clean_id(r.get("UNIT_ID")).lower() == t_uid), None)
    if not target_row:
        return False, f"Юнит {uid} не найден в Gunits.dbf."

    tglobal_rows = load_dbf_data(TGLOBAL_DBF)
    txt_lookup = {clean_id(r.get("TXT_ID")).lower(): str(r.get("TEXT", "")).strip() for r in tglobal_rows}
    del_name = txt_lookup.get(clean_id(target_row.get("NAME_TXT")).lower(), uid)

    root_cfg.init_paths(os.path.dirname(DBF_DIR))
    set_progress(True, f"Удаление юнита {uid} из базы...", clear_logs=True)
    print(f"Создаём резервную копию перед удалением «{del_name}» ({uid})...")
    snap = root_cfg.make_snapshot("Удаление юнита", f"Удалён «{del_name}» ({uid})")
    print("Очищаем записи юнита и атак из таблиц DBF...")

    txt_ids_to_del = set()
    for col in ("NAME_TXT", "DESC_TXT", "ABIL_TXT"):
        tid = clean_id(target_row.get(col)).lower()
        if _is_custom_9001_id(tid, "x000tg"):
            txt_ids_to_del.add(tid)

    other_units = [r for r in gunits_rows if clean_id(r.get("UNIT_ID")).lower() != t_uid]
    used_attacks = set()
    used_dyns = set()
    for r in other_units:
        for ac in ("ATTACK_ID", "ATTACK2_ID"):
            av = clean_id(r.get(ac)).lower()
            if av and av != "g000000000":
                used_attacks.add(av)
        for dc in ("DYN_UPG1", "DYN_UPG2"):
            dv = clean_id(r.get(dc)).lower()
            if dv and dv != "g000000000":
                used_dyns.add(dv)

    # Проверяем также ссылки ALT_ATTACK в Gattacks.dbf
    gattacks_rows = load_dbf_data(GATTACKS_DBF)
    for ar in gattacks_rows:
        aid_cur = clean_id(ar.get("ATT_ID")).lower()
        alt_cur = clean_id(ar.get("ALT_ATTACK")).lower()
        if alt_cur and alt_cur != "g000000000" and aid_cur not in (
            clean_id(target_row.get("ATTACK_ID")).lower(),
            clean_id(target_row.get("ATTACK2_ID")).lower(),
        ):
            used_attacks.add(alt_cur)

    att_ids_to_del = set()
    for ac in ("ATTACK_ID", "ATTACK2_ID"):
        av = clean_id(target_row.get(ac)).lower()
        if _is_custom_9001_id(av, "g000aa") and av not in used_attacks:
            att_ids_to_del.add(av)
            ar_row = next((ar for ar in gattacks_rows if clean_id(ar.get("ATT_ID")).lower() == av), None)
            if ar_row:
                alt_av = clean_id(ar_row.get("ALT_ATTACK")).lower()
                if _is_custom_9001_id(alt_av, "g000aa") and alt_av not in used_attacks:
                    att_ids_to_del.add(alt_av)

    dyn_ids_to_del = set()
    for dc in ("DYN_UPG1", "DYN_UPG2"):
        dv = clean_id(target_row.get(dc)).lower()
        if _is_custom_9001_id(dv, "g000du") and dv not in used_dyns:
            dyn_ids_to_del.add(dv)

    # 1. Удаляем из Gunits.dbf и сбрасываем ссылки у возможных наследников
    t_units = dbf.Table(GUNITS_DBF, codepage="cp866")
    t_units.open(mode=dbf.READ_WRITE)
    for rec in t_units:
        if dbf.is_deleted(rec):
            continue
        cur_u = str(rec["UNIT_ID"]).strip().lower()
        if cur_u == t_uid:
            dbf.delete(rec)
        else:
            upd = {}
            if str(rec["PREV_ID"]).strip().lower() == t_uid:
                upd["PREV_ID"] = "g000000000"
            if upd:
                dbf.write(rec, **upd)
    t_units.pack()
    t_units.close()
    root_cfg.ensure_dbf_integrity(GUNITS_DBF)

    # 2. Удаляем неиспользуемые пользовательские атаки из Gattacks.dbf
    if att_ids_to_del:
        t_att = dbf.Table(GATTACKS_DBF, codepage="cp866")
        t_att.open(mode=dbf.READ_WRITE)
        for rec in t_att:
            if dbf.is_deleted(rec):
                continue
            if str(rec["ATT_ID"]).strip().lower() in att_ids_to_del:
                for tc in ("NAME_TXT", "DESC_TXT"):
                    tv = str(rec[tc]).strip().lower()
                    if _is_custom_9001_id(tv, "x000tg"):
                        txt_ids_to_del.add(tv)
                dbf.delete(rec)
        t_att.close()
        root_cfg.ensure_dbf_integrity(GATTACKS_DBF)

        gtransf_path = os.path.join(DBF_DIR, "Gtransf.dbf")
        if os.path.exists(gtransf_path):
            t_tr = dbf.Table(gtransf_path, codepage="cp866")
            t_tr.open(mode=dbf.READ_WRITE)
            has_tr_del = False
            for rec in t_tr:
                if dbf.is_deleted(rec):
                    continue
                if str(rec["ATTACK_ID"]).strip().lower() in att_ids_to_del:
                    dbf.delete(rec)
                    has_tr_del = True
            if has_tr_del:
                t_tr.pack()
            t_tr.close()
            root_cfg.ensure_dbf_integrity(gtransf_path)

    # 3. Удаляем пользовательские тексты из Tglobal.dbf
    if txt_ids_to_del:
        t_glob = dbf.Table(TGLOBAL_DBF, codepage="cp866")
        t_glob.open(mode=dbf.READ_WRITE)
        for rec in t_glob:
            if dbf.is_deleted(rec):
                continue
            if str(rec["TXT_ID"]).strip().lower() in txt_ids_to_del:
                dbf.delete(rec)
        t_glob.close()
        root_cfg.ensure_dbf_integrity(TGLOBAL_DBF)

    # 4. Удаляем иммунитеты из Gimmu.dbf и GimmuC.dbf
    for im_name in ("Gimmu.dbf", "GimmuC.dbf"):
        im_path = os.path.join(DBF_DIR, im_name)
        if os.path.exists(im_path):
            t_im = dbf.Table(im_path, codepage="cp866")
            t_im.open(mode=dbf.READ_WRITE)
            has_del = False
            for rec in t_im:
                if dbf.is_deleted(rec):
                    continue
                if str(rec["UNIT_ID"]).strip().lower() == t_uid:
                    dbf.delete(rec)
                    has_del = True
            if has_del:
                t_im.pack()
            t_im.close()
            root_cfg.ensure_dbf_integrity(im_path)

    # 5. Удаляем неиспользуемые CDA из GDynUpgr.DBF
    gdyn_path = os.path.join(DBF_DIR, "GDynUpgr.DBF")
    if dyn_ids_to_del and os.path.exists(gdyn_path):
        t_dyn = dbf.Table(gdyn_path, codepage="cp866")
        t_dyn.open(mode=dbf.READ_WRITE)
        for rec in t_dyn:
            if dbf.is_deleted(rec):
                continue
            if str(rec["UPGRADE_ID"]).strip().lower() in dyn_ids_to_del:
                dbf.delete(rec)
        t_dyn.pack()
        t_dyn.close()
        root_cfg.ensure_dbf_integrity(gdyn_path)

    # 6. Очищаем ссылки в GRace.dbf и GLabi.dbf
    grace_path = os.path.join(DBF_DIR, "GRace.dbf")
    if os.path.exists(grace_path):
        t_gr = dbf.Table(grace_path, codepage="cp866")
        t_gr.open(mode=dbf.READ_WRITE)
        for rec in t_gr:
            if dbf.is_deleted(rec):
                continue
            for fn in t_gr.field_names:
                if fn != "RACE_ID" and str(rec[fn]).strip().lower() == t_uid:
                    dbf.write(rec, **{fn: "g000000000"})
        t_gr.close()
        root_cfg.ensure_dbf_integrity(grace_path)

    for gl_name in ("GLabi.dbf", "Glabi.dbf", "GMabi.dbf", "Gmabi.dbf"):
        gl_path = os.path.join(DBF_DIR, gl_name)
        if os.path.exists(gl_path):
            t_gl = dbf.Table(gl_path, codepage="cp866")
            t_gl.open(mode=dbf.READ_WRITE)
            has_del = False
            for rec in t_gl:
                if dbf.is_deleted(rec):
                    continue
                if str(rec["UNIT_ID"]).strip().lower() == t_uid:
                    dbf.delete(rec)
                    has_del = True
            if has_del:
                t_gl.pack()
            t_gl.close()
            root_cfg.ensure_dbf_integrity(gl_path)

    # 7. Удаляем графические и звуковые ресурсы из .ff / .wdt / .wdb, если ими не пользуются другие юниты
    still_referenced = any(
        clean_id(r.get("BASE_UNIT")).lower() == t_uid or clean_id(r.get("UNIT_ID")).lower() == t_uid
        for r in other_units
    )
    if not still_referenced:
        print(f"Очищаем графику и звуки {uid} из архивов...")
        clone_everywhere_mod.delete_unit_assets(os.path.dirname(DBF_DIR), uid.upper())

    image_cache.clear()
    frame_cache.clear()
    gif_cache.clear()
    RES.portraits_map.clear()
    RES.events_raw.clear()
    RES.bat_raw.clear()
    RES.bat_slices.clear()
    RES.voices_raw.clear()
    if hasattr(RES.get_battle_media, "cache_clear"):
        RES.get_battle_media.cache_clear()
    RES.build_indexes()
    build_units_metadata()
    set_progress(False)
    plugin_loader.PLUGIN_CTX.emit("on_unit_deleted", unit_id=uid.upper())
    return True, f"Юнит {uid} и его ресурсы удалены! Бэкап: {snap['folder']}"


def select_and_apply_game_dir():
    """Открывает системный диалог выбора папки с Disciples 2 и перегружает ресурсы."""
    import tkinter as tk
    from tkinter import filedialog
    import parsers as parsers_mod
    import capital_builder as cap_builder_mod

    tk_root = tk.Tk()
    tk_root.withdraw()
    tk_root.attributes("-topmost", True)
    chosen = filedialog.askdirectory(
        title="Выберите корневую папку Disciples 2",
        initialdir=root_cfg.get_last_dir("game_dir", root_cfg.GAME_DIR),
    )
    tk_root.destroy()

    if not chosen:
        return False, "cancelled", root_cfg.GAME_DIR

    chosen = os.path.normpath(chosen)
    root_cfg.set_last_dir(chosen, "game_dir")
    if not os.path.exists(os.path.join(chosen, "Globals", "Gunits.dbf")):
        return False, "В выбранной папке не найдена директория Globals\\Gunits.dbf!", root_cfg.GAME_DIR

    set_progress(True, "Переключение папки игры и авто-разделение юнитов...", clear_logs=True)
    try:
        print(f"Выбрана папка: {chosen}")
        root_cfg.save_game_dir_setting(chosen)
        root_cfg.ensure_zero_backup(chosen)

        for mod in (sys.modules[__name__], parsers_mod, cap_builder_mod):
            for attr in (
                "GAME_DIR", "IMGS_DIR", "DBF_DIR",
                "EVENTS_FF", "ISOUNIT_FF", "GUNITS_DBF", "GATTACKS_DBF", "TGLOBAL_DBF",
                "BATUNITS_FF", "ISOANIM_FF", "MIDGARD_WDB",
                "CAPITAL_FF", "CAPITAL_DAT", "GBUILD_DBF", "ICONBLD_FF", "FACES_FF",
            ):
                if hasattr(root_cfg, attr):
                    setattr(mod, attr, getattr(root_cfg, attr))

        detach_res = batch_detach.run_detach_all_base_units(chosen, dry_run=False) or {}

        print("Очищаем кэш предыдущей версии игры...")
        image_cache.clear()
        frame_cache.clear()
        gif_cache.clear()
        parsers_mod.CAPITAL_MEDIA_CACHE["cap_path"] = ""
        parsers_mod.CAPITAL_MEDIA_CACHE["bld_path"] = ""
        parsers_mod.CAPITAL_MEDIA_CACHE["face_path"] = ""
        RES.portraits_map.clear()
        RES.events_raw.clear()
        RES.bat_raw.clear()
        RES.bat_slices.clear()
        RES.voices_raw.clear()
        RES.cap_icons_raw.clear()
        if hasattr(RES.get_battle_media, "cache_clear"): RES.get_battle_media.cache_clear()
        RES.build_indexes()
        build_units_metadata()
        print("Загрузка новой папки успешно завершена!")
        extra_msg = ""
        if detach_res.get("detached", 0) > 0:
            extra_msg = f"\n\nАвто-разделение BASE_UNIT: отвязано {detach_res['detached']} юнитов (создан защищённый бэкап 0001_PRE_AUTODETACH)."
        return True, f"Папка игры изменена на:\n{chosen}{extra_msg}", chosen
    finally:
        set_progress(False)

def perform_mod_install(filename, mode="clean"):
    global RES
    import parsers as parsers_mod
    set_progress(True, "Установка мода в папку игры...", clear_logs=True)
    try:
        ok, msg = mod_manager.install_mod_package(filename, "clean", root_cfg.GAME_DIR)
        if not ok:
            return False, msg

        print("Переиндексируем обновлённые архивы и базы данных...")
        image_cache.clear()
        frame_cache.clear()
        gif_cache.clear()
        parsers_mod.CAPITAL_MEDIA_CACHE["cap_path"] = ""
        parsers_mod.CAPITAL_MEDIA_CACHE["bld_path"] = ""
        parsers_mod.CAPITAL_MEDIA_CACHE["face_path"] = ""
        RES = FastResourceManager()
        RES.build_indexes()
        build_units_metadata()
        print("Установка мода успешно завершена!")
        return True, msg
    finally:
        set_progress(False)


def perform_backup_restore(folder_name):
    import parsers as parsers_mod
    set_progress(True, "Восстановление файлов игры из бэкапа...", clear_logs=True)
    try:
        print(f"Восстанавливаем бэкап: {folder_name}...")
        ok, msg = root_cfg.restore_game_backup(folder_name, root_cfg.GAME_DIR)
        if not ok:
            return False, msg
        if folder_name == "0000_INITIAL_ZERO":
            backups_root = os.path.join(root_cfg.GAME_DIR, "D2UnitForge_Backups")
            if os.path.isdir(backups_root):
                removed_cnt = 0
                for entry in os.listdir(backups_root):
                    if entry in root_cfg.PROTECTED_BACKUP_NAMES:
                        continue
                    full_p = os.path.join(backups_root, entry)
                    if os.path.isdir(full_p):
                        shutil.rmtree(full_p, ignore_errors=True)
                        removed_cnt += 1
                if removed_cnt > 0:
                    print(f"Очищено промежуточных бэкапов: {removed_cnt}")
        print("Переиндексируем восстановленные архивы и базы данных...")
        image_cache.clear()
        frame_cache.clear()
        gif_cache.clear()
        parsers_mod.CAPITAL_MEDIA_CACHE["cap_path"] = ""
        parsers_mod.CAPITAL_MEDIA_CACHE["bld_path"] = ""
        parsers_mod.CAPITAL_MEDIA_CACHE["face_path"] = ""
        RES.portraits_map.clear()
        RES.events_raw.clear()
        RES.bat_raw.clear()
        RES.bat_slices.clear()
        RES.voices_raw.clear()
        RES.cap_icons_raw.clear()
        if hasattr(RES.get_battle_media, "cache_clear"): RES.get_battle_media.cache_clear()
        RES.build_indexes()
        build_units_metadata()
        print("Откат успешно завершён!")
        return True, msg
    finally:
        set_progress(False)

def validate_database_integrity():
    """Проверяет DBF-таблицы и медиа-индексы на битые ссылки, дубликаты и конфликты ветки."""
    issues = []

    def add_issue(severity, category, target_id, target_name, message, unit_id=""):
        issues.append({
            "severity": severity,  # "critical" или "warning"
            "category": category,
            "target_id": target_id,
            "target_name": target_name,
            "message": message,
            "unit_id": unit_id,
        })

    gunits = load_dbf_data(GUNITS_DBF)
    gattacks = load_dbf_data(GATTACKS_DBF)
    tglobal = load_dbf_data(TGLOBAL_DBF)
    gbuild = load_dbf_data(GBUILD_DBF)
    gdyn = load_dbf_data(os.path.join(DBF_DIR, "GDynUpgr.DBF"))
    grace = load_dbf_data(os.path.join(DBF_DIR, "GRace.dbf"))

    txt_map = {}
    seen_txt = set()
    for r in tglobal:
        tid = clean_id(r.get("TXT_ID")).upper()
        if not tid:
            continue
        if tid in seen_txt:
            add_issue("critical", "Tglobal.dbf", tid, tid, f"Дубликат текстового ID {tid} в Tglobal.dbf.")
        seen_txt.add(tid)
        txt_map[tid] = str(r.get("TEXT", "")).strip()

    att_map = {}
    seen_att = set()
    for r in gattacks:
        aid = clean_id(r.get("ATT_ID")).upper()
        if not aid:
            continue
        if aid in seen_att:
            add_issue("critical", "Gattacks.dbf", aid, aid, f"Дубликат ID атаки {aid} в Gattacks.dbf.")
        seen_att.add(aid)
        att_map[aid] = r

    build_ids = {clean_id(r.get("BUILD_ID")).upper() for r in gbuild if clean_id(r.get("BUILD_ID"))}
    dyn_ids = {clean_id(r.get("UPGRADE_ID")).upper() for r in gdyn if clean_id(r.get("UPGRADE_ID"))}

    unit_map = {}
    seen_units = set()
    for r in gunits:
        uid = clean_id(r.get("UNIT_ID")).upper()
        if not uid:
            continue
        n_ref = clean_id(r.get("NAME_TXT")).upper()
        uname = txt_map.get(n_ref, uid)
        if uid in seen_units:
            add_issue("critical", "Gunits.dbf", uid, uname, f"Дубликат UNIT_ID {uid} в Gunits.dbf.", uid)
        seen_units.add(uid)
        unit_map[uid] = r

    # Проверка атак
    for aid, r in att_map.items():
        n_ref = clean_id(r.get("NAME_TXT")).upper()
        aname = txt_map.get(n_ref, aid)
        if n_ref and n_ref != "X000000000" and n_ref not in txt_map:
            add_issue("warning", "Gattacks.dbf", aid, aname, f"Атака {aid} ссылается на несуществующий текст имени {n_ref}.")
        alt_id = clean_id(r.get("ALT_ATTACK")).upper()
        if alt_id and alt_id != "G000000000" and alt_id not in att_map:
            add_issue("warning", "Gattacks.dbf", aid, aname, f"Атака {aid} («{aname}») ссылается на несуществующую ALT_ATTACK {alt_id}.")

    # Проверка юнитов
    cached_by_id = {u["id"]: u for u in UNITS_CACHE}
    for uid, r in unit_map.items():
        n_ref = clean_id(r.get("NAME_TXT")).upper()
        d_ref = clean_id(r.get("DESC_TXT")).upper()
        uname = txt_map.get(n_ref, uid)

        if n_ref and n_ref != "X000000000" and n_ref not in txt_map:
            add_issue("warning", "Текст", uid, uname, f"Не найден NAME_TXT ({n_ref}) в Tglobal.dbf.", uid)
        if d_ref and d_ref != "X000000000" and d_ref not in txt_map:
            add_issue("warning", "Текст", uid, uname, f"Не найден DESC_TXT ({d_ref}) в Tglobal.dbf.", uid)

        u_cat_v = int(r.get("UNIT_CAT") or 0)
        if u_cat_v == 2:
            abil_ref = clean_id(r.get("ABIL_TXT")).upper()
            if not abil_ref or abil_ref == "G000000000" or abil_ref not in txt_map:
                add_issue("critical", "Лидер", uid, uname, "У лидера отсутствует текст способности ABIL_TXT (вылет игры при открытии героя!).", uid)
            if int(r.get("BRANCH") or 0) != 5:
                add_issue("critical", "Лидер", uid, uname, f"У лидера в поле BRANCH стоит {r.get('BRANCH')} вместо 5 (вылет игры при найме/открытии героя!).", uid)
        elif u_cat_v == 8 and int(r.get("BRANCH") or 0) != 5:
            add_issue("critical", "Страж столицы", uid, uname, f"У стража столицы в поле BRANCH стоит {r.get('BRANCH')} вместо 5 (вылет игры при загрузке столицы!).", uid)

        a1 = clean_id(r.get("ATTACK_ID")).upper()
        a2 = clean_id(r.get("ATTACK2_ID")).upper()
        if a1 and a1 != "G000000000" and a1 not in att_map:
            add_issue("critical", "Атаки", uid, uname, f"Основная атака {a1} не найдена в Gattacks.dbf (вылет в бою!).", uid)
        if a2 and a2 != "G000000000" and a2 not in att_map:
            add_issue("critical", "Атаки", uid, uname, f"Вторая атака {a2} не найдена в Gattacks.dbf (вылет в бою!).", uid)

        prev_id = clean_id(r.get("PREV_ID")).upper()
        if prev_id and prev_id != "G000000000":
            if prev_id not in unit_map:
                add_issue("critical", "Эволюция", uid, uname, f"Предыдущий юнит PREV_ID ({prev_id}) не найден в Gunits.dbf.", uid)
            else:
                prev_r = unit_map[prev_id]
                cur_small = bool(r.get("SIZE_SMALL") in (True, "T", 1))
                prev_small = bool(prev_r.get("SIZE_SMALL") in (True, "T", 1))
                if cur_small != prev_small:
                    add_issue("critical", "Размер отряда", uid, uname, f"Несовпадение размера (1/2 клетки) с предыдущим юнитом {prev_id} в ветке прокачки!", uid)

        upg_b = clean_id(r.get("UPGRADE_B")).upper()
        enr_b = clean_id(r.get("ENROLL_B")).upper()
        if upg_b and upg_b != "G000000000" and upg_b not in build_ids:
            add_issue("critical", "Столица", uid, uname, f"Здание улучшения UPGRADE_B ({upg_b}) не найдено в Gbuild.DBF.", uid)
        if enr_b and enr_b != "G000000000" and enr_b not in build_ids:
            add_issue("critical", "Столица", uid, uname, f"Здание найма ENROLL_B ({enr_b}) не найдено в Gbuild.DBF.", uid)

        for d_col in ("DYN_UPG1", "DYN_UPG2"):
            did = clean_id(r.get(d_col)).upper()
            if did and did != "G000000000" and did not in dyn_ids:
                add_issue("critical", "Прокачка (CDA)", uid, uname, f"Ссылка {d_col} ({did}) не найдена в GDynUpgr.DBF.", uid)

        u_cached = cached_by_id.get(uid)
        if u_cached:
            if not u_cached.get("portrait"):
                add_issue("warning", "Графика", uid, uname, "Не найден портрет в Events.ff.", uid)
            if not u_cached.get("battle_anim"):
                add_issue("warning", "Графика", uid, uname, "Не найдена боевая анимация в BatUnits.ff.", uid)
        lcat_raw = r.get("LEADER_CAT")
        has_leader_cat = lcat_raw is not None and str(lcat_raw).strip() not in ("", "0", "None")
        if u_cat_v == 2 and has_leader_cat and os.path.exists(ISOUNIT_FF):
            try:
                if not hasattr(validate_database_integrity, "_iso_uids_cache") or validate_database_integrity._iso_mtime != os.path.getmtime(ISOUNIT_FF):
                    import re as _re
                    with open(ISOUNIT_FF, "rb") as _f_iso:
                        _raw_iso = _f_iso.read().upper()
                    found_full = {m.decode("ascii") for m in _re.findall(rb"G\d{3}UU\d{4}(?=(?:STOP|MOVE)\d)", _raw_iso)}
                    validate_database_integrity._iso_uids_cache = found_full | {x[4:] for x in found_full if len(x) >= 10}
                    validate_database_integrity._iso_mtime = os.path.getmtime(ISOUNIT_FF)

                chain_uids = []
                cur_u = uid
                seen_u = set()
                while cur_u and cur_u != "G000000000" and cur_u not in seen_u:
                    seen_u.add(cur_u)
                    chain_uids.append(cur_u)
                    if len(cur_u) >= 10:
                        chain_uids.append(cur_u[4:])
                    u_row = unit_map.get(cur_u)
                    cur_u = clean_id(u_row.get("BASE_UNIT")).upper() if u_row else ""

                if not any(cu in validate_database_integrity._iso_uids_cache for cu in chain_uids):
                    add_issue("critical", "Глобальная карта", uid, uname, "У лидера отсутствуют спрайты в IsoUnit.ff (STOP0..7 / MOVE0..7) — вылет на карте!", uid)
            except Exception:
                pass

        # Проверка звуков в Battle.wdt (Атака, Удар 2, Ранение + Ходьба для UNIT_CAT == 2)
        try:
            wdt_check_path = os.path.join(os.path.dirname(IMGS_DIR), "Sounds", "Battle.wdt")
            if os.path.exists(wdt_check_path):
                if not hasattr(validate_database_integrity, "_wdt_units_cache") or validate_database_integrity._wdt_mtime != os.path.getmtime(wdt_check_path):
                    from pathlib import Path as _Path
                    _wdt_obj = clone_everywhere_mod.BattleWdtHandler(_Path(wdt_check_path))
                    validate_database_integrity._wdt_units_cache = dict(_wdt_obj.units)
                    validate_database_integrity._wdt_mtime = os.path.getmtime(wdt_check_path)

                wdt_map = validate_database_integrity._wdt_units_cache
                resolved_snd = {}
                cur_su = uid
                seen_su = set()
                while cur_su and cur_su != "G000000000" and cur_su not in seen_su:
                    seen_su.add(cur_su)
                    u_snd_row = wdt_map.get(cur_su)
                    if u_snd_row:
                        for sk in ("attack_list", "hit1_list", "hit2_list", "damaged_list", "walk_list"):
                            if not resolved_snd.get(sk) and str(u_snd_row.get(sk) or "").strip():
                                resolved_snd[sk] = str(u_snd_row.get(sk)).strip()
                    u_r_su = unit_map.get(cur_su)
                    cur_su = clean_id(u_r_su.get("BASE_UNIT")).upper() if u_r_su else ""

                missing_snd_labels = []
                if not resolved_snd.get("attack_list") and not resolved_snd.get("hit1_list") and not resolved_snd.get("hit2_list"):
                    missing_snd_labels.append("Атака/Удар 1/Удар 2")
                if not resolved_snd.get("damaged_list"):
                    missing_snd_labels.append("Ранение")
                if u_cat_v == 2 and not resolved_snd.get("walk_list"):
                    missing_snd_labels.append("Ходьба")

                if missing_snd_labels:
                    add_issue(
                        "warning",
                        "Звуки (Battle.wdt)",
                        uid,
                        uname,
                        f"Не заданы звуковые списки (.LST): {', '.join(missing_snd_labels)}.",
                        uid,
                    )
        except Exception:
            pass

        # Проверка голосовых реплик в Midgard.wdb для юнитов с UNIT_CAT == 2
        if u_cat_v == 2 and os.path.exists(MIDGARD_WDB):
            try:
                if not hasattr(validate_database_integrity, "_mid_voices_cache") or validate_database_integrity._mid_mtime != os.path.getmtime(MIDGARD_WDB):
                    from pathlib import Path as _Path
                    _mwdb_obj = clone_everywhere_mod.MidgardWdbHandler(_Path(MIDGARD_WDB))
                    _v_prefs = set()
                    for _me in _mwdb_obj.entries:
                        _mn = _me["name"].strip().upper()
                        if len(_mn) >= 10 and _mn.startswith("G") and "UU" in _mn:
                            _v_prefs.add(_mn[:10])
                            _v_prefs.add(_mn[4:10])
                    validate_database_integrity._mid_voices_cache = _v_prefs
                    validate_database_integrity._mid_mtime = os.path.getmtime(MIDGARD_WDB)

                mid_cache = validate_database_integrity._mid_voices_cache
                voice_cands = []
                cur_vu = uid
                seen_vu = set()
                while cur_vu and cur_vu != "G000000000" and cur_vu not in seen_vu:
                    seen_vu.add(cur_vu)
                    voice_cands.append(cur_vu)
                    if len(cur_vu) >= 10:
                        voice_cands.append(cur_vu[4:10])
                    u_r_vu = unit_map.get(cur_vu)
                    cur_vu = clean_id(u_r_vu.get("BASE_UNIT")).upper() if u_r_vu else ""

                if not any(vc in mid_cache for vc in voice_cands):
                    add_issue(
                        "warning",
                        "Озвучка (Midgard.wdb)",
                        uid,
                        uname,
                        "У юнита категории 2 (Лидер) отсутствуют голосовые реплики в Midgard.wdb.",
                        uid,
                    )
            except Exception:
                pass

    # Проверка GRace.dbf
    for r in grace:
        race_id = clean_id(r.get("RACE_ID")).upper()
        for fn, val in r.items():
            if fn.upper() == "RACE_ID":
                continue
            sval = clean_id(val).upper()
            if len(sval) == 10 and sval.startswith("G") and sval[4:6] == "UU" and sval != "G000000000" and sval not in unit_map:
                add_issue("critical", "GRace.dbf", race_id, race_id, f"Поле {fn} расы {race_id} ссылается на несуществующего юнита {sval}.")

    # Проверка GMabi.dbf и GLabi.dbf
    for abi_fname in ("GMabi.dbf", "GLabi.dbf"):
        abi_rows = load_dbf_data(os.path.join(DBF_DIR, abi_fname))
        for r in abi_rows:
            u_ref = clean_id(r.get("UNIT_ID")).upper()
            if u_ref and u_ref not in ("G000000000", "G000UU0000") and u_ref not in unit_map:
                add_issue("warning", abi_fname, u_ref, u_ref, f"В таблице {abi_fname} осталась запись для несуществующего юнита {u_ref}.")

    # Проверка Gtransf.dbf (Призыв / Трансформация)
    gtransf_rows = load_dbf_data(os.path.join(DBF_DIR, "Gtransf.dbf"))
    transf_by_atk = {}
    for r in gtransf_rows:
        a_ref = clean_id(r.get("ATTACK_ID")).upper()
        t_ref = clean_id(r.get("TRANSF_ID")).upper()
        if a_ref and a_ref in att_map:
            transf_by_atk.setdefault(a_ref, []).append(t_ref)
        if t_ref and t_ref != "G000000000" and t_ref not in unit_map:
            add_issue("critical", "Gtransf.dbf", a_ref, a_ref, f"Атака {a_ref} призывает/превращает в несуществующего юнита {t_ref}!")
    for aid, r in att_map.items():
        if int(r.get("CLASS") or 1) in (17, 21, 22) and not transf_by_atk.get(aid):
            aname = txt_map.get(clean_id(r.get("NAME_TXT")).upper(), aid)
            add_issue("critical", "Gtransf.dbf", aid, aname, f"У атаки призыва/трансформации {aid} («{aname}») не назначен ни один юнит в Gtransf.dbf!")

    issues = plugin_loader.PLUGIN_CTX.apply_filters(
        "on_validate_db",
        issues,
        unit_map=unit_map,
        att_map=att_map,
        txt_map=txt_map,
    )
    crit_cnt = sum(1 for x in issues if x["severity"] == "critical")
    warn_cnt = sum(1 for x in issues if x["severity"] == "warning")
    return {
        "ok": True,
        "critical_count": crit_cnt,
        "warning_count": warn_cnt,
        "total_units": len(unit_map),
        "issues": issues,
    }


def launch_game_executable(exe_name):
    """Безопасно запускает Discipl2.exe или ScenEdit.exe из текущей папки игры."""
    allowed = {"discipl2.exe": "Discipl2.exe", "scenedit.exe": "ScenEdit.exe"}
    key = exe_name.strip().lower()
    if key not in allowed:
        return False, "Недопустимый исполняемый файл."

    target_name = allowed[key]
    game_dir = root_cfg.GAME_DIR
    if not os.path.isdir(game_dir):
        return False, "Папка с игрой не найдена. Сначала выберите её в правом верхнем углу."

    # Ищем файл без учёта регистра в корневой папке игры
    found_path = None
    for fname in os.listdir(game_dir):
        if fname.lower() == key:
            found_path = os.path.join(game_dir, fname)
            break

    if not found_path or not os.path.isfile(found_path):
        return False, f"Файл {target_name} не найден в папке:\n{game_dir}"

    subprocess.Popen([found_path], cwd=game_dir)
    return True, f"Запущен {target_name}"


def wait_for_server_ready(host, port, timeout=5.0):
    import socket
    import time
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.2):
                return True
        except OSError:
            time.sleep(0.05)
    return False


def launch_desktop_window(url):
    import webview
    webview.create_window(
        "D2UnitForge",
        url,
        width=1440,
        height=860,
        min_size=(1100, 700),
        background_color="#0b0b0e",
    )
    webview.start()


if __name__ == "__main__":
    if getattr(sys, "stdout", None) is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if getattr(sys, "stderr", None) is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    try:
        plugin_loader.load_all_plugins()
        root_cfg.ensure_zero_backup(root_cfg.GAME_DIR)
        batch_detach.run_detach_all_base_units(root_cfg.GAME_DIR, dry_run=False)
        RES.build_indexes()
        build_units_metadata()

        port = 8000
        server = ThreadingHTTPServer(("127.0.0.1", port), UnitForgeHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        wait_for_server_ready("127.0.0.1", port)

        url = f"http://127.0.0.1:{port}/"
        print(f"Запускаем окно программы: {url}")
        launch_desktop_window(url)
        server.shutdown()
    except Exception:
        import traceback
        err_file = os.path.join(root_cfg.BASE_DIR, "D2UnitForge_error.log")
        with open(err_file, "w", encoding="utf-8") as ef:
            ef.write(traceback.format_exc())
