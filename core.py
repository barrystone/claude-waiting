"""共用邏輯：事件 -> 狀態、提醒門檻、選單文字、檔案與通知。"""
import fcntl, json, os, re, shlex, subprocess, sys, tempfile
from contextlib import contextmanager

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.environ.get("CLAUDE_WAITING_HOME") or os.path.expanduser("~/Library/Application Support/claude-waiting")
STATE = os.path.join(HOME, "state")
CONFIG = os.path.join(HOME, "config.json")
LIMITS = os.path.join(HOME, "limits.json")
REMINDERS = (10, 30)          # 分鐘，config 的 reminders 可以改
EXPIRE = 24 * 3600
LABEL = {"permission": ("🔴", "等你同意權限"), "question": ("🔴", "等你回答問題"),
         "error": ("🔴", "出錯停止了"), "limit": ("🔴", "額度用完或被限流"), "done": ("🟡", "做完了，等下一句"),
         "interrupted": ("🟡", "你中斷了"), "running": ("🟢", "執行中")}
BUSY_TASKS = ("subagent", "workflow", "teammate")  # 這些跑完會自己接著做

# ---------- 純邏輯 ----------
def apply_event(prev, e, now):
    """回傳 (新狀態或 None, 是否立即通知)"""
    name, tool, agent = e.get("hook_event_name"), e.get("tool_name"), e.get("agent_id")
    if name == "SessionEnd":
        return None, False
    cur = (prev or {}).get("status")
    status = None
    if name == "UserPromptSubmit":
        status = "running"
    elif name in ("PostToolUse", "PostToolUseFailure", "PostToolBatch"):
        if cur in ("permission", "question"):
            same = agent == prev.get("agent") and (name == "PostToolBatch" or tool == prev.get("tool"))
            status = "running" if same else None
        elif not agent:
            status = "running"
    elif name == "Stop":
        busy = any(t.get("type") in BUSY_TASKS and t.get("status") in ("running", "pending")
                   for t in e.get("background_tasks") or [])
        status = "running" if busy else "done"
    elif name == "StopFailure":
        status = "limit" if e.get("error") == "rate_limit" else "error"
    elif name == "Interrupt":
        status = "interrupted"
    elif name == "PermissionRequest" or (name == "PreToolUse" and tool == "AskUserQuestion"):
        status = "question" if tool == "AskUserQuestion" else "permission"
    if status is None:
        if prev:
            prev = dict(prev, updated=now)
            prev.pop("stalled", None)
        return prev, False
    changed = status != cur
    new = {"id": e["session_id"], "cwd": e.get("cwd") or (prev or {}).get("cwd") or "",
           "root": (prev or {}).get("root") or (prev or {}).get("cwd") or e.get("cwd") or "",   # 開始時的資料夾，接續對話要用
           "status": status, "updated": now, "tool": tool, "agent": agent,
           "since": now if changed or name == "UserPromptSubmit" else prev["since"]}
    # worked：這一輪實際執行的秒數，不含等你回覆的時間
    new["worked"] = 0 if name == "UserPromptSubmit" else (prev or {}).get("worked", 0)
    if cur == "running" and changed:
        new["worked"] += now - prev["since"]
    new["prompt"] = (prev or {}).get("prompt", "")
    if name == "UserPromptSubmit":
        text = e.get("prompt")
        if isinstance(text, str) and text.strip() and not text.lstrip().startswith("<"):  # 略過系統訊息
            new["prompt"] = clean(text, 24)
    if not changed and status != "running":
        new["reminded"] = prev.get("reminded", 0)
    return new, changed and status not in ("running", "interrupted")

def due_reminder(since, last, now, reminders=REMINDERS):
    """該送的提醒門檻（分鐘），不用送則為 0；一次跨過多個只送最大的"""
    hit = [m for m in reminders if now - since >= m * 60 and m > last]
    return max(hit) if hit else 0

def quick(prev, new, cfg):
    """很快就做完的回覆，不必吵手機；沒看到這一輪開頭時不算"""
    return bool(prev) and new["status"] == "done" and new["worked"] < cfg["phone_min_seconds"]

def idle(s, now):
    """執行中多久沒動靜（秒）；awake 是 Mac 睡醒的時間，睡眠期間不算"""
    return now - max(s["updated"], s.get("awake", 0))

