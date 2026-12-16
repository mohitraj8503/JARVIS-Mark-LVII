# Microsoft Store (MSIX) Readiness

## What Is Ready
- `installer/AppxManifest.xml` with `runFullTrust` + `microphone` capabilities and Partner Center identity placeholders.
- `asInvoker` manifest (no UAC elevation), no UPX packing, `CREATE_NO_WINDOW` for background subprocesses.

## What Needs Owner Action
1. **License**: `LICENSE` is currently `CC BY-NC 4.0`. Decide whether to relicense (e.g., MIT/Apache-2.0) for SignPath OSS signing or commercial Store distribution.
2. **Partner Center Account**: Replace `Name` and `Publisher` in `installer/AppxManifest.xml` with your Partner Center values.
3. **Store Justification**: Microsoft Store review may ask for justification for screen capture and input control (`computer_control`).
4. **SmartScreen**: Non-Store `.exe`/`.msi` downloads will still show SmartScreen until signed with a commercial OV/EV certificate; Store MSIX avoids SmartScreen because Microsoft re-signs it.
