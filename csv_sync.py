import csv
import io
import zipfile
from pathlib import Path
import dbf
import config as root_cfg
from parsers import load_dbf_data

SUPPORTED_TABLES = {
    "GUNITS.DBF": {"key": "UNIT_ID", "title": "Юниты (Gunits.dbf)"},
    "GDYNUPGR.DBF": {"key": "UPGRADE_ID", "title": "Прокачка по уровням (GDynUpgr.dbf)"},
    "GATTACKS.DBF": {"key": "ATT_ID", "title": "Атаки и способности (Gattacks.dbf)"},
    "TGLOBAL.DBF": {"key": "TXT_ID", "title": "Тексты и описания (Tglobal.dbf)"},
    "GBUILD.DBF": {"key": "BUILD_ID", "title": "Постройки столицы (Gbuild.dbf)"},
}


def _resolve_dbf_path(dbf_name_upper: str) -> Path | None:
    dbf_dir = Path(root_cfg.DBF_DIR)
    if not dbf_dir.exists():
        return None
    for p in dbf_dir.iterdir():
        if p.is_file() and p.name.upper() == dbf_name_upper:
            return p
    return None


def _build_helper_names() -> dict[str, dict[str, str]]:
    tglobal = load_dbf_data(root_cfg.TGLOBAL_DBF)
    txt_map = {str(r.get("TXT_ID") or "").strip().upper(): str(r.get("TEXT") or "").strip() for r in tglobal}

    gunits = load_dbf_data(root_cfg.GUNITS_DBF)
    unit_names, upg_to_units, atk_to_units = {}, {}, {}

    for u in gunits:
        uid = str(u.get("UNIT_ID") or "").strip().upper()
        if not uid:
            continue
        uname = txt_map.get(str(u.get("NAME_TXT") or "").strip().upper(), uid)
        unit_names[uid] = uname
        upg = str(u.get("DYN_UPG1") or "").strip().upper()
        if upg and upg != "G000000000":
            upg_to_units.setdefault(upg, []).append(uname)
        for col in ("ATTACK_ID", "ATTACK2_ID"):
            aid = str(u.get(col) or "").strip().upper()
            if aid and aid != "G000000000":
                atk_to_units.setdefault(aid, []).append(f"{uname} ({col})")

    gattacks = load_dbf_data(root_cfg.GATTACKS_DBF)
    atk_names = {}
    for a in gattacks:
        aid = str(a.get("ATT_ID") or a.get("ATTACK_ID") or "").strip().upper()
        if not aid:
            continue
        aname = txt_map.get(str(a.get("NAME_TXT") or "").strip().upper(), "")
        owners = ", ".join(atk_to_units.get(aid, [])[:3])
        atk_names[aid] = f"{aname} [{owners}]".strip() if owners else aname

    gbuild = load_dbf_data(root_cfg.GBUILD_DBF)
    bld_names = {
        str(b.get("BUILD_ID") or "").strip().upper(): txt_map.get(str(b.get("NAME_TXT") or "").strip().upper(), "")
        for b in gbuild
    }

    return {
        "GUNITS.DBF": unit_names,
        "GDYNUPGR.DBF": {k: ", ".join(v[:4]) for k, v in upg_to_units.items()},
        "GATTACKS.DBF": atk_names,
        "GBUILD.DBF": bld_names,
    }


def _format_cell_for_csv(val) -> str:
    if val is None:
        return ""
    if isinstance(val, bool):
        return "1" if val else "0"
    if isinstance(val, float):
        return f"{val:.4f}".rstrip("0").rstrip(".") if not val.is_integer() else str(int(val))
    return str(val).strip()


