"""
Claude Usage — o uso da sua conta do Claude na bandeja do Windows.

- Ícone perto do relógio com o % da sessão atual (limite de 5 horas)
- Clique no ícone: painel estilo Apple com anéis (sessão, semana, modelo),
  limites, gráfico da semana e ajustes
- Botão "Conectar ao Claude": abre o login do claude.ai e guarda a sessão sozinho
- Notificações do Windows ao passar de 50/75/90/100% e quando o limite renova

Fontes de dados (a primeira que funcionar):
  1. Sessão do claude.ai (botão Conectar, ou chave colada à mão)
  2. Login do Claude Code (%USERPROFILE%\\.claude\\.credentials.json)

Os endpoints são os mesmos que o site e o Claude Code usam internamente;
não são uma API pública documentada e podem mudar sem aviso.
"""

import datetime as dt
import faulthandler
import json
import logging
import os
import sys
import threading
import time
import webbrowser

import pystray
import webview
from PIL import Image, ImageDraw, ImageFont

try:  # curl_cffi imita o Chrome e passa pela proteção do claude.ai
    from curl_cffi import requests as http
    HTTP_KW = {"impersonate": "chrome"}
except ImportError:  # pragma: no cover
    import requests as http
    HTTP_KW = {}

VERSION = "1.0.4"
APP_NAME = "Claude Usage"
APP_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "ClaudeUsageTray")
CONFIG_FILE = os.path.join(APP_DIR, "config.json")
HISTORY_FILE = os.path.join(APP_DIR, "history.json")
STATE_FILE = os.path.join(APP_DIR, "notify_state.json")
LOG_FILE = os.path.join(APP_DIR, "app.log")
log = logging.getLogger("claude_usage")
CLAUDE_CODE_CREDS = os.path.join(os.path.expanduser("~"), ".claude", ".credentials.json")
USAGE_PAGE = "https://claude.ai/settings/usage"
PANEL_W = 372

DEFAULT_CONFIG = {
    "session_key": "",
    "org_id": "",
    "use_claude_code": True,
    "refresh_seconds": 120,
    "thresholds": [50, 75, 90, 100],
    "notify_on_reset": True,
    "tray_promoted": False,
    "first_run_done": False,
}

LABELS = {
    "five_hour": ("Sessão atual (5 h)", "Sessão"),
    "seven_day": ("Semanal · todos os modelos", "Semana"),
    "seven_day_opus": ("Semanal · Opus", "Opus"),
    "seven_day_sonnet": ("Semanal · Sonnet", "Sonnet"),
    "seven_day_oauth_apps": ("Semanal · apps conectados", "Apps"),
}
ORDER = list(LABELS)
DIAS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
DIAS_LONGOS = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]


# ----------------------------------------------------------------- arquivos
def resource(rel):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel)


