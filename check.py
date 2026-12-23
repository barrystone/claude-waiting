"""檢查各部分是否正常。用法：check.py。必要項目有問題時 exit 1。不會送出通知。"""
import json, os, shutil, socket, subprocess, sys, tempfile, time, urllib.request
import core, install

def run(*cmd, **k):
    """回傳 (是否成功, 輸出)；找不到指令或逾時都算失敗"""
    try:
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=8, **k)
        return r.returncode == 0, r.stdout.decode("utf-8", "replace").strip()
    except (OSError, subprocess.TimeoutExpired):
        return False, ""

def hooks_ok(settings):
    """每個事件都裝了這個資料夾的 hook"""
    hooks = settings.get("hooks") or {}
    return all(any(h.get("command") == install.COMMAND for g in hooks.get(n, []) for h in g.get("hooks", []))
               for n in install.EVENTS)

def hook_works():
    """在暫存資料夾實際跑一次 hook，不影響真正的狀態，也不送通知"""
    with tempfile.TemporaryDirectory() as d:
        env = dict(os.environ, CLAUDE_WAITING_HOME=d, CLAUDE_WAITING_DRY="1")
        env.pop("CLAUDE_CODE_ENTRYPOINT", None)
        e = {"hook_event_name": "Stop", "session_id": "check", "cwd": "/check"}
        run("/usr/bin/python3", os.path.join(core.HERE, "hook.py"), input=json.dumps(e).encode(), env=env)
        return (core.read_json(os.path.join(d, "state", "check.json")) or {}).get("status") == "done"

def rendered_recently(now):
    try:
        with open(os.path.join(core.HOME, "last_render")) as f:
            return now - float(f.read()) < 60
    except (OSError, ValueError):
        return False

def ntfy_ok():
    try:   # 只查伺服器狀態，不帶頻道名稱
        with urllib.request.urlopen("https://ntfy.sh/v1/health", timeout=8) as r:
            return json.loads(r.read().decode()).get("healthy") is True
    except Exception:
        return False

def port_open(port):
    try:
        socket.create_connection(("127.0.0.1", port), timeout=3).close()
        return True
    except OSError:
        return False

def required():
    cfg = core.load_config()
    yield "Claude Code hook 已安裝", hooks_ok(core.read_json(install.SETTINGS) or {}), "執行 install.py"
    yield "hook 能正常記錄狀態", hook_works(), "執行 test_core.py 看錯誤"
    yield "SwiftBar 執行中", run("/usr/bin/pgrep", "-x", "SwiftBar")[0], "執行 open -a SwiftBar"
    yield "選單列有在更新", rendered_recently(time.time()), "確認 SwiftBar 的外掛資料夾是 " + os.path.join(core.HERE, "plugins")
    yield "沒有全部靜音", not cfg["mute"], "在選單關閉「全部靜音」"
    if cfg["phone"]:
        yield "已設定 ntfy 頻道", bool(cfg["topic"]), "執行 install.py"
        yield "連得到 ntfy.sh", ntfy_ok(), "檢查網路"

def remote():
    """從外面連回 Mac 用的，沒用到可以忽略"""
    ts = shutil.which("tailscale") or "/usr/local/bin/tailscale"
    yield "Tailscale 已連線", run(ts, "status")[0], "打開 Tailscale 並登入"
    yield "SSH 遠端登入已開啟", port_open(22), "系統設定 → 一般 → 共享 → 遠端登入"
    tmux = next((p for p in (shutil.which("tmux"), "/usr/local/bin/tmux", "/opt/homebrew/bin/tmux") if p and os.path.exists(p)), "tmux")
    ok, names = run(tmux, "list-sessions", "-F", "#S")
    yield "tmux session：" + (names.replace("\n", "、") or "無"), ok, "啟動 tmux session"

def report(checks, bad):
    good = True
    for name, ok, fix in checks:
        print("%s %s%s" % ("✅" if ok else bad, name, "" if ok else "　→ " + fix))
        good = good and ok
    return good

if __name__ == "__main__":
    ok = report(required(), "❌")
    print("\n遠端連線（選用）")
    report(remote(), "⚠️ ")
    print("\n" + ("通知功能正常" if ok else "有項目需要處理"))
    sys.exit(0 if ok else 1)
