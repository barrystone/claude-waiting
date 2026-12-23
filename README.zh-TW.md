# claude-waiting

[English](README.md) | 繁體中文

Claude Code 停下來等你時，立刻通知 Mac 和手機，並在 Mac 選單列顯示每個 session 等了多久、額度還剩多少。

## 需求
- macOS、VS Code（點清單上的 session 會用它打開資料夾）
- [SwiftBar](https://github.com/swiftbar/SwiftBar)：`brew install --cask swiftbar`
- 手機通知：[ntfy](https://ntfy.sh) App

## 安裝
在這個資料夾執行：

```sh
defaults write com.ameba.SwiftBar PluginDirectory -string "$PWD/plugins"
/usr/bin/python3 install.py
open -a SwiftBar
```

1. `install.py` 會備份 `~/.claude/settings.json`，加入 hook 和狀態列（已有狀態列就不更動），並印出隨機產生的 ntfy 頻道。
2. 在手機的 ntfy App 訂閱該頻道。頻道名稱等於密碼，不要公開。
3. 系統設定 → 通知 → SwiftBar：允許通知，樣式選「持續顯示」。
4. 在選單列按「送一則測試通知」。

移動資料夾前先執行 `install.py --uninstall`，移動後再重新安裝。

## 設定
`~/Library/Application Support/claude-waiting/config.json`

| 欄位 | 用途 |
|---|---|
| `phone` / `mute` / `summary` | 手機通知、全部靜音、手機摘要（選單也能切換） |
| `no_summary` | 不送摘要的專案資料夾名稱，例如 `["my-secret-project"]` |
| `topic` | ntfy 頻道 |

## 隱私
手機通知會經過公開的 ntfy.sh 伺服器，沒有端對端加密。內容包含專案資料夾名稱、狀態、執行時間、剩餘額度，以及最多 80 字的摘要。像金鑰的長字串會遮掉，但不保證擋下所有敏感內容。

## 測試與移除
```sh
/usr/bin/python3 test_core.py
/usr/bin/python3 install.py --uninstall
```

## 授權
[MIT](LICENSE)
