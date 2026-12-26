"""AboveQGIS plugin — Plugins menu + Processing provider."""

import glob
import importlib
import os
import subprocess
import sys

from qgis.core import QgsApplication
from qgis.PyQt.QtWidgets import QAction, QMenu, QMessageBox

from .deps import INSTALL_COMMAND, MIN_VERSION, REQUIRED_PACKAGE, find_problems
from .provider import AboveQGISProvider


def _find_python():
    """Find the Python executable in the QGIS environment.

    sys.executable points to qgis-bin.exe on Windows, not Python.
    This searches the QGIS installation for the real Python interpreter.
    """
    # 1. If sys.executable is actually Python, use it
    if "python" in os.path.basename(sys.executable).lower():
        return sys.executable

    # 2. Try sys.prefix (common on Linux/Mac QGIS)
    for name in ("python3.exe", "python.exe", "python3", "python"):
        candidate = os.path.join(sys.prefix, name)
        if os.path.exists(candidate):
            return candidate

    # 3. Search QGIS apps directory (Windows OSGeo4W)
    qgis_root = os.path.dirname(os.path.dirname(sys.executable))
    for pattern in ("apps/Python*/python.exe", "apps/Python*/python3.exe"):
        matches = glob.glob(os.path.join(qgis_root, pattern))
        if matches:
            return sorted(matches)[-1]  # highest Python version

    # 4. Try PATH
    import shutil
    found = shutil.which("python3") or shutil.which("python")
    if found:
        return found

    return sys.executable


def _install_abovepy(iface):
    """Prompt the user to install abovepy, then install via pip."""
    python_exe = _find_python()

    reply = QMessageBox.question(
        iface.mainWindow(),
        "AboveQGIS — Missing Dependency",
        f"AboveQGIS requires the <b>abovepy</b> package (>= {MIN_VERSION}).\n\n"
        f"Would you like to install it now?\n\n"
        f"Python: {python_exe}",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.Yes,
    )
    if reply != QMessageBox.StandardButton.Yes:
        return False

    try:
        subprocess.check_call(
            [python_exe, "-m", "pip", "install", f"{REQUIRED_PACKAGE}>={MIN_VERSION}"],
            timeout=300,
        )
        importlib.invalidate_caches()  # let this session see the new packages
        QMessageBox.information(
            iface.mainWindow(),
            "AboveQGIS",
            "abovepy installed successfully.\n\n"
            "Please restart QGIS to activate the plugin.",
        )
        return True
    except Exception as e:
        QMessageBox.critical(
            iface.mainWindow(),
            "AboveQGIS — Install Failed",
            f"Failed to install abovepy:\n\n{e}\n\n"
            f"Python tried: {python_exe}\n\n"
            "Try manually from the OSGeo4W Shell:\n"
            f"  {INSTALL_COMMAND}",
        )
        return False


class AboveQGISPlugin:
    """Main plugin class — adds menu entries and Processing provider."""

    def __init__(self, iface):
        self.iface = iface
        self.provider = None
        self.menu = None
        self.actions = []

    def initProcessing(self):  # noqa: N802 — QGIS convention
        self.provider = AboveQGISProvider()
        QgsApplication.processingRegistry().addProvider(self.provider)

    def initGui(self):  # noqa: N802 — QGIS convention
        # Check dependency before registering anything
        if find_problems():
            _install_abovepy(self.iface)
            problems = find_problems()
            if problems:
                self.iface.messageBar().pushWarning(
                    "AboveQGIS",
                    "Plugin tools will not work until this is resolved and QGIS is "
                    "restarted: " + "; ".join(problems),
                )

        self.initProcessing()

        # Build Plugins > AboveQGIS menu
        self.menu = QMenu("&AboveQGIS — KyFromAbove", self.iface.mainWindow())

        tools = [
            ("Search KyFromAbove Tiles", "aboveqgis:search_tiles"),
            ("Download KyFromAbove Tiles", "aboveqgis:download_tiles"),
            ("Load County Ortho Mosaic", "aboveqgis:load_county_mosaic"),
            ("Mosaic KyFromAbove Tiles", "aboveqgis:mosaic_tiles"),
            ("Generate Hillshade Tile URL", "aboveqgis:hillshade_tile_url"),
        ]

        for label, alg_id in tools:
            action = QAction(label, self.iface.mainWindow())
            action.triggered.connect(self._make_runner(alg_id))
            self.menu.addAction(action)
            self.actions.append(action)

        self.iface.pluginMenu().addMenu(self.menu)

    def _make_runner(self, algorithm_id):
        """Return a callback that opens the Processing dialog for an algorithm."""
        def run():
            if find_problems():
                _install_abovepy(self.iface)
                return
            import processing
            processing.execAlgorithmDialog(algorithm_id, {})
        return run

    def unload(self):
        if self.menu is not None:
            self.iface.pluginMenu().removeAction(self.menu.menuAction())
            self.menu = None
        self.actions.clear()
        if self.provider is not None:
            QgsApplication.processingRegistry().removeProvider(self.provider)
