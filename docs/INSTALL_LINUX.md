# Installing & Updating JARVIS on Linux

## 1. Debian / Ubuntu (`.deb`)
```bash
sudo apt-get update
sudo dpkg -i jarvis_<version>_amd64.deb || sudo apt-get install -f -y
```
Launch from your application menu (**JARVIS Mark LVII**) or run `jarvis` in terminal.

## 2. Updating Your Local Build
```bash
git pull origin main
./run.sh
```
On Wayland sessions, `run.sh` sets `QT_QPA_PLATFORM=xcb` for Qt stability; screen capture/input injection may require X11 or XDG Desktop Portal permissions.