def export_tables_zip(table_names: list[str], delimiter: str = ";") -> bytes:
    helpers = _build_helper_names()
    buf = io.BytesIO()

    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for raw_name in table_names:
            t_up = raw_name.strip().upper()
            if not t_up.endswith(".DBF"):
                t_up += ".DBF"
            if t_up not in SUPPORTED_TABLES:
                continue
            dbf_path = _resolve_dbf_path(t_up)
            if not dbf_path or not dbf_path.exists():
                continue

            key_col = SUPPORTED_TABLES[t_up]["key"]
            helper_map = helpers.get(t_up)
            tbl = dbf.Table(str(dbf_path), codepage="cp866")
            tbl.open(mode=dbf.READ_ONLY)
            try:
                fnames = list(tbl.field_names)
                out_cols = list(fnames)
                if helper_map is not None and key_col in out_cols:
                    out_cols.insert(out_cols.index(key_col) + 1, "_REF_NAME")

                sio = io.StringIO()
                writer = csv.writer(sio, delimiter=delimiter, lineterminator="\r\n")
                writer.writerow(out_cols)
                for rec in tbl:
                    if dbf.is_deleted(rec):
                        continue
                    key_val = str(rec[key_col] or "").strip().upper() if key_col in fnames else ""
                    writer.writerow([
                        (helper_map.get(key_val, "") if helper_map else "") if col == "_REF_NAME" else _format_cell_for_csv(rec[col])
                        for col in out_cols
                    ])
                zf.writestr(dbf_path.stem + ".csv", sio.getvalue().encode("utf-8-sig"))
            finally:
                tbl.close()

    return buf.getvalue()
def _detect_delimiter(sample_text: str) -> str:
    lines = sample_text.splitlines()
    first_line = lines[0] if lines else ""
    counts = {";": first_line.count(";"), ",": first_line.count(","), "\t": first_line.count("\t")}
    best = max(counts, key=counts.get)
    return best if counts[best] > 0 else ";"


def _looks_like_d2_id(val: str) -> bool:
    s = str(val or "").lstrip("\ufeff").strip().upper()
    return (len(s) == 10 and (s.startswith(("G000", "G001", "G002", "G003", "X000", "X001", "X002")) or (s[0] in ("G", "X") and s[1:4].isdigit() and s[6:].isdigit())))


def _detect_table_by_id_prefix(first_id: str) -> str | None:
    s = str(first_id or "").lstrip("\ufeff").strip().upper()
    if "UU" in s[:6]:
        return "GUNITS.DBF"
    if "DU" in s[:6]:
        return "GDYNUPGR.DBF"
    if "AA" in s[:6]:
        return "GATTACKS.DBF"
    if "TG" in s[:6]:
        return "TGLOBAL.DBF"
    if "BB" in s[:6]:
        return "GBUILD.DBF"
    return None


def _detect_target_table(headers_up: list[str], filename: str) -> str | None:
    hset = set(headers_up)
    if "UNIT_ID" in hset and ("HIT_POINT" in hset or "UNIT_CAT" in hset or "DYN_UPG1" in hset):
        return "GUNITS.DBF"
    if "UPGRADE_ID" in hset and "UNIT_ID" not in hset:
        return "GDYNUPGR.DBF"
    if ("ATT_ID" in hset or "ATTACK_ID" in hset) and ("QTY_DAM" in hset or "CLASS" in hset or "SOURCE" in hset):
        return "GATTACKS.DBF"
    if "TXT_ID" in hset and "TEXT" in hset:
        return "TGLOBAL.DBF"
    if "BUILD_ID" in hset and ("CATEGORY" in hset or "BRANCH" in hset):
        return "GBUILD.DBF"

    stem = Path(filename).stem.upper() + ".DBF"
    return stem if stem in SUPPORTED_TABLES else None


def _unpack_field_info(field_info) -> tuple[str, int, int]:
    if isinstance(field_info, tuple):
        raw_t = field_info[0]
        flen = int(field_info[1]) if len(field_info) > 1 else 10
        fdec = int(field_info[2]) if len(field_info) > 2 else 0
    else:
        raw_t = getattr(field_info, "field_type", getattr(field_info, "type", "C"))
        flen = int(getattr(field_info, "length", getattr(field_info, "field_length", 10)))
        fdec = int(getattr(field_info, "decimal", getattr(field_info, "decimal_count", 0)))
    if isinstance(raw_t, int):
        ftype = chr(raw_t).upper()
    elif isinstance(raw_t, bytes):
        ftype = raw_t.decode("ascii", errors="ignore").strip().upper()
    else:
        ftype = str(raw_t).strip().upper()
    return ftype, flen, fdec


