import os
import sys
import json
import time
import shutil
import zipfile
import tempfile
import subprocess
import urllib.request
import urllib.error

APP_VERSION = "1.3.3"
GITHUB_REPO = "ahmadetff/D2UnitForge"  # Укажите ваш логин/репозиторий на GitHub

PROTECTED_NAMES = {
    "d2unitforge_settings.json",
    "mods",
    "portrait_frames",
    "__pycache__",
    ".git",
}


def _parse_ver(v_str: str) -> tuple:
    s = str(v_str or "").strip().lstrip("vV")
    nums = []
    for part in s.split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        nums.append(int(digits) if digits else 0)
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums[:4])


def _format_exc(exc: Exception) -> str:
    msg = str(exc).strip()
    name = type(exc).__name__
    return f"{name}: {msg}" if msg else name


def check_for_updates() -> dict:
    """Проверяет последний релиз (или тег) на GitHub."""
    url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"D2UnitForge/{APP_VERSION}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {
                "ok": False,
                "current_version": APP_VERSION,
                "message": f"Релизы не найдены в репозитории {GITHUB_REPO} (HTTP 404). Проверьте имя репозитория в updater.py или создайте первый Release на GitHub.",
            }
        return {"ok": False, "current_version": APP_VERSION, "message": f"Ошибка GitHub API: HTTP {e.code}"}
    except Exception as exc:
        return {"ok": False, "current_version": APP_VERSION, "message": f"Нет связи с GitHub: {_format_exc(exc)}"}

    latest_tag = str(data.get("tag_name") or "").strip()
    release_name = str(data.get("name") or latest_tag).strip()
    changelog = str(data.get("body") or "Описание изменений не указано.").strip()
    html_url = str(data.get("html_url") or f"https://github.com/{GITHUB_REPO}/releases").strip()

    is_frozen = _is_compiled_app()
    assets = data.get("assets") or []
    download_url = ""
    asset_name = ""

    # Если запущен .exe — ищем в ассетах .exe или .zip, иначе берём zipball исходников
    if is_frozen:
        for a in assets:
            nm = str(a.get("name") or "")
            if nm.lower().endswith(".exe") or nm.lower().endswith(".zip"):
                download_url = str(a.get("browser_download_url") or "")
                asset_name = nm
                break
    else:
        for a in assets:
            nm = str(a.get("name") or "")
            if nm.lower().endswith(".zip") and "src" in nm.lower():
                download_url = str(a.get("browser_download_url") or "")
                asset_name = nm
                break
        if not download_url:
            download_url = str(data.get("zipball_url") or "")
            asset_name = f"{latest_tag or 'update'}.zip"

    has_update = _parse_ver(latest_tag) > _parse_ver(APP_VERSION)
    return {
        "ok": True,
        "current_version": APP_VERSION,
        "latest_version": latest_tag.lstrip("vV") or APP_VERSION,
        "release_name": release_name,
        "changelog": changelog,
        "has_update": has_update,
        "download_url": download_url,
        "asset_name": asset_name,
        "html_url": html_url,
        "repo": GITHUB_REPO,
    }


def _is_compiled_app() -> bool:
    return bool(getattr(sys, "frozen", False) or ("__compiled__" in globals()))


def _get_real_exe_path() -> str:
    for env_key in ("NUITKA_ONEFILE_BINARY", "NUITKA_ONEFILE_PARENT"):
        val = os.environ.get(env_key)
        if val and os.path.exists(val):
            return os.path.abspath(val)
    if sys.argv and sys.argv[0]:
        cand = os.path.abspath(sys.argv[0])
        if os.path.isfile(cand) and cand.lower().endswith(".exe"):
            return cand
        if os.path.isfile(cand + ".exe"):
            return cand + ".exe"
    return os.path.abspath(sys.executable)