def is_stalled(s, cfg, now):
    limit = cfg.get("stall_minutes", 0) * 60
    return s["status"] == "running" and limit > 0 and idle(s, now) >= limit

def resume_command(s):
    return "cd %s && claude --resume %s" % (shlex.quote(s.get("root") or s["cwd"]), s["id"])

def duration(sec):
    m = int(max(0, sec) // 60)
    if m >= 2880:
        return "%d 天" % (m // 1440)
    if m < 1:
        return "不到 1 分"
    if m < 60:
        return "%d 分" % m
    return "%d 小時" % (m // 60) + (" %d 分" % (m % 60) if m % 60 else "")

def clean(text, limit):
    """去掉會弄壞選單的字元並截短"""
    text = re.sub(r"[|\s\x00-\x1f\x7f]+", " ", text).strip()
    return text if len(text) <= limit else text[:limit] + "…"

def folder(cwd):
    return clean(os.path.basename(cwd.rstrip("/")) or "/", 40)

def summary(e, limit=80):
    """手機摘要：Claude 最後回覆或提問的開頭。權限請求的指令可能含密碼，不取。"""
    name = e.get("hook_event_name")
    if name == "Stop":
        text = e.get("last_assistant_message")
    elif name == "PreToolUse":
        try:
            text = e["tool_input"]["questions"][0]["question"]
        except (KeyError, IndexError, TypeError):
            text = ""
    else:
        text = ""
    if not isinstance(text, str):
        return ""
    text = re.sub(r"```.*?(```|\Z)", " ", text, flags=re.S)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"(?m)^\s*(#+|>|[-*+]|\d+\.)\s+", "", text)
    text = re.sub(r"[*`]+", "", text)
    text = re.sub(r"(?=[A-Za-z_-]*\d)[A-Za-z0-9_-]{24,}", "[已隱藏]", text)   # 像金鑰的長字串
    return clean(text, limit)

def summary_allowed(cfg, cwd):
    return bool(cfg["summary"]) and not set(cwd.split("/")) & set(cfg["no_summary"])

WINDOWS = (("five_hour", "5 小時"), ("seven_day", "每週"))

def _window(w):
    return isinstance(w, dict) and all(isinstance(w.get(k), (int, float)) for k in ("used_percentage", "resets_at"))

def merge_limits(old, new):
    """多個 session 會各自回報；閒置的可能是舊資料，所以取較新的週期，同週期取用量較高的"""
    out = {}
    for key, _ in WINDOWS:
        a, b = (old or {}).get(key), (new or {}).get(key)
        c = [{k: w[k] for k in ("used_percentage", "resets_at")} for w in (a, b) if _window(w)]
        if len(c) == 2 and abs(c[0]["resets_at"] - c[1]["resets_at"]) < 600:
            out[key] = max(c, key=lambda w: w["used_percentage"])
        elif c:
            out[key] = max(c, key=lambda w: w["resets_at"])
    return out

def left(w):
    return max(0, int(round(100 - w["used_percentage"])))

def limits_line(limits, now):
    parts = ["%s %d%%" % (label, left(limits[k])) for k, label in WINDOWS if k in limits and limits[k]["resets_at"] > now]
    return "額度剩餘：" + " · ".join(parts) if parts else ""

def limits_menu(limits, now):
    out = []
    for k, label in WINDOWS:
        if k not in limits:
            continue
        wait = limits[k]["resets_at"] - now
        out.append("%s額度：%s" % (label, "剩 %d%%，%s後重置" % (left(limits[k]), duration(wait)) if wait > 0 else "已重置"))
    return out or ["額度：等 Claude 下一次回覆後顯示"]

def worked(s):
    return "（執行了 %s）" % duration(s["worked"]) if s.get("worked") else ""

def _action(*args):
    cmd = ["/usr/bin/python3", os.path.join(HERE, "action.py")] + list(args)
    return "bash=%s %s terminal=false refresh=true" % (
        cmd[0], " ".join("param%d=%s" % (i, a) for i, a in enumerate(cmd[1:], 1)))

def render(states, config, now, limits=None):
    waiting = sorted((s for s in states if s["status"] != "running"), key=lambda s: s["since"])
    busy = sorted((s for s in states if s["status"] == "running"), key=lambda s: s["since"])
    off = " 🔕" if config.get("mute") else ""
    if waiting:
        icon = "🔴" if any(LABEL[s["status"]][0] == "🔴" for s in waiting) else "🟡"
        title = "%s %d 個在等 · 最久 %s" % (icon, len(waiting), duration(now - waiting[0]["since"]))
    else:
        title = "🟢" if busy else "⚪️"
    out = [title + off, "---"]
    for s in waiting + busy:
        icon, text = LABEL[s["status"]]
        if is_stalled(s, config, now):
            icon, text = "🟠", "執行中，%s沒動靜" % duration(idle(s, now))
        doing = " · " + s["prompt"] if s.get("prompt") else ""
        out.append("%s %s%s　%s　%s | %s" % (icon, folder(s["cwd"]), doing, text, duration(now - s["since"]), _action("open", s["id"])))
    if not states:
        out.append("沒有進行中的 session")
    else:
        out.append("複製接續指令")
        for s in waiting + busy:
            doing = " · " + s["prompt"] if s.get("prompt") else ""
            out.append("--%s%s | %s" % (folder(s["cwd"]), doing, _action("copy", s["id"])))
    out += ["---"] + limits_menu(limits or {}, now)
    out += ["---",
            "手機摘要：%s | %s" % ("開" if config.get("summary") else "關", _action("toggle", "summary")),
            "手機通知：%s | %s" % ("開" if config.get("phone") else "關", _action("toggle", "phone")),
            "全部靜音：%s | %s" % ("開" if config.get("mute") else "關", _action("toggle", "mute")),
            "送一則測試通知 | " + _action("test"),
            "檢查是否正常運作 | bash=/usr/bin/python3 param1=%s terminal=true" % os.path.join(HERE, "check.py"),
            "清除等待中的項目 | " + _action("clear")]
    return "\n".join(out)

# ---------- 檔案 ----------
@contextmanager
def lock():
    os.makedirs(STATE, mode=0o700, exist_ok=True)
    with open(os.path.join(HOME, "lock"), "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield

def read_json(path):
    try:
        with open(path) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None

def write_json(path, data):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path))   # mkstemp 權限為 600
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)