def _coerce_dbf_value(raw_str: str, field_pack, sample_old_val=None):
    field_info, py_type = field_pack if isinstance(field_pack, tuple) and len(field_pack) == 2 else (field_pack, None)
    ftype, flen, fdec = _unpack_field_info(field_info)
    if py_type is bool or isinstance(sample_old_val, bool):
        ftype = "L"
    elif py_type is int or isinstance(sample_old_val, int):
        ftype, fdec = "N", 0
    elif py_type is float or isinstance(sample_old_val, float):
        ftype = "F"

    s = str(raw_str).strip()
    if s == "":
        return None

    if ftype == "L":
        low = s.lower()
        if low in ("1", "true", "t", "y", "yes", "да", "истина"):
            return True
        if low in ("0", "false", "f", "n", "no", "нет", "ложь"):
            return False
        raise ValueError(f"некорректное логическое значение '{s}'")

    if ftype in ("N", "F"):
        val = float(s.replace(",", "."))
        num_val = int(round(val)) if fdec == 0 else round(val, fdec)
        int_digits = max(1, flen - (fdec + 1 if fdec > 0 else 0))
        max_allowed = (10 ** int_digits) - 1
        min_allowed = -((10 ** max(0, int_digits - 1)) - 1) if int_digits > 1 else 0
        if num_val > max_allowed or num_val < min_allowed:
            raise ValueError(f"значение {num_val} выходит за пределы поля DBF (допустимо {min_allowed}..{max_allowed})")
        return num_val

    if ftype == "C":
        return s.encode("cp866", errors="replace")[:flen].decode("cp866", errors="ignore")
    return s


def _values_equal(old_val, new_val, ftype: str) -> bool:
    if old_val is None and new_val is None:
        return True
    # Если в CSV ячейка пустая (new_val is None), не перезаписываем существующие 0, False или пустые строки
    if new_val is None:
        if old_val is False or old_val == 0:
            return True
        if isinstance(old_val, str) and old_val.strip() == "":
            return True
        return False
    if old_val is None:
        if new_val is False or new_val == 0:
            return True
        if isinstance(new_val, str) and new_val.strip() == "":
            return True
        return False
    if isinstance(old_val, bool) or isinstance(new_val, bool) or ftype == "L":
        old_b = (old_val is True) or (str(old_val).strip().upper() in ("T", "1", "TRUE", "Y"))
        new_b = (new_val is True) or (str(new_val).strip().upper() in ("T", "1", "TRUE", "Y"))
        return old_b == new_b
    if isinstance(old_val, (int, float)) and isinstance(new_val, (int, float)):
        return abs(float(old_val) - float(new_val)) < 1e-6
    return str(old_val).strip() == str(new_val).strip()


