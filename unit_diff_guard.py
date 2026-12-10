from parsers import clean_id


def _parse_gold(val):
    if isinstance(val, int):
        return val
    s = str(val or "").strip()
    for part in s.split(":"):
        if part.startswith("g") and part[1:].isdigit():
            return int(part[1:])
    return 0


def build_overwrite_diff_plan(
    dbf_dir, src_uid, src_row, payload, cached_unit, txt_by_id, gattacks_rows, gunits_rows, resolve_donors_fn=None
):
    """
    Глобальный анализатор изменений для режима mode == 'overwrite'.
    Определяет, какие именно таблицы DBF и медиа-архивы реально затронуты правкой.
    """
    plan = {
        "has_any_change": False,
        "need_tglobal": False,
        "need_gattacks": False,
        "need_gunits": False,
        "need_gimmu": False,
        "need_gumodif": False,
        "need_gmabi": False,
        "changed_media": {},
        "reasons": [],
    }

    new_name = str(payload.get("name", "")).strip()
    new_desc = str(payload.get("desc", "")).strip()
    old_name = txt_by_id.get(clean_id(src_row.get("NAME_TXT")).lower(), "")
    old_desc = txt_by_id.get(clean_id(src_row.get("DESC_TXT")).lower(), "")
    if new_name != old_name or new_desc != old_desc:
        plan["need_tglobal"] = True
        plan["need_gunits"] = True
        plan["reasons"].append("Текст (имя/описание)")

    # Проверка атак
    att_by_id = {clean_id(r.get("ATT_ID")).lower(): r for r in gattacks_rows if clean_id(r.get("ATT_ID"))}
    attacks_in = payload.get("attacks") or []
    old_aids = [
        clean_id(src_row.get("ATTACK_ID")).lower() or "g000000000",
        clean_id(src_row.get("ATTACK2_ID")).lower() or "g000000000",
    ]
    new_aids = ["g000000000", "g000000000"]

    for idx, a_edit in enumerate(attacks_in[:2]):
        if not isinstance(a_edit, dict):
            continue
        aid = str(a_edit.get("id") or "").strip().lower()
        if not aid or aid == "g000000000":
            continue
        new_aids[idx] = aid
        db_a = att_by_id.get(aid)
        if not db_a:
            plan["need_gattacks"] = True
            plan["reasons"].append(f"Новая атака #{idx + 1}")
            continue

        old_aname = txt_by_id.get(clean_id(db_a.get("NAME_TXT")).lower(), "")
        new_aname = str(a_edit.get("name") or "").strip()
        if new_aname and new_aname != old_aname:
            plan["need_gattacks"] = True
            plan["need_tglobal"] = True
            plan["reasons"].append(f"Имя атаки #{idx + 1}")

        is_heal = (a_edit.get("val_label") == "Лечение")
        new_val = int(a_edit.get("val_num") or 0)
        old_val = int(db_a.get("QTY_HEAL") or 0) if is_heal else int(db_a.get("QTY_DAM") or 0)
        old_is_heal = int(db_a.get("QTY_HEAL") or 0) > 0

        init_src = attacks_in[0] if (idx == 1 and isinstance(attacks_in[0], dict)) else a_edit
        rch_src = attacks_in[0] if (idx == 1 and isinstance(attacks_in[0], dict)) else a_edit

        checks = [
            (int(a_edit.get("power_num") if a_edit.get("power_num") is not None else (db_a.get("POWER") or 80)), int(db_a.get("POWER") or 80)),
            (new_val, old_val),
            (bool(is_heal), bool(old_is_heal)),
            (int(init_src.get("initiative") if init_src.get("initiative") is not None else (db_a.get("INITIATIVE") or 50)), int(db_a.get("INITIATIVE") or 50)),
            (int(a_edit.get("source_id") if a_edit.get("source_id") is not None else (db_a.get("SOURCE") or 0)), int(db_a.get("SOURCE") or 0)),
            (int(rch_src.get("reach_id") if rch_src.get("reach_id") is not None else (db_a.get("REACH") or 3)), int(db_a.get("REACH") or 3)),
        ]
        if "atk_class" in a_edit and a_edit["atk_class"] is not None:
            checks.append((int(a_edit["atk_class"]), int(db_a.get("CLASS") or 1)))
        if "atk_level" in a_edit and a_edit["atk_level"] is not None:
            cur_cls_chk = int(a_edit.get("atk_class") if a_edit.get("atk_class") is not None else (db_a.get("CLASS") or 1))
            if cur_cls_chk != 11:
                checks.append((int(a_edit["atk_level"]), int(db_a.get("LEVEL") or 1)))
        if "infinite" in a_edit and a_edit["infinite"] is not None:
            checks.append((bool(a_edit.get("infinite")), bool(db_a.get("INFINITE") in (True, "T", "t", 1))))
        if "crit_hit" in a_edit and a_edit["crit_hit"] is not None:
            checks.append((bool(a_edit.get("crit_hit")), bool(db_a.get("CRIT_HIT") in (True, "T", "t", 1))))
        if idx == 0 and "alt_attack" in a_edit:
            new_alt = str(a_edit.get("alt_attack") or "").strip().lower() or "g000000000"
            old_alt = clean_id(db_a.get("ALT_ATTACK")).lower() or "g000000000"
            checks.append((new_alt, old_alt))
        for w_key, w_col in (("ward1", "WARD1"), ("ward2", "WARD2"), ("ward3", "WARD3"), ("ward4", "WARD4")):
            if w_key in a_edit:
                checks.append((
                    str(a_edit.get(w_key) or "").strip().upper(),
                    str(db_a.get(w_col) or "").strip().upper(),
                ))

        for ext_key, ext_col, def_v in (
            ("crit_power", "CRIT_POWER", 0),
            ("crit_dam", "CRIT_DAM", 0),
            ("dam_ratio", "DAM_RATIO", 100),
        ):
            if ext_key in a_edit and a_edit[ext_key] is not None and ext_col in db_a:
                checks.append((int(a_edit[ext_key]), int(db_a.get(ext_col) if db_a.get(ext_col) is not None else def_v)))

        for ext_bkey, ext_bcol in (("dr_repeat", "DR_REPEAT"), ("dam_split", "DAM_SPLIT")):
            if ext_bkey in a_edit and a_edit[ext_bkey] is not None and ext_bcol in db_a:
                checks.append((bool(a_edit[ext_bkey]), bool(db_a.get(ext_bcol) in (True, "T", "t", 1))))

        if idx == 0 and isinstance(a_edit.get("alt_attack_data"), dict):
            old_alt_d = ((cached_unit or {}).get("attacks") or [{}])[0].get("alt_attack_data") or {}
            new_alt_d = a_edit["alt_attack_data"]
            for ak in ("name", "val_label", "val_num", "power_num", "source_id", "reach_id", "atk_class", "atk_level", "infinite", "crit_hit", "ward1", "ward2", "ward3", "ward4", "crit_power", "crit_dam", "dam_ratio", "dr_repeat", "dam_split", "transf_units"):
                if ak in new_alt_d and new_alt_d[ak] != old_alt_d.get(ak):
                    plan["need_gattacks"] = True
                    plan["need_tglobal"] = True
                    plan["reasons"].append("Альтернативная атака")
                    break

        if "transf_units" in a_edit:
            old_tr = ((cached_unit or {}).get("attacks") or [{}])[idx].get("transf_units") if idx < len((cached_unit or {}).get("attacks") or []) else []
            new_tr = [str(u).strip().upper() for u in (a_edit.get("transf_units") or []) if str(u).strip()]
            old_tr_up = [str(u).strip().upper() for u in (old_tr or []) if str(u).strip()]
            if new_tr != old_tr_up:
                plan["need_gattacks"] = True
                plan["reasons"].append(f"Призыв/превращение #{idx + 1}")

        if any(a != b for a, b in checks):
            plan["need_gattacks"] = True
            plan["reasons"].append(f"Параметры атаки #{idx + 1}")

    if new_aids != old_aids or plan["need_gattacks"]:
        plan["need_gunits"] = True
        if new_aids != old_aids:
            plan["reasons"].append("Слоты атак юнита")
    # Проверка базовых и расширенных статов в Gunits.dbf
    adv_dbf = payload.get("adv_dbf") or {}
    leader_in = payload.get("leader_stats") or {}
    unit_checks = [
        (int(payload.get("level") or 1), int(src_row.get("LEVEL") or 1)),
        (int(payload.get("hp") or 1), int(src_row.get("HIT_POINT") or 1)),
        (int(payload.get("armor") or 0), int(src_row.get("ARMOR") or 0)),
    ]
    new_xp = int(payload.get("xp_next") or 0)
    if new_xp > 0:
        unit_checks.append((new_xp, int(src_row.get("XP_NEXT") or 0)))

    if int(src_row.get("UNIT_CAT") or 0) == 2 and leader_in:
        if "leadership" in leader_in and leader_in["leadership"] is not None:
            unit_checks.append((int(leader_in["leadership"]), int(src_row.get("LEADERSHIP") or 3)))
        if "move" in leader_in and leader_in["move"] is not None:
            unit_checks.append((int(leader_in["move"]), int(src_row.get("MOVE") or 20)))
        if "scout" in leader_in and leader_in["scout"] is not None:
            unit_checks.append((int(leader_in["scout"]), int(src_row.get("SCOUT") or 0)))

    if adv_dbf:
        if adv_dbf.get("RACE_ID"):
            unit_checks.append((str(adv_dbf["RACE_ID"]).strip().lower(), clean_id(src_row.get("RACE_ID")).lower()))
        for ic in ("UNIT_CAT", "BRANCH", "SUBRACE", "DEATH_ANIM", "REGEN", "XP_KILLED"):
            if ic in adv_dbf and adv_dbf[ic] is not None:
                unit_checks.append((int(adv_dbf[ic]), int(src_row.get(ic) or 0)))
        if "DYN_UPG_LV" in adv_dbf and adv_dbf["DYN_UPG_LV"] is not None:
            unit_checks.append((int(adv_dbf["DYN_UPG_LV"]), int(src_row.get("DYN_UPG_LV") or 10)))
        for bc in ("SIZE_SMALL", "ATCK_TWICE", "WATER_ONLY"):
            if bc in adv_dbf and adv_dbf[bc] is not None:
                unit_checks.append((bool(adv_dbf[bc]), bool(src_row.get(bc) in (True, "T", "t", 1))))
        for c_col, g_key in [("ENROLL_C", "ENROLL_GOLD"), ("REVIVE_C", "REVIVE_GOLD"), ("HEAL_C", "HEAL_GOLD"), ("TRAINING_C", "TRAIN_GOLD")]:
            if g_key in adv_dbf and adv_dbf[g_key] is not None:
                unit_checks.append((int(adv_dbf[g_key]), _parse_gold(src_row.get(c_col))))
        if adv_dbf.get("cda_manual"):
            plan["need_gunits"] = True
            plan["reasons"].append("Ручной прирост уровня (CDA)")
        else:
            for dc in ("DYN_UPG1", "DYN_UPG2"):
                if dc in adv_dbf:
                    nv = str(adv_dbf.get(dc) or "").strip().lower() or "g000000000"
                    ov = clean_id(src_row.get(dc)).lower() or "g000000000"
                    unit_checks.append((nv, ov))

    if any(a != b for a, b in unit_checks):
        plan["need_gunits"] = True
        plan["reasons"].append("Характеристики в Gunits.dbf")

    # Проверка иммунитетов (Gimmu / GimmuC)
    immu_map_in = payload.get("immu_map") or {}
    immu_cls_in = payload.get("immu_class_map")
    norm_new_src = {int(k): int(v) for k, v in immu_map_in.items() if int(v or 1) in (2, 3)}
    norm_old_src = {int(k): int(v) for k, v in ((cached_unit or {}).get("immu_map") or {}).items() if int(v or 1) in (2, 3)}
    norm_new_cls = {int(k): int(v) for k, v in immu_cls_in.items() if int(v or 1) in (2, 3)} if immu_cls_in is not None else None
    norm_old_cls = {int(k): int(v) for k, v in ((cached_unit or {}).get("immu_class_map") or {}).items() if int(v or 1) in (2, 3)}
    if norm_new_src != norm_old_src or (norm_new_cls is not None and norm_new_cls != norm_old_cls):
        plan["need_gimmu"] = True
        plan["reasons"].append("Иммунитеты/стойкости")

    # Проверка модификаторов (GUmodif)
    if "unit_modifs" in payload:
        new_m = [(str(x or "").strip().upper() if str(x or "").strip().upper() != "G000000000" else "") for x in (payload.get("unit_modifs") or [])][:6]
        while len(new_m) < 6:
            new_m.append("")
        old_m = [(str(x or "").strip().upper() if str(x or "").strip().upper() != "G000000000" else "") for x in ((cached_unit or {}).get("unit_modifs") or [])][:6]
        while len(old_m) < 6:
            old_m.append("")
        if new_m != old_m:
            plan["need_gumodif"] = True
            plan["reasons"].append("Модификаторы (GUmodif)")

    # Проверка полёта (GMabi)
    if adv_dbf and "CAN_FLY" in adv_dbf:
        can_fly = bool(adv_dbf.get("CAN_FLY"))
        old_fly = bool(((cached_unit or {}).get("raw_dbf") or {}).get("CAN_FLY"))
        if can_fly != old_fly:
            plan["need_gmabi"] = True
            plan["reasons"].append("Полёт (GMabi)")

    # Проверка медиа-доноров (только реально изменённые селекторы!)
    assets = payload.get("assets")
    if isinstance(assets, dict):
        cur_raw = (cached_unit or {}).get("raw_dbf") or {}
        src_up = src_uid.upper()
        base_up = clean_id(src_row.get("BASE_UNIT")).upper()
        if not base_up or base_up == "G000000000":
            base_up = src_up
        cur_port = str(cur_raw.get("port_donor") or base_up).upper()
        cur_bat = str(cur_raw.get("bat_donor") or base_up).upper()
        cur_snd = str(cur_raw.get("voice_donor") or src_up).upper()

        was_ldr = int(src_row.get("UNIT_CAT") or 0) == 2
        now_ldr = int((adv_dbf.get("UNIT_CAT") if adv_dbf and "UNIT_CAT" in adv_dbf else src_row.get("UNIT_CAT")) or 0) == 2
        became_leader = (not was_ldr) and now_ldr

        resolved = {}
        if callable(resolve_donors_fn):
            try:
                resolved = resolve_donors_fn(
                    gunits_rows, src_up, base_up, is_leader=now_ldr, race_id=clean_id(src_row.get("RACE_ID")).upper()
                ) or {}
            except Exception:
                resolved = {}

        defaults_by_key = {
            "iso": set() if became_leader else {src_up, base_up, cur_bat, cur_port, str(resolved.get("iso") or "").upper()},
            "battle": {src_up, base_up, cur_bat, str(resolved.get("battle") or "").upper()},
            "face": {src_up, base_up, cur_port, str(resolved.get("face") or "").upper()},
            "sound": {src_up, base_up, cur_snd, str(resolved.get("sound_wdt") or "").upper(), str(resolved.get("sound_wdb") or "").upper(), ""},
        }
        for m_key in ("iso", "battle", "face", "sound"):
            req_val = str(assets.get(m_key) or "").strip().upper()
            if req_val and req_val not in defaults_by_key[m_key]:
                plan["changed_media"][m_key] = req_val
                plan["need_gunits"] = True
                plan["reasons"].append(f"Графика/звук ({m_key}: {req_val})")

    affected = []
    if plan["need_tglobal"]:
        affected.append("Globals/Tglobal.dbf")
    if plan["need_gattacks"]:
        affected.extend(["Globals/Gattacks.dbf", "Globals/Gtransf.dbf"])
    if plan["need_gunits"]:
        affected.extend(["Globals/Gunits.dbf", "Globals/GDynUpgr.DBF"])
    if plan["need_gimmu"]:
        affected.extend(["Globals/Gimmu.dbf", "Globals/GimmuC.dbf"])
    if plan["need_gumodif"]:
        affected.append("Globals/GUmodif.dbf")
    if plan["need_gmabi"]:
        affected.append("Globals/GMabi.dbf")
    cm = plan["changed_media"]
    if cm.get("face"):
        affected.extend(["Imgs/Faces.ff", "Imgs/Events.ff"])
    if cm.get("battle"):
        affected.append("Imgs/BatUnits.ff")
    if cm.get("iso"):
        affected.append("Imgs/ISOUnit.ff")
    if cm.get("sound"):
        affected.append("Sounds/Battle.wdt")
        target_cat = int((payload.get("adv_dbf") or {}).get("UNIT_CAT") if (payload.get("adv_dbf") and "UNIT_CAT" in payload["adv_dbf"]) else (src_row.get("UNIT_CAT") or 0))
        if target_cat == 2:
            affected.append("Sounds/Midgard.wdb")

    plan["affected_files"] = affected
    plan["has_any_change"] = bool(affected)
    return plan
