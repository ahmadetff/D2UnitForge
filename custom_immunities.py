import os
import dbf
from parsers import clean_id, load_dbf_data
import config as root_cfg

VANILLA_SOURCE_LABELS = {
    0: "Оружие",
    1: "Разум",
    2: "Жизнь",
    3: "Смерть",
    4: "Огонь",
    5: "Вода",
    6: "Земля",
    7: "Воздух",
}

LATTS_TEXT_FALLBACKS = {
    "L_WEAPON": "Оружие",
    "L_MIND": "Разум",
    "L_LIFE": "Жизнь",
    "L_DEATH": "Смерть",
    "L_FIRE": "Огонь",
    "L_WATER": "Вода",
    "L_EARTH": "Земля",
    "L_AIR": "Воздух",
    "L_MAGIC": "Магия",
}

LATTC_LABELS = {
    1: "Повреждение",
    2: "Истощение",
    3: "Паралич",
    6: "Исцеление",
    7: "Страх",
    8: "Увеличение урона",
    9: "Окаменение",
    10: "Снижение урона",
    11: "Снижение инициативы",
    12: "Яд",
    13: "Обморожение",
    14: "Воскрешение",
    15: "Выпить жизнь",
    16: "Лечение",
    17: "Призыв",
    18: "Понизить уровень",
    19: "Прибавить атаку",
    20: "Двойник",
    21: "Превратить себя",
    22: "Превратить другого",
    23: "Ожог",
    24: "Защита от стихий",
    25: "Разбить броню",
}

# Строгий эталон чистой ванили Disciples 2 ROTE
VANILLA_SOURCE_IDS = {0, 1, 2, 3, 4, 5, 6, 7}
VANILLA_CLASS_IMMU_IDS = {1, 2, 3, 7, 9}
NON_RESISTABLE_CLASS_IDS = {6, 8, 14, 16, 17, 19, 21, 24}


def _find_file_ci(folder: str, filename: str):
    if not folder or not os.path.isdir(folder):
        return None
    target = filename.lower()
    for fn in os.listdir(folder):
        if fn.lower() == target:
            return os.path.join(folder, fn)
    return None


def get_immunity_registry(dbf_dir: str):
    """Читает источники из LattS.dbf и классы атак из LattC.dbf + проверяет отклонение от ванильного эталона."""
    txt_map = {}
    game_root = os.path.dirname(os.path.normpath(dbf_dir or ""))
    for txt_dbf in (
        _find_file_ci(dbf_dir, "Tglobal.dbf"),
        _find_file_ci(os.path.join(game_root, "Interf"), "TApp.dbf"),
        _find_file_ci(os.path.join(game_root, "Interf"), "TAppEdit.DBF"),
    ):
        if txt_dbf and os.path.exists(txt_dbf):
            for r in load_dbf_data(txt_dbf):
                tid = clean_id(r.get("TXT_ID") or r.get("TEXT_ID")).upper()
                if tid and tid not in txt_map:
                    val = str(r.get("TEXT", "")).replace("\\n", " ").strip()
                    if val:
                        txt_map[tid] = val

    sources = dict(VANILLA_SOURCE_LABELS)
    latts_path = _find_file_ci(dbf_dir, "LattS.dbf")
    if latts_path:
        for r in load_dbf_data(latts_path):
            if r.get("ID") is None:
                continue
            sid = int(r["ID"])
            name_ref = clean_id(r.get("NAME_TXT")).upper()
            raw_code = str(r.get("TEXT") or "").strip().upper()
            if name_ref and name_ref in txt_map and txt_map[name_ref]:
                sources[sid] = txt_map[name_ref]
            elif sid in VANILLA_SOURCE_LABELS:
                sources[sid] = VANILLA_SOURCE_LABELS[sid]
            elif raw_code in LATTS_TEXT_FALLBACKS:
                sources[sid] = LATTS_TEXT_FALLBACKS[raw_code]
            else:
                sources[sid] = raw_code or f"Источник {sid}"

    gimmuc_path = _find_file_ci(dbf_dir, "GimmuC.dbf")
    gimmuc_rows = load_dbf_data(gimmuc_path) if (gimmuc_path and os.path.exists(gimmuc_path)) else []

    # Проверяем отклонение от ванильного эталона: есть ли источники вне {0..7} или классы в GimmuC вне {1, 2, 3, 7, 9}
    has_non_vanilla_sources = any(sid not in VANILLA_SOURCE_IDS for sid in sources.keys())
    has_non_vanilla_classes = any(
        clean_id(r.get("UNIT_ID"))
        and int(r.get("IMMUNECAT") or 0) in (2, 3)
        and int(r.get("IMMUNITY") or 0) not in VANILLA_CLASS_IMMU_IDS
        for r in gimmuc_rows
    )
    is_modded = bool(has_non_vanilla_sources or has_non_vanilla_classes)
    has_gimmuc = bool(gimmuc_path and os.path.exists(gimmuc_path))

    classes = {}
    if has_gimmuc:
        if not is_modded:
            for cid in sorted(VANILLA_CLASS_IMMU_IDS):
                classes[cid] = LATTC_LABELS.get(cid, f"Класс {cid}")
        else:
            lattc_path = _find_file_ci(dbf_dir, "LattC.dbf")
            lattc_names = {}
            available_cids = set(VANILLA_CLASS_IMMU_IDS)
            if lattc_path:
                for r in load_dbf_data(lattc_path):
                    if r.get("ID") is None:
                        continue
                    cid = int(r["ID"])
                    if cid in NON_RESISTABLE_CLASS_IDS:
                        continue
                    available_cids.add(cid)
                    nt = clean_id(r.get("NAME_TXT")).upper()
                    raw_code = str(r.get("TEXT") or "").strip()
                    if nt and nt in txt_map and txt_map[nt]:
                        lattc_names[cid] = txt_map[nt]
                    elif cid in LATTC_LABELS:
                        lattc_names[cid] = LATTC_LABELS[cid]
                    elif raw_code:
                        lattc_names[cid] = raw_code

            for r in gimmuc_rows:
                if r.get("IMMUNITY") is not None:
                    try:
                        cid = int(r["IMMUNITY"])
                        if cid not in NON_RESISTABLE_CLASS_IDS:
                            available_cids.add(cid)
                    except (ValueError, TypeError):
                        pass

            for cid in sorted(available_cids):
                classes[cid] = lattc_names.get(cid) or LATTC_LABELS.get(cid, f"Класс атаки {cid}")

    return {
        "sources": sources,
        "classes": classes,
        "has_gimmuc": has_gimmuc,
        "source_options": [[sid, sources[sid]] for sid in sorted(sources.keys())],
        "class_options": [[cid, classes[cid]] for cid in sorted(classes.keys())],
    }


