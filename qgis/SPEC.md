# AboveQGIS 2.0 — dependency-free plugin and QGIS CI

Status: proposed. Follows the root cause analysis behind AboveQGIS 1.1.2.

## Problem

AboveQGIS needs `abovepy`, which it installs with pip into the user's QGIS on
first launch. That step fails on platforms the plugin claims to support:

| Platform | Why the install fails | Evidence |
|---|---|---|
| QGIS with Python < 3.11 (Windows builds before about April 2024) | `abovepy` requires Python 3.11+ | `pyproject.toml`, OSGeo4W mailing list |
| Debian and Ubuntu | pip refuses: `externally-managed-environment` | Reproduced on Ubuntu 24.04 |
| macOS | `_find_python()` does not look inside the app bundle | Code reading, not reproduced |
| Windows via OSGeo4W | pip may not be installed | Third-party documentation, not reproduced |

1.1.2 explains these failures clearly but does not remove them. No CI job loads
the plugin, so regressions reach users unnoticed.

## Part A: remove the pip dependency

### Requirements

| ID | Requirement |
|---|---|
| A1 | The plugin imports only the standard library, PyQGIS, `qgis.PyQt` and `osgeo`. |
| A2 | Search queries the STAC API with `QgsBlockingNetworkRequest`, so QGIS proxy and authentication settings apply. |
| A3 | Search follows STAC `next` links until the maximum tile count is reached, and warns when results were cut off. |
| A4 | Download writes to a `.part` file, renames it on success, skips existing files, retries, and supports cancelling mid-file. |
| A5 | Mosaic uses `gdal.BuildVRT` for VRT and `gdal.Translate` for GeoTIFF. |
| A6 | Hillshade and county mosaic URLs are built in the plugin. |
| A7 | Algorithm IDs, parameter names and output field names do not change, so saved models and scripts keep working. |
| A8 | Coverage fallback works as in `coverage.py`: if the selected phase has no tiles at the centre of the county, use the next older phase that does, and warn. Extent searches never switch phase. |
| A9 | The first-run install prompt, `_find_python()` and `deps.py` are deleted. |

### Structure

```
aboveqgis/
├── core/              # no Qt widgets; testable without a running QGIS GUI
│   ├── catalog.py     # products, counties, bounding boxes, endpoints
│   ├── stac.py        # paged search
│   ├── download.py    # concurrent transfers
│   └── urls.py        # hillshade and county mosaic URLs
├── algorithms/        # thin: read parameters, call core, report
├── layers.py          # unchanged
├── plugin.py
└── provider.py
```

### Decisions

| Decision | Rationale | Alternative rejected |
|---|---|---|
| Reimplement the small part of `abovepy` the plugin uses | It uses 5 functions; GDAL and QGIS networking already cover them | Vendoring wheels: `rasterio`, `pyproj` and `shapely` are compiled per platform and Python version |
| Generate `catalog.py` from `abovepy` with a script, and check it in CI | Products and county boxes would otherwise drift apart | Maintaining two copies by hand |
| Keep `abovepy` unchanged | It serves notebook, CLI and ArcGIS Pro users | Making its dependencies optional |

### Acceptance criteria

- All five tools work in a clean QGIS 3 LTR and QGIS 4 profile with no `abovepy`
  and no network access to PyPI.
- For the same inputs, Search returns the same tile IDs as `abovepy.search()`.
- Cancelling a download stops within 2 seconds and leaves no file under its final name.

## Part B: test the plugin in QGIS

### Requirements

| ID | Requirement |
|---|---|
| B1 | A CI job runs on pull requests touching `qgis/**` or `src/abovepy/**`, in a QGIS 3 LTR and a QGIS 4 environment. |
| B2 | Until Part A ships, each version runs with and without the dependencies. Afterwards, only without. |
| B3 | Algorithms run through `QgsProcessingAlgRunnerTask`, the worker-thread path the dialog uses, followed by `QgsProcessingRegistry.handleAlgorithmResults` (QGIS 4) or `processing.gui.Postprocessing` (QGIS 3). |
| B4 | CI fails if `aboveqgis.zip` does not match the source. |
| B5 | `ruff check` covers `qgis/` with `target-version = "py39"` for as long as QGIS 3.22 is supported. |
| B6 | Uploading to plugins.qgis.org happens from a tagged commit in CI, never from a local folder. This prevents another 1.1.1, which was published but not committed. |

### Minimum test cases

| Case | Expected result |
|---|---|
| Load and unload the plugin | No exception; 5 algorithms registered |
| Dependency missing, or present but broken | The tool fails and names the package |
| Search by county and by extent | Features returned |
| Search a county without Phase 3 DEM (Adair), one with only edge tiles (Boyle) and one with full coverage (Pike) | Phase 2, Phase 2, Phase 3 |
| Download 2 or more DEM tiles | Layers on the main thread, hillshade applied, no crash after the context is destroyed |
| County mosaic URL, all 120 counties (weekly, live) | HTTP 200 for one of the two years |

Two or more tiles matter in the download case: a post-processor shared between
layers only crashes QGIS from the second layer on.

Conda-forge packages both QGIS versions and worked headless with
`QT_QPA_PLATFORM=offscreen`. Pin the environment with a lock file, because
solving it from scratch used more than 7 GB of memory.

## Out of scope

- New tools or products.
- Shipping a MrSID driver. County mosaics depend on GDAL's proprietary MrSID
  plugin; the tool reports when it is missing.

## Open questions

1. **Minimum QGIS version.** Without `abovepy`, 3.22 becomes possible again. Is it
   worth supporting, or should the minimum move to the current LTR?
2. **MrSID year.** 89 counties are 2024 and 31 are 2023, but `county_mosaic_url()`
   defaults to 2023. Should `abovepy` carry a per-county year table?
