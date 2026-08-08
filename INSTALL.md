# Installation Guide

## Using the Executable (Non-Technical Users)
1. Download `whims.exe`.
2. Move it to a secure, permanent location (e.g., `C:\Program Files\whims\` or a folder in your Documents).
3. Double-click `whims.exe` to run it.
4. You will see a "W" icon appear in your system tray (near the clock).
5. **(Optional)**: Right-click the system tray icon and select "Run on Startup" to have it launch automatically when Windows starts.

## Uninstallation
To completely remove whims from your system:

1. Right-click the system tray icon and select **Exit**.
2. If you enabled "Run on Startup", the application automatically created a shortcut. To remove it manually (if the app is already deleted):
   - Press `Win + R`, type `shell:startup`, and press Enter.
   - Delete the `whims.url` file.
3. Delete the `whims.exe` file.
4. Delete the application data directory where the dictionary and logs are stored:
   - Press `Win + R`, type `%LOCALAPPDATA%`, and press Enter.
   - Find the folder named `whims` and delete it.

The application leaves no background services, registry keys (beyond standard OS tracking of executions), or scheduled tasks.
