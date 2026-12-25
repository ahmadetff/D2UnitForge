import os
import json

# Пути к ресурсам
IMGS_DIR = r"D:\Vanilla\Disciples 2 - Rise of the Elves\Imgs"
DBF_DIR = r"D:\Vanilla\Disciples 2 - Rise of the Elves\Globals"

EVENTS_FF = os.path.join(IMGS_DIR, "Events.ff")
ISOUNIT_FF = os.path.join(IMGS_DIR, "Isounit.ff")
GUNITS_DBF = os.path.join(DBF_DIR, "Gunits.dbf")
GATTACKS_DBF = os.path.join(DBF_DIR, "Gattacks.dbf")
TGLOBAL_DBF = os.path.join(DBF_DIR, "Tglobal.dbf")
BATUNITS_FF = os.path.join(IMGS_DIR, "BatUnits.ff")
ISOANIM_FF = os.path.join(IMGS_DIR, "IsoAnim.ff")
MIDGARD_WDB = r"D:\Vanilla\Disciples 2 - Rise of the Elves\Sounds\Midgard.wdb"

# Пути из City.py
CAPITAL_FF = os.path.join(IMGS_DIR, "Capital.ff")
CAPITAL_DAT = os.path.join(IMGS_DIR, "capital.dat")
GBUILD_DBF = os.path.join(DBF_DIR, "Gbuild.DBF")
ICONBLD_FF = os.path.join(IMGS_DIR, "IconBld.ff")
FACES_FF = os.path.join(IMGS_DIR, "Faces.ff")

import sys
def _resolve_base_dir():
    if getattr(sys, "frozen", False) or "__compiled__" in globals():
        for env_key in ("NUITKA_ONEFILE_BINARY", "NUITKA_ONEFILE_PARENT"):
            val = os.environ.get(env_key)
            if val and os.path.exists(val):
                return os.path.dirname(os.path.abspath(val))
        if sys.argv and sys.argv[0]:
            cand = os.path.abspath(sys.argv[0])
            if os.path.isfile(cand):
                return os.path.dirname(cand)
            if os.path.isfile(cand + ".exe"):
                return os.path.dirname(cand + ".exe")
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))

BASE_DIR = _resolve_base_dir()
OUTPUT_HTML = os.path.join(BASE_DIR, "Disciples2_Unit_Catalog.html")

# Словари
CAPITAL_ICON_MAP = {
    "G000RR0000": "G000FT0000HU0",
    "G000RR0001": "G000FT0000DWC0",
    "G000RR0002": "G000FT0000HE0",
    "G000RR0003": "G000FT0000UN0",
    "G000RR0005": "G000FT0000EL0",
}

SOURCE_NAMES = {
    0: "Оружие", 1: "Разум", 2: "Жизнь", 3: "Смерть",
    4: "Огонь", 5: "Вода", 6: "Земля", 7: "Воздух"
}

REACH_NAMES = {1: "Все воины", 2: "Любой воин", 3: "Соседний воин"}
OUTPUT_CAPITALS_HTML = os.path.join(BASE_DIR, "Disciples2_Capitals.html")
import shutil
from datetime import datetime

ZERO_BACKUP_NAME = "0000_INITIAL_ZERO"
PROTECTED_DETACH_BACKUP_NAME = "0001_PRE_AUTODETACH"
PROTECTED_BACKUP_NAMES = {ZERO_BACKUP_NAME, PROTECTED_DETACH_BACKUP_NAME}
MAX_REGULAR_BACKUPS = 10

