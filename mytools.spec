# -*- mode: python ; coding: utf-8 -*-
# Build: pyinstaller --noconfirm mytools.spec
# Produces dist/MyTools/ (one folder). On Windows it holds MyTools.exe (GUI, no console)
# and mytools-cli.exe (console, for the command line).
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

IS_WIN = sys.platform.startswith("win")

datas = [("src/mytools/assets", "mytools/assets")]
datas += collect_data_files("rembg")
datas += collect_data_files("pptx")  # default.pptx template
for pkg in ("rembg", "pdf2docx", "pymupdf", "onnxruntime", "pillow_heif", "python-pptx"):
    try:
        datas += copy_metadata(pkg)
    except Exception:
        pass

hiddenimports = collect_submodules("rembg") + collect_submodules("mytools") + collect_submodules("pillow_heif")

excludes = [
    # alpha matting stack (~180 MB); mytools stubs pymatting when it is missing
    "pymatting", "numba", "llvmlite",
    # pymupdf layout-analysis models (pymupdf4llm), not used
    "pymupdf.layout", "pymupdf_layout", "pymupdf4llm",
    "tkinter", "matplotlib", "IPython", "pytest", "pandas", "gradio", "fastapi", "uvicorn",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
    "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets", "PySide6.Qt3DCore",
    "PySide6.QtMultimedia", "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtPdf",
    "PySide6.QtPdfWidgets", "PySide6.QtBluetooth", "PySide6.QtPositioning", "PySide6.QtSql",
    "PySide6.QtTest", "PySide6.QtDesigner", "PySide6.QtNetworkAuth", "PySide6.QtSerialPort",
]

a = Analysis(
    ["run_mytools.py"],
    pathex=["src"],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=excludes,
    noarchive=False,
)
# Drop Qt libraries and plugins the app never loads.
_DROP = ("Qt6Qml", "Qt6Quick", "Qt6VirtualKeyboard", "Qt6Pdf", "Qt6EglFs", "Qt6EglFS",
         "qtvirtualkeyboard", "platforminputcontexts/libqtvirtualkeyboard", "/qml/",
         "pymupdf/layout", "pymupdf/mupdf-devel", "pymupdf_layout", "pymupdf4llm")


def _keep(entry):
    dest = entry[0].replace("\\", "/")
    return not any(d in dest for d in _DROP)


a.binaries = [b for b in a.binaries if _keep(b)]
a.datas = [d for d in a.datas if _keep(d)]
pyz = PYZ(a.pure)

icon = "src/mytools/assets/icon.ico" if IS_WIN else None
exes = [EXE(pyz, a.scripts, [], exclude_binaries=True, name="MyTools", console=not IS_WIN,
            icon=icon, upx=False)]
if IS_WIN:
    exes.append(EXE(pyz, a.scripts, [], exclude_binaries=True, name="mytools-cli", console=True,
                    icon=icon, upx=False))

coll = COLLECT(*exes, a.binaries, a.datas, upx=False, name="MyTools")
