import importlib.util
import json
import sys
import traceback
from pathlib import Path
import config as root_cfg
from parsers import clean_id, load_dbf_data


def get_app_base_dir() -> Path:
    return Path(root_cfg.BASE_DIR)


class PluginContext:
    def __init__(self):
        self.get_routes: dict[str, callable] = {}
        self.post_routes: dict[str, callable] = {}
        self.hooks: dict[str, list[callable]] = {}
        self.ui_snippets: list[str] = []
        self.menu_buttons: list[dict] = []
        self.all_plugins: list[dict] = []

        self.config = root_cfg
        self.load_dbf_data = load_dbf_data
        self.clean_id = clean_id

    @property
    def game_dir(self) -> Path:
        return Path(root_cfg.GAME_DIR)

    def make_snapshot(self, title: str, detail: str = ""):
        root_cfg.init_paths(str(self.game_dir))
        return root_cfg.make_snapshot(title, detail)

    def register_get(self, path: str, handler):
        self.get_routes[path] = handler

    def register_post(self, path: str, handler):
        self.post_routes[path] = handler

    def register_hook(self, event_name: str, callback):
        """Подписка плагина на событие ядра: on_unit_saved, on_unit_deleted, on_tree_saved, on_units_loaded."""
        self.hooks.setdefault(event_name, []).append(callback)

    def emit(self, event_name: str, **kwargs):
        """Вызывает все подписчики события event_name."""
        for cb in self.hooks.get(event_name, []):
            try:
                cb(self, **kwargs)
            except Exception as exc:
                print(f"[PluginHook:{event_name}] Ошибка в плагине: {exc}")
                traceback.print_exc()

    def apply_filters(self, event_name: str, value, **kwargs):
        """Прогоняет объект (кадр Image, payload, список проверок) через цепочку обработчиков плагинов."""
        cur = value
        for cb in self.hooks.get(event_name, []):
            try:
                res = cb(self, cur, **kwargs)
                if res is not None:
                    cur = res
            except Exception as exc:
                print(f"[PluginFilter:{event_name}] Ошибка в плагине: {exc}")
                traceback.print_exc()
        return cur

    def add_menu_button(self, btn_id: str, label: str, onclick_js: str, title: str = ""):
        """Регистрирует кнопку плагина для автоматической вставки в левое меню #side-drawer."""
        self.menu_buttons.append({
            "id": str(btn_id),
            "label": str(label),
            "onclick": str(onclick_js),
            "title": str(title or label),
        })

    def inject_html(self, html_or_script: str):
        if html_or_script and html_or_script.strip():
            self.ui_snippets.append(html_or_script)

    def read_json(self, req) -> dict:
        content_len = int(req.headers.get("Content-Length", 0))
        raw = req.rfile.read(content_len).decode("utf-8") if content_len > 0 else "{}"
        return json.loads(raw)

    def send_json(self, req, data: dict, status: int = 200):
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        req._send_bytes(raw, "application/json; charset=utf-8", status=status)


PLUGIN_CTX = PluginContext()


def _state_file_path() -> Path:
    return get_app_base_dir() / "plugins" / "_plugins_state.json"


