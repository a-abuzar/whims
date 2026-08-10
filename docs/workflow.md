# Workflow

## Development Methodology
- Follow **karpathy-guidelines**: surgical changes, simplicity first, do not over-engineer.
- Apply **security-auditor** principles: zero remote execution, zero user input execution, validate local dictionary files.

## Git Workflow
- Make focused, atomic commits.

## Testing & Quality Assurance
- **Unit Tests**: Achieved via `pytest`. Must run and pass before creating a build.
- **Code Linting/Formatting**: Achieved via `ruff` checks and format before commit.
- **Test Scopes**: 
  - Clipboard (saving state, simulating keys, restoring).
  - Dictionary Lookup (case variations, missing words).
  - Popup Logic (borderless initialization, focus events).

## Release Procedure
1. Run all tests.
2. Build executable via PyInstaller script (`build.py`).
3. Verify standalone executable manually.
