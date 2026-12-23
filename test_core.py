import contextlib, io, json, os, shlex, subprocess, sys, tempfile, time, unittest
import check, core, install
HERE = os.path.dirname(os.path.abspath(__file__))
CFG = {"phone": True, "mute": False}

def ev(name, **k):
    return dict({"hook_event_name": name, "session_id": "s1", "cwd": "/x/proj"}, **k)

def run(*events):
    """依序套用 (時間, 事件)，回傳最後狀態與每次是否通知"""
    st, notes = None, []
    for t, e in events:
        st, n = core.apply_event(st, e, t)
        notes.append(n)
    return st, notes

class Apply(unittest.TestCase):
    def test_stop_starts_timer_and_prompt_resets(self):
        st, n = run((0, ev("UserPromptSubmit")), (100, ev("Stop")))
        self.assertEqual((st["status"], st["since"], n), ("done", 100, [False, True]))
        st, n = core.apply_event(st, ev("UserPromptSubmit"), 200)
        self.assertEqual((st["status"], st["since"], n), ("running", 200, False))

    def test_question_notifies_once(self):
        st, n = run((0, ev("PreToolUse", tool_name="AskUserQuestion")),
                    (1, ev("PermissionRequest", tool_name="AskUserQuestion")))
        self.assertEqual((st["status"], st["since"], n), ("question", 0, [True, False]))
        st, _ = core.apply_event(st, ev("PostToolUse", tool_name="AskUserQuestion"), 9)
        self.assertEqual(st["status"], "running")

    def test_other_tools_do_not_clear_permission(self):
        st, _ = run((0, ev("PermissionRequest", tool_name="Bash")),
                    (1, ev("PostToolUse", tool_name="Read")),
                    (2, ev("PostToolUse", tool_name="Bash", agent_id="a")),
                    (3, ev("PostToolBatch", agent_id="a")))
        self.assertEqual((st["status"], st["since"]), ("permission", 0))
        st, _ = core.apply_event(st, ev("PostToolBatch"), 4)
        self.assertEqual(st["status"], "running")

    def test_subagent_tool_does_not_clear_done(self):
        st, _ = run((0, ev("Stop")), (5, ev("PostToolUse", tool_name="Read", agent_id="a")))
        self.assertEqual((st["status"], st["since"]), ("done", 0))

    def test_stop_with_background_agent_is_not_waiting(self):
        st, n = run((0, ev("Stop", background_tasks=[{"type": "subagent", "status": "running"}])))
        self.assertEqual((st["status"], n), ("running", [False]))
        st, n = run((0, ev("Stop", background_tasks=[{"type": "shell", "status": "running"}])))
        self.assertEqual((st["status"], n), ("done", [True]))

    def test_interrupt_times_silently_and_failure_notifies(self):
        st, n = run((0, ev("UserPromptSubmit")), (7, ev("Interrupt")))
        self.assertEqual((st["status"], st["since"], n[-1]), ("interrupted", 7, False))
        st, n = run((0, ev("StopFailure")))
        self.assertEqual((st["status"], n), ("error", [True]))

    def test_repeat_stop_keeps_reminder_record(self):
        st, _ = run((0, ev("Stop")))
        st, n = core.apply_event(dict(st, reminded=10), ev("Stop"), 700)
        self.assertEqual((st["since"], st["reminded"], n), (0, 10, False))

    def test_worktime_excludes_waiting(self):
        st, _ = run((0, ev("UserPromptSubmit")), (30, ev("PostToolUse", tool_name="Read")),
                    (100, ev("PermissionRequest", tool_name="Bash")),
                    (1000, ev("PostToolUse", tool_name="Bash")), (1050, ev("Stop")))
        self.assertEqual((st["worked"], st["since"]), (150, 1050))
        st, _ = core.apply_event(st, ev("UserPromptSubmit"), 2000)
        self.assertEqual(st["worked"], 0)

    def test_running_timer_not_reset_by_tools(self):
        st, _ = run((0, ev("UserPromptSubmit")), (300, ev("PostToolUse", tool_name="Read")))
        self.assertEqual(st["since"], 0)

    def test_prompt_is_kept_and_cleaned(self):
        st, _ = run((0, ev("UserPromptSubmit", prompt="修 a|b\n的問題" + "長" * 50)), (5, ev("Stop")))
        self.assertTrue(st["prompt"].startswith("修 a b 的問題"))
        self.assertLessEqual(len(st["prompt"]), 25)
        st, _ = core.apply_event(st, ev("UserPromptSubmit", prompt="<task-notification>x"), 9)
        self.assertTrue(st["prompt"].startswith("修"))
        self.assertIn("修 a b", core.render([st], CFG, 10))

    def test_session_end_removes(self):
        self.assertEqual(run((0, ev("Stop")), (1, ev("SessionEnd")))[0], None)

class Summary(unittest.TestCase):
    def test_plain_short_text(self):
        t = core.summary(ev("Stop", last_assistant_message="## 完成\n```py\nsecret()\n```\n**好了** [看](http://x/y)" + "長" * 200))
        self.assertTrue(t.startswith("完成 好了 看")); self.assertNotIn("secret", t)
        self.assertLessEqual(len(t), 81)
    def test_question_text_and_no_permission_command(self):
        self.assertEqual(core.summary(ev("PreToolUse", tool_input={"questions": [{"question": "選哪個？"}]})), "選哪個？")
        self.assertEqual(core.summary(ev("PermissionRequest", tool_name="Bash", tool_input={"command": "x --pw 1"})), "")
    def test_masks_tokens(self):
        t = core.summary(ev("Stop", last_assistant_message="金鑰 sk-ant-REDACTED 好"))
        self.assertNotIn("abc123", t)
    def test_rate_limit_is_labelled(self):
        st, n = run((0, ev("StopFailure", error="rate_limit")))
        self.assertEqual((st["status"], n), ("limit", [True]))

class Stall(unittest.TestCase):
    CFG = dict(CFG, stall_minutes=15)
    def test_threshold_and_off(self):
        st, _ = run((0, ev("UserPromptSubmit")))
        self.assertFalse(core.is_stalled(st, self.CFG, 899))
        self.assertTrue(core.is_stalled(st, self.CFG, 900))
        self.assertFalse(core.is_stalled(st, dict(CFG, stall_minutes=0), 9999))
        self.assertFalse(core.is_stalled(dict(st, awake=800), self.CFG, 1000))
        self.assertIn("15 分沒動靜", core.render([st], self.CFG, 900))
    def test_waiting_is_not_stalled(self):
        st, _ = run((0, ev("Stop")))
        self.assertFalse(core.is_stalled(st, self.CFG, 9999))
    def test_any_activity_clears_flag(self):
        st, _ = run((0, ev("UserPromptSubmit")))
        for e in (ev("PostToolUse", tool_name="Read"), ev("PostToolUse", tool_name="Read", agent_id="a")):
            new, _ = core.apply_event(dict(st, stalled=True), e, 1000)
            self.assertNotIn("stalled", new)
            self.assertFalse(core.is_stalled(new, self.CFG, 1001))

class Resume(unittest.TestCase):
    def test_uses_starting_folder_and_quotes(self):
        st, _ = run((0, ev("UserPromptSubmit", cwd="/x/it's 我的")), (1, ev("Stop", cwd="/x/other")))
        self.assertEqual(st["cwd"], "/x/other")
        self.assertEqual(shlex.split(core.resume_command(st)),
                         ["cd", "/x/it's 我的", "&&", "claude", "--resume", "s1"])
    def test_menu_has_copy_item(self):
        st, _ = run((0, ev("Stop")))
        self.assertIn("--proj | ", core.render([st], CFG, 1))
        self.assertNotIn("複製接續指令", core.render([], CFG, 1))

class Check(unittest.TestCase):
    def test_hooks_ok(self):
        s = install.merge({})
        self.assertTrue(check.hooks_ok(s))
        del s["hooks"]["Stop"]
        self.assertFalse(check.hooks_ok(s)); self.assertFalse(check.hooks_ok({}))
    def test_hook_works(self):
        self.assertTrue(check.hook_works())