def load_unit_immunities(dbf_dir: str, reg: dict):
    """Раздельно читает Gimmu.dbf (источники) и GimmuC.dbf (классы атак)."""
    sources_map = reg["sources"]
    classes_map = reg["classes"]

    src_labels_by_u = {}
    src_wards_by_u = {}
    src_raw_by_u = {}

    gimmu_path = _find_file_ci(dbf_dir, "Gimmu.dbf")
    if gimmu_path:
        for row in load_dbf_data(gimmu_path):
            u_id = clean_id(row.get("UNIT_ID")).upper()
            if not u_id:
                continue
            try:
                sid = int(row.get("IMMUNITY"))
                cat = int(row.get("IMMUNECAT"))
            except (ValueError, TypeError):
                continue
            lbl = sources_map.get(sid, f"Источник {sid}")
            if cat == 3:
                src_labels_by_u.setdefault(u_id, []).append(lbl)
                src_raw_by_u.setdefault(u_id, {})[sid] = 3
            elif cat == 2:
                src_wards_by_u.setdefault(u_id, []).append(lbl)
                src_raw_by_u.setdefault(u_id, {})[sid] = 2

    cls_labels_by_u = {}
    cls_wards_by_u = {}
    cls_raw_by_u = {}

    gimmuc_path = _find_file_ci(dbf_dir, "GimmuC.dbf")
    if gimmuc_path:
        for row in load_dbf_data(gimmuc_path):
            u_id = clean_id(row.get("UNIT_ID")).upper()
            if not u_id:
                continue
            try:
                cid = int(row.get("IMMUNITY"))
                cat = int(row.get("IMMUNECAT"))
            except (ValueError, TypeError):
                continue
            if cid not in classes_map:
                continue
            lbl = classes_map[cid]
            if cat == 3:
                cls_labels_by_u.setdefault(u_id, []).append(lbl)
                cls_raw_by_u.setdefault(u_id, {})[cid] = 3
            elif cat == 2:
                cls_wards_by_u.setdefault(u_id, []).append(lbl)
                cls_raw_by_u.setdefault(u_id, {})[cid] = 2

    return {
        "src_immu_labels": src_labels_by_u,
        "src_ward_labels": src_wards_by_u,
        "src_raw": src_raw_by_u,
        "cls_immu_labels": cls_labels_by_u,
        "cls_ward_labels": cls_wards_by_u,
        "cls_raw": cls_raw_by_u,
    }


def save_unit_immunities(dbf_dir: str, unit_uid: str, immu_sources: dict, immu_classes: dict):
    """Записывает сопротивления к источникам в Gimmu.dbf и к классам атак в GimmuC.dbf."""
    u_low = unit_uid.strip().lower()

    gimmu_path = _find_file_ci(dbf_dir, "Gimmu.dbf")
    if gimmu_path and os.path.exists(gimmu_path):
        t_im = dbf.Table(gimmu_path, codepage="cp866")
        t_im.open(mode=dbf.READ_WRITE)
        had_del = False
        for rec in t_im:
            if str(rec["UNIT_ID"]).strip().lower() == u_low:
                dbf.delete(rec)
                had_del = True
        if had_del:
            t_im.pack()
        for sid_str, cat_val in (immu_sources or {}).items():
            c_int = int(cat_val or 1)
            s_int = int(sid_str)
            if c_int in (2, 3):
                t_im.append({"UNIT_ID": u_low, "IMMUNITY": s_int, "IMMUNECAT": c_int})
        t_im.close()
        root_cfg.ensure_dbf_integrity(gimmu_path)

    gimmuc_path = _find_file_ci(dbf_dir, "GimmuC.dbf")
    if gimmuc_path and os.path.exists(gimmuc_path) and immu_classes is not None:
        t_imc = dbf.Table(gimmuc_path, codepage="cp866")
        t_imc.open(mode=dbf.READ_WRITE)
        had_del_c = False
        for rec in t_imc:
            if str(rec["UNIT_ID"]).strip().lower() == u_low:
                dbf.delete(rec)
                had_del_c = True
        if had_del_c:
            t_imc.pack()
        for cid_str, cat_val in (immu_classes or {}).items():
            c_int = int(cat_val or 1)
            cls_int = int(cid_str)
            if c_int in (2, 3):
                t_imc.append({"UNIT_ID": u_low, "IMMUNITY": cls_int, "IMMUNECAT": c_int})
        t_imc.close()
        root_cfg.ensure_dbf_integrity(gimmuc_path)
