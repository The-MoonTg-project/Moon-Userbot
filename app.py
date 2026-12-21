import hashlib
import hmac
import os
import platform
import threading
import time
from datetime import timedelta

import psutil
from bottle import Bottle, HTTPResponse, SimpleTemplate, redirect, request, response

from utils import config
from utils.scripts import restart

bottle_app = Bottle()

BASE_PATH = os.path.abspath(os.getcwd())
PUBLIC_PATH = os.path.join(BASE_PATH, "public")
START_TIME = time.time()

COOKIE_NAME = "moon_panel"
IDLE_TIMEOUT = 30 * 60
MAX_ATTEMPTS = 5
LOCKOUT_SECONDS = 300
_failed = {}


def pin_enabled():
    return bool(config.web_pin)


def _sign_timestamp(ts):
    return hmac.new(
        config.web_pin.encode(),
        f"moon-web-panel-session:{ts}".encode(),
        hashlib.sha256,
    ).hexdigest()


def _set_session_cookie():
    ts = int(time.time())
    response.set_cookie(
        COOKIE_NAME,
        f"{ts}.{_sign_timestamp(ts)}",
        max_age=IDLE_TIMEOUT,
        path="/",
        httponly=True,
        samesite="lax",
    )


def is_authenticated():
    if not pin_enabled():
        return True
    cookie = request.get_cookie(COOKIE_NAME) or ""
    ts_str, _, sig = cookie.partition(".")
    if not ts_str.isdigit():
        return False
    ts = int(ts_str)
    if not hmac.compare_digest(sig, _sign_timestamp(ts)):
        return False
    return time.time() - ts <= IDLE_TIMEOUT


def _client_ip():
    return request.environ.get("REMOTE_ADDR", "unknown")


def _lock_remaining(ip):
    entry = _failed.get(ip)
    if not entry:
        return 0
    count, first = entry
    elapsed = time.time() - first
    if elapsed > LOCKOUT_SECONDS:
        _failed.pop(ip, None)
        return 0
    return int(LOCKOUT_SECONDS - elapsed) if count >= MAX_ATTEMPTS else 0


@bottle_app.hook("before_request")
def require_pin():
    if not pin_enabled() or request.path == "/login":
        return
    if is_authenticated():
        if not request.path.startswith("/api/"):
            _set_session_cookie()
        return
    if request.path.startswith("/api/"):
        raise HTTPResponse(
            body='{"error": "unauthorized"}',
            status=401,
            headers={"Content-Type": "application/json"},
        )
    redirect("/login")


def render_login(error=""):
    with open(os.path.join(PUBLIC_PATH, "login.html")) as f:
        return SimpleTemplate(f.read()).render(error=error)


@bottle_app.get("/login")
def login_page():
    if is_authenticated():
        return redirect("/")
    return render_login()


@bottle_app.post("/login")
def login_submit():
    if not pin_enabled():
        return redirect("/")
    ip = _client_ip()
    wait = _lock_remaining(ip)
    if wait:
        response.status = 429
        return render_login(f"Too many attempts. Try again in {wait // 60 + 1} min.")

    pin = request.forms.get("pin", "")
    if hmac.compare_digest(pin.encode(), config.web_pin.encode()):
        _failed.pop(ip, None)
        _set_session_cookie()
        return redirect("/")

    count, first = _failed.get(ip, (0, time.time()))
    _failed[ip] = (count + 1, first)
    response.status = 401
    return render_login("Incorrect PIN")


@bottle_app.get("/logout")
def logout():
    response.delete_cookie(COOKIE_NAME, path="/")
    return redirect("/login" if pin_enabled() else "/")


def get_stats():
    uptime_seconds = int(time.time() - START_TIME)
    uptime_str = str(timedelta(seconds=uptime_seconds))
    memory = psutil.virtual_memory()
    cpu_percent = psutil.cpu_percent(interval=0.1)
    return {
        "uptime": uptime_str,
        "memory_used": memory.used // (1024 * 1024),
        "memory_total": memory.total // (1024 * 1024),
        "memory_percent": int(memory.percent),
        "cpu_percent": int(cpu_percent),
        "platform": platform.system(),
        "python_version": platform.python_version(),
    }