def _load_disabled_set() -> set[str]:
    sf = _state_file_path()
    if sf.is_file():
        try:
            data = json.loads(sf.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return set(data.get("disabled", []))
        except Exception:
            pass
    return set()


def _save_disabled_set(disabled: set[str]):
    sf = _state_file_path()
    sf.parent.mkdir(parents=True, exist_ok=True)
    sf.write_text(json.dumps({"disabled": sorted(disabled)}, ensure_ascii=False, indent=2), encoding="utf-8")


def toggle_plugin_state(filename: str, enabled: bool) -> list[dict]:
    disabled = _load_disabled_set()
    if enabled:
        disabled.discard(filename)
    else:
        disabled.add(filename)
    _save_disabled_set(disabled)
    load_all_plugins()
    return PLUGIN_CTX.all_plugins


def load_all_plugins() -> PluginContext:
    plugins_dir = get_app_base_dir() / "plugins"
    plugins_dir.mkdir(parents=True, exist_ok=True)

    readme_file = plugins_dir / "_README_PLUGINS.txt"
    if not readme_file.exists():
        readme_file.write_text(
            "Поместите сюда .py файлы плагинов для D2UnitForge.\n"
            "Доступные хуки: on_unit_saved, on_unit_deleted, on_tree_saved, on_units_loaded.\n\n"
            "def register(ctx):\n"
            "    ctx.register_hook('on_unit_saved', lambda c, unit_id, mode: print('Сохранён:', unit_id))\n",
            encoding="utf-8",
        )

    disabled = _load_disabled_set()
    PLUGIN_CTX.get_routes.clear()
    PLUGIN_CTX.post_routes.clear()
    PLUGIN_CTX.hooks.clear()
    PLUGIN_CTX.ui_snippets.clear()
    PLUGIN_CTX.menu_buttons.clear()
    PLUGIN_CTX.all_plugins.clear()

    for py_file in sorted(plugins_dir.glob("*.py")):
        if py_file.name.startswith("_"):
            continue
        is_enabled = py_file.name not in disabled
        info = {
            "file": py_file.name,
            "name": py_file.stem,
            "version": "1.0",
            "desc": "",
            "enabled": is_enabled,
            "error": "",
        }
        mod_name = f"d2uf_plugin_{py_file.stem}"
        try:
            spec = importlib.util.spec_from_file_location(mod_name, str(py_file))
            if not spec or not spec.loader:
                continue
            mod = importlib.util.module_from_spec(spec)
            sys.modules[mod_name] = mod
            spec.loader.exec_module(mod)
            info["name"] = getattr(mod, "PLUGIN_NAME", py_file.stem)
            info["version"] = getattr(mod, "PLUGIN_VERSION", "1.0")
            info["desc"] = getattr(mod, "PLUGIN_DESC", "")
            if is_enabled and hasattr(mod, "register") and callable(mod.register):
                mod.register(PLUGIN_CTX)
                print(f"[PluginLoader] Активен плагин: {py_file.name}")
        except Exception as exc:
            info["error"] = str(exc)
            print(f"[PluginLoader] Ошибка в {py_file.name}: {exc}")
            traceback.print_exc()

        PLUGIN_CTX.all_plugins.append(info)

    return PLUGIN_CTX


_MANAGER_UI = """
<script>
(function() {
  async function refreshPluginsList() {
    const listEl = document.getElementById('plugin-list-container');
    const cntEl = document.getElementById('d2uf-pm-count');
    try {
      const res = await fetch('/api/plugins?t=' + Date.now());
      const data = await res.json();
      const items = data.plugins || [];
      if (cntEl) {
        const activeCnt = items.filter(p => p.enabled).length;
        cntEl.textContent = items.length ? `${activeCnt}/${items.length}` : '0';
        cntEl.style.color = activeCnt > 0 ? '#2ecc71' : '#888';
      }
      if (!listEl) return;
      if (!items.length) {
        listEl.innerHTML = '<div style="color:#888; text-align:center; padding:18px;">В папке plugins пока нет ни одного плагина (.py)</div>';
        return;
      }
      listEl.innerHTML = items.map(p => `
        <div style="background:#14141a; border:1px solid ${p.error ? '#e74c3c' : '#3a3a46'}; border-radius:8px; padding:10px 12px; display:flex; justify-content:space-between; align-items:center; gap:10px;">
          <div style="min-width:0;">
            <div style="color:#f1c40f; font-weight:bold; font-size:0.95em;">🧩 ${p.name} <span style="color:#888; font-weight:normal; font-size:0.82em;">v${p.version} (${p.file})</span></div>
            ${p.desc ? `<div style="color:#ccc; font-size:0.84em; margin-top:2px;">${p.desc}</div>` : ''}
            ${p.error ? `<div style="color:#ff7675; font-size:0.82em; margin-top:4px;">Ошибка: ${p.error}</div>` : ''}
          </div>
          <label style="display:flex; align-items:center; gap:6px; cursor:pointer; font-size:0.86em; flex-shrink:0; user-select:none;">
            <input type="checkbox" style="accent-color:#2ecc71; width:16px; height:16px; cursor:pointer;" ${p.enabled ? 'checked' : ''} onchange="window.__d2ufTogglePlugin('${p.file}', this.checked)">
            ${p.enabled ? '<span style="color:#2ecc71; font-weight:bold;">Вкл</span>' : '<span style="color:#888;">Выкл</span>'}
          </label>
        </div>
      `).join('');
    } catch (e) {
      if (listEl) listEl.innerHTML = `<div style="color:#ff7675;">Ошибка загрузки списка плагинов: ${e}</div>`;
    }
  }

  window.openPluginManager = async () => {
    const modal = document.getElementById('plugin-manager-modal');
    if (!modal) return;
    await refreshPluginsList();
    modal.style.display = 'flex';
  };

  window.closePluginManager = () => {
    const modal = document.getElementById('plugin-manager-modal');
    if (modal) modal.style.display = 'none';
  };

  window.__d2ufTogglePlugin = async (file, enabled) => {
    await fetch('/api/plugins/toggle', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({file, enabled})
    });
    location.reload();
  };

  window.reloadAllPluginsUI = async () => {
    await fetch('/api/plugins/reload', {method: 'POST'});
    location.reload();
  };

  document.addEventListener('DOMContentLoaded', refreshPluginsList);
  refreshPluginsList();
})();
</script>
"""


def apply_plugin_ui(html_text: str) -> str:
    menu_btns_js = ""
    if PLUGIN_CTX.menu_buttons:
        btns_json = json.dumps(PLUGIN_CTX.menu_buttons, ensure_ascii=False)
        menu_btns_js = f"""
<script>
(function() {{
  const btns = {btns_json};
  function mountPluginMenuButtons() {{
    const anchor = document.getElementById('btn-plugins');
    if (!anchor) return;
    let lastEl = anchor;
    for (const b of btns) {{
      if (document.getElementById(b.id)) continue;
      const el = document.createElement('button');
      el.id = b.id;
      el.className = 'drawer-btn';
      el.innerHTML = `<span>${{b.label}}</span>`;
      el.title = b.title || b.label;
      el.setAttribute('onclick', b.onclick);
      lastEl.insertAdjacentElement('afterend', el);
      lastEl = el;
    }}
  }}
  document.addEventListener('DOMContentLoaded', mountPluginMenuButtons);
  mountPluginMenuButtons();
}})();
</script>
"""
    combined = _MANAGER_UI + menu_btns_js + ("\n" + "\n".join(PLUGIN_CTX.ui_snippets) if PLUGIN_CTX.ui_snippets else "")
    block = "\n<!-- D2UnitForge Plugins -->\n" + combined + "\n"
    if "</body>" in html_text:
        return html_text.replace("</body>", block + "</body>", 1)
    return html_text + block
