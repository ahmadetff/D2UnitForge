import os
import re
import dbf
from parsers import clean_id, load_dbf_data
import config as root_cfg

MODIF_EFFECT_LABELS = {
    0: "Целей атаки",
    1: "Обзор",
    2: "Лидерство",
    3: "Точность",
    4: "Урон",
    5: "Броня",
    6: "Здоровье (HP)",
    7: "Очки движения",
    9: "Инициатива",
    10: "Тип передвижения",
    11: "Способность лидера",
    12: "Иммунитет к источнику",
    13: "Регенерация",
    14: "Иммунитет к классу",
    15: "Вампиризм",
    16: "Быстрое отступление",
    17: "Снижение стоимости",
}


def _find_file_ci(folder: str, filename: str):
    if not folder or not os.path.isdir(folder):
        return None
    target = filename.lower()
    for fn in os.listdir(folder):
        if fn.lower() == target:
            return os.path.join(folder, fn)
    return None


def _clean_d2_formatting(raw: str) -> str:
    if not raw:
        return ""
    s = str(raw).replace("\x00", "").replace("\\n", " ").replace("\n", " ").replace("\r", " ")
    s = re.sub(r"\\[fFcCtTpP][^;]*;", " ", s)
    while "  " in s:
        s = s.replace("  ", " ")
    return s.strip()


def get_unit_modif_registry(dbf_dir: str):
    """Читает реестр модификаторов из Gmodif.dbf + GmodifL.dbf + Tglobal/TApp, если есть GUmodif.dbf."""
    gumodif_path = _find_file_ci(dbf_dir, "GUmodif.dbf")
    has_gumodif = bool(gumodif_path and os.path.exists(gumodif_path))
    if not has_gumodif:
        return {
            "has_gumodif": False,
            "modifs": {},
            "options": [],
            "unit_slots": {},
        }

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
                    cleaned = _clean_d2_formatting(r.get("TEXT"))
                    if cleaned:
                        txt_map[tid] = cleaned

    gmodifl_by_id = {}
    gmodifl_path = _find_file_ci(dbf_dir, "GmodifL.dbf")
    if gmodifl_path and os.path.exists(gmodifl_path):
        for r in load_dbf_data(gmodifl_path):
            mid = clean_id(r.get("MODIF_ID")).upper()
            if mid:
                gmodifl_by_id.setdefault(mid, []).append(r)

    gumodif_rows = load_dbf_data(gumodif_path)
    used_in_units = set()
    unit_slots = {}
    for r in gumodif_rows:
        uid = clean_id(r.get("UNIT_ID")).upper()
        if not uid:
            continue
        slots = []
        for idx in range(1, 7):
            m_val = clean_id(r.get(f"MODIF_{idx}")).upper()
            if m_val and m_val != "G000000000":
                slots.append(m_val)
                used_in_units.add(m_val)
            else:
                slots.append("")
        unit_slots[uid] = slots
    modifs = {}
    gmodif_path = _find_file_ci(dbf_dir, "Gmodif.dbf")
    if gmodif_path and os.path.exists(gmodif_path):
        for r in load_dbf_data(gmodif_path):
            mid = clean_id(r.get("MODIF_ID")).upper()
            if not mid or mid == "G000000000":
                continue
            src = r.get("SOURCE")
            script_name = _clean_d2_formatting(r.get("SCRIPT"))
            desc_id = clean_id(r.get("DESC_TXT")).upper()
            desc_text = txt_map.get(desc_id, "")

            if not desc_text and mid in gmodifl_by_id:
                parts = []
                for lr in gmodifl_by_id[mid]:
                    eff_id = lr.get("EFFECT")
                    eff_lbl = MODIF_EFFECT_LABELS.get(eff_id, f"Эффект {eff_id}")
                    num_v = lr.get("NUMBER")
                    if num_v is not None and num_v != 0:
                        sign = "+" if float(num_v) > 0 else ""
                        parts.append(f"{sign}{num_v} {eff_lbl}")
                    else:
                        parts.append(eff_lbl)
                desc_text = ", ".join(parts)

            if not desc_text and script_name:
                desc_text = f"Скрипт: {script_name}"
            if not desc_text:
                desc_text = mid

            # Показываем модификаторы юнитов/лидеров (SOURCE in 0,1,2,4) или уже использованные в GUmodif
            is_unit_relevant = (src in (0, 1, 2, 4)) or (mid in used_in_units)
            if not is_unit_relevant:
                continue

            modifs[mid] = {
                "id": mid,
                "desc": desc_text,
                "script": script_name,
                "display": bool(r.get("DISPLAY") is not False),
                "in_units": mid in used_in_units,
            }

    for mid in used_in_units:
        if mid not in modifs:
            modifs[mid] = {
                "id": mid,
                "desc": mid,
                "script": "",
                "display": True,
                "in_units": True,
            }

    # Сортируем: сначала модификаторы, встречающиеся у юнитов, затем остальные по описанию
    sorted_items = sorted(
        modifs.values(),
        key=lambda x: (0 if x["in_units"] else 1, x["desc"].lower(), x["id"]),
    )
    options = [[item["id"], f"{item['desc']} [{item['id']}]"] for item in sorted_items]

    return {
        "has_gumodif": True,
        "modifs": modifs,
        "options": options,
        "unit_slots": unit_slots,
    }


def save_unit_modifs(dbf_dir: str, unit_uid: str, slots_list: list):
    """Сохраняет 6 слотов модификаторов юнита в GUmodif.dbf (или удаляет запись, если все слоты пустые)."""
    gumodif_path = _find_file_ci(dbf_dir, "GUmodif.dbf")
    if not gumodif_path or not os.path.exists(gumodif_path):
        return

    u_low = unit_uid.strip().lower()
    cleaned_slots = []
    for i in range(6):
        val = ""
        if isinstance(slots_list, list) and i < len(slots_list):
            val = clean_id(slots_list.at(i) if hasattr(slots_list, "at") else next(iter(slots_list[i:i+1]), "")).lower()
        cleaned_slots.append(val if (val and val != "g000000000") else "")

    has_any = any(bool(s) for s in cleaned_slots)

    tbl = dbf.Table(gumodif_path, codepage="cp866")
    tbl.open(mode=dbf.READ_WRITE)
    target_rec = None
    for rec in tbl:
        if str(rec["UNIT_ID"]).strip().lower() == u_low:
            target_rec = rec
            break

    if not has_any:
        if target_rec is not None:
            dbf.delete(target_rec)
            tbl.pack()
    else:
        row_data = {
            "MODIF_1": cleaned_slots[0],
            "MODIF_2": cleaned_slots[1],
            "MODIF_3": cleaned_slots[2],
            "MODIF_4": cleaned_slots[3],
            "MODIF_5": cleaned_slots[4],
            "MODIF_6": cleaned_slots[5],
        }
        if target_rec is not None:
            dbf.write(target_rec, **row_data)
        else:
            row_data["UNIT_ID"] = u_low
            tbl.append(row_data)

    tbl.close()
    root_cfg.ensure_dbf_integrity(gumodif_path)