TRACKED_GAME_FILES = [
    ("Globals", "Gunits.dbf"),
    ("Globals", "Gattacks.dbf"),
    ("Globals", "Tglobal.dbf"),
    ("Globals", "GRace.dbf"),
    ("Globals", "Gbuild.DBF"),
    ("Globals", "GbuiList.dbf"),
    ("Globals", "Gimmu.dbf"),
    ("Globals", "GimmuC.dbf"),
    ("Globals", "GUmodif.dbf"),
    ("Globals", "GDynUpgr.DBF"),
    ("Globals", "GLabi.dbf"),
    ("Globals", "GMabi.dbf"),
    ("Globals", "Gtransf.dbf"),
    ("Imgs", "Events.ff"),
    ("Imgs", "Faces.ff"),
    ("Imgs", "BatUnits.ff"),
    ("Imgs", "ISOUnit.ff"),
    ("Imgs", "IconBld.ff"),
    ("Imgs", "Capital.ff"),
    ("Imgs", "capital.dat"),
    ("Interf", "Interf.ff"),
    ("Interf", "Interf.dlg"),
    ("Sounds", "Battle.wdt"),
    ("Sounds", "Midgard.wdb"),
    ("", "Discipl2.exe"),
]


def get_game_backup_root(game_root_dir=None):
    root = os.path.normpath(game_root_dir) if game_root_dir else os.path.dirname(DBF_DIR)
    return os.path.join(root, "D2UnitForge_Backups")


def _find_case_insensitive_file(folder, target_name):
    if not os.path.isdir(folder):
        return None
    t_low = target_name.lower()
    for fn in os.listdir(folder):
        if fn.lower() == t_low:
            return os.path.join(folder, fn)
    return None


def _copy_tracked_files_to(target_dir, game_root, prefer_orig=False, dbf_only=False, only_files=None):
    allowed = {x.replace("\\", "/").lower() for x in only_files} if only_files else None
    for sub_dir, fname in TRACKED_GAME_FILES:
        if dbf_only and sub_dir != "Globals":
            continue
        if allowed is not None and f"{sub_dir}/{fname}".lower() not in allowed:
            continue
        src_folder = os.path.join(game_root, sub_dir)
        src_file = None
        if prefer_orig:
            src_file = _find_case_insensitive_file(src_folder, fname + ".orig")
        if not src_file:
            src_file = _find_case_insensitive_file(src_folder, fname)
        if src_file and os.path.isfile(src_file):
            dst_sub = os.path.join(target_dir, sub_dir)
            os.makedirs(dst_sub, exist_ok=True)
            real_name = os.path.basename(src_file)
            if real_name.lower().endswith(".orig"):
                real_name = real_name[:-5]
            shutil.copy2(src_file, os.path.join(dst_sub, real_name))


def _backfill_missing_tracked_files(target_dir, game_root, b_root, prefer_orig=True):
    """Докладывает в защищённый бэкап только те файлы из TRACKED_GAME_FILES, которых в нём ещё нет."""
    added = []
    other_backups = sorted([
        os.path.join(b_root, d) for d in os.listdir(b_root)
        if os.path.isdir(os.path.join(b_root, d)) and os.path.join(b_root, d) != target_dir
    ]) if os.path.isdir(b_root) else []

    for sub_dir, fname in TRACKED_GAME_FILES:
        dst_sub = os.path.join(target_dir, sub_dir)
        if _find_case_insensitive_file(dst_sub, fname):
            continue

        src_file = None
        if prefer_orig:
            src_file = _find_case_insensitive_file(os.path.join(game_root, sub_dir), fname + ".orig")
        if not src_file:
            for ob in other_backups:
                cand = _find_case_insensitive_file(os.path.join(ob, sub_dir), fname)
                if cand and os.path.isfile(cand):
                    src_file = cand
                    break
        if not src_file:
            src_file = _find_case_insensitive_file(os.path.join(game_root, sub_dir), fname)

        if src_file and os.path.isfile(src_file):
            os.makedirs(dst_sub, exist_ok=True)
            real_name = os.path.basename(src_file)
            if real_name.lower().endswith(".orig"):
                real_name = real_name[:-5]
            shutil.copy2(src_file, os.path.join(dst_sub, real_name))
            added.append(f"{sub_dir}/{real_name}")
    return added


