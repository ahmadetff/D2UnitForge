import os
import re
import shutil
from datetime import datetime
from parsers import clean_id, load_dbf_data
import config as root_cfg

STAT_FUNC_LABELS = {
    "gethitpoint": "Очки здоровья (HP)",
    "getarmor": "Броня",
    "getregen": "Регенерация (%)",
    "getmove": "Очки движения",
    "getscout": "Обзор",
    "getleadership": "Лидерство",
    "getxpnext": "Опыт до уровня",
    "getxpkilled": "Опыт за убийство",
    "getlowercost": "Снижение стоимости найма (%)",
    "getattackpower": "Точность атаки 1 (%)",
    "getattackdamage": "Урон атаки 1",
    "getattackheal": "Лечение атаки 1",
    "getattackinitiative": "Инициатива атаки 1",
    "getattackdrain": "Вампиризм атаки 1 (%)",
    "getattackcrithit": "Крит. удар атаки 1",
    "getattackcritdamage": "Крит. урон атаки 1 (%)",
    "getattackcritpower": "Шанс крита атаки 1 (%)",
    "getattacksplash": "Урон по вторичным целям 1 (%)",
    "getattack2power": "Точность атаки 2 (%)",
    "getattack2damage": "Урон атаки 2",
    "getattack2heal": "Лечение атаки 2",
    "getattack2initiative": "Инициатива атаки 2",
    "getattack2drain": "Вампиризм атаки 2 (%)",
    "getattack2crithit": "Крит. удар атаки 2",
    "getattack2critdamage": "Крит. урон атаки 2 (%)",
    "getattack2critpower": "Шанс крита атаки 2 (%)",
    "getattack2splash": "Урон по вторичным целям 2 (%)",
    "getnegotiate": "Переговоры",
    "getfastretreat": "Быстрое отступление",
    "_getrandomtargets": "Доп. случайные цели",
    "getrandomtargets": "Доп. случайные цели",
    "unit_change_stats": "Бонус от заклинания на юнита",
    "group_change_stats": "Бонус от заклинания на отряд",
}

AURA_TABLE_LABELS = {
    "uahitpoint_valpercent": "Аура: бонус ОЗ (%)",
    "uahitpoint_valflat": "Аура: бонус ОЗ (фикс.)",
    "uaregen_valflat": "Аура: регенерация (%)",
    "uaarmor_valflat": "Аура: броня (фикс.)",
    "uaattackinitiative_valpercent": "Аура: инициатива (%)",
    "uaattackdamageheal_valpercent": "Аура: урон и лечение (%)",
    "uaattackpower_valpercent": "Аура: точность (%)",
    "uaattackdrain_valflat": "Аура: вампиризм (%)",
    "uaattackcrit_valflat": "Аура: крит. урон (%)",
    "umattackprotection": "Защита от атак (%)",
    "umattackprotectionignorance": "Игнорирование защиты от атак",
    "umattackprotectionperlevel": "Защита от атак за уровень (%)",
    "umsummonbonuslevel": "Бонус уровня призыва",
    "uasummontransform_valflat": "Уровень призыва / превращения",
    "uaexpkill_valflat": "Бонус опыта за убийство (%)",
    "uacurseprotection_valcovered": "Защита прикрываемого от проклятий",
    "uaarmorflat_valcovered": "Броня прикрываемому союзнику",
    "uaarmorflat_valnearest": "Аура: броня соседним союзникам",
}
CATEGORY_LABELS = {
    "perks": "Перки",
    "units": "Юниты",
    "items": "Предметы",
    "leadermods": "Лидеры",
    "spells": "Заклинания",
}

NUM_LITERAL_RE = r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)"
MOD_ID_RE = r"[gG]\d{3}(?:um|UM|uu|UU|aa|AA|ab|AB|sp|SP|it|IT)\d{4}"


def _find_file_ci(folder: str, filename: str):
    if not folder or not os.path.isdir(folder):
        return None
    target = filename.lower()
    for fn in os.listdir(folder):
        if fn.lower() == target:
            return os.path.join(folder, fn)
    return None


def _clean_d2_text(raw: str) -> str:
    if not raw:
        return ""
    s = str(raw).replace("\x00", "").replace("\\n", " ").replace("\n", " ").replace("\r", " ")
    s = re.sub(r"\\[fFcCtTpP][^;]*;", " ", s)
    while "  " in s:
        s = s.replace("  ", " ")
    return s.strip()