def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    os.makedirs(APP_DIR, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    cfg.update(load_json(CONFIG_FILE, {}))
    return cfg


# ----------------------------------------------------------------- formatação
def parse_time(value):
    if not value:
        return None
    try:
        return dt.datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone()
    except ValueError:
        return None


def fmt_reset(value):
    t = parse_time(value)
    if not t:
        return ""
    secs = int((t - dt.datetime.now().astimezone()).total_seconds())
    if secs <= 0:
        return "renovando…"
    h, rem = divmod(secs, 3600)
    m = rem // 60
    if h >= 24:
        return f"renova {DIAS[t.weekday()]} às {t:%H:%M}"
    if h:
        return f"renova em {h} h {m:02d} min"
    return f"renova em {m} min"


# ----------------------------------------------------------------- busca de dados
def _get(url, headers):
    r = http.get(url, headers=headers, timeout=20, **HTTP_KW)
    if r.status_code in (401, 403):
        raise PermissionError(f"acesso negado ({r.status_code}): sessão expirada ou inválida")
    if r.status_code >= 400:
        raise RuntimeError(f"o servidor respondeu HTTP {r.status_code}")
    return r.json()


def fetch_claude_ai(session_key, org_id=""):
    headers = {
        "Cookie": f"sessionKey={session_key}",
        "Accept": "application/json",
        "Referer": USAGE_PAGE,
    }
    if not org_id:
        orgs = _get("https://claude.ai/api/organizations", headers)
        if not orgs:
            raise RuntimeError("nenhuma organização encontrada na conta")
        chosen = next((o for o in orgs if "chat" in (o.get("capabilities") or [])), orgs[0])
        org_id = chosen["uuid"]
    return _get(f"https://claude.ai/api/organizations/{org_id}/usage", headers), org_id


def claude_code_available():
    return os.path.exists(CLAUDE_CODE_CREDS)


def read_claude_code_token():
    data = load_json(CLAUDE_CODE_CREDS, None)
    if not data:
        return None
    oauth = data.get("claudeAiOauth") or {}
    token, exp = oauth.get("accessToken"), oauth.get("expiresAt")
    if token and exp and exp / 1000 < time.time():
        raise PermissionError("login do Claude Code expirado: abra o Claude Code uma vez para renovar")
    return token


def fetch_claude_code(token):
    headers = {
        "Authorization": f"Bearer {token}",
        "anthropic-beta": "oauth-2025-04-20",
        "Accept": "application/json",
    }
    return _get("https://api.anthropic.com/api/oauth/usage", headers)


def has_credentials(cfg):
    return bool(cfg.get("session_key")) or (cfg.get("use_claude_code") and claude_code_available())


def fetch_usage(cfg):
    """Retorna (dados_normalizados, fonte). Levanta erro se nenhuma fonte funcionar."""
    errors = []
    if cfg.get("session_key"):
        try:
            raw, org_id = fetch_claude_ai(cfg["session_key"], cfg.get("org_id", ""))
            if org_id != cfg.get("org_id"):
                cfg["org_id"] = org_id
                save_json(CONFIG_FILE, cfg)
            return normalize(raw), "claude.ai"
        except Exception as e:
            errors.append(f"claude.ai: {e}")
    if cfg.get("use_claude_code"):
        try:
            token = read_claude_code_token()
            if token:
                return normalize(fetch_claude_code(token)), "Claude Code"
        except Exception as e:
            errors.append(f"Claude Code: {e}")
    if not errors:
        raise LookupError("nenhuma conta conectada")
    raise RuntimeError("\n".join(errors))


def normalize(raw):
    out = {}
    for key, val in (raw or {}).items():
        if isinstance(val, dict) and val.get("utilization") is not None:
            out[key] = {"pct": float(val["utilization"]), "resets_at": val.get("resets_at")}
    if not out:
        raise RuntimeError("a resposta veio sem dados de uso")
    return out


def find_session_key(cookies):
    """Procura o cookie sessionKey na lista que o pywebview devolve."""
    for c in cookies or []:
        try:
            items = c.items()
        except AttributeError:
            continue
        for name, morsel in items:
            value = getattr(morsel, "value", morsel)
            if name == "sessionKey" and value:
                return value
    return None


# ----------------------------------------------------------------- histórico
def record_history(usage):
    hist = load_json(HISTORY_FILE, [])
    hist.append([time.time(), usage.get("seven_day", {}).get("pct"), usage.get("five_hour", {}).get("pct")])
    cutoff = time.time() - 15 * 86400
    hist = [h for h in hist if h[0] >= cutoff]
    save_json(HISTORY_FILE, hist)
    return hist


def daily_consumption(hist, days=7):
    """Pontos % do limite semanal gastos em cada dia (soma só os aumentos; quedas são renovações)."""
    today = dt.date.today()
    buckets = {today - dt.timedelta(days=i): 0.0 for i in range(days)}
    prev = None
    for ts, week, _ in hist:
        if week is None:
            continue
        if prev is not None and week > prev:
            day = dt.date.fromtimestamp(ts)
            if day in buckets:
                buckets[day] += week - prev
        prev = week
    return sorted(buckets.items())


# ----------------------------------------------------------------- notificações
def same_window(old_reset, new_reset):
    """O claude.ai devolve o horário de renovação com variações de milissegundos a cada consulta.
    Só é uma janela (limite) nova quando o horário de renovação andou bastante para frente."""
    if old_reset == new_reset:
        return True
    old_t, new_t = parse_time(old_reset), parse_time(new_reset)
    if old_t is None or new_t is None:
        return old_t is None and new_t is None
    return abs((new_t - old_t).total_seconds()) < 30 * 60


class Notifier:
    """Avisa uma vez por limite e por janela: passou de 50% → um aviso; só avisa de novo
    em 75%, 90%, 100%, ou depois que o limite renovar. O estado fica salvo em disco,
    então reiniciar o app ou o PC não repete o aviso."""

    def __init__(self, notify_fn):
        self.state = load_json(STATE_FILE, {})
        self.notify = notify_fn

    def check(self, usage, cfg):
        thresholds = sorted(cfg.get("thresholds") or [])
        changed = False
        for key, data in usage.items():
            if key not in LABELS:
                continue
            label = LABELS[key][0]
            pct, reset = data["pct"], data.get("resets_at")
            st = self.state.get(key)
            if st is None:
                # primeira leitura deste limite: não avisa do que já estava usado antes do app existir
                st = {"level": max([t for t in thresholds if pct >= t] or [0]), "reset": reset, "last": pct}
                self.state[key] = st
                changed = True
                continue
            if not same_window(st.get("reset"), reset):
                renewed = pct < st.get("last", 0)
                if renewed and cfg.get("notify_on_reset") and st.get("last", 0) >= 75:
                    self.notify("Limite renovado", f"{label}: pode usar de novo ({pct:.0f}% usado).")
                log.info("%s: janela nova (renova %s)", key, reset)
                st = {"level": 0, "reset": reset, "last": pct}
                changed = True
            else:
                st["reset"] = reset
            crossed = [t for t in thresholds if pct >= t > st.get("level", 0)]
            if crossed:
                level = max(crossed)
                st["level"] = level
                when = fmt_reset(reset)
                log.info("aviso: %s passou de %s%% (%.0f%%)", key, level, pct)
                if level >= 100:
                    self.notify("Você chegou ao limite", f"{label}. {when.capitalize()}.")
                else:
                    self.notify(f"{level}% do limite usado", f"{label}: {pct:.0f}%. {when.capitalize()}.")
                changed = True
            if st.get("last") != pct:
                st["last"] = pct
                changed = True
            self.state[key] = st
        if changed:
            save_json(STATE_FILE, self.state)


# ----------------------------------------------------------------- ícone da bandeja
def _font(size):
    for name in ("seguisb.ttf", "segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def tray_color(pct):
    if pct is None:
        return (142, 142, 147)
    if pct >= 80:
        return (215, 0, 21)
    if pct >= 50:
        return (201, 52, 0)
    return (36, 138, 61)


def make_tray_icon(pct):
    s = 4  # desenha grande e reduz (bordas suaves)
    size = 64 * s
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, size - 1, size - 1), radius=18 * s, fill=tray_color(pct))
    text = "–" if pct is None else ("!" if pct >= 100 else f"{pct:.0f}")
    font = _font((42 if len(text) <= 2 else 30) * s)
    box = d.textbbox((0, 0), text, font=font)
    w, h = box[2] - box[0], box[3] - box[1]
    d.text(((size - w) / 2 - box[0], (size - h) / 2 - box[1]), text, font=font, fill="white")
    return img.resize((64, 64), Image.LANCZOS)


# ----------------------------------------------------------------- Windows
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _exe_command():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    pyw = sys.executable.replace("python.exe", "pythonw.exe")
    return f'"{pyw}" "{os.path.abspath(__file__)}"'


def autostart_enabled():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, APP_NAME)
            return True
    except Exception:
        return False


def set_autostart(enable):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if enable:
            winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, _exe_command())
        else:
            try:
                winreg.DeleteValue(k, APP_NAME)
            except FileNotFoundError:
                pass


HWND_TOPMOST = -1


def _user32():
    """user32 com os tipos certos (no Windows 64 bits, HWND é um ponteiro de 64 bits)."""
    import ctypes
    from ctypes import wintypes
    u = ctypes.WinDLL("user32", use_last_error=True)
    u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                               ctypes.c_int, ctypes.c_int, wintypes.UINT]
    u.SetWindowPos.restype = wintypes.BOOL
    u.SetForegroundWindow.argtypes = [wintypes.HWND]
    u.GetForegroundWindow.restype = wintypes.HWND
    u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.c_void_p]
    u.GetCursorPos.argtypes = [ctypes.c_void_p]
    u.GetAsyncKeyState.restype = ctypes.c_short
    u.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
    u.GetDpiForWindow.argtypes = [wintypes.HWND]
    u.GetDpiForWindow.restype = wintypes.UINT
    u.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    u.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    u.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    return u


def work_area():
    """Área útil da tela principal, em pixels físicos (sem a barra de tarefas)."""
    import ctypes
    from ctypes import wintypes
    rect = wintypes.RECT()
    ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(rect), 0)
    return rect.left, rect.top, rect.right, rect.bottom


