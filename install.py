"""安裝 / 移除 Claude Code hook。用法：install.py [--uninstall]"""
import json, os, secrets, shutil, sys, time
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

def main():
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
            cfg = core.load_config()
            cfg["topic"] = cfg["topic"] or "claude-" + secrets.token_urlsafe(18)
            core.write_json(core.CONFIG, cfg)
        print("ntfy 頻道：" + cfg["topic"])
    print("備份：" + backup)

if __name__ == "__main__":
    main()