def _read_lua_text(filepath: str):
    with open(filepath, "rb") as f:
        raw = f.read()
    for enc in ("utf-8-sig", "utf-8", "cp1251"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("cp1251", errors="replace"), "cp1251"


def _humanize_stat_func(func_name: str, sv_name: str = "") -> str:
    raw = (func_name or "").strip().lower()
    if not raw and sv_name:
        raw = sv_name.strip().lower()
    norm = re.sub(r"^_?(?:smns|ua|um)_?(?:flat|percent|multiplicative|additive)?", "get", raw)
    norm = re.sub(r"bonus$", "", norm)
    norm = norm.replace("initiative", "attackinitiative").replace("damage", "attackdamage").replace("power", "attackpower")
    if raw in STAT_FUNC_LABELS:
        return STAT_FUNC_LABELS[raw]
    if norm in STAT_FUNC_LABELS:
        return STAT_FUNC_LABELS[norm]
    short_norm = norm.replace("attack", "")
    if short_norm in STAT_FUNC_LABELS:
        return STAT_FUNC_LABELS[short_norm]
    if sv_name:
        sv_l = sv_name.lower()
        for key, title in (
            ("hp", "Очки здоровья (HP)"), ("hitpoint", "Очки здоровья (HP)"),
            ("armor", "Броня"), ("power", "Точность (%)"), ("damage", "Урон"),
            ("heal", "Лечение"), ("init", "Инициатива"), ("regen", "Регенерация (%)"),
            ("drain", "Вампиризм (%)"), ("crit", "Крит. урон (%)"), ("move", "Очки движения"),
            ("scout", "Обзор"), ("lowercost", "Снижение стоимости найма (%)"),
        ):
            if key in sv_l:
                return title
    return func_name or sv_name or "Бонус стата"
def _humanize_aura_target(target_expr: str, func_name: str = "") -> str:
    cleaned = re.sub(r"[{}\s]", "", target_expr or "")
    low = cleaned.lower()
    base_low = re.sub(r"\d+[a-z]?$", "", low)
    if base_low in AURA_TABLE_LABELS:
        return AURA_TABLE_LABELS[base_low]
    if low in AURA_TABLE_LABELS:
        return AURA_TABLE_LABELS[low]
    return _humanize_stat_func(func_name, cleaned)


def _strip_lua_comments_keep_len(text: str) -> str:
    chars = list(text)
    n, i, in_str = len(chars), 0, None
    while i < n:
        ch = chars[i]
        if in_str:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ('"', "'"):
            in_str = ch
            i += 1
            continue
        if ch == "-" and i + 1 < n and chars[i + 1] == "-":
            if i + 3 < n and chars[i + 2] == "[" and chars[i + 3] == "[":
                end_blk = text.find("]]", i + 4)
                end_pos = (end_blk + 2) if end_blk != -1 else n
                for k in range(i, end_pos):
                    if chars[k] != "\n":
                        chars[k] = " "
                i = end_pos
                continue
            end_ln = text.find("\n", i + 2)
            end_pos = end_ln if end_ln != -1 else n
            for k in range(i, end_pos):
                chars[k] = " "
            i = end_pos
            continue
        i += 1
    return "".join(chars)


def _find_prev_comment(lines: list, line_idx_0: int) -> str:
    notes = []
    for k in range(max(0, line_idx_0 - 2), line_idx_0):
        ln = lines[k].strip()
        if ln.startswith("--") and not ln.startswith("--[["):
            notes.append(ln.lstrip("-").strip())
    cur_ln = lines[line_idx_0] if 0 <= line_idx_0 < len(lines) else ""
    m_inline = re.search(r"--(?!\[\[)(.+)$", cur_ln)
    if m_inline:
        notes.append(m_inline.group(1).strip())
    return " | ".join(dict.fromkeys([x for x in notes if x]))
def parse_lua_file_params(filepath: str, game_root: str) -> dict:
    text, encoding = _read_lua_text(filepath)
    clean_text = _strip_lua_comments_keep_len(text)
    lines = text.splitlines()
    rel_path = os.path.relpath(filepath, game_root).replace("\\", "/")

    rel_parts = [p.lower() for p in rel_path.split("/")]
    cat_key = next((ck for ck in CATEGORY_LABELS if ck in rel_parts), "other")

    modif_ids = []
    for m in re.finditer(rf"""['"]({MOD_ID_RE})['"]""", clean_text):
        val = m.group(1).upper()
        if val not in modif_ids:
            modif_ids.append(val)

    table_members = {}
    for m_tbl in re.finditer(r"(?m)^[ \t]*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*\{([^}]*)\}", clean_text):
        syms = re.findall(r"\b([A-Za-z_][A-Za-z0-9_]*)\b", m_tbl.group(2))
        if syms:
            table_members[m_tbl.group(1)] = syms

    var_to_sym = {}

    def _extract_cond_info(cond_str: str):
        all_syms, owners = [], []
        for m_c in re.finditer(
            rf"""\b([A-Za-z0-9_]*(?:ModifierAmount|UnitHasModifierValue|HasModifier)[A-Za-z0-9_]*)\s*\(\s*(?:([^(),\n]+),\s*)?(?:Id\.new\s*\(\s*['"]({MOD_ID_RE})['"]\s*\)(?:\s*\.\s*value)?|([A-Za-z_][A-Za-z0-9_]*))\s*\)(\s*==\s*0)?""",
            cond_str,
        ):
            if m_c.group(5):
                continue
            fn_c, arg1 = m_c.group(1), (m_c.group(2) or "").strip()
            s = (m_c.group(3).upper() if m_c.group(3) else m_c.group(4))
            if not s:
                continue
            if s not in all_syms:
                all_syms.append(s)
            if "unithasmodifiervalue" in fn_c.lower() and arg1 == "unit" and s not in owners:
                owners.append(s)
        for tok in re.findall(r"\b([A-Za-z_][A-Za-z0-9_]*)\b", cond_str):
            if tok in var_to_sym and var_to_sym[tok] not in all_syms:
                all_syms.append(var_to_sym[tok])
        return all_syms, owners

    func_ranges, if_ranges, block_stack = [], [], []
    for idx, raw_ln in enumerate(clean_text.splitlines()):
        s_ln = raw_ln.strip()
        m_fn = re.match(r"^(?:local\s+)?function\s+([A-Za-z_][A-Za-z0-9_.:]*)\s*\(", s_ln)
        if m_fn:
            var_to_sym.clear()
            block_stack.append(("func", m_fn.group(1), idx, None))
            continue
        m_amt = re.match(
            r"^(?:local\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*_?[A-Za-z0-9_]*(?:ModifierAmount|ModifierValue)[A-Za-z0-9_]*\s*\(\s*(?:[^(),\n]+,\s*)?([A-Za-z_][A-Za-z0-9_]*)\s*\)",
            s_ln,
        )
        if m_amt:
            var_to_sym[m_amt.group(1)] = m_amt.group(2)
            continue
        m_if = re.match(r"^if\b(.*)\bthen\b", s_ln)
        if m_if:
            c_syms, o_syms = _extract_cond_info(m_if.group(1))
            if re.search(r"\bend\s*$", s_ln):
                if c_syms:
                    if_ranges.append((idx, idx, c_syms, o_syms))
            else:
                block_stack.append(("if", "__if__", idx, (c_syms, o_syms)))
            continue
        if re.match(r"^(?:for\b.*\bdo|while\b.*\bdo|repeat\b)", s_ln) and not re.search(r"\bend\s*$", s_ln):
            block_stack.append(("blk", "__block__", idx, None))
            continue
        if re.match(r"^end\b", s_ln) and block_stack:
            b_kind, b_name, start_l, payload = block_stack.pop()
            if b_kind == "func":
                func_ranges.append((start_l, idx, b_name))
            elif b_kind == "if" and payload and payload[0]:
                if_ranges.append((start_l, idx, payload[0], payload[1]))

    def _line_of_offset(off: int) -> int:
        return text.count("\n", 0, off)

    def _func_at_line(line_0: int) -> str:
        best, best_span = "", 10**9
        for s_l, e_l, fn in func_ranges:
            if s_l <= line_0 <= e_l and (e_l - s_l) < best_span:
                best, best_span = fn, e_l - s_l
        return best

    def _syms_at_line(line_0: int) -> list:
        c_all, o_all = [], []
        for s_l, e_l, c_syms, o_syms in if_ranges:
            if s_l <= line_0 <= e_l:
                for s in c_syms:
                    if s not in c_all:
                        c_all.append(s)
                for o in o_syms:
                    if o not in o_all:
                        o_all.append(o)
        if len(o_all) == 1:
            return o_all
        return c_all

    params, used_spans = [], set()
    is_single_mod_file = ("modifiers/" in rel_path.lower())

    def _add_stat_param(start: int, end: int, ptype: str, label: str, code_key: str, func_name: str, raw_val: str, rel_syms=None):
        if (start, end) in used_spans:
            return
        line_0 = _line_of_offset(start)
        syms = list(rel_syms) if rel_syms else _syms_at_line(line_0)
        if not syms and not is_single_mod_file:
            return
        used_spans.add((start, end))
        snip = "\n".join(
            f"{'-> ' if k == line_0 else '   '}{k + 1}: {lines[k]}"
            for k in range(max(0, line_0 - 1), min(len(lines), line_0 + 3))
        )
        val = (raw_val.strip().lower() == "true") if ptype == "bool" else (float(raw_val) if "." in raw_val else int(raw_val))
        params.append({
            "id": f"p_{start}_{end}", "start": start, "end": end, "line": line_0 + 1,
            "type": ptype, "label": label, "code_key": code_key, "func": func_name,
            "value": val, "comment": _find_prev_comment(lines, line_0),
            "related_syms": syms, "code_snippet": snip,
            "file": os.path.basename(filepath), "rel_path": rel_path,
        })
    # 1. Прямые функции статов движка: svFlatEffectArmor(unit, prev, 25) или svMultimplyDamage1(unit, prev, result * 0.1)
    for m in re.finditer(
        rf"\b(sv[A-Za-z0-9_]+)\s*\(([^()\n]*?,\s*)?(?:[^(),\n]*?[+\-*/]\s*)?({NUM_LITERAL_RE})\s*\)",
        clean_text,
    ):
        sv_fn = m.group(1)
        if sv_fn.lower().startswith("svget"):
            continue
        fn_ctx = _func_at_line(_line_of_offset(m.start()))
        _add_stat_param(m.start(3), m.end(3), "number", _humanize_stat_func(fn_ctx, sv_fn), f"{sv_fn}(..., {m.group(3)})", fn_ctx, m.group(3))

    # 2. Накопители статов в аурах и перках: result = result + 0.1, BonusArmor = BonusArmor + 10, BonusDamage = BonusDamage + 5 * Count
    for m in re.finditer(
        rf"\b(result|additive|multiplicative|Bonus[A-Za-z0-9_]*)\s*=\s*\1\s*([+\-*/])\s*\(?\s*(?:[A-Za-z_][A-Za-z0-9_.]*\s*\*\s*)?({NUM_LITERAL_RE})\b",
        clean_text,
    ):
        acc, op, num_str = m.group(1), m.group(2), m.group(3)
        fn_ctx = _func_at_line(_line_of_offset(m.start()))
        op_lbl = {"+": "прибавка", "-": "штраф", "*": "множитель", "/": "делитель"}.get(op, op)
        lbl = f"{_humanize_stat_func(fn_ctx, acc)} ({op_lbl})"
        _add_stat_param(m.start(3), m.end(3), "number", lbl, f"{acc} {op} {num_str}", fn_ctx, num_str)

    # 3. Прямой возврат бонуса из функции стата: return prev + 10 или return 15
    for m in re.finditer(rf"\breturn\s+(?:prev\s*([+\-*/])\s*(?:[A-Za-z_][A-Za-z0-9_.]*\s*\*\s*)?({NUM_LITERAL_RE})|({NUM_LITERAL_RE}))\b", clean_text):
        fn_ctx = _func_at_line(_line_of_offset(m.start()))
        if not fn_ctx or fn_ctx in ("canApplyToUnit", "getModifierDisplay", "getModifierDescTxt"):
            continue
        if m.group(2) is not None:
            op, num_str = m.group(1), m.group(2)
            op_lbl = {"+": "прибавка", "-": "штраф", "*": "множитель", "/": "делитель"}.get(op, op)
            _add_stat_param(m.start(2), m.end(2), "number", f"{_humanize_stat_func(fn_ctx)} ({op_lbl})", f"return prev {op} {num_str}", fn_ctx, num_str)
        elif m.group(3) is not None and float(m.group(3)) != 0:
            _add_stat_param(m.start(3), m.end(3), "number", _humanize_stat_func(fn_ctx), f"return {m.group(3)}", fn_ctx, m.group(3))

    # 4. Потолок/бонус в math.min внутри функции стата: math.min(20, 5 * ...)
    for m in re.finditer(rf"\bmath\.min\s*\(\s*({NUM_LITERAL_RE})\s*,\s*({NUM_LITERAL_RE})\s*\*", clean_text):
        fn_ctx = _func_at_line(_line_of_offset(m.start()))
        base_lbl = _humanize_stat_func(fn_ctx)
        _add_stat_param(m.start(1), m.end(1), "number", f"{base_lbl} — максимум", f"math.min({m.group(1)}, ...)", fn_ctx, m.group(1))
        _add_stat_param(m.start(2), m.end(2), "number", f"{base_lbl} — шаг за уровень", f"math.min(..., {m.group(2)} * ...)", fn_ctx, m.group(2))

    # 5. Табличные ауры unitAura.lua: _unitAura_EffectSumStack(uaArmorFlat_valNearest5, 5)
    for m in re.finditer(
        rf"\b(_[A-Za-z0-9_]*EffectSum[A-Za-z0-9_]*)\s*\((?:[^(),\n]+,\s*)?(\{{[^{{}}()\n]+\}}|[A-Za-z_][A-Za-z0-9_]*)\s*,\s*({NUM_LITERAL_RE})\s*(?:\*[^)\n]+)?\)",
        clean_text,
    ):
        efn, target_expr, num_str = m.group(1), m.group(2).strip(), m.group(3)
        if efn.endswith("_cnt"):
            continue
        fn_ctx = _func_at_line(_line_of_offset(m.start()))
        clean_t = re.sub(r"[{}\s]", "", target_expr)
        rel_syms = table_members.get(clean_t, re.findall(r"\b([A-Za-z_][A-Za-z0-9_]*)\b", clean_t))
        ctx_tag = " (в отряде)" if "stack" in efn.lower() else (" (в бою)" if "unit" in efn.lower() else "")
        _add_stat_param(m.start(3), m.end(3), "number", f"{_humanize_aura_target(target_expr, fn_ctx)}{ctx_tag}", f"{efn}({num_str})", fn_ctx, num_str, rel_syms)

    # 6. Прямые ауры с ID в аргументе: smnsConditions_permanentAura(unit, Id.new('g040um0100').value, 10)
    for m in re.finditer(
        rf"""\b([A-Za-z_][A-Za-z0-9_]*)\s*\(\s*(?:[^(),\n]+,\s*)?(?:Id\.new\s*\(\s*['"]({MOD_ID_RE})['"]\s*\)(?:\s*\.\s*value)?|([A-Za-z_][A-Za-z0-9_]*))\s*,\s*({NUM_LITERAL_RE})\s*\)""",
        clean_text,
    ):
        call_fn = m.group(1)
        if call_fn.lower().startswith("sv") or "modifier" in call_fn.lower():
            continue
        sym_or_id = m.group(2).upper() if m.group(2) else m.group(3)
        fn_ctx = _func_at_line(_line_of_offset(m.start()))
        _add_stat_param(m.start(4), m.end(4), "number", _humanize_stat_func(fn_ctx, call_fn), f"{call_fn}(..., {m.group(4)})", fn_ctx, m.group(4), [sym_or_id])

    params.sort(key=lambda x: x["start"])
    return {
        "rel_path": rel_path, "filename": os.path.basename(filepath),
        "category": cat_key, "category_label": CATEGORY_LABELS.get(cat_key, "Прочее"),
        "encoding": encoding, "linked_ids": modif_ids,
        "table_members": table_members, "params": params, "delegates": [],
    }
def scan_game_lua_scripts(game_dir: str, filter_modif_id: str = "") -> dict:
    game_root = os.path.normpath(game_dir or "")
    scripts_dir = os.path.join(game_root, "Scripts")
    if not game_root or not os.path.isdir(scripts_dir):
        return {"has_scripts": False, "scripts": [], "modif_script_map": {}}

    dbf_dir = os.path.join(game_root, "Globals")
    txt_map = {}
    for txt_path in (
        _find_file_ci(dbf_dir, "Tglobal.dbf"),
        _find_file_ci(os.path.join(game_root, "Interf"), "TApp.dbf"),
        _find_file_ci(os.path.join(game_root, "Interf"), "TAppEdit.DBF"),
    ):
        if txt_path and os.path.exists(txt_path):
            for r in load_dbf_data(txt_path):
                tid = clean_id(r.get("TXT_ID") or r.get("TEXT_ID")).upper()
                if tid and tid not in txt_map:
                    cleaned = _clean_d2_text(r.get("TEXT"))
                    if cleaned:
                        txt_map[tid] = cleaned

    unit_names, units_by_modif, item_names = {}, {}, {}
    if os.path.exists(_find_file_ci(dbf_dir, "Gunits.dbf") or ""):
        for r in load_dbf_data(_find_file_ci(dbf_dir, "Gunits.dbf")):
            uid = clean_id(r.get("UNIT_ID")).upper()
            if uid:
                unit_names[uid] = txt_map.get(clean_id(r.get("NAME_TXT")).upper(), uid)

    for fn_dbf, cols in (("GUmodif.dbf", None), ("GLabi.dbf", ["MODIF_ID"])):
        p_dbf = _find_file_ci(dbf_dir, fn_dbf)
        if p_dbf and os.path.exists(p_dbf):
            for r in load_dbf_data(p_dbf):
                uid = clean_id(r.get("UNIT_ID")).upper()
                if not uid:
                    continue
                for col, val in r.items():
                    if col.upper() == "UNIT_ID" or (cols and col.upper() not in cols):
                        continue
                    mid = clean_id(val).upper()
                    if mid and mid != "G000000000":
                        units_by_modif.setdefault(mid, set()).add(f"{unit_names.get(uid, uid)} ({uid})")

    gitem_path = _find_file_ci(dbf_dir, "GItem.dbf")
    if gitem_path and os.path.exists(gitem_path):
        for r in load_dbf_data(gitem_path):
            iname = txt_map.get(clean_id(r.get("NAME_TXT")).upper(), "")
            for col in ("MODIF_ID", "L_MODIF_ID", "U_MODIF_ID"):
                imid = clean_id(r.get(col)).upper()
                if iname and imid and imid != "G000000000" and imid not in item_names:
                    item_names[imid] = iname

    gmodif_info, script_to_modifs = {}, {}
    gmodif_path = _find_file_ci(dbf_dir, "Gmodif.dbf")
    if gmodif_path and os.path.exists(gmodif_path):
        for r in load_dbf_data(gmodif_path):
            mid = clean_id(r.get("MODIF_ID")).upper()
            if not mid or mid == "G000000000":
                continue
            desc_id = clean_id(r.get("DESC_TXT")).upper()
            raw_desc_txt = txt_map.get(desc_id, "")
            desc_txt = raw_desc_txt
            if mid in item_names:
                desc_txt = f"Предмет «{item_names[mid]}»" + (f" ({desc_txt})" if desc_txt else "")
            scr_raw = _clean_d2_text(r.get("SCRIPT")).replace("\\", "/")
            gmodif_info[mid] = {
                "desc": desc_txt,
                "raw_desc": raw_desc_txt,
                "desc_id": desc_id if desc_id != "G000000000" else "",
                "script": scr_raw,
            }
            if scr_raw:
                scr_low = scr_raw.lower()
                script_to_modifs.setdefault(scr_low, []).append(mid)
                if not scr_low.startswith("modifiers/"):
                    script_to_modifs.setdefault(f"modifiers/{scr_low}", []).append(mid)
    all_parsed, sym_to_mid = [], {}
    for root_dir, _, files in os.walk(scripts_dir):
        if os.path.relpath(root_dir, scripts_dir).replace("\\", "/").lower().startswith(("battleai", "unitencyclopediatemplate", "workshop")):
            continue
        for fn in sorted(files):
            if not fn.lower().endswith(".lua") or fn.lower().endswith("_mods.lua"):
                continue
            full_p = os.path.join(root_dir, fn)
            all_parsed.append(parse_lua_file_params(full_p, game_root))
            raw_txt, _ = _read_lua_text(full_p)
            for m_id_def in re.finditer(rf"""\b([A-Za-z_][A-Za-z0-9_]*)\s*=\s*Id\.new\s*\(\s*['"]({MOD_ID_RE})['"]\s*\)""", _strip_lua_comments_keep_len(raw_txt)):
                sym_to_mid[m_id_def.group(1)] = m_id_def.group(2).upper()

    modif_script_map, modifier_cards = {}, {}
    target_mid_up = (filter_modif_id or "").strip().upper()

    for parsed in all_parsed:
        rel_low = parsed["rel_path"].lower()
        rel_no_s = rel_low[8:] if rel_low.startswith("scripts/") else rel_low
        rel_no_m = rel_no_s[10:] if rel_no_s.startswith("modifiers/") else rel_no_s
        dbf_owners = []
        for ck in dict.fromkeys([rel_low, rel_no_s, rel_no_m]):
            for mid_dbf in script_to_modifs.get(ck, []):
                if mid_dbf not in dbf_owners:
                    dbf_owners.append(mid_dbf)

        has_strict_dbf_owner = ("modifiers/" in rel_low and len(dbf_owners) > 0)
        matched_mids = list(dbf_owners) if has_strict_dbf_owner else list(dict.fromkeys(dbf_owners + list(parsed["linked_ids"])))

        for p_item in parsed["params"]:
            p_mids = []
            for sym in p_item.get("related_syms", []):
                rm = sym_to_mid.get(sym) or (sym.upper() if re.match(rf"^{MOD_ID_RE}$", sym, re.I) else "")
                if rm:
                    if rm not in matched_mids:
                        matched_mids.append(rm)
                    if rm not in p_mids:
                        p_mids.append(rm)
            if not p_mids and has_strict_dbf_owner:
                p_mids = list(dbf_owners)
            p_item["linked_mids"] = p_mids

        is_single_mod = (len(matched_mids) == 1)
        for m_id in matched_mids:
            if target_mid_up and target_mid_up != m_id:
                continue
            info = gmodif_info.get(m_id)
            title = f"{info['desc']} [{m_id}]" if (info and info["desc"]) else f"{unit_names.get(m_id, m_id)} [{m_id}]"
            card = modifier_cards.setdefault(m_id, {
                "entry_id": m_id, "rel_path": parsed["rel_path"], "all_rel_paths": [],
                "filename": parsed["filename"], "category": "units" if m_id[4:6] == "UM" else parsed["category"],
                "category_label": "Юниты" if m_id[4:6] == "UM" else parsed["category_label"],
                "encoding": parsed["encoding"], "linked_ids": [m_id], "params": [], "delegates": [],
                "title": title, "all_titles": [title], "assigned_units": sorted(units_by_modif.get(m_id, set())),
                "desc_id": (info.get("desc_id", "") if info else ""),
                "desc_text": (info.get("raw_desc", "") if info else ""),
            })
            existing = {(x["rel_path"], x["id"]) for x in card["params"]}
            for pi in parsed["params"]:
                if (m_id in pi.get("linked_mids", []) or (is_single_mod and not pi.get("related_syms"))) and (pi["rel_path"], pi["id"]) not in existing:
                    existing.add((pi["rel_path"], pi["id"]))
                    card["params"].append(pi)
                    if pi["rel_path"] not in card["all_rel_paths"]:
                        card["all_rel_paths"].append(pi["rel_path"])
            if card["all_rel_paths"]:
                card["rel_path"] = card["all_rel_paths"][0]
                modif_script_map[m_id] = card["rel_path"]

    results = [c for c in modifier_cards.values() if c["params"]]
    results.sort(key=lambda x: (x["category"], x["title"].lower()))
    return {"has_scripts": True, "scripts": results, "modif_script_map": modif_script_map}

def _update_dbf_text_by_id(game_root: str, txt_id: str, new_text: str, b_root: str, ts: str):
    tid_up = clean_id(txt_id).upper()
    if not tid_up or tid_up == "G000000000":
        return False, ""
    candidates = [
        _find_file_ci(os.path.join(game_root, "Globals"), "Tglobal.dbf"),
        _find_file_ci(os.path.join(game_root, "Interf"), "TApp.dbf"),
        _find_file_ci(os.path.join(game_root, "Interf"), "TAppEdit.DBF"),
    ]
    for dbf_path in [p for p in candidates if p and os.path.isfile(p)]:
        with open(dbf_path, "rb") as f:
            buf = bytearray(f.read())
        if len(buf) < 32:
            continue
        num_rec = int.from_bytes(buf[4:8], "little")
        hdr_len = int.from_bytes(buf[8:10], "little")
        rec_len = int.from_bytes(buf[10:12], "little")
        fields, pos, f_off = {}, 32, 1
        while pos + 32 <= hdr_len and buf[pos] != 0x0D:
            fname = buf[pos:pos + 11].split(b"\x00")[0].decode("ascii", errors="ignore").upper()
            flen = buf[pos + 16]
            fields[fname] = (f_off, flen)
            f_off += flen
            pos += 32
        id_col = "TXT_ID" if "TXT_ID" in fields else ("TEXT_ID" if "TEXT_ID" in fields else "")
        if not id_col or "TEXT" not in fields:
            continue
        id_off, id_len = fields[id_col]
        tx_off, tx_len = fields["TEXT"]
        for i in range(num_rec):
            r_start = hdr_len + i * rec_len
            if r_start + rec_len > len(buf) or buf[r_start] == 0x2A:
                continue
            cur_id = clean_id(buf[r_start + id_off:r_start + id_off + id_len].decode("cp866", errors="ignore")).upper()
            if cur_id == tid_up:
                rel_dbf = os.path.relpath(dbf_path, game_root)
                snap_dir = os.path.join(b_root, f"{ts}_LuaDesc_{os.path.splitext(os.path.basename(dbf_path))[0]}")
                os.makedirs(os.path.join(snap_dir, os.path.dirname(rel_dbf)), exist_ok=True)
                shutil.copy2(dbf_path, os.path.join(snap_dir, rel_dbf))
                raw_bytes = str(new_text or "").encode("cp866", errors="replace")[:tx_len]
                buf[r_start + tx_off:r_start + tx_off + tx_len] = raw_bytes.ljust(tx_len, b" ")
                with open(dbf_path, "wb") as f:
                    f.write(buf)
                root_cfg.ensure_dbf_integrity(dbf_path)
                return True, os.path.basename(dbf_path)
    return False, ""

def save_lua_script_edits(game_dir: str, rel_path: str, edits: list, desc_edit: dict = None):
    game_root = os.path.normpath(game_dir or "")
    if not game_root:
        return False, "Не задан путь к папке игры."
    root_cfg.init_paths(game_root)
    b_root = root_cfg.get_game_backup_root(game_root)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    desc_saved_msg = ""
    if isinstance(desc_edit, dict) and desc_edit.get("desc_id"):
        new_txt = str(desc_edit.get("text") or "").strip()
        old_txt = str(desc_edit.get("orig_text") or "").strip()
        if new_txt != old_txt:
            ok_d, dbf_name = _update_dbf_text_by_id(game_root, desc_edit["desc_id"], new_txt, b_root, ts)
            if ok_d:
                desc_saved_msg = f"текст описания обновлён в {dbf_name}"

    edits_by_file = {}
    for item in (edits or []):
        target_rel = str(item.get("rel_path") or rel_path or "").split(",")[0].replace("\\", "/").lstrip("/").strip()
        if not target_rel:
            continue
        edits_by_file.setdefault(target_rel, []).append(item)

    if not edits_by_file:
        return True, "Изменений не обнаружено — файлы не перезаписывались."

    total_saved = 0
    saved_files = []
    root_cfg.init_paths(game_root)
    b_root = root_cfg.get_game_backup_root(game_root)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")

    for safe_rel, file_edits in edits_by_file.items():
        full_path = os.path.normpath(os.path.join(game_root, safe_rel))
        if not full_path.startswith(os.path.join(game_root, "Scripts")):
            return False, f"Недопустимый путь к Lua-скрипту: {safe_rel}"
        if not os.path.isfile(full_path):
            return False, f"Файл скрипта не найден: {safe_rel}"

        parsed = parse_lua_file_params(full_path, game_root)
        params_by_id = {p["id"]: p for p in parsed["params"]}
        if not params_by_id:
            continue

        text, encoding = _read_lua_text(full_path)
        replacements = []
        for item in file_edits:
            pid = str(item.get("id") or "")
            p_info = params_by_id.get(pid)
            if not p_info:
                continue
            new_raw = item.get("value")
            try:
                num_f = float(new_raw)
                rep_str = str(int(num_f)) if num_f.is_integer() else str(num_f)
            except (ValueError, TypeError):
                return False, f"Некорректное числовое значение для «{p_info['label']}»: {new_raw}"
            if str(p_info["value"]) == rep_str:
                continue
            replacements.append((p_info["start"], p_info["end"], rep_str))

        if not replacements:
            continue

        stem = os.path.splitext(os.path.basename(full_path))[0]
        snap_dir = os.path.join(b_root, f"{ts}_LuaScript_{stem}")
        dst_bak = os.path.join(snap_dir, os.path.dirname(safe_rel))
        os.makedirs(dst_bak, exist_ok=True)
        shutil.copy2(full_path, os.path.join(dst_bak, os.path.basename(full_path)))

        replacements.sort(key=lambda x: x[0], reverse=True)
        new_text = text
        for start, end, rep_str in replacements:
            new_text = new_text[:start] + rep_str + new_text[end:]

        with open(full_path, "wb") as f:
            f.write(new_text.encode(encoding))

        total_saved += len(replacements)
        saved_files.append(safe_rel)

    if total_saved == 0 and not desc_saved_msg:
        return True, "Изменений не обнаружено — файлы не перезаписывались."
    parts = []
    if total_saved > 0:
        parts.append(f"параметров в Lua: {total_saved} ({', '.join(saved_files)})")
    if desc_saved_msg:
        parts.append(desc_saved_msg)
    return True, f"Сохранено ({'; '.join(parts)})!"
