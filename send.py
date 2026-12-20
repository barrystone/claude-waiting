"""送出 Mac 通知、音效、手機推播。手機只收到 phone_text 這段固定文字。"""
import json, subprocess, sys, urllib.parse, urllib.request
import core

def main(title, body, phone_text):
    q = urllib.parse.urlencode({"plugin": "claude-waiting", "title": title, "body": body, "silent": "true"},
                               quote_via=urllib.parse.quote)
    subprocess.run(["/usr/bin/open", "-g", "swiftbar://notify?" + q])
    sound = subprocess.Popen(["/usr/bin/afplay", "/System/Library/Sounds/Glass.aiff"])
    ok = True
    topic = core.load_config()["topic"]
    if phone_text and topic:
        data = json.dumps({"topic": topic, "title": "Claude Code", "message": phone_text, "priority": 4}).encode()
        try:
            urllib.request.urlopen(urllib.request.Request("https://ntfy.sh/", data=data), timeout=15).read()
        except Exception as e:
            ok = False
            print("手機通知失敗：%s" % e, file=sys.stderr)
    sound.wait()
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
