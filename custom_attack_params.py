import os
import dbf
from parsers import clean_id, load_dbf_data
import config as root_cfg

EXT_ATTACK_COLS = ("CRIT_DAM", "CRIT_POWER", "DAM_RATIO", "DR_REPEAT", "DAM_SPLIT")


def _find_file_ci(folder: str, filename: str):
    if not folder or not os.path.isdir(folder):
        return None
    target = filename.lower()
    for fn in os.listdir(folder):
        if fn.lower() == target:
            return os.path.join(folder, fn)
    return None


def get_attack_ext_info(dbf_dir: str) -> dict:
    """Проверяет наличие расширенных колонок крита/сплеша в Gattacks.dbf."""
    gatk_path = _find_file_ci(dbf_dir, "Gattacks.dbf")
    if not gatk_path or not os.path.exists(gatk_path):
        return {"has_ext_attack_cols": False, "cols": []}

    try:
        tbl = dbf.Table(gatk_path, codepage="cp866")
        tbl.open(mode=dbf.READ_ONLY)
        fields = [f.upper() for f in tbl.field_names]
        tbl.close()
    except Exception:
        return {"has_ext_attack_cols": False, "cols": []}

    present = [c for c in EXT_ATTACK_COLS if c in fields]
    return {
        "has_ext_attack_cols": len(present) > 0,
        "cols": present,
    }


def extract_ext_attack_fields(atk_row: dict) -> dict:
    """Извлекает значения CRIT_DAM, CRIT_POWER, DAM_RATIO, DR_REPEAT, DAM_SPLIT из строки Gattacks.dbf."""
    if not atk_row:
        return {}
    out = {}
    if "CRIT_POWER" in atk_row:
        out["crit_power"] = int(atk_row.get("CRIT_POWER") or 0)
    if "CRIT_DAM" in atk_row:
        out["crit_dam"] = int(atk_row.get("CRIT_DAM") or 0)
    if "DAM_RATIO" in atk_row:
        raw_dr = atk_row.get("DAM_RATIO")
        out["dam_ratio"] = 100 if raw_dr is None else int(raw_dr)
    if "DR_REPEAT" in atk_row:
        out["dr_repeat"] = bool(atk_row.get("DR_REPEAT"))
    if "DAM_SPLIT" in atk_row:
        out["dam_split"] = bool(atk_row.get("DAM_SPLIT"))
    return out


def apply_ext_attack_fields_to_record(rec, atk_payload: dict, field_names_upper: set):
    """Записывает расширенные поля крита/сплеша в открытую запись Gattacks.dbf."""
    if not atk_payload:
        return
    updates = {}
    if "CRIT_POWER" in field_names_upper and "crit_power" in atk_payload:
        updates["CRIT_POWER"] = max(0, min(100, int(atk_payload.get("crit_power") or 0)))
    if "CRIT_DAM" in field_names_upper and "crit_dam" in atk_payload:
        updates["CRIT_DAM"] = max(0, min(999, int(atk_payload.get("crit_dam") or 0)))
    if "DAM_RATIO" in field_names_upper and "dam_ratio" in atk_payload:
        raw_dr = atk_payload.get("dam_ratio")
        updates["DAM_RATIO"] = max(0, min(999, 100 if raw_dr is None else int(raw_dr)))
    if "DR_REPEAT" in field_names_upper and "dr_repeat" in atk_payload:
        updates["DR_REPEAT"] = bool(atk_payload.get("dr_repeat"))
    if "DAM_SPLIT" in field_names_upper and "dam_split" in atk_payload:
        updates["DAM_SPLIT"] = bool(atk_payload.get("dam_split"))
    if updates:
        dbf.write(rec, **updates)