def get_builtin_modules():
    modules = []
    modules_path = f"{BASE_PATH}/modules"
    for f in os.listdir(modules_path):
        if (
            f.endswith(".py")
            and not f.startswith("_")
            and f not in ("loader.py", "__init__.py")
        ):
            modules.append({"name": f[:-3], "type": "builtin"})
    return modules


def get_custom_modules():
    custom_path = f"{BASE_PATH}/modules/custom_modules"
    modules = []
    if os.path.exists(custom_path):
        for f in os.listdir(custom_path):
            if f.endswith(".py"):
                modules.append({"name": f[:-3], "type": "custom"})
    return modules


def get_all_modules():
    return get_builtin_modules() + get_custom_modules()


def render_page(content_name, page, **vars):
    with open(os.path.join(PUBLIC_PATH, "base.html")) as f:
        base_tpl = f.read()
    with open(os.path.join(PUBLIC_PATH, content_name)) as f:
        content_tpl = f.read()

    content = SimpleTemplate(content_tpl).render(**vars)
    vars["base"] = content
    vars["page"] = page
    return SimpleTemplate(base_tpl).render(**vars)


@bottle_app.get("/")
def index():
    stats = get_stats()
    modules = get_all_modules()
    builtin = get_builtin_modules()
    custom = get_custom_modules()
    message = request.params.get("message", "")
    message_type = request.params.get("type", "")
    restart = request.params.get("restart", "") == "1"

    return render_page(
        "overview.html",
        "overview",
        uptime=stats["uptime"],
        memory_used=stats["memory_used"],
        memory_total=stats["memory_total"],
        memory_percent=stats["memory_percent"],
        cpu_percent=stats["cpu_percent"],
        module_count=len(modules),
        platform=stats["platform"],
        python_version=stats["python_version"],
        builtin_count=len(builtin),
        custom_count=len(custom),
        message=message,
        message_type=message_type,
        restart=restart,
    )


@bottle_app.get("/modules")
def modules_page():
    modules = get_all_modules()
    builtin = get_builtin_modules()
    custom = get_custom_modules()
    message = request.params.get("message", "")
    message_type = request.params.get("type", "")

    return render_page(
        "modules.html",
        "modules",
        modules=modules,
        builtin_count=len(builtin),
        custom_count=len(custom),
        message=message,
        message_type=message_type,
    )


@bottle_app.post("/modules/delete")
def delete_module():
    module_name = request.forms.get("module_name")
    custom_path = f"{BASE_PATH}/modules/custom_modules/{module_name}.py"
    if os.path.exists(custom_path):
        os.remove(custom_path)
        return redirect(f"/modules?message={module_name}+deleted&type=success")
    return redirect("/modules?message=Module+not+found&type=error")


@bottle_app.post("/restart")
def restart_userbot():
    def do_restart():
        if "LAVHOST" in os.environ:
            os.system("lavhost restart")
            return
        if os.path.exists("moonlogs.txt"):
            os.remove("moonlogs.txt")
        restart()

    # restart() replaces the whole process via os.execvp, so it must run
    # only after this redirect response has been flushed to the browser.
    threading.Timer(1.5, do_restart).start()
    return redirect("/?message=Restarting+userbot...&type=success&restart=1")


@bottle_app.get("/logs")
def logs():
    log_file = f"{BASE_PATH}/moonlogs.txt"
    logs_content = "No logs yet"
    if os.path.exists(log_file):
        with open(log_file, "r") as f:
            lines = f.readlines()
            logs_content = "".join(lines[-500:]) or "No logs yet"

    message = request.params.get("message", "")
    message_type = request.params.get("type", "")

    return render_page(
        "logs.html",
        "logs",
        logs=logs_content,
        message=message,
        message_type=message_type,
    )


@bottle_app.get("/logs/clear")
def clear_logs():
    log_file = f"{BASE_PATH}/moonlogs.txt"
    if os.path.exists(log_file):
        with open(log_file, "w") as f:
            f.write("")
    return redirect("/logs?message=Logs+cleared&type=success")


@bottle_app.get("/api/stats")
def api_stats():
    import json

    response.content_type = "application/json"
    return json.dumps(get_stats())


@bottle_app.get("/api/modules")
def api_modules():
    import json

    response.content_type = "application/json"
    return json.dumps(get_all_modules())


if __name__ == "__main__":
    from bottle import run

    run(bottle_app, host="0.0.0.0", port=5000, debug=False)
