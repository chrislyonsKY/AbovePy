"""Dependency checks shared by the plugin GUI and the Processing algorithms.

Two levels are provided because importing the full geospatial stack can take
many seconds on a cold start:

* ``find_problems()`` only locates packages. It is cheap enough to run while
  QGIS is starting.
* ``find_problems(deep=True)`` really imports them, which also catches packages
  that are present but broken (missing DLLs, incompatible binaries). The
  algorithms use this through ``require_abovepy()``.

This module must stay importable on every Python that QGIS >= 3.22 ships
(3.9+), even though abovepy itself needs a newer one.
"""

import importlib
import importlib.util
import re
import sys

from qgis.core import QgsProcessingException

REQUIRED_PACKAGE = "abovepy"
MIN_VERSION = "2.1.2"  # first release with abovepy.mosaics
MIN_PYTHON = (3, 11)  # abovepy's requires-python

# abovepy imports most of these lazily, so "import abovepy" succeeding does not
# prove that they are available.
REQUIRED_MODULES = (
    "httpx",
    "tqdm",
    "shapely",
    "pyproj",
    "geopandas",
    "rasterio",
    "pystac_client",
)

INSTALL_COMMAND = f'python -m pip install "{REQUIRED_PACKAGE}>={MIN_VERSION}"'


def _release_tuple(version):
    """Return the numeric release part of a version string, e.g. (2, 1, 3)."""
    match = re.match(r"\d+(?:\.\d+)*", version)
    return tuple(int(part) for part in match.group().split(".")) if match else ()


def find_problems(deep=False):
    """List everything that stops abovepy from working.

    Parameters
    ----------
    deep : bool
        Import every dependency instead of only locating it.

    Returns
    -------
    list[str]
        Human-readable problems. Empty when everything is available.
    """
    problems = []

    if sys.version_info[:2] < MIN_PYTHON:
        problems.append(
            "abovepy needs Python {}.{} or newer, but this QGIS uses Python {}.{}. "
            "Installing packages cannot fix this; a newer QGIS is required.".format(
                *MIN_PYTHON, *sys.version_info[:2]
            )
        )

    for name in REQUIRED_MODULES:
        try:
            if deep:
                importlib.import_module(name)
            elif importlib.util.find_spec(name) is None:
                problems.append(f"{name} is not installed")
        except Exception as e:  # broken binaries raise more than ImportError
            problems.append(f"{name} could not be imported: {type(e).__name__}: {e}")

    # Import the package itself, not abovepy._version: after a failed import the
    # submodule stays in sys.modules and would be reported as available.
    try:
        installed = importlib.import_module(REQUIRED_PACKAGE).__version__
    except Exception as e:
        problems.append(f"{REQUIRED_PACKAGE} could not be imported: {type(e).__name__}: {e}")
    else:
        if _release_tuple(installed) < _release_tuple(MIN_VERSION):
            problems.append(
                f"{REQUIRED_PACKAGE} {installed} is installed, but >= {MIN_VERSION} is required"
            )

    return problems


def require_abovepy():
    """Import abovepy for use in an algorithm.

    Returns
    -------
    module
        The imported ``abovepy`` package.

    Raises
    ------
    QgsProcessingException
        If abovepy or any of its dependencies is missing, broken or too old.
    """
    problems = find_problems(deep=True)
    if problems:
        raise QgsProcessingException(
            "AboveQGIS cannot run because its Python dependencies are not available:\n  - "
            + "\n  - ".join(problems)
            + f"\n\nPython: {sys.version.split()[0]} ({sys.prefix})\n"
            f"To install them in the QGIS Python environment, run:\n  {INSTALL_COMMAND}\n"
            "then restart QGIS."
        )
    return importlib.import_module(REQUIRED_PACKAGE)