def download_and_apply_update(download_url: str, asset_name: str = "") -> tuple[bool, str]:
    """Скачивает обновление с GitHub, распаковывает и запускает перезапуск программы."""
    if not download_url:
        return False, "Не найдена ссылка для скачивания релиза."

    is_compiled = _is_compiled_app()
    real_exe = _get_real_exe_path()
    base_dir = os.path.dirname(real_exe if is_compiled else os.path.abspath(__file__))
    tmp_dir = tempfile.mkdtemp(prefix="d2uf_upd_")
    dl_name = asset_name or "update_pkg.zip"
    dl_path = os.path.join(tmp_dir, dl_name)
    cmd_exe = os.environ.get("COMSPEC") or os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "cmd.exe")

    try:
        print(f"Скачиваем обновление с GitHub: {dl_name}...")
        req = urllib.request.Request(download_url, headers={"User-Agent": f"D2UnitForge/{APP_VERSION}"})
        with urllib.request.urlopen(req, timeout=60) as resp, open(dl_path, "wb") as out_f:
            shutil.copyfileobj(resp, out_f)

        if is_compiled and dl_name.lower().endswith(".exe"):
            bat_path = os.path.join(tmp_dir, "apply_upd.bat")
            with open(bat_path, "w", encoding="cp866") as bf:
                bf.write("@echo off\r\n")
                bf.write("set /a tries=0\r\n")
                bf.write(":retry_move\r\n")
                bf.write("timeout /t 1 /nobreak >nul\r\n")
                bf.write(f'move /y "{dl_path}" "{real_exe}" >nul 2>&1\r\n')
                bf.write("if errorlevel 1 (\r\n")
                bf.write("    set /a tries+=1\r\n")
                bf.write("    if %tries% LSS 15 goto retry_move\r\n")
                bf.write(")\r\n")
                bf.write(f'start "" "{real_exe}"\r\n')
                bf.write(f'rmdir /s /q "{tmp_dir}" >nul 2>&1\r\n')
            subprocess.Popen([cmd_exe, "/c", bat_path], creationflags=0x08000000, close_fds=True)
            return True, "RESTART_REQUIRED"

        extract_dir = os.path.join(tmp_dir, "extracted")
        os.makedirs(extract_dir, exist_ok=True)
        with zipfile.ZipFile(dl_path, "r") as zf:
            zf.extractall(extract_dir)

        entries = os.listdir(extract_dir)
        src_root = extract_dir
        if len(entries) == 1 and os.path.isdir(os.path.join(extract_dir, entries[0])):
            src_root = os.path.join(extract_dir, entries[0])

        if is_compiled:
            bat_path = os.path.join(tmp_dir, "apply_upd.bat")
            with open(bat_path, "w", encoding="cp866") as bf:
                bf.write("@echo off\r\n")
                bf.write("timeout /t 2 /nobreak >nul\r\n")
                bf.write(f'xcopy /e /y /i "{src_root}\\*" "{base_dir}\\"\r\n')
                bf.write(f'start "" "{real_exe}"\r\n')
            subprocess.Popen([cmd_exe, "/c", bat_path], creationflags=0x08000000)
            return True, "RESTART_REQUIRED"

        print("Копируем обновлённые файлы в папку программы...")
        for root_walk, dirs, files in os.walk(src_root):
            rel = os.path.relpath(root_walk, src_root)
            rel_parts = [] if rel == "." else rel.split(os.sep)
            if rel_parts and rel_parts[0].lower() in PROTECTED_NAMES:
                dirs[:] = []
                continue
            dst_folder = base_dir if rel == "." else os.path.join(base_dir, rel)
            os.makedirs(dst_folder, exist_ok=True)
            for fn in files:
                if fn.lower() in PROTECTED_NAMES:
                    continue
                shutil.copy2(os.path.join(root_walk, fn), os.path.join(dst_folder, fn))

        shutil.rmtree(tmp_dir, ignore_errors=True)
        app_py = os.path.join(base_dir, "app.py")
        py_exe = sys.executable if os.path.exists(sys.executable) else "python"
        subprocess.Popen([py_exe, app_py], cwd=base_dir)
        return True, "RESTART_REQUIRED"

    except Exception as exc:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        return False, f"Ошибка обновления: {_format_exc(exc)}"