# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files

datas = [('assets', 'assets')]
datas += collect_data_files('customtkinter')

a = Analysis(
    ['launch.py'],
    pathex=['src'],
    binaries=[],
    datas=datas,
    hiddenimports=[
        'pystray._win32',
        'whims',
        'whims.main',
        'whims.audio',
        'whims.brand',
        'whims.clipboard',
        'whims.config',
        'whims.curated',
        'whims.dictionary',
        'whims.hotkeys',
        'whims.logger',
        'whims.models',
        'whims.popup',
        'whims.startup',
        'whims.storage',
        'whims.studio',
        'whims.theme',
        'whims.win_platform',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='Whims',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/whims.ico',
)
