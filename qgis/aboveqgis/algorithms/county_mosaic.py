"""Load County Mosaic — stream a pre-built county ortho directly from S3."""

from osgeo import gdal
from qgis.core import (
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingParameterEnum,
    QgsProcessingOutputString,
    QgsRasterLayer,
)

from ..deps import require_abovepy
from ..layers import load_raster_on_completion
from .search import COUNTIES


def _mrsid_url(url, county):
    """Uppercase the county in a MrSID URL, as the (case-sensitive) S3 keys do.

    abovepy <= 2.1.3 builds these names in title case. Correcting them here
    means users do not need to upgrade abovepy; it is a no-op for newer ones.
    """
    folder, _, filename = url.rpartition("/")
    return f"{folder}/" + filename.replace(f"_{county.title()}_", f"_{county.upper()}_")


def _find_tpkx(phase3_url, county, feedback):
    """Return the newest TPKX that exists on S3 for a county.

    Some counties have no Phase 3 package. Raises QgsProcessingException if
    there is none for any phase, or if S3 cannot be reached.
    """
    import httpx

    for phase in (3, 2, 1):
        url = phase3_url.replace("_Phase3_", f"_Phase{phase}_")
        try:
            response = httpx.head(url, timeout=30)
        except httpx.HTTPError as e:
            raise QgsProcessingException(f"Could not check {url}: {e}") from e
        if response.status_code == 200:
            if phase != 3:
                feedback.pushWarning(
                    f"No Phase 3 TPKX exists for {county} County. Using Phase {phase} instead."
                )
            return url
        if response.status_code not in (403, 404):
            raise QgsProcessingException(f"Could not check {url}: HTTP {response.status_code}")

    raise QgsProcessingException(
        f"KyFromAbove has not published a TPKX for {county} County. Use the MrSID format instead."
    )


class LoadCountyMosaicAlgorithm(QgsProcessingAlgorithm):
    COUNTY = "COUNTY"
    FORMAT = "FORMAT"
    RESULT_MSG = "RESULT_MSG"

    FORMATS = ["MrSID (streamable, recommended for QGIS)", "TPKX (ArcGIS tile package)"]
    FORMAT_KEYS = ["mrsid", "tpkx"]

    def name(self):
        return "load_county_mosaic"

    def displayName(self):  # noqa: N802
        return "Load County Ortho Mosaic"

    def group(self):
        return "KyFromAbove"

    def groupId(self):  # noqa: N802
        return "kyfromabove"

    def shortHelpString(self):  # noqa: N802
        return (
            "Load a pre-built county orthoimagery mosaic directly from S3.\n\n"
            "KyFromAbove provides Phase 3 (3-inch) ortho mosaics for all "
            "120 Kentucky counties. MrSID files are streamed via the network "
            "— no download required. The layer appears in your project "
            "immediately.\n\n"
            "This is much faster than downloading individual tiles and "
            "mosaicking them yourself."
        )

    def createInstance(self):  # noqa: N802
        return LoadCountyMosaicAlgorithm()

    def initAlgorithm(self, config=None):  # noqa: N802
        county_param = QgsProcessingParameterEnum(
            self.COUNTY,
            "County",
            options=COUNTIES[1:],  # Skip the "(use map extent)" option
            defaultValue=0,
            optional=False,
        )
        county_param.setHelp(
            "Select a Kentucky county. The full 3-inch Phase 3 ortho mosaic "
            "will be streamed directly from S3 into your QGIS project."
        )
        self.addParameter(county_param)

        fmt_param = QgsProcessingParameterEnum(
            self.FORMAT,
            "Format",
            options=self.FORMATS,
            defaultValue=0,
            optional=False,
        )
        fmt_param.setHelp(
            "MrSID is recommended for QGIS — it streams efficiently over "
            "the network without downloading the entire file (18-110 GB). "
            "TPKX is for ArcGIS Pro users."
        )
        self.addParameter(fmt_param)

        self.addOutput(QgsProcessingOutputString(self.RESULT_MSG, "Result"))

    def processAlgorithm(self, parameters, context, feedback):  # noqa: N802
        require_abovepy()
        from abovepy.mosaics import county_mosaic_url

        county_idx = self.parameterAsEnum(parameters, self.COUNTY, context)
        county = COUNTIES[county_idx + 1]  # +1 because we skipped index 0
        fmt = self.FORMAT_KEYS[self.parameterAsEnum(parameters, self.FORMAT, context)]

        if fmt == "tpkx":
            url = _find_tpkx(county_mosaic_url(county, fmt=fmt), county, feedback)
            feedback.pushInfo(
                f"TPKX URL generated. Download manually or open in ArcGIS Pro:\n{url}"
            )
            return {self.RESULT_MSG: url}

        if gdal.GetDriverByName("MrSID") is None:
            raise QgsProcessingException(
                "This QGIS installation cannot read MrSID files because GDAL's MrSID "
                "driver is not available. With OSGeo4W, install the 'gdal-mrsid' package. "
                "Otherwise use the Download tool with an ortho product instead."
            )

        feedback.pushInfo(f"Loading {county} County ortho mosaic ({fmt})...")

        # The acquisition year is part of the file name and differs by county
        tried = []
        for year in ("2024", "2023"):
            if feedback.isCanceled():
                return {}
            url = _mrsid_url(county_mosaic_url(county, fmt=fmt, year=year), county)
            tried.append(url)
            feedback.pushInfo(f"Trying {url}")
            source = f"/vsicurl/{url}"
            if QgsRasterLayer(source, county).isValid():
                break
        else:
            raise QgsProcessingException(
                f"Could not open the {county} County mosaic. Tried:\n  " + "\n  ".join(tried)
            )

        load_raster_on_completion(context, source, f"{county} County - Phase 3 Ortho")
        feedback.setProgress(100)
        msg = f"{county} County ortho mosaic will be added to the project (streaming from S3)"
        feedback.pushInfo(msg)
        return {self.RESULT_MSG: msg}
