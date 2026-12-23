# Claude 等待提醒 Implementation Plan

**Goal:** 選單列顯示每個 Claude Code session 等了多久，並在等待時通知 Mac 和手機。
**Architecture:** 全域 hook 呼叫 `hook.py` 寫本機狀態檔；SwiftBar 每 10 秒執行外掛，讀狀態、顯示、送逾時提醒。共用邏輯在 `core.py`。
**Tech Stack:** `/usr/bin/python3`（3.9，只用標準函式庫）、SwiftBar、ntfy.sh
**Spec:** `design.md`　**執行方式:** 在同一個 session 直接實作

## Global Constraints
- 手機通知包含專案資料夾名稱、狀態、執行時間、剩餘額度，以及最多 80 字的摘要（可關閉，或用 `no_summary` 排除專案）；不含完整路徑和權限請求的指令。
- hook 永遠 exit 0、不輸出任何內容；網路請求在獨立背景程序執行。
- 修改 `~/.claude/settings.json` 前備份，只新增。
- 提醒門檻：0、10、30 分鐘。過期：24 小時。

## Review Focus（都要有測試）
1. 子 agent 的工具完成，不可清掉主 session 的等待狀態。
2. 同一次等待觸發多個事件，只通知一次。
3. 狀態檔損毀時，選單列仍正常顯示其他 session。
4. Mac 睡眠後一次跨過 10 和 30 分鐘，只提醒一次。
5. 資料夾名稱含 `|` 或換行，不可弄壞選單。

## Tasks
- [ ] **1. `core.py` + `test_core.py`**：`apply_event(prev, event, now) -> (state|None, notify: bool)`、`due_reminder(since, last, now) -> int`、`render(states, config, now) -> str`。先寫測試，確認失敗再實作。
- [ ] **2. `hook.py`**：stdin JSON → 加鎖、原子寫入 `state/<session>.json` → 通知。測試：壞輸入也 exit 0 且無輸出。
- [ ] **3. `plugins/claude-waiting.10s.py`、`action.py`**：選單、逾時提醒、靜音、清除。
- [ ] **4. `install.py`**：備份並合併 hook，可重複執行；`--uninstall` 只移除自己的 hook。先用假的 settings 測試。
- [ ] **5. 實機驗證**：安裝、用真的 Claude session 跑一次、送 ntfy 測試通知。
