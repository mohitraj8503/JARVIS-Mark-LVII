# Releasing an Update (JARVIS — Mark LVII)

1. Bump the version in `VERSION` (e.g. `0.6.7`) and add a section to `CHANGELOG.md`.
2. Commit and push to `main`:
   ```bash
   git add VERSION CHANGELOG.md
   git commit -m "chore(release): v0.6.7"
   git push origin main
   ```
3. Tag and push the release tag:
   ```bash
   git tag -a v0.6.7 -m "Release v0.6.7"
   git push origin v0.6.7
   ```
4. The `JARVIS Cross-Platform Release` workflow builds and publishes:
   - `JARVIS-0.6.7-Setup.exe` (Windows installer)
   - `jarvis_0.6.7_amd64.deb` (Debian and Ubuntu)
   - `JARVIS-0.6.7-macOS-arm64.dmg`
   - `SHA256SUMS.txt`
5. Check the release page. Every asset name must keep this pattern, because the
   in-app updater finds the file by name (`*-Setup.exe`, `*.deb`, `*.dmg`).

## How the in-app update runs

- On startup, `core/updater.start_background_auto_check()` asks the GitHub
  Releases API for the latest tag and compares it with `VERSION`.
- Settings, Software Updates holds three switches: `auto_check`,
  `auto_download`, `auto_install`. The defaults are on, on and on.
- Windows: JARVIS downloads the setup file, checks it against `SHA256SUMS.txt`,
  and writes `apply_update.cmd` in the data folder (`%APPDATA%\Jarvis\updates`).
  That helper waits for JARVIS to close, runs the installer with
  `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART`, then starts JARVIS again.
- Debian and Ubuntu: JARVIS downloads the `.deb`, checks SHA-256, and starts
  `pkexec dpkg -i`, so the user gets one password prompt.
- The "Download & Install Update" button in Settings runs the same path on
  demand. The voice action `check_updates` does it with `install=true`.

## Without a code-signing certificate

The workflow signs the installers only when `WINDOWS_SIGN_THUMBPRINT` or
`WINDOWS_SIGN_PFX_B64` plus `WINDOWS_SIGN_PFX_PASSWORD` are set. Without them,
the build still publishes unsigned installers, and Windows SmartScreen may show
a warning on first run.
