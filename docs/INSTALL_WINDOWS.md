# Installing JARVIS on Windows

## 1. Verify Download Integrity (SHA-256)
Download `SHA256SUMS.txt` alongside your installer (`JARVIS-<version>-Setup.exe`, `JARVIS-<version>.msi`, or `JARVIS-<version>-portable.zip`) and run in PowerShell:
```powershell
Get-FileHash .\JARVIS-0.6.5-Setup.exe -Algorithm SHA256
```
Compare the output hash with `SHA256SUMS.txt`.

## 2. SmartScreen "Windows protected your PC"
If the build is unsigned or newly signed:
1. Click **More info**.
2. Verify the file name and click **Run anyway**.

## 3. Reporting a False Positive to Microsoft
If Windows Defender flags a verified build, submit the file at:
https://www.microsoft.com/en-us/wdsi/filesubmission