class Reminders(unittest.TestCase):
    def test_thresholds(self):
        self.assertEqual(core.due_reminder(0, 0, 599), 0)
        self.assertEqual(core.due_reminder(0, 0, 600), 10)
        self.assertEqual(core.due_reminder(0, 10, 1799), 0)
        self.assertEqual(core.due_reminder(0, 10, 1800), 30)
        self.assertEqual(core.due_reminder(0, 30, 99999), 0)
    def test_after_sleep_only_one(self):
        self.assertEqual(core.due_reminder(0, 0, 7200), 30)

class Menu(unittest.TestCase):
    def st(self, **k):
        return dict({"id": "s1", "cwd": "/x/proj", "status": "done", "since": 0, "updated": 0}, **k)
    def test_title_counts_and_oldest_first(self):
        out = core.render([self.st(id="a", cwd="/x/new", since=2000), self.st(id="b", cwd="/x/old"),
                           self.st(id="c", cwd="/x/busy", status="running")], CFG, 2820)
        self.assertTrue(out.splitlines()[0].startswith("🟡 2 個在等 · 最久 47 分"))
        self.assertLess(out.index("old"), out.index("new"))
        self.assertLess(out.index("new"), out.index("busy"))
    def test_empty_title_is_icon_only(self):
        self.assertNotIn("個在等", core.render([], CFG, 0).splitlines()[0])
    def test_hostile_folder_name(self):
        out = core.render([self.st(cwd="/x/a|b\nc")], CFG, 60)
        line = [l for l in out.splitlines() if "做完了" in l]
        self.assertEqual(len(line), 1)
        self.assertEqual(line[0].count("|"), 1)
    def test_duration(self):
        self.assertEqual([core.duration(s) for s in (5, 60, 3600, 5000)],
                         ["不到 1 分", "1 分", "1 小時", "1 小時 23 分"])

class Files(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.env = dict(os.environ, CLAUDE_WAITING_HOME=self.d, CLAUDE_WAITING_DRY="1")
        self.env.pop("CLAUDE_CODE_ENTRYPOINT", None)
    def hook(self, text, **env):
        return subprocess.run(["/usr/bin/python3", HERE + "/hook.py"], input=text.encode(),
                              env=dict(self.env, **env), capture_output=True)
    def sent(self):
        p = self.d + "/dry.log"
        return open(p).read().splitlines() if os.path.exists(p) else []
    def test_bad_input_is_silent(self):
        for t in ("", "{bad", "[]", "{}", json.dumps(ev("Stop", session_id="../../evil"))):
            r = self.hook(t)
            self.assertEqual((r.returncode, r.stdout, r.stderr), (0, b"", b""), t)
        self.assertEqual(self.sent(), [])
    def test_end_to_end_and_corrupt_file(self):
        r = self.hook(json.dumps(ev("Stop")))
        self.assertEqual((r.returncode, r.stdout), (0, b""))
        open(self.d + "/state/broken.json", "w").write("{")
        out = subprocess.run(["/usr/bin/python3", HERE + "/plugins/claude-waiting.10s.py"],
                             env=self.env, capture_output=True, text=True)
        self.assertIn("1 個在等", out.stdout)
        self.assertIn("proj", out.stdout)
    def status(self, five, week, reset5=4e9, reset7=4e9):
        data = {"rate_limits": {"five_hour": {"used_percentage": five, "resets_at": reset5},
                                "seven_day": {"used_percentage": week, "resets_at": reset7}}}
        return subprocess.run(["/usr/bin/python3", HERE + "/status.py"], input=json.dumps(data),
                              env=self.env, capture_output=True, text=True).stdout.strip()
    def test_limits_reach_status_line_menu_and_phone(self):
        self.assertEqual(self.status(37.4, 60), "額度剩餘：5 小時 63% · 每週 40%")
        self.hook(json.dumps(ev("Stop")))
        self.assertIn("額度剩餘：5 小時 63% · 每週 40%", "\n".join(self.sent()))
        out = subprocess.run(["/usr/bin/python3", HERE + "/plugins/claude-waiting.10s.py"],
                             env=self.env, capture_output=True, text=True).stdout
        self.assertIn("5 小時額度：剩 63%", out); self.assertIn("每週額度：剩 40%", out)
    def test_stale_session_does_not_overwrite_limits(self):
        self.status(50, 60)
        self.assertEqual(self.status(10, 20), "額度剩餘：5 小時 50% · 每週 40%")
        self.assertEqual(self.status(5, 20, reset5=4e9 + 18000), "額度剩餘：5 小時 95% · 每週 40%")
    def test_status_bad_input(self):
        for t in ("", "[]", "{}", '{"rate_limits":null}', '{"rate_limits":{"five_hour":{"used_percentage":"x"}}}'):
            r = subprocess.run(["/usr/bin/python3", HERE + "/status.py"], input=t, env=self.env, capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout.strip(), r.stderr), (0, "", ""), t)
    def test_summary_on_phone_unless_excluded_or_off(self):
        os.makedirs(self.d, exist_ok=True)
        def phone(cwd, **cfg):
            json.dump(dict({"no_summary": ["private-proj"], "phone_min_seconds": 0}, **cfg), open(self.d + "/config.json", "w"))
            open(self.d + "/dry.log", "w").close()
            self.hook(json.dumps(ev("UserPromptSubmit")))
            self.hook(json.dumps(ev("Stop", cwd=cwd, last_assistant_message="完成登入頁")))
            return "\n".join(self.sent()).split("phone ", 1)[1]
        self.assertIn("完成登入頁", phone("/x/proj"))
        self.assertNotIn("完成登入頁", phone("/x/private-proj"))
        self.assertNotIn("完成登入頁", phone("/x/private-proj/src"))
        self.assertNotIn("完成登入頁", phone("/x/proj", summary=False))
    def test_phone_has_project_and_worktime(self):
        self.hook(json.dumps(ev("UserPromptSubmit", prompt="PROMPTSECRET")))
        p = self.d + "/state/s1.json"
        s = json.load(open(p)); s["since"] -= 750; json.dump(s, open(p, "w"))
        self.hook(json.dumps(ev("Stop")))
        phone = [l for l in self.sent() if l.startswith("phone")]
        self.assertEqual(phone, ["phone proj：做完了，等下一句（執行了 12 分）"])
    def test_headless_sessions_are_skipped(self):
        self.hook(json.dumps(ev("Stop")), CLAUDE_CODE_ENTRYPOINT="sdk-cli")
        self.assertEqual(self.sent(), [])
    def test_reminder_sent_once(self):
        self.hook(json.dumps(ev("Stop")))
        p = self.d + "/state/s1.json"
        s = json.load(open(p)); s["since"] -= 700; json.dump(s, open(p, "w"))
        for _ in range(2):
            subprocess.run(["/usr/bin/python3", HERE + "/plugins/claude-waiting.10s.py"], env=self.env, capture_output=True)
        self.assertEqual(len([l for l in self.sent() if l.startswith("phone")]), 2)  # 立即 + 10 分
    def plugin(self, **env):
        return subprocess.run(["/usr/bin/python3", HERE + "/plugins/claude-waiting.10s.py"],
                              env=dict(self.env, **env), capture_output=True, text=True)
    def edit(self, **k):
        p = self.d + "/state/s1.json"
        s = json.load(open(p)); s.update(k); json.dump(s, open(p, "w"))
    def phone(self):
        return [l for l in self.sent() if l.startswith("phone")]
    def test_quick_reply_skips_phone_but_not_mac(self):
        self.hook(json.dumps(ev("UserPromptSubmit"))); self.hook(json.dumps(ev("Stop")))
        self.assertEqual(self.phone(), [])
        self.assertEqual(len([l for l in self.sent() if l.startswith("mac")]), 1)
    def test_quick_permission_still_reaches_phone(self):
        self.hook(json.dumps(ev("UserPromptSubmit"))); self.hook(json.dumps(ev("PermissionRequest", tool_name="Bash")))
        self.assertEqual(len(self.phone()), 1)
    def test_bad_config_numbers_use_defaults(self):
        json.dump({"phone_min_seconds": "x", "stall_minutes": None}, open(self.d + "/config.json", "w"))
        self.assertEqual(self.hook(json.dumps(ev("UserPromptSubmit"))).returncode, 0)
        self.hook(json.dumps(ev("PermissionRequest", tool_name="Bash")))
        self.assertEqual(len(self.phone()), 1)
        self.assertEqual(self.plugin().returncode, 0)
    def test_custom_reminders(self):
        for value, count in (([1], 2), ([], 1), (["x"], 1)):   # 立即那則 + 提醒；填錯時用 10、30 分
            json.dump({"reminders": value}, open(self.d + "/config.json", "w"))
            open(self.d + "/dry.log", "w").close()
            self.hook(json.dumps(ev("SessionEnd"))); self.hook(json.dumps(ev("Stop")))
            self.edit(since=time.time() - 90); self.plugin()
            self.assertEqual(len(self.phone()), count, value)
    def test_stall_alerts_once_until_activity(self):
        self.hook(json.dumps(ev("UserPromptSubmit"))); self.edit(updated=time.time() - 1000)
        self.plugin(); self.plugin()
        self.assertEqual(len(self.phone()), 1); self.assertIn("沒動靜", self.phone()[0])
        self.hook(json.dumps(ev("PostToolUse", tool_name="Read"))); self.edit(updated=time.time() - 1000)
        self.plugin()
        self.assertEqual(len(self.phone()), 2)
    def test_no_stall_alert_right_after_sleep(self):
        self.hook(json.dumps(ev("UserPromptSubmit"))); self.edit(updated=time.time() - 5000)
        open(self.d + "/last_render", "w").write(str(time.time() - 4000))
        self.plugin(SWIFTBAR="1"); self.plugin(SWIFTBAR="1")
        self.assertEqual(self.sent(), [])
    def test_mute(self):
        subprocess.run(["/usr/bin/python3", HERE + "/action.py", "toggle", "mute"], env=self.env, check=True)
        self.hook(json.dumps(ev("Stop")))
        self.assertEqual(self.sent(), [])

class Ask(unittest.TestCase):
    CUR = {"reminders": [5, 20], "stall_minutes": 15, "phone": True, "phone_min_seconds": 30, "summary": False}
    def ask(self, *answers):
        left = list(answers)
        with contextlib.redirect_stdout(io.StringIO()):
            out = install.ask(self.CUR, "en", lambda prompt: left.pop(0))
        self.assertEqual(left, [])
        return out
    def test_language(self):
        self.assertEqual(install.TEXT["zh"].keys(), install.TEXT["en"].keys())
        self.assertEqual(install.default_lang({"lang": "en"}), "en")
        self.assertIn(install.default_lang({"lang": "xx"}), install.TEXT)
        left = ["fr", "ZH"]
        self.assertEqual(install.ask_lang("en", lambda prompt: left.pop(0)), "zh")
        self.assertEqual(install.ask_lang("en", lambda prompt: ""), "en")
    def test_enter_keeps_current_values(self):
        self.assertEqual(self.ask("", "", "", "", ""), self.CUR)
    def test_answers_and_retry_on_bad_input(self):
        self.assertEqual(self.ask("abc", "30, 10", "-1", "0", "maybe", "Y", "60", "yes"),
                         {"reminders": [10, 30], "stall_minutes": 0, "phone": True, "phone_min_seconds": 60, "summary": True})
    def test_phone_off_skips_phone_questions(self):
        self.assertEqual(self.ask("0", "", "n"), {"reminders": [], "stall_minutes": 15, "phone": False})

class Install(unittest.TestCase):
    def test_merge_idempotent_and_uninstall_restores(self):
        orig = {"theme": "dark", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "mine"}]}]}}
        once = install.merge(json.loads(json.dumps(orig)))
        self.assertEqual(len(once["hooks"]["Stop"]), 2)
        self.assertEqual(install.merge(json.loads(json.dumps(once))), once)
        self.assertEqual(install.remove(once), orig)
        self.assertEqual(install.remove(install.merge({"theme": "dark"})), {"theme": "dark"})
        mine = {"statusLine": {"type": "command", "command": "mine"}}
        self.assertEqual(install.merge(json.loads(json.dumps(mine)))["statusLine"], mine["statusLine"])

if __name__ == "__main__":
    unittest.main()