def promote_tray_icon():
    """Windows 11 esconde ícones novos na setinha ^. Marca o nosso como visível na barra (uma vez só)."""
    import winreg
    exe = os.path.normcase(os.path.abspath(sys.executable))
    base = r"Control Panel\NotifyIconSettings"
    found = False
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base) as root:
        i = 0
        while True:
            try:
                sub = winreg.EnumKey(root, i)
            except OSError:
                break
            i += 1
            try:
                with winreg.OpenKey(root, sub, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
                    path, _ = winreg.QueryValueEx(k, "ExecutablePath")
                    if os.path.normcase(os.path.abspath(os.path.expandvars(path))) == exe:
                        winreg.SetValueEx(k, "IsPromoted", 0, winreg.REG_DWORD, 1)
                        found = True
            except OSError:
                continue
    return found


def allow_login_popups():
    """O botão "Continuar com o Google" do claude.ai abre uma janelinha (popup) que precisa
    continuar ligada à página de login. Por padrão o pywebview manda essas janelinhas para o
    navegador do sistema, onde elas ficam em branco. Aqui deixamos o próprio WebView2 abri-las."""
    try:
        from webview.platforms import edgechromium
    except Exception:
        return

    def on_new_window_request(self, sender, args):
        try:
            args.set_Handled(False)  # o WebView2 abre a janelinha dele, ligada à página que a pediu
            log.info("abrindo janelinha de login: %s", args.get_Uri())
        except Exception:
            log.exception("falha ao abrir janelinha de login")

    edgechromium.EdgeChrome.on_new_window_request = on_new_window_request


def single_instance():
    """Evita abrir o app duas vezes."""
    try:
        import ctypes
        ctypes.windll.kernel32.CreateMutexW(None, False, "ClaudeUsageTray.SingleInstance")
        return ctypes.windll.kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS
    except Exception:
        return True


# ----------------------------------------------------------------- ponte com o painel (JS)
class Api:
    """Métodos chamados pelo painel via pywebview.api.* (atributos com _ ficam ocultos do JS)."""

    def __init__(self, app):
        self._app = app

    def get_state(self):
        return self._app.state_for_ui()

    def refresh(self):
        self._app.refresh_now.set()

    def hide(self):
        self._app.hide_panel()

    def resize(self, height):
        self._app.resize_panel(int(height))

    def connect(self):
        threading.Thread(target=self._app.login_flow, daemon=True).start()

    def disconnect(self):
        self._app.disconnect()

    def set_session_key(self, key):
        self._app.set_session_key(key)

    def set_option(self, name, value):
        self._app.set_option(name, value)

    def open_usage_page(self):
        self._app.hide_panel()
        webbrowser.open(USAGE_PAGE)

    def quit(self):
        self._app.quit()


# ----------------------------------------------------------------- app
class App:
    def __init__(self):
        self.cfg = load_config()
        self.lock = threading.Lock()
        self.usage = None
        self.source = ""
        self.error = None
        self.updated_at = None
        self.history = load_json(HISTORY_FILE, [])
        self.refresh_now = threading.Event()
        self.panel_visible = False
        self.panel_h = 560
        self.last_hidden = 0.0
        self.login_win = None
        self.styled = False
        self._panel_token = 0
        self.ui_ready = threading.Event()   # painel (WebView2) carregado
        self.pending_show = False

        self.notifier = Notifier(self.notify)
        self.icon = None  # criado na thread da bandeja (no Windows a janela do ícone precisa ser da mesma thread)
        self.icon_ready = threading.Event()
        self.panel = webview.create_window(
            APP_NAME, url=resource(os.path.join("ui", "panel.html")), js_api=Api(self),
            width=PANEL_W, height=self.panel_h, frameless=True, easy_drag=False, on_top=True,
            resizable=False, hidden=True, background_color="#000000",
        )

    # ---- bandeja
    def build_menu(self):
        M = pystray.MenuItem
        return pystray.Menu(
            M("Abrir painel", lambda: self.toggle_panel(), default=True),
            M("Atualizar agora", lambda: self.refresh_now.set()),
            pystray.Menu.SEPARATOR,
            M("Conectar ao Claude…", lambda: threading.Thread(target=self.login_flow, daemon=True).start()),
            M("Abrir página de uso no claude.ai", lambda: webbrowser.open(USAGE_PAGE)),
            M("Iniciar com o Windows", lambda: self.set_option("autostart", not autostart_enabled()),
              checked=lambda _: autostart_enabled()),
            pystray.Menu.SEPARATOR,
            M("Sair", lambda: self.quit()),
        )

    def run_icon(self):
        try:
            self.icon = pystray.Icon(APP_NAME, make_tray_icon(None), "Claude · carregando…", menu=self.build_menu())
            log.info("ícone da bandeja criado; entrando no loop")
            self.icon.run(setup=self._icon_setup)
        except Exception:
            log.exception("o ícone da bandeja falhou")
            message_box("Não consegui criar o ícone perto do relógio.\n\nDetalhes em:\n" + LOG_FILE, error=True)
        finally:
            log.info("loop do ícone terminou")

    def _icon_setup(self, icon):
        icon.visible = True
        self.icon_ready.set()
        log.info("ícone visível na bandeja")
        threading.Thread(target=self.first_run_tasks, name="primeira-vez", daemon=True).start()

    def first_run_tasks(self):
        # deixa o ícone fixo na barra (e não escondido na setinha ^), só na primeira vez
        if not self.cfg.get("tray_promoted") and getattr(sys, "frozen", False):
            for _ in range(10):
                time.sleep(2)
                try:
                    if promote_tray_icon():
                        self.cfg["tray_promoted"] = True
                        save_json(CONFIG_FILE, self.cfg)
                        log.info("ícone fixado na barra de tarefas")
                        break
                except Exception:
                    log.exception("não consegui fixar o ícone na barra")
                    break
        # primeira vez: abre o painel sozinho, para a pessoa ver que o app abriu
        if not self.cfg.get("first_run_done"):
            self.cfg["first_run_done"] = True
            save_json(CONFIG_FILE, self.cfg)
            self.ui_ready.wait()
            time.sleep(1.0)
            log.info("primeira vez: abrindo o painel")
            if not self.panel_visible:
                self.show_panel()

    def notify(self, title, msg):
        if not self.icon_ready.wait(10):
            return
        try:
            self.icon.notify(msg, title)
        except Exception:
            log.exception("falha ao notificar")

    def update_icon(self):
        if not self.icon_ready.is_set():
            return
        with self.lock:
            usage, error = self.usage, self.error
        if usage:
            sess = usage.get("five_hour", {}).get("pct")
            week = usage.get("seven_day", {}).get("pct")
            self.icon.icon = make_tray_icon(sess if sess is not None else week)
            parts = [f"Sessão {sess:.0f}%" if sess is not None else "", f"Semana {week:.0f}%" if week is not None else ""]
            self.icon.title = "Claude · " + " · ".join(p for p in parts if p)
        else:
            self.icon.icon = make_tray_icon(None)
            self.icon.title = "Claude · clique para conectar" if not has_credentials(self.cfg) else "Claude · erro ao buscar o uso"

    # ---- busca periódica
    def poll_loop(self):
        while True:
            try:
                usage, source = fetch_usage(self.cfg)
                hist = record_history(usage)
                with self.lock:
                    self.usage, self.source, self.error, self.history = usage, source, None, hist
                    self.updated_at = dt.datetime.now()
                self.notifier.check(usage, self.cfg)
            except LookupError:
                with self.lock:
                    self.usage, self.error, self.source = None, None, ""
            except Exception as e:
                log.warning("falha ao buscar uso: %s", e)
                with self.lock:
                    self.error = str(e)
                    if isinstance(e, PermissionError) or "acesso negado" in str(e):
                        self.usage = None  # sessão caiu: mostra a tela de conectar
            self.update_icon()
            self.push_to_panel()
            self.refresh_now.wait(max(30, int(self.cfg.get("refresh_seconds", 120))))
            self.refresh_now.clear()

    def push_to_panel(self):
        if self.panel_visible:
            try:
                self.panel.evaluate_js("window.refreshState && refreshState()")
            except Exception:
                pass

    # ---- estado para o painel
    def state_for_ui(self):
        with self.lock:
            usage, error, source, updated, hist = self.usage, self.error, self.source, self.updated_at, list(self.history)
        today = dt.date.today()
        items = []
        if usage:
            for key in ORDER + [k for k in usage if k not in ORDER]:
                if key in usage:
                    label, short = LABELS.get(key, (key, key))
                    items.append({
                        "key": key, "label": label, "short": short,
                        "pct": usage[key]["pct"], "reset_text": fmt_reset(usage[key].get("resets_at")),
                    })
        daily = daily_consumption(hist)
        return {
            "connected": bool(usage),
            "has_credentials": has_credentials(self.cfg),
            "claude_code_available": claude_code_available(),
            "error": error,
            "source": source,
            "plan": "",
            "updated": updated.strftime("%H:%M") if updated else "--:--",
            "date_text": f"{DIAS_LONGOS[today.weekday()]}, {today.day} de {MESES[today.month - 1]}",
            "usage": items,
            "daily": [{"label": DIAS[d.weekday()], "value": round(v, 1), "today": d == today} for d, v in daily],
            "today": round(daily[-1][1], 1) if daily else 0,
            "history_points": len(hist),
            "version": VERSION,
            "options": {
                "autostart": autostart_enabled(),
                "notify_on_reset": bool(self.cfg.get("notify_on_reset")),
                "thresholds": list(self.cfg.get("thresholds") or []),
                "use_claude_code": bool(self.cfg.get("use_claude_code")),
            },
        }

    # ---- ajustes
    def set_option(self, name, value):
        if name == "autostart":
            try:
                set_autostart(bool(value))
            except Exception as e:
                self.notify(APP_NAME, f"Não consegui mudar a inicialização: {e}")
            return
        if name in ("notify_on_reset", "use_claude_code"):
            self.cfg[name] = bool(value)
        elif name == "thresholds":
            self.cfg[name] = sorted({int(v) for v in value if 0 < int(v) <= 100})
        else:
            return
        save_json(CONFIG_FILE, self.cfg)

    def set_session_key(self, key):
        self.cfg["session_key"] = (key or "").strip()
        self.cfg["org_id"] = ""
        save_json(CONFIG_FILE, self.cfg)
        self.refresh_now.set()

    def disconnect(self):
        self.cfg.update(session_key="", org_id="", use_claude_code=False)
        save_json(CONFIG_FILE, self.cfg)
        with self.lock:
            self.usage, self.error, self.source = None, None, ""
        self.update_icon()

    # ---- login embutido
    def login_flow(self):
        if self.login_win is not None:
            return
        self.hide_panel()
        closed = threading.Event()
        try:
            self.login_win = webview.create_window(
                "Conectar ao Claude", "https://claude.ai/login", width=480, height=760,
            )
            self.login_win.events.closed += lambda: closed.set()
            self.login_win.events.loaded += self._login_hint
        except Exception as e:
            self.login_win = None
            self.notify(APP_NAME, f"Não consegui abrir o login: {e}")
            return
        key = None
        deadline = time.time() + 15 * 60
        while not closed.is_set() and time.time() < deadline:
            time.sleep(1.5)
            try:
                key = find_session_key(self.login_win.get_cookies())
            except Exception:
                key = None
            if key:
                break
        if key:
            self.set_session_key(key)
            self.notify("Conectado ✅", "Pronto! Clique no ícone para ver o seu uso.")
            try:
                self.login_win.destroy()
            except Exception:
                pass
        self.login_win = None

    def _login_hint(self):
        """Mostra uma dica discreta no topo da página de login."""
        js = r"""
        (function () {
          if (!location.hostname.endsWith('claude.ai') || document.getElementById('cu-hint')) return;
          var d = document.createElement('div');
          d.id = 'cu-hint';
          d.textContent = 'Claude Usage: entre na sua conta. Se o Google não abrir, use "Continuar com e-mail" (o Claude manda um código).';
          d.style.cssText = 'position:fixed;left:12px;right:12px;bottom:12px;z-index:2147483647;padding:10px 14px;' +
            'border-radius:14px;background:rgba(28,28,30,.92);color:#fff;font:13px/1.35 Segoe UI,system-ui,sans-serif;' +
            'box-shadow:0 6px 24px rgba(0,0,0,.25);cursor:pointer';
          d.onclick = function () { d.remove(); };
          document.body.appendChild(d);
        })();
        """
        try:
            self.login_win.evaluate_js(js)
        except Exception:
            pass

    # ---- painel
    def _hwnd(self):
        try:
            return int(self.panel.native.Handle.ToInt64())
        except Exception:
            return None

    def _style_panel(self):
        """Tira o painel da barra de tarefas e arredonda os cantos (Windows 11)."""
        if self.styled:
            return
        hwnd = self._hwnd()
        if not hwnd:
            return
        try:
            import ctypes
            from ctypes import wintypes
            user32 = _user32()
            GWL_EXSTYLE, WS_EX_TOOLWINDOW, WS_EX_APPWINDOW = -20, 0x80, 0x40000
            ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
            user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, (ex | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW)
            dwm = ctypes.WinDLL("dwmapi")
            dwm.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
            pref = ctypes.c_int(2)  # DWMWCP_ROUND
            dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref))
            self.styled = True
        except Exception:
            log.exception("falha ao estilizar o painel")

    def place_panel(self):
        """Encosta o painel no canto de baixo à direita, acima do relógio."""
        hwnd = self._hwnd()
        if not hwnd:
            log.warning("painel sem hwnd; não dá para posicionar")
            return
        try:
            user32 = _user32()
            left, top, right, bottom = work_area()
            scale = (user32.GetDpiForWindow(hwnd) or 96) / 96
            w, h = int(PANEL_W * scale), int(self.panel_h * scale)
            h = min(h, bottom - top - int(24 * scale))
            x, y = right - w - int(12 * scale), bottom - h - int(12 * scale)
            # HWND_TOPMOST, SWP_SHOWWINDOW | SWP_NOOWNERZORDER
            ok = user32.SetWindowPos(hwnd, HWND_TOPMOST, x, y, w, h, 0x0040 | 0x0200)
            if not ok:
                import ctypes
                log.warning("SetWindowPos falhou (erro %s)", ctypes.get_last_error())
        except Exception:
            log.exception("falha ao posicionar o painel")

    def _focus_panel(self):
        """O Windows não deixa um app em segundo plano roubar o foco; o truque do Alt libera."""
        hwnd = self._hwnd()
        if not hwnd:
            return
        try:
            user32 = _user32()
            if user32.GetForegroundWindow() != hwnd:
                user32.keybd_event(0x12, 0, 0, 0)        # Alt pressionado
                user32.keybd_event(0x12, 0, 0x0002, 0)   # Alt solto
                user32.SetForegroundWindow(hwnd)
        except Exception:
            log.exception("falha ao focar o painel")

    def _watch_outside_clicks(self, token):
        """Fecha o painel quando a pessoa clica fora dele ou troca de janela."""
        try:
            import ctypes
            from ctypes import wintypes
            user32 = _user32()
            hwnd = self._hwnd()
            time.sleep(0.4)  # ignora o próprio clique que abriu o painel
            had_focus = False
            while self.panel_visible and self._panel_token == token:
                fg = user32.GetForegroundWindow()
                if fg == hwnd:
                    had_focus = True
                elif had_focus and fg:
                    log.info("painel perdeu o foco: fechando")
                    self.hide_panel()
                    return
                if any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in (0x01, 0x02)):  # botão esq./dir.
                    pt = wintypes.POINT()
                    user32.GetCursorPos(ctypes.byref(pt))
                    rect = wintypes.RECT()
                    user32.GetWindowRect(hwnd, ctypes.byref(rect))
                    if not (rect.left <= pt.x < rect.right and rect.top <= pt.y < rect.bottom):
                        log.info("clique fora do painel: fechando")
                        self.hide_panel()
                        return
                time.sleep(0.05)
        except Exception:
            log.exception("falha ao vigiar cliques fora do painel")

    def _place_later(self):
        # o show() do pywebview roda na thread da interface e pode recentralizar a janela
        # depois de nós; reposiciona algumas vezes logo depois de abrir
        for delay in (0.05, 0.15, 0.35):
            time.sleep(delay)
            if self.panel_visible:
                self.place_panel()
        self._focus_panel()

    def toggle_panel(self):
        if not self.ui_ready.is_set():
            # o painel ainda está carregando: abre assim que ficar pronto
            self.pending_show = True
            self.notify("Abrindo o painel…", "Só um instante, ele já aparece.")
            return
        if self.panel_visible:
            self.hide_panel()
        elif time.time() - self.last_hidden > 0.35:  # o clique no ícone tira o foco e fecha; não reabrir em seguida
            self.show_panel()

    def show_panel(self):
        self._style_panel()
        try:
            self.panel.evaluate_js("window.onPanelShow && onPanelShow()")
        except Exception:
            pass
        self.panel.show()
        self._style_panel()
        self.panel_visible = True
        self._panel_token += 1
        self.place_panel()
        self._focus_panel()
        threading.Thread(target=self._place_later, daemon=True).start()
        threading.Thread(target=self._watch_outside_clicks, args=(self._panel_token,), name="vigia", daemon=True).start()

    def hide_panel(self):
        if self.panel_visible:
            self.panel_visible = False
            self.last_hidden = time.time()
            self.panel.hide()

    def resize_panel(self, height):
        height = max(200, min(height, 900))
        if height != self.panel_h:
            self.panel_h = height
            log.info("altura do painel: %s", height)
            if self.panel_visible:
                self.place_panel()

    # ---- ciclo de vida
    def quit(self):
        log.info("saindo")
        try:
            if self.icon:
                self.icon.stop()
        finally:
            os._exit(0)

    def on_start(self):
        log.info("interface iniciada")
        self.ui_ready.set()
        if self.pending_show:
            self.pending_show = False
            self.show_panel()
        threading.Thread(target=self.poll_loop, name="busca", daemon=True).start()
        if os.environ.get("CLAUDE_USAGE_SELFTEST"):
            threading.Thread(target=self.self_test, name="autoteste", daemon=True).start()
        if not has_credentials(self.cfg) and self.cfg.get("first_run_done"):
            time.sleep(3)
            self.notify("Claude Usage está aqui", "Clique no ícone perto do relógio para conectar a sua conta.")

    def self_test(self):
        """Usado só no teste automático: abre o painel sozinho para tirar foto."""
        ok = self.icon_ready.wait(20)
        log.info("autoteste: ícone pronto=%s", ok)
        time.sleep(12)
        self.show_panel()
        log.info("autoteste: painel aberto (hwnd=%s, altura=%s)", self._hwnd(), self.panel_h)
        if os.environ.get("CLAUDE_USAGE_SELFTEST") == "login":
            time.sleep(8)
            threading.Thread(target=self.login_flow, daemon=True).start()
            time.sleep(14)
            js = """(function(){var b=[...document.querySelectorAll('button')].find(x=>/google/i.test(x.textContent));
                     if(b){b.click();return 'clicou';} return 'sem botão: '+document.title;})()"""
            try:
                log.info("autoteste: botão Google -> %s", self.login_win.evaluate_js(js))
            except Exception:
                log.exception("autoteste: falha ao clicar no Google")

    def run(self):
        # 1) o ícone aparece primeiro. O painel usa .NET + WebView2, que em alguns PCs
        #    (antivírus verificando os arquivos) leva dezenas de segundos para carregar
        #    e trava o resto do app enquanto isso — então só começa depois do ícone.
        threading.Thread(target=self.run_icon, name="bandeja", daemon=True).start()
        if not self.icon_ready.wait(20):
            log.warning("o ícone demorou mais de 20 s; seguindo mesmo assim")
        time.sleep(0.3)
        # 2) agora carrega o painel
        t0 = time.time()
        allow_login_popups()
        log.info("componente do painel carregado em %.1f s", time.time() - t0)
        log.info("iniciando a interface (pywebview %s)", getattr(webview, "__version__", "?"))
        webview.start(self.on_start, private_mode=True)
        log.info("interface encerrada")


