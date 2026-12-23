# claude-waiting

English | [繁體中文](README.zh-TW.md)

Get notified on your Mac and phone the moment Claude Code stops to wait for you. The macOS menu bar shows how long each session has been waiting and how much of your usage limit is left.

The installer runs in English or Traditional Chinese. The menu, notifications and health check are in Traditional Chinese. Menu labels below are given in English with the original text.

## Requirements
- macOS and VS Code (clicking a session in the menu opens its folder in VS Code)
- [SwiftBar](https://github.com/swiftbar/SwiftBar): `brew install --cask swiftbar`
- For phone notifications: the [ntfy](https://ntfy.sh) app

## Install
Run these in this folder:

```sh
defaults write com.ameba.SwiftBar PluginDirectory -string "$PWD/plugins"
/usr/bin/python3 install.py
open -a SwiftBar
```

1. `install.py` asks for a language, your reminder times and phone settings (press Enter to keep the value in brackets), backs up `~/.claude/settings.json`, adds the hooks and a status line (an existing status line is left alone), and prints a randomly generated ntfy topic.
2. Subscribe to that topic in the ntfy app on your phone. Treat the topic name like a password and keep it private.
3. In System Settings → Notifications → SwiftBar, allow notifications and choose the persistent style.
4. In the menu bar, click "Send a test notification" (送一則測試通知).

Before moving this folder, run `install.py --uninstall`, then install again from the new location.

## Features
- **Fewer phone alerts**: replies finished within 30 seconds only notify the Mac. Permission requests, questions and errors always reach the phone.
- **Copy resume command** (複製接續指令): copies `cd <folder> && claude --resume <id>` for a session, so you can continue it in another terminal. Exit the original session first, or the conversation will fork.
- **Stall alert**: a running session with no activity for 15 minutes turns 🟠 and notifies once. A long build or test can also trigger it.
- **Health check** (檢查是否正常運作): run it from the menu or with `/usr/bin/python3 check.py`. It checks the hooks, SwiftBar and ntfy, plus Tailscale, SSH and tmux if you use them. It sends no notifications.

## Windows
This project is a macOS example and does not run on Windows as is. To port it, you would need to replace:

| Part | macOS (this repo) | Windows equivalent |
|---|---|---|
| Always-visible status | SwiftBar menu bar | System tray icon, e.g. `pystray` (no text next to the icon) |
| Desktop notifications | SwiftBar | Windows toast notifications |
| Sound | `afplay` | `winsound` |
| File locking | `fcntl` | `msvcrt` |
| Python path | `/usr/bin/python3` | Path to your installed Python |
| Data folder | `~/Library/Application Support` | `%LOCALAPPDATA%` |
| Opening VS Code | `open -a` | `code` command |

Also specify UTF-8 when reading and writing files, and update the `no_summary` check in `core.py`: it splits paths on `/`, so with Windows `\` paths excluded projects would still have their summaries sent.

The status, timer, reminder and usage limit logic in `core.py` and the ntfy phone notifications can be reused.

## Settings
Run `install.py` again to change the common ones, or edit the file directly:

`~/Library/Application Support/claude-waiting/config.json`

| Field | Purpose |
|---|---|
| `phone` / `mute` / `summary` | Phone notifications, mute everything, phone summaries (also in the menu) |
| `no_summary` | Project folder names whose summaries are never sent, e.g. `["my-secret-project"]` |
| `reminders` | Minutes of waiting before each reminder. Default `[10, 30]`, `[]` = none |
| `phone_min_seconds` | Replies finished faster than this skip the phone. Default 30, `0` = always notify |
| `stall_minutes` | Minutes without activity before a stall alert. Default 15, `0` = off |
| `topic` | ntfy topic |

## Privacy
Phone notifications go through the public ntfy.sh server without end-to-end encryption. They contain the project folder name, status, working time, remaining usage limit, and a summary of up to 80 characters. Long strings that look like keys are masked, but this is not guaranteed to catch all sensitive content.

## Test and uninstall
```sh
/usr/bin/python3 test_core.py
/usr/bin/python3 install.py --uninstall
```

## License
[MIT](LICENSE)
