import os
import sys
import io
import json
import zipfile
import platform
import traceback
import threading
from datetime import datetime
from collections import deque

LOG_RING = deque(maxlen=400)
ERROR_RING = deque(maxlen=60)
_LOCK = threading.Lock()


def log_line(msg: str, level: str = "INFO"):
    ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
    line = f"[{ts}] [{level}] {msg}"
    with _LOCK:
        LOG_RING.append(line)


def record_exception(context: str, exc: BaseException = None, tb_str: str = ""):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if not tb_str:
        tb_str = traceback.format_exc() if exc is not None else "".join(traceback.format_stack())
    entry = {
        "time": ts,
        "context": context,
        "error": f"{type(exc).__name__}: {exc}" if exc else context,
        "traceback": tb_str.strip(),
    }
    with _LOCK:
        ERROR_RING.append(entry)
        LOG_RING.append(f"[{ts}] [ERROR] {context}: {entry['error']}")


def record_client_error(payload: dict):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    msg = str(payload.get("message") or "JS Error").strip()
    src = str(payload.get("source") or "").strip()
    stack = str(payload.get("stack") or "").strip()
    entry = {
        "time": ts,
        "context": f"Browser UI ({src})" if src else "Browser UI",
        "error": msg,
        "traceback": stack or msg,
    }
    with _LOCK:
        ERROR_RING.append(entry)
        LOG_RING.append(f"[{ts}] [UI_ERR] {msg}")


def install_global_hooks(base_dir: str):
    err_log_path = os.path.join(base_dir, "D2UnitForge_error.log")

    def _sys_hook(exc_type, exc_value, exc_tb):
        tb_txt = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        record_exception("Unhandled Main Thread", exc_value, tb_txt)
        try:
            with open(err_log_path, "a", encoding="utf-8") as f:
                f.write(f"\n=== {datetime.now().isoformat()} ===\n{tb_txt}\n")
        except Exception:
            pass

    def _thread_hook(args):
        tb_txt = "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
        t_name = getattr(args.thread, "name", "Thread")
        record_exception(f"Unhandled Thread ({t_name})", args.exc_value, tb_txt)

    sys.excepthook = _sys_hook
    if hasattr(threading, "excepthook"):
        threading.excepthook = _thread_hook


def build_diagnostic_bundle(root_cfg, units_count: int = 0) -> tuple[str, bytes]:
    try:
        import updater as _upd
        app_ver = getattr(_upd, "APP_VERSION", None) or getattr(root_cfg, "APP_VERSION", "unknown")
    except Exception:
        app_ver = getattr(root_cfg, "APP_VERSION", "unknown")

    ts_file = datetime.now().strftime("%Y%m%d_%H%M%S")
    zip_name = f"D2UnitForge_Report_{ts_file}.zip"
    game_dir = getattr(root_cfg, "GAME_DIR", "") or ""
    globals_dir = os.path.join(game_dir, "Globals")

    dbf_files = []
    if os.path.isdir(globals_dir):
        for fn in sorted(os.listdir(globals_dir)):
            fp = os.path.join(globals_dir, fn)
            if os.path.isfile(fp):
                st = os.stat(fp)
                dbf_files.append({
                    "name": fn,
                    "size_kb": round(st.st_size / 1024, 1),
                    "mtime": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                })

    env_info = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "app_version": app_ver,
        "os": platform.platform(),
        "python": sys.version,
        "game_dir": game_dir,
        "has_scripts_dir": os.path.isdir(os.path.join(game_dir, "Scripts")),
        "indexed_units": units_count,
        "globals_files": dbf_files,
    }

    with _LOCK:
        logs_snapshot = list(LOG_RING)
        errors_snapshot = list(ERROR_RING)

    summary_lines = [
        f"D2UnitForge Diagnostic Report ({env_info['generated_at']})",
        f"Версия: {env_info['app_version']} | ОС: {env_info['os']}",
        f"Папка игры: {game_dir} (Scripts: {'Да' if env_info['has_scripts_dir'] else 'Нет'}, юнитов: {units_count})",
        f"Зафиксировано ошибок: {len(errors_snapshot)}",
        "-" * 60,
    ]
    for err in errors_snapshot[-10:]:
        summary_lines.append(f"[{err['time']}] {err['context']} -> {err['error']}")
        summary_lines.append(err["traceback"])
        summary_lines.append("-" * 60)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("summary.txt", "\n".join(summary_lines).encode("utf-8"))
        zf.writestr("environment.json", json.dumps(env_info, ensure_ascii=False, indent=2).encode("utf-8"))
        zf.writestr("errors.json", json.dumps(errors_snapshot, ensure_ascii=False, indent=2).encode("utf-8"))
        zf.writestr("console_log.txt", "\n".join(logs_snapshot).encode("utf-8"))

    return zip_name, buf.getvalue()
