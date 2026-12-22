"""A suíte usa gráficos 2D, sem os exemplos interativos e o módulo 3D."""

from PyInstaller.utils.hooks import collect_data_files, collect_submodules
from PyInstaller.utils.hooks.qt import exclude_extraneous_qt_bindings

excludedimports = exclude_extraneous_qt_bindings("hook-pyqtgraph", qt_bindings_order=None)
excludedimports += ["pyqtgraph.opengl", "pyqtgraph.examples", "pyqtgraph.jupyter"]
datas = collect_data_files("pyqtgraph", excludes=["examples/**", "opengl/**"])
hiddenimports = [
    name
    for name in collect_submodules("pyqtgraph", filter=lambda name: name not in excludedimports)
    if "Template" in name or name == "pyqtgraph.multiprocess.bootstrap"
]
