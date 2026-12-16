# Known Platform & CI Limitations

1. **GitHub `windows-latest` Non-Interactive Session**: GitHub Actions runners do not have an unlocked interactive desktop session for UWP Store apps (like WhatsApp Desktop) or full `SendInput` UIPI testing. Those steps must be verified manually on a real Windows laptop using `docs/RELEASE_CHECKLIST.md`.
2. **Linux Wayland**: Compositors restrict synthetic input and global screenshots unless XDG Desktop Portal ScreenCast/RemoteDesktop permissions are granted.
3. **Code Signing**: Without `WINDOWS_CERT_PFX_BASE64` or an OSI-approved `LICENSE` for SignPath, Windows `.exe`/`.msi` builds are unsigned and will show SmartScreen until signed or distributed via Microsoft Store MSIX.
