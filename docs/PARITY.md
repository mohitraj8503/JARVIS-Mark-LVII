# JARVIS Windows + Linux Feature Parity Matrix

| Feature | Windows (`WindowsPlatform`) | Linux (`LinuxPlatform`) | Status |
|---|---|---|---|
| `open_app` | `cmd /c start` | `shutil.which` + `Popen` | Parity |
| `focus_window` | `win32gui.SetForegroundWindow` | `wmctrl` / `xdotool` (X11; Wayland restricted) | Parity (X11) |
| `list_windows` | `win32gui.EnumWindows` | `wmctrl -l` | Parity (X11) |
| `screenshot` | `mss` + DPI awareness | `mss` | Parity (X11) |
| `click` / `type_text` / `hotkey` | `pyautogui` | `pyautogui` | Parity (X11) |
| `clipboard_get` / `clipboard_set` | `pyperclip` | `pyperclip` | Parity |
| `notify` | PowerShell / Toast | `notify-send` | Parity |
| `get_user_directories` | Registry + OneDrive fallback | `$HOME` / XDG | Parity |
| `set_autostart` | `HKCU\...\Run` | `~/.config/autostart/jarvis.desktop` | Parity |
| `kill_process` | `psutil.Process.terminate` | `psutil.Process.terminate` | Parity |
