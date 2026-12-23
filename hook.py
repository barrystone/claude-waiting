"""Claude Code hook：更新狀態，必要時通知。任何錯誤都安靜結束，不影響 Claude Code。"""
import json, os, sys, time

def main():
    if os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk"):
        return      # claude -p 之類的非互動 session
    e = json.load(sys.stdin)
    import core
    if not core.valid_id(e.get("session_id")):
        return
    path = core.state_path(e["session_id"])
    with core.lock():
        prev = core.read_json(path)
        new, alert = core.apply_event(prev, e, time.time())
        if new is None:
            if os.path.exists(path):
                os.remove(path)
        else:
            core.write_json(path, new)
    if alert:
        cfg = core.load_config()
        text = core.LABEL[new["status"]][1]
        text += core.worked(new)
        name, brief = core.folder(new["cwd"]), core.summary(e)
        limits = core.limits_line(core.load_limits(), time.time())
        phone = [name + "：" + text, brief if core.summary_allowed(cfg, new["cwd"]) else "", limits]
        core.notify(name, "\n".join(x for x in (text, brief) if x), 
                    "" if core.quick(prev, new, cfg) else "\n".join(x for x in phone if x))

if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