def ensure_zero_backup(game_root_dir=None):
    """Создаёт нулевой бэкап и докладывает в него недостающие новые отслеживаемые файлы без перезаписи существующих."""
    game_root = os.path.normpath(game_root_dir) if game_root_dir else os.path.dirname(DBF_DIR)
    if not os.path.isdir(os.path.join(game_root, "Globals")):
        return None
    b_root = get_game_backup_root(game_root)
    os.makedirs(b_root, exist_ok=True)
    zero_dir = os.path.join(b_root, ZERO_BACKUP_NAME)
    if os.path.exists(zero_dir):
        added = _backfill_missing_tracked_files(zero_dir, game_root, b_root, prefer_orig=True)
        if added:
            print(f"В нулевой бэкап добавлены недостающие файлы ({len(added)}): {', '.join(added)}")
        return zero_dir

    print("Создаём нулевой эталонный бэкап (Globals, Imgs, Interf, Sounds)...")
    os.makedirs(zero_dir, exist_ok=True)
    _copy_tracked_files_to(zero_dir, game_root, prefer_orig=True)
    ts_human = datetime.now().strftime("%d.%m.%Y %H:%M:%S")
    with open(os.path.join(zero_dir, "meta.json"), "w", encoding="utf-8") as f:
        json.dump({
            "folder": ZERO_BACKUP_NAME,
            "title": "Нулевой эталонный бэкап",
            "details": "Исходное состояние файлов игры до редактирования",
            "time": ts_human,
            "is_zero": True,
        }, f, ensure_ascii=False, indent=2)
    return zero_dir


def ensure_pre_detach_backup(game_root_dir=None, details_text="Состояние файлов игры до авто-разделения BASE_UNIT"):
    """Создаёт несгораемый защищённый бэкап перед авто-детачем и дополняет его недостающими файлами."""
    game_root = os.path.normpath(game_root_dir) if game_root_dir else os.path.dirname(DBF_DIR)
    if not os.path.isdir(os.path.join(game_root, "Globals")):
        return None
    ensure_zero_backup(game_root)
    b_root = get_game_backup_root(game_root)
    os.makedirs(b_root, exist_ok=True)
    detach_dir = os.path.join(b_root, PROTECTED_DETACH_BACKUP_NAME)
    if os.path.exists(detach_dir):
        _backfill_missing_tracked_files(detach_dir, game_root, b_root, prefer_orig=False)
        return detach_dir

    print("Создаём защищённый бэкап перед авто-разделением юнитов (0001_PRE_AUTODETACH)...")
    os.makedirs(detach_dir, exist_ok=True)
    _copy_tracked_files_to(detach_dir, game_root, prefer_orig=False)
    ts_human = datetime.now().strftime("%d.%m.%Y %H:%M:%S")
    with open(os.path.join(detach_dir, "meta.json"), "w", encoding="utf-8") as f:
        json.dump({
            "folder": PROTECTED_DETACH_BACKUP_NAME,
            "title": "🔒 До авто-разделения BASE_UNIT",
            "details": details_text,
            "time": ts_human,
            "is_zero": True,
            "is_protected": True,
        }, f, ensure_ascii=False, indent=2)
    return detach_dir


def init_paths(game_root_dir=None):
    ensure_zero_backup(game_root_dir)


def _prune_old_backups(b_root):
    regular = sorted([
        d for d in os.listdir(b_root)
        if d not in PROTECTED_BACKUP_NAMES and os.path.isdir(os.path.join(b_root, d))
    ])
    while len(regular) > MAX_REGULAR_BACKUPS:
        oldest = regular.pop(0)
        shutil.rmtree(os.path.join(b_root, oldest), ignore_errors=True)


