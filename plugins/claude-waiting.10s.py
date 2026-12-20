#!/usr/bin/python3
# <swiftbar.hideAbout>true</swiftbar.hideAbout>
# <swiftbar.hideRunInTerminal>true</swiftbar.hideRunInTerminal>
# <swiftbar.hideDisablePlugin>true</swiftbar.hideDisablePlugin>
import os, sys, time
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
import core

now = time.time()
late = []
with core.lock():
    states = []
    for s in core.load_states():
        path = core.state_path(s["id"])
        if now - s["updated"] > core.EXPIRE:
            os.remove(path)
            continue
        states.append(s)
        if s["status"] != "running":
            m = core.due_reminder(s["since"], s.get("reminded", 0), now)
            if m:
                s["reminded"] = m
                core.write_json(path, s)
                late.append(s)
if late:   # 多個同時到期時合併成一則
    longest = core.duration(now - min(s["since"] for s in late))
    names = "、".join(core.folder(s["cwd"]) for s in late)
    core.notify(names, "已經等你 " + longest, "%s：已經等你 %s" % (names, longest))
print(core.render(states, core.load_config(), now, core.load_limits()))
if os.environ.get("SWIFTBAR"):   # 由 SwiftBar 執行時留下時間，方便檢查它是否正常運作
    with open(os.path.join(core.HOME, "last_render"), "w") as f:
        f.write(str(now))
