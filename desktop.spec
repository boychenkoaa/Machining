# PyInstaller spec — Tkinter-редактор БД (src/desktop.py)
# Запуск сборки: .venv\Scripts\python.exe -m PyInstaller desktop.spec

from datetime import date

from PyInstaller.compat import is_win

version_info = None
if is_win:
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo,
        StringFileInfo,
        StringStruct,
        StringTable,
        VarFileInfo,
        VarStruct,
        VSVersionInfo,
    )

    build_date = date.today()
    build_version = build_date.strftime('%y%m%d')
    version_parts = (build_date.year, build_date.month, build_date.day, 0)
    version_info = VSVersionInfo(
        ffi=FixedFileInfo(filevers=version_parts, prodvers=version_parts),
        kids=[
            StringFileInfo([
                StringTable('040904B0', [
                    StringStruct('FileVersion', build_version),
                    StringStruct('ProductVersion', build_version),
                ]),
            ]),
            VarFileInfo([VarStruct('Translation', [0x0409, 1200])]),
        ],
    )

a = Analysis(
    ['src/desktop.py'],
    pathex=['src'],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    excludes=['streamlit', 'plotly', 'altair', 'pyarrow'],
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='desktop',
    version=version_info,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='desktop',
)