def process_csv_files(files_payload: list[dict], dry_run: bool = True) -> dict:
    if not files_payload:
        return {"ok": False, "message": "Не передано ни одного CSV-файла."}

    parsed_plans, errors = [], []

    for item in files_payload:
        fname = str(item.get("filename") or "unknown.csv")
        text = str(item.get("text") or "").lstrip("\ufeff")
        if not text.strip():
            errors.append(f"{fname}: файл пуст.")
            continue

        rows = list(csv.reader(io.StringIO(text), delimiter=_detect_delimiter(text)))
        if not rows:
            errors.append(f"{fname}: в таблице нет строк данных.")
            continue

        first_row_clean = [h.lstrip("\ufeff").strip().upper() for h in rows[0]]
        headerless_mode = bool(first_row_clean and _looks_like_d2_id(first_row_clean[0]))

        if headerless_mode:
            target_dbf = _detect_table_by_id_prefix(first_row_clean[0]) or _detect_target_table([], fname)
            data_rows = rows
            start_line_num = 1
        else:
            if len(rows) < 2:
                errors.append(f"{fname}: в таблице нет строк данных.")
                continue
            headers_up = first_row_clean
            target_dbf = _detect_target_table(headers_up, fname)
            data_rows = rows[1:]
            start_line_num = 2

        if not target_dbf:
            errors.append(f"{fname}: не удалось определить таблицу DBF по колонкам или имени файла.")
            continue

        dbf_path = _resolve_dbf_path(target_dbf)
        if not dbf_path or not dbf_path.exists():
            errors.append(f"{fname}: целевой файл {target_dbf} не найден в папке игры.")
            continue

        key_col = SUPPORTED_TABLES[target_dbf]["key"]
        tbl = dbf.Table(str(dbf_path), codepage="cp866")
        tbl.open(mode=dbf.READ_ONLY)
        try:
            dbf_fields = {fn.upper(): tbl.field_info(fn) for fn in tbl.field_names}
            real_names = {fn.upper(): fn for fn in tbl.field_names}

            if headerless_mode:
                headers_up = [fn.upper() for fn in tbl.field_names]
            elif target_dbf == "GATTACKS.DBF" and "ATT_ID" not in headers_up and "ATTACK_ID" in headers_up:
                headers_up = ["ATT_ID" if h == "ATTACK_ID" else h for h in headers_up]

            if key_col not in headers_up:
                errors.append(f"{fname}: отсутствует обязательная колонка {key_col}.")
                continue

            key_idx = headers_up.index(key_col)

            existing_rows = {}
            for rec in tbl:
                if dbf.is_deleted(rec):
                    continue
                k_val = str(rec[real_names[key_col]] or "").strip().upper()
                if k_val:
                    existing_rows[k_val] = {fn_up: rec[real_fn] for fn_up, real_fn in real_names.items()}

            col_mapping = [
                (idx_c, h_up, real_names[h_up], dbf_fields[h_up])
                for idx_c, h_up in enumerate(headers_up)
                if h_up and not h_up.startswith("_") and h_up != key_col and h_up in dbf_fields
            ]
            if not col_mapping:
                errors.append(f"{fname}: не найдено ни одной совпадающей колонки (проверьте разделитель столбцов).")
                continue

            row_updates, changed_cols, missing_keys, cell_changes, diff_preview = {}, set(), [], 0, []
            for r_num, csv_row in enumerate(data_rows, start=start_line_num):
                if not csv_row or all(not c.strip() for c in csv_row):
                    continue
                k_val = csv_row[key_idx].lstrip("\ufeff").strip().upper() if key_idx < len(csv_row) else ""
                if not k_val:
                    continue
                if k_val not in existing_rows:
                    missing_keys.append(k_val)
                    continue

                cur_rec = existing_rows[k_val]
                patches = {}
                for idx_c, h_up, real_fn, finfo in col_mapping:
                    if idx_c >= len(csv_row):
                        continue
                    try:
                        typed_val = _coerce_dbf_value(csv_row[idx_c], finfo, cur_rec.get(h_up))
                    except Exception as conv_err:
                        errors.append(f"{fname} (строка {r_num}, {h_up}): {conv_err}")
                        continue
                    if not _values_equal(cur_rec.get(h_up), typed_val, "L" if isinstance(typed_val, bool) else _unpack_field_info(finfo)[0]):
                        patches[real_fn] = typed_val
                        changed_cols.add(h_up)
                        cell_changes += 1
                        if len(diff_preview) < 15:
                            diff_preview.append(f"{k_val}.{h_up}: {cur_rec.get(h_up)!r} → {typed_val!r}")

                if patches:
                    row_updates.setdefault(k_val, {}).update(patches)

            parsed_plans.append({
                "filename": fname,
                "target_dbf": target_dbf,
                "dbf_rel_path": f"Globals/{dbf_path.name}",
                "dbf_path": str(dbf_path),
                "title": SUPPORTED_TABLES[target_dbf]["title"],
                "key_col": real_names[key_col],
                "updated_rows": len(row_updates),
                "changed_cells": cell_changes,
                "changed_cols": sorted(changed_cols),
                "missing_keys_count": len(missing_keys),
                "missing_keys_sample": missing_keys[:5],
                "diff_preview": diff_preview,
                "row_updates": row_updates,
            })
        finally:
            tbl.close()

    if errors and not parsed_plans:
        return {"ok": False, "message": "Ошибки разбора CSV:\n" + "\n".join(errors[:10]), "errors": errors}

    active_plans = [p for p in parsed_plans if p["updated_rows"] > 0]
    summary_items = [
        {
            **{k: p[k] for k in ("filename", "target_dbf", "title", "updated_rows", "changed_cells", "changed_cols", "missing_keys_count", "missing_keys_sample", "diff_preview")},
            "checked_rows": len(data_rows),
            "checked_cols": len(col_mapping),
        }
        for p in parsed_plans
    ]

    if dry_run:
        return {"ok": True, "has_changes": bool(active_plans), "tables": summary_items, "errors": errors}

    if not active_plans:
        return {"ok": False, "message": "В загруженных CSV-файлах не обнаружено отличий от текущей базы игры."}

    # Собираем все валидные TXT_ID из текущего Tglobal.dbf и загружаемого Tglobal.csv
    known_txt_ids = set()
    tglob_path = _resolve_dbf_path("TGLOBAL.DBF")
    if tglob_path and tglob_path.exists():
        for r in load_dbf_data(str(tglob_path)):
            tid = str(r.get("TXT_ID") or "").strip().upper()
            if tid:
                known_txt_ids.add(tid)
    for p in active_plans:
        if p["target_dbf"] == "TGLOBAL.DBF":
            known_txt_ids.update(p["row_updates"].keys())

    if known_txt_ids:
        txt_ref_cols = {"NAME_TXT", "DESC_TXT", "ABIL_TXT"}
        for p in active_plans:
            if p["target_dbf"] == "TGLOBAL.DBF":
                continue
            for k_val, patches in list(p["row_updates"].items()):
                for col_name in list(patches.keys()):
                    if col_name.upper() in txt_ref_cols:
                        new_tid = str(patches[col_name] or "").strip().upper()
                        if new_tid and new_tid not in ("X000000000", "G000000000") and new_tid not in known_txt_ids:
                            del patches[col_name]
                            errors.append(f"{p['filename']} ({k_val}.{col_name}): текст {new_tid} отсутствует в Tglobal.dbf — поле пропущено во избежание вылета.")
            p["updated_rows"] = sum(1 for v in p["row_updates"].values() if v)
        active_plans = [p for p in parsed_plans if p["updated_rows"] > 0]
        if not active_plans:
            return {"ok": False, "message": "Импорт отменён: все изменения ссылались на отсутствующие в Tglobal.dbf тексты.\n" + "\n".join(errors[:8]), "errors": errors}

    affected_files = sorted({p["dbf_rel_path"] for p in active_plans})
    tables_desc = ", ".join(f"{p['target_dbf']} ({p['updated_rows']} зап.)" for p in active_plans)
    snap = root_cfg.make_snapshot("Импорт баланса из CSV", tables_desc, dbf_only=True, only_files=affected_files)

    for plan in active_plans:
        tbl = dbf.Table(plan["dbf_path"], codepage="cp866")
        tbl.open(mode=dbf.READ_WRITE)
        try:
            for rec in tbl:
                if dbf.is_deleted(rec):
                    continue
                k_val = str(rec[plan["key_col"]] or "").strip().upper()
                if k_val in plan["row_updates"]:
                    dbf.write(rec, **plan["row_updates"][k_val])
        finally:
            tbl.close()
        root_cfg.ensure_dbf_integrity(plan["dbf_path"])

    return {
        "ok": True,
        "message": f"Импорт из CSV успешно завершён!\nОбновлено: {tables_desc}\nБэкап: {snap['folder']}",
        "tables": summary_items,
        "errors": errors,
    }