def setup_logging():
    """Grava tudo em %APPDATA%\\ClaudeUsageTray\\app.log (o .exe não tem console)."""
    os.makedirs(APP_DIR, exist_ok=True)
    try:
        if os.path.getsize(LOG_FILE) > 1_000_000:
            os.replace(LOG_FILE, LOG_FILE + ".old")
    except OSError:
        pass
    stream = open(LOG_FILE, "a", encoding="utf-8", buffering=1)
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream
    logging.basicConfig(stream=stream, level=logging.INFO,
                        format="%(asctime)s [%(threadName)s] %(levelname)s %(name)s: %(message)s")
    faulthandler.enable(stream)
    sys.excepthook = lambda t, v, tb: log.critical("erro não tratado", exc_info=(t, v, tb))
    threading.excepthook = lambda a: log.critical(
        "erro na thread %s", getattr(a.thread, "name", "?"), exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
    log.info("==== Claude Usage %s iniciando (Python %s, %s) ====", VERSION, sys.version.split()[0],
             "exe" if getattr(sys, "frozen", False) else "script")


def message_box(text, error=False):
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, APP_NAME, 0x10 if error else 0x40)
    except Exception:
        print(text)


def main():
    try:
        setup_logging()
    except Exception:
        pass
    try:
        if not single_instance():
            log.info("já existe outra instância aberta")
            message_box("O Claude Usage já está aberto.\n\nO ícone fica perto do relógio. "
                        "Se não aparecer, clique na setinha ^ ao lado do relógio.")
            return
        App().run()
    except Exception as e:
        log.exception("falha ao abrir")
        message_box(f"O Claude Usage não conseguiu abrir.\n\n{type(e).__name__}: {e}\n\nDetalhes em:\n{LOG_FILE}", error=True)


if __name__ == "__main__":
    main()
