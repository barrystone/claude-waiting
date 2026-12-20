"""Claude Code 狀態列：記下剩餘額度並顯示一行文字。錯誤時安靜結束。"""
import json, sys, time

def main():
    d = json.load(sys.stdin)
    import core
    with core.lock():
        old = core.read_json(core.LIMITS)
        new = core.merge_limits(old, d.get("rate_limits"))
        if new and new != old:
            core.write_json(core.LIMITS, new)
    print(core.limits_line(new, time.time()))

if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
