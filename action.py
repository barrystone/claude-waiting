"""選單動作：open <id> | toggle phone|mute|summary | test | clear"""
import os, subprocess, sys
import core

def main(cmd, arg=None):
    if cmd == "open" and core.valid_id(arg):
        s = core.read_json(core.state_path(arg))
        if s and os.path.isdir(s["cwd"]):
            subprocess.run(["/usr/bin/open", "-a", "Visual Studio Code", s["cwd"]])
    elif cmd == "toggle" and arg in ("phone", "mute", "summary"):
        with core.lock():
            cfg = core.load_config()
            cfg[arg] = not cfg[arg]
            core.write_json(core.CONFIG, cfg)
    elif cmd == "test":
        core.notify("測試通知", "Mac 通知正常", "測試：手機通知正常")
    elif cmd == "clear":
        with core.lock():
            for s in core.load_states():
                if s["status"] != "running":
                    os.remove(core.state_path(s["id"]))

if __name__ == "__main__":
    main(*sys.argv[1:3])
