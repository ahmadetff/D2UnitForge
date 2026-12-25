from parsers import clean_id


def _norm_val(val):
    if val is None or val is False:
        return None
    if val is True:
        return True
    if isinstance(val, (int, float)):
        return None if val == 0 else val
    if isinstance(val, list):
        return [_norm_val(x) for x in val]
    if isinstance(val, dict):
        return {str(k).upper(): _norm_val(v) for k, v in val.items()}
    s = str(val).strip()
    low = s.lower()
    if low in ("", "none", "0", "g000000000", "x000000000"):
        return None
    if low == "t":
        return True
    if low == "f":
        return None
    if s.startswith("g") and ":" in s:
        head = s.split(":", 1)[0][1:]
        if head.isdigit():
            num = int(head)
            return None if num == 0 else num
    if s.lstrip("-").isdigit():
        num = int(s)
        return None if num == 0 else num
    return low


def _dict_diff_keys(before_map, after_map, ignore_keys=()):
    skip = {str(k).upper() for k in ignore_keys}
    b_norm = {str(k).upper(): _norm_val(v) for k, v in (before_map or {}).items()}
    a_norm = {str(k).upper(): _norm_val(v) for k, v in (after_map or {}).items()}
    return [k for k, new_v in a_norm.items() if k not in skip and b_norm.get(key := k) != new_v]


def _dict_changed(before_map, after_map, ignore_keys=()):
    return bool(_dict_diff_keys(before_map, after_map, ignore_keys=ignore_keys))


def build_overwrite_diff_plan(
    dbf_dir, src_uid, src_row, payload, cached_unit, txt_by_id, gattacks_rows, gunits_rows, resolve_donors_fn=None
):
    """Универсальный детектор изменений для mode == 'overwrite' без хардкода имён колонок."""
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
    raw_before = dict(src_row or {})
    raw_before.update((cached_unit or {}).get("raw_dbf") or {})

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

        cached_atks = (cached_unit or {}).get("attacks") or []
        old_atk = dict(db_a)
        if idx < len(cached_atks) and isinstance(cached_atks[idx], dict):
            old_atk.update(cached_atks[idx])

        atk_skip = ("alt_attack_data", "initiative", "reach_id") if idx == 1 else ("alt_attack_data",)
        if _dict_changed(old_atk, a_edit, ignore_keys=atk_skip):
            plan["need_gattacks"] = True
            if _norm_val(a_edit.get("name")) != _norm_val(old_atk.get("name")):
                plan["need_tglobal"] = True
            plan["reasons"].append(f"Параметры атаки #{idx + 1}")

        if isinstance(a_edit.get("alt_attack_data"), dict):
            if _dict_changed(old_atk.get("alt_attack_data") or {}, a_edit["alt_attack_data"]):
                plan["need_gattacks"] = True
                plan["need_tglobal"] = True
                plan["reasons"].append("Альтернативная атака")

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

    if adv_dbf.get("cda_manual"):
        plan["need_gunits"] = True
        plan["reasons"].append("Ручной прирост уровня (CDA)")

    adv_skip = ["CAN_FLY", "CDA_MANUAL", "CDA_CUSTOM"]
    if not adv_dbf.get("cda_manual"):
        adv_skip.extend(["CDA1", "CDA2"])
    diff_keys = _dict_diff_keys(raw_before, adv_dbf, ignore_keys=adv_skip)
    if any(_norm_val(a) != _norm_val(b) for a, b in unit_checks) or diff_keys:
        plan["need_gunits"] = True
        detail = f" ({', '.join(diff_keys)})" if diff_keys else " (базовые поля)"
        plan["reasons"].append(f"Характеристики в Gunits.dbf{detail}")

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
