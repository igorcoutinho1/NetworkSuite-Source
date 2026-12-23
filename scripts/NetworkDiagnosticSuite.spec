# Arquivo único, sem console. A lista de bibliotecas é conhecida após a análise do PyInstaller.
import sys
from pathlib import Path

root = Path(SPECPATH).parent
sys.path.insert(0, str(root))
from scripts.nativos import prepare, windows_binaries

windows = sys.platform == "win32"
analysis = Analysis(
    [str(root / "main.py")],
    pathex=[str(root)],
    datas=[(str(root / "assets"), "assets")],
    hookspath=[str(root / "scripts" / "hooks")],
    excludes=["PIL", "readline"],
)
if windows:
    analysis.binaries = windows_binaries(analysis.binaries)
prepare(analysis.binaries + analysis.datas, root / "build")
analysis.datas.append(("assets/avisos.json", str(root / "build" / "avisos.json"), "DATA"))
options = {}
if windows:
    options.update(icon=str(root / "build" / "app_icon.ico"), version=str(root / "version.txt"))
exe = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    analysis.binaries,
    analysis.datas,
    name="NetworkDiagnosticSuite",
    console=False,
    upx=False,
    **options,
)