def state_path(sid):
    return os.path.join(STATE, sid + ".json")

def valid_id(sid):
    return isinstance(sid, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,100}", sid) is not None

def load_states():
    out = []
    for n in os.listdir(STATE) if os.path.isdir(STATE) else []:
        s = read_json(os.path.join(STATE, n)) if n.endswith(".json") else None
        if s and s.get("status") in LABEL and valid_id(s.get("id")) and isinstance(s.get("cwd"), str) \
                and all(isinstance(s.get(k), (int, float)) for k in ("since", "updated")):
            out.append(s)
    return out

def load_config():
    cfg = dict({"phone": True, "mute": False, "topic": "", "summary": True, "no_summary": []}, **(read_json(CONFIG) or {}))
    for key, default in (("phone_min_seconds", 30), ("stall_minutes", 15)):
        if isinstance(cfg.get(key), bool) or not isinstance(cfg.get(key), (int, float)):   # 填錯時用預設值
            cfg[key] = default
    r = cfg.get("reminders")
    if not isinstance(r, list) or any(isinstance(m, bool) or not isinstance(m, (int, float)) or m <= 0 for m in r):
        cfg["reminders"] = list(REMINDERS)
    return cfg

def load_limits():
    return merge_limits(read_json(LIMITS), None)

# ---------- 通知 ----------
def notify(title, body, phone_text):
    """在獨立程序送出，不等待結果；phone_text 空白時不送手機"""
    cfg = load_config()
    if cfg["mute"]:
        return
    if os.environ.get("CLAUDE_WAITING_DRY"):
        with open(os.path.join(HOME, "dry.log"), "a") as f:
            f.write("mac %s %s\n" % (title, body) + ("phone %s\n" % phone_text if cfg["phone"] and phone_text else ""))
        return
    subprocess.Popen(["/usr/bin/python3", os.path.join(HERE, "send.py"), title, body,
                      phone_text if cfg["phone"] else ""],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)
