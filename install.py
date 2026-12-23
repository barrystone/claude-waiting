"""安裝 / 移除 Claude Code hook。用法：install.py [--uninstall]，重新執行可以改設定"""
import json, os, re, secrets, shutil, sys, time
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

QUESTIONS = (
    ("reminders", "等待幾分鐘後再提醒？可填多個，用空格分開，0 = 不提醒", parse_minutes),
    ("stall_minutes", "執行中幾分鐘沒動靜算卡住？0 = 關閉", parse_number),
    ("phone", "要通知手機嗎？y/n", parse_yes),
    ("phone_min_seconds", "幾秒內做完就不通知手機？0 = 一律通知", parse_number),
    ("summary", "手機通知要附上回覆摘要嗎？會經過公開的 ntfy.sh。y/n", parse_yes),
)

def ask(cfg, read=input):
    """逐項詢問，直接按 Enter 沿用目前的值"""
    print("設定（直接按 Enter 使用 [ ] 裡的值）")
    out = {}
    for key, text, parse in QUESTIONS:
        if key in ("phone_min_seconds", "summary") and not out["phone"]:
            continue
        while True:
            answer = read("%s [%s]：" % (text, show(cfg[key]))).strip()
            value = parse(answer) if answer else cfg[key]
            if value is not None:
                break
            print("  看不懂這個答案，請再填一次")
        out[key] = value
    return out

def main():
    answers = {}
    if "--uninstall" not in sys.argv and sys.stdin.isatty():   # 先問完再動檔案，中途取消不會留下改動
        try:
            answers = ask(core.load_config())
        except (KeyboardInterrupt, EOFError):
            print("\n已取消，沒有更動任何設定")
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
        print("ntfy 頻道：" + cfg["topic"])
    print("備份：" + backup)

if __name__ == "__main__":
    main()
