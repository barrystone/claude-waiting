#!/usr/bin/python3
# <swiftbar.hideAbout>true</swiftbar.hideAbout>
# <swiftbar.hideRunInTerminal>true</swiftbar.hideRunInTerminal>
# <swiftbar.hideDisablePlugin>true</swiftbar.hideDisablePlugin>
import os, sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
import core

now = time.time()
late, stalled = [], []
cfg = core.load_config()
RENDERED = os.path.join(core.HOME, "last_render")
try:
    with open(RENDERED) as f:
        woke = now - float(f.read()) > 120   # 太久沒更新，代表 Mac 剛睡醒
except (OSError, ValueError):
    woke = False
with core.lock():
    states = []
    for s in core.load_states():
        path = core.state_path(s["id"])
        if now - s["updated"] > core.EXPIRE:
            os.remove(path)
            continue
        states.append(s)
        if s["status"] != "running":
            m = core.due_reminder(s["since"], s.get("reminded", 0), now, cfg["reminders"])
            if m:
                s["reminded"] = m
                core.write_json(path, s)
                late.append(s)
            continue
        if woke:
            s["awake"] = now
            core.write_json(path, s)
        if core.is_stalled(s, cfg, now) and not s.get("stalled"):
            s["stalled"] = True
            core.write_json(path, s)
            stalled.append(s)
if late:   # 多個同時到期時合併成一則
    longest = core.duration(now - min(s["since"] for s in late))
    names = "、".join(core.folder(s["cwd"]) for s in late)
    core.notify(names, "已經等你 " + longest, "%s：已經等你 %s" % (names, longest))
if stalled:
    names = "、".join(core.folder(s["cwd"]) for s in stalled)
    text = "執行中，但 %s沒動靜，可能卡住了" % core.duration(max(core.idle(s, now) for s in stalled))
    core.notify(names, text, names + "：" + text)
print(core.render(states, cfg, now, core.load_limits()))
if os.environ.get("SWIFTBAR"):   # 由 SwiftBar 執行時留下時間，方便檢查它是否正常運作
    with open(RENDERED, "w") as f:
        f.write(str(now))
