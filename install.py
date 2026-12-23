"""安裝 / 移除 Claude Code hook。用法：install.py [--uninstall]，重新執行可以改設定"""
import json, os, re, secrets, shutil, subprocess, sys, time
import core

SETTINGS = os.path.expanduser("~/.claude/settings.json")
COMMAND = "/usr/bin/python3 '%s'" % os.path.join(core.HERE, "hook.py")
EVENTS = {"UserPromptSubmit": None, "PreToolUse": "AskUserQuestion", "PermissionRequest": None,
          "PostToolUse": None, "PostToolUseFailure": None, "PostToolBatch": None,
          "Stop": None, "StopFailure": None, "Interrupt": None, "SessionEnd": None}

STATUS = "/usr/bin/python3 '%s'" % os.path.join(core.HERE, "status.py")

def remove(s):
    if (s.get("statusLine") or {}).get("command") == STATUS:
        del s["statusLine"]
    hooks = s.get("hooks", {})
    for name in list(hooks):
        hooks[name] = [g for g in hooks[name] if not any(h.get("command") == COMMAND for h in g.get("hooks", []))]
        if not hooks[name]:
            del hooks[name]
    if "hooks" in s and not hooks:
        del s["hooks"]
    return s

def merge(s):
    s = remove(s)
    hooks = s.setdefault("hooks", {})
    for name, matcher in EVENTS.items():
        g = {"hooks": [{"type": "command", "command": COMMAND, "timeout": 5}]}
        if matcher:
            g["matcher"] = matcher
        hooks.setdefault(name, []).append(g)
    s.setdefault("statusLine", {"type": "command", "command": STATUS})   # 已有狀態列就不動
    return s

def parse_number(text):
    return int(text) if text.isdecimal() else None

def parse_minutes(text):
    """「10 30」或「10,30」-> [10, 30]；0 -> []（不提醒）"""
    parts = [p for p in re.split(r"[\s,，、]+", text) if p]
    if not parts or not all(p.isdecimal() for p in parts):
        return None
    return sorted({int(p) for p in parts} - {0})

def parse_yes(text):
    return {"y": True, "yes": True, "n": False, "no": False}.get(text.lower())

def show(value):
    if isinstance(value, bool):
        return "y" if value else "n"
    if isinstance(value, list):
        return " ".join(map(str, value)) or "0"
    return str(value)

TEXT = {
    "zh": {
        "intro": "設定（直接按 Enter 使用 [ ] 裡的值）",
        "reminders": "等待幾分鐘後再提醒？可填多個，用空格分開，0 = 不提醒",
        "stall_minutes": "執行中幾分鐘沒動靜算卡住？0 = 關閉",
        "phone": "要通知手機嗎？y/n",
        "phone_min_seconds": "幾秒內做完就不通知手機？0 = 一律通知",
        "summary": "手機通知要附上回覆摘要嗎？會經過公開的 ntfy.sh。y/n",
        "prompt": "%s [%s]：",
        "retry": "  看不懂這個答案，請再填一次",
        "cancelled": "已取消，沒有更動任何設定",
        "topic": "ntfy 頻道：",
        "backup": "備份：",
    },
    "en": {
        "intro": "Settings (press Enter to keep the value in [ ])",
        "reminders": "Remind again after how many minutes of waiting? Separate several with spaces, 0 = never",
        "stall_minutes": "Minutes without activity before a running session counts as stalled? 0 = off",
        "phone": "Send notifications to your phone? y/n",
        "phone_min_seconds": "Skip the phone for replies finished within how many seconds? 0 = always notify",
        "summary": "Include a summary of the reply in phone notifications? It goes through the public ntfy.sh. y/n",
        "prompt": "%s [%s]: ",
        "retry": "  Sorry, that answer isn't valid. Please try again",
        "cancelled": "Cancelled. Nothing was changed",
        "topic": "ntfy topic: ",
        "backup": "Backup: ",
    },
}

QUESTIONS = (("reminders", parse_minutes), ("stall_minutes", parse_number), ("phone", parse_yes),
             ("phone_min_seconds", parse_number), ("summary", parse_yes))

def default_lang(cfg):
    """上次選的語言，沒選過就看 Mac 的系統語言"""
    if cfg.get("lang") in TEXT:
        return cfg["lang"]
    try:
        r = subprocess.run(["/usr/bin/defaults", "read", "-g", "AppleLocale"], stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, timeout=5)
        return "zh" if r.stdout.startswith(b"zh") else "en"
    except (OSError, subprocess.TimeoutExpired):
        return "en"

def ask_lang(default, read=input):
    while True:
        answer = read("Language / 語言 (en/zh) [%s]: " % default).strip().lower() or default
        if answer in TEXT:
            return answer

def ask(cfg, lang, read=input):
    """逐項詢問，直接按 Enter 沿用目前的值"""
    t = TEXT[lang]
    print(t["intro"])
    out = {}
    for key, parse in QUESTIONS:
        if key in ("phone_min_seconds", "summary") and not out["phone"]:
            continue
        while True:
            answer = read(t["prompt"] % (t[key], show(cfg[key]))).strip()
            value = parse(answer) if answer else cfg[key]
            if value is not None:
                break
            print(t["retry"])
        out[key] = value
    return out

def main():
    cfg = core.load_config()
    answers, lang = {}, default_lang(cfg)
    if "--uninstall" not in sys.argv and sys.stdin.isatty():   # 先問完再動檔案，中途取消不會留下改動
        try:
            lang = ask_lang(lang)
            answers = dict(ask(cfg, lang), lang=lang)
        except (KeyboardInterrupt, EOFError):
            print("\n" + TEXT[lang]["cancelled"])
            sys.exit(1)
    with open(SETTINGS) as f:
        s = json.load(f)
    backup = SETTINGS + ".bak-" + time.strftime("%Y%m%d-%H%M%S")
    shutil.copy2(SETTINGS, backup)
    s = remove(s) if "--uninstall" in sys.argv else merge(s)
    tmp = SETTINGS + ".tmp"
    with open(tmp, "w") as f:
        json.dump(s, f, ensure_ascii=False, indent=2)
        f.write("\n")
    shutil.copymode(SETTINGS, tmp)
    os.replace(tmp, SETTINGS)
    if "--uninstall" not in sys.argv:
        with core.lock():
            cfg = dict(core.load_config(), **answers)
            cfg["topic"] = cfg["topic"] or "claude-" + secrets.token_urlsafe(18)
            core.write_json(core.CONFIG, cfg)
        print(TEXT[lang]["topic"] + cfg["topic"])
    print(TEXT[lang]["backup"] + backup)

if __name__ == "__main__":
    main()
