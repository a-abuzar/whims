# Tech Stack

## Primary Languages & Tools
- **Python**: 3.12+ (strictly typed).
- **uv**: Project management and fast dependency resolution.

## Libraries & Dependencies
- `keyboard`: For registering global hotkeys without polling.
- `pyperclip`: For cross-platform clipboard interactions.
- `pystray`: For creating the system tray icon and menu.
- `Pillow`: Required by `pystray` for icon image processing.
- `requests`: For the initial one-time dictionary JSON download.

## Development Tools
- `pytest`: For robust unit testing with fixtures and mocking.
- `ruff`: For fast linting and code formatting, ensuring PEP 8 compliance.
- `pyinstaller`: For bundling the application into a single `.exe` file.

## UI/UX
- **Tkinter**: Built-in Python GUI library, used for the borderless popup window.

## Architecture
- **Offline First**: Network is ONLY used on first launch if `dictionary.json` is missing.
- **Stateless Clipboard**: Clipboard is restored to its original state after reading the selected text.