def make_snapshot(action_title, details="", dbf_only=False, only_files=None):
    game_root = os.path.dirname(DBF_DIR)
    ensure_zero_backup(game_root)
    b_root = get_game_backup_root(game_root)
    os.makedirs(b_root, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    ts_human = datetime.now().strftime("%d.%m.%Y %H:%M:%S")
    safe_title = "".join(c if c.isalnum() or c in ("_", "-", " ") else "_" for c in action_title).strip().replace(" ", "_")
    folder_name = f"{ts}_{safe_title}"
    snap_dir = os.path.join(b_root, folder_name)
    os.makedirs(snap_dir, exist_ok=True)

    _copy_tracked_files_to(snap_dir, game_root, prefer_orig=False, dbf_only=dbf_only, only_files=only_files)

    with open(os.path.join(snap_dir, "meta.json"), "w", encoding="utf-8") as f:
        json.dump({
            "folder": folder_name,
            "title": action_title,
            "details": details,
            "time": ts_human,
            "is_zero": False,
        }, f, ensure_ascii=False, indent=2)

    _prune_old_backups(b_root)
    return {"folder": folder_name, "path": snap_dir}


def list_game_backups(game_root_dir=None):
    game_root = os.path.normpath(game_root_dir) if game_root_dir else os.path.dirname(DBF_DIR)
    ensure_zero_backup(game_root)
    b_root = get_game_backup_root(game_root)
    if not os.path.isdir(b_root):
        return []
    items = []
    for folder in sorted(os.listdir(b_root), reverse=True):
        f_path = os.path.join(b_root, folder)
        if not os.path.isdir(f_path):
            continue
        meta_path = os.path.join(f_path, "meta.json")
        if os.path.exists(meta_path):
            try:
                with open(meta_path, "r", encoding="utf-8") as f:
                    items.append(json.load(f))
                continue
            except Exception:
                pass
        items.append({
            "folder": folder,
            "title": "Нулевой эталон" if folder == ZERO_BACKUP_NAME else ("🔒 До авто-разделения BASE_UNIT" if folder == PROTECTED_DETACH_BACKUP_NAME else folder),
            "details": "",
            "time": "",
            "is_zero": (folder in PROTECTED_BACKUP_NAMES),
            "is_protected": (folder in PROTECTED_BACKUP_NAMES),
        })
    items.sort(key=lambda x: (0 if x.get("is_zero") else 1, x.get("folder", "")), reverse=False)
    regular = [x for x in items if not x.get("is_zero")]
    regular.sort(key=lambda x: x.get("folder", ""), reverse=True)
    zeros = [x for x in items if x.get("is_zero")]
    return zeros + regular


def restore_game_backup(folder_name, game_root_dir=None):
    game_root = os.path.normpath(game_root_dir) if game_root_dir else os.path.dirname(DBF_DIR)
    b_root = get_game_backup_root(game_root)
    snap_dir = os.path.join(b_root, os.path.basename(folder_name))
    if not os.path.isdir(snap_dir):
        return False, "Выбранный бэкап не найден."

    for sub_dir, fname in TRACKED_GAME_FILES:
        src_sub = os.path.join(snap_dir, sub_dir)
        src_file = _find_case_insensitive_file(src_sub, fname)
        if src_file and os.path.isfile(src_file):
            dst_sub = os.path.join(game_root, sub_dir)
            os.makedirs(dst_sub, exist_ok=True)
            existing_dst = _find_case_insensitive_file(dst_sub, fname)
            dst_path = existing_dst if existing_dst else os.path.join(dst_sub, os.path.basename(src_file))
            shutil.copy2(src_file, dst_path)
            if sub_dir == "Globals":
                ensure_dbf_integrity(dst_path)
            else:
                # Удаляем .orig, чтобы при следующем клонировании создался свежий .orig от восстановленного файла
                orig_f = dst_path + ".orig"
                if os.path.exists(orig_f):
                    os.remove(orig_f)

    return True, "Файлы игры успешно восстановлены из бэкапа!"


def ensure_dbf_integrity(dbf_path):
    if not os.path.exists(dbf_path):
        return
    with open(dbf_path, "rb+") as f:
        raw = bytearray(f.read())
        if len(raw) < 32:
            return
        hdr_len = int.from_bytes(raw[8:10], "little")
        if 0 < hdr_len - 1 < len(raw):
            raw[hdr_len - 1] = 0x0D
        if not raw.endswith(b"\x1a"):
            raw.append(0x1A)
        f.seek(0)
        f.write(raw)
        f.truncate()

SETTINGS_JSON = os.path.join(BASE_DIR, "settings.json")


def set_game_dir(game_dir):
    global GAME_DIR, IMGS_DIR, DBF_DIR
    global EVENTS_FF, ISOUNIT_FF, GUNITS_DBF, GATTACKS_DBF, TGLOBAL_DBF
    global BATUNITS_FF, ISOANIM_FF, MIDGARD_WDB
    global CAPITAL_FF, CAPITAL_DAT, GBUILD_DBF, ICONBLD_FF, FACES_FF

    GAME_DIR = os.path.normpath(game_dir)
    IMGS_DIR = os.path.join(GAME_DIR, "Imgs")
    DBF_DIR = os.path.join(GAME_DIR, "Globals")

    EVENTS_FF = os.path.join(IMGS_DIR, "Events.ff")
    ISOUNIT_FF = os.path.join(IMGS_DIR, "Isounit.ff")
    GUNITS_DBF = os.path.join(DBF_DIR, "Gunits.dbf")
    GATTACKS_DBF = os.path.join(DBF_DIR, "Gattacks.dbf")
    TGLOBAL_DBF = os.path.join(DBF_DIR, "Tglobal.dbf")
    BATUNITS_FF = os.path.join(IMGS_DIR, "BatUnits.ff")
    ISOANIM_FF = os.path.join(IMGS_DIR, "IsoAnim.ff")
    MIDGARD_WDB = os.path.join(GAME_DIR, "Sounds", "Midgard.wdb")

    CAPITAL_FF = os.path.join(IMGS_DIR, "Capital.ff")
    CAPITAL_DAT = os.path.join(IMGS_DIR, "capital.dat")
    GBUILD_DBF = os.path.join(DBF_DIR, "Gbuild.DBF")
    ICONBLD_FF = os.path.join(IMGS_DIR, "IconBld.ff")
    FACES_FF = os.path.join(IMGS_DIR, "Faces.ff")


def load_saved_game_dir():
    if os.path.exists(SETTINGS_JSON):
        try:
            with open(SETTINGS_JSON, "r", encoding="utf-8") as f:
                saved = json.load(f).get("game_dir", "").strip()
            if saved and os.path.exists(os.path.join(saved, "Globals", "Gunits.dbf")):
                set_game_dir(saved)
                return saved
        except Exception:
            pass
    default_root = os.path.dirname(DBF_DIR)
    set_game_dir(default_root)
    return default_root


def save_game_dir_setting(game_dir):
    set_game_dir(game_dir)
    with open(SETTINGS_JSON, "w", encoding="utf-8") as f:
        json.dump({"game_dir": GAME_DIR}, f, ensure_ascii=False, indent=2)


GAME_DIR = load_saved_game_dir()

def _last_dirs_file() -> str:
    return os.path.join(BASE_DIR, ".d2uf_last_dirs.json")


def get_last_dir(category: str = "default", fallback: str = "") -> str:
    try:
        p = _last_dirs_file()
        if os.path.isfile(p):
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
            saved = str(data.get(category) or "").strip()
            if saved and os.path.isdir(saved):
                return saved
    except Exception:
        pass
    if fallback and os.path.isdir(fallback):
        return fallback
    return GAME_DIR if os.path.isdir(GAME_DIR) else BASE_DIR


def set_last_dir(path_or_file: str, category: str = "default") -> None:
    if not path_or_file:
        return
    norm = os.path.normpath(path_or_file)
    folder = norm if os.path.isdir(norm) else os.path.dirname(norm)
    if not folder or not os.path.isdir(folder):
        return
    try:
        p = _last_dirs_file()
        data = {}
        if os.path.isfile(p):
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
        data[category] = folder
        with open(p, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass