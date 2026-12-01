import os
import dbf

BASE_REACH_NAMES = {
    1: "Все воины",
    2: "Любой воин",
    3: "Соседний воин",
}
BASE_REACH_TARGETS = {
    1: "6",
    2: "1",
    3: "1",
}

_CACHE = {
    "dbf_dir": "",
    "is_extended": False,
    "names": dict(BASE_REACH_NAMES),
    "targets": dict(BASE_REACH_TARGETS),
    "valid_ids": {1, 2, 3},
}


def _read_dbf_rows(filepath: str) -> list[dict]:
    if not filepath or not os.path.exists(filepath):
        return []
    try:
        tbl = dbf.Table(filepath, codepage="cp866")
        tbl.open(mode=dbf.READ_ONLY)
        rows = [{f: r[f] for f in tbl.field_names} for r in tbl if not dbf.is_deleted(r)]
        tbl.close()
        return rows
    except Exception:
        return []


def _clean_str(val) -> str:
    if val is None:
        return ""
    return str(val).replace("\x00", "").strip()


def _format_tapp_text(raw_text: str) -> str:
    txt = _clean_str(raw_text).replace("\\n", " ").replace("\n", " ").replace("\r", " ")
    while "  " in txt:
        txt = txt.replace("  ", " ")
    return txt


def get_reach_registry(dbf_dir: str, force_reload: bool = False) -> dict:
    """
    Автоматически определяет наличие нестандартных зон поражения (REACH > 3 в Gattacks.dbf или ID > 3 в LAttR.dbf).
    Для ванильной игры возвращает только {1, 2, 3}.
    Для модов (SemgaMod / mss32) подтягивает русские названия и число целей из LAttR.dbf + Interf/TApp.dbf.
    """
    norm_dir = os.path.normpath(dbf_dir or "")
    if not force_reload and _CACHE["dbf_dir"] == norm_dir and _CACHE["names"]:
        return _CACHE

    names = dict(BASE_REACH_NAMES)
    targets = dict(BASE_REACH_TARGETS)
    valid_ids = {1, 2, 3}
    is_extended = False

    if not norm_dir or not os.path.isdir(norm_dir):
        _CACHE.update({"dbf_dir": norm_dir, "is_extended": False, "names": names, "targets": targets, "valid_ids": valid_ids})
        return _CACHE

    gattacks_rows = _read_dbf_rows(os.path.join(norm_dir, "Gattacks.dbf"))
    lattr_rows = _read_dbf_rows(os.path.join(norm_dir, "LAttR.dbf"))

    vanilla_ids = {1, 2, 3}
    has_custom_in_gattacks = any(int(r.get("REACH") or 0) not in vanilla_ids and int(r.get("REACH") or 0) > 0 for r in gattacks_rows)
    has_custom_in_lattr = any(int(r.get("ID") or 0) not in vanilla_ids and int(r.get("ID") or 0) > 0 for r in lattr_rows)

    if has_custom_in_gattacks or has_custom_in_lattr:
        is_extended = True
        game_root = os.path.dirname(norm_dir)
        tapp_map = {}
        for rel_tapp in (
            os.path.join(game_root, "Interf", "TApp.dbf"),
            os.path.join(game_root, "Interf", "TAppEdit.DBF"),
            os.path.join(norm_dir, "Tglobal.dbf"),
        ):
            for r in _read_dbf_rows(rel_tapp):
                tid = _clean_str(r.get("TXT_ID") or r.get("TEXT_ID")).upper()
                if tid and tid not in tapp_map:
                    tapp_map[tid] = _format_tapp_text(r.get("TEXT"))

        for r in sorted(lattr_rows, key=lambda x: int(x.get("ID") or 0)):
            rid = int(r.get("ID") or 0)
            if rid <= 0:
                continue
            valid_ids.add(rid)
            if rid in BASE_REACH_NAMES:
                names[rid] = BASE_REACH_NAMES[rid]
                targets[rid] = BASE_REACH_TARGETS[rid]
                continue

            r_txt_id = _clean_str(r.get("REACH_TXT") or r.get("NAME_TXT")).upper()
            t_txt_id = _clean_str(r.get("TARGET_TXT")).upper()
            sys_key = _clean_str(r.get("TEXT"))

            label = tapp_map.get(r_txt_id) or sys_key or f"Зона #{rid}"
            names[rid] = f"{rid} - {label}"

            t_desc = tapp_map.get(t_txt_id)
            if t_desc:
                targets[rid] = t_desc
            else:
                max_t = r.get("MAX_TARGTS")
                targets[rid] = str(int(max_t)) if max_t is not None else "1"

        for a in gattacks_rows:
            ar = int(a.get("REACH") or 0)
            if ar > 3 and ar not in valid_ids:
                valid_ids.add(ar)
                names[ar] = f"{ar} - Особая зона ({ar})"
                targets[ar] = "1"

    _CACHE.update({
        "dbf_dir": norm_dir,
        "is_extended": is_extended,
        "names": names,
        "targets": targets,
        "valid_ids": valid_ids,
    })
    return _CACHE


def get_reach_ui_options(dbf_dir: str, force_reload: bool = False) -> dict:
    """Возвращает данные для фронтенда: флаг is_extended и список [[id, label, targets_desc], ...]."""
    reg = get_reach_registry(dbf_dir, force_reload=force_reload)
    options = [
        [rid, reg["names"][rid], reg["targets"].get(rid, "1")]
        for rid in sorted(reg["names"].keys())
    ]
    return {
        "is_extended": reg["is_extended"],
        "options": options,
    }


def sanitize_reach_id(dbf_dir: str, raw_reach, fallback: int = 3) -> int:
    """Валидирует ID зоны поражения с учётом ваниллы (1..3) или активного мода."""
    reg = get_reach_registry(dbf_dir)
    try:
        val = int(raw_reach)
    except (TypeError, ValueError):
        return fallback
    return val if val in reg["valid_ids"] else fallback
