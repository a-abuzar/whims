# Installation Guide — Whims v2.0

No Python or developer tools are needed to install Whims on Windows.

## Recommended: Windows Setup Installer
1. Download **`Whims-Setup-v2.0.0.exe`** from [GitHub Releases](https://github.com/a-abuzar/whims/releases/latest).
2. Double-click the installer (if SmartScreen appears, choose **More info → Run anyway**).
3. Complete the quick per-user setup (no administrator prompt required).
   - Optional checkboxes let you add a **Desktop shortcut** and **Launch minimized when Windows starts**.
4. Whims launches **Whims Studio** and adds the **W** icon to your system tray.

## Alternative: Portable Edition
- Download **`Whims-v2.0.0-portable-x64.exe`** (single file) or **`Whims-v2.0.0-windows-x64.zip`**.
- Place it in any folder and double-click `Whims.exe`.
- Verify integrity anytime using **`SHA256SUMS.txt`** from the release page:
  ```powershell
  Get-FileHash .\Whims-Setup-v2.0.0.exe -Algorithm SHA256
  ```

## Uninstallation
- **Installer edition**: Open **Windows Settings → Apps → Installed apps → Whims → Uninstall**. (This cleanly removes the executable, shortcuts, and Windows startup entry.)
- **Portable edition**: Right-click the tray icon → **Exit Whims**, disable **Run on Startup** if enabled, and delete `Whims.exe`.
- **Optional — delete personal data**: Remove `%LOCALAPPDATA%\whims\` to delete your saved Vault, history, cached audio, WordNet corpus, and logs.
