"""Pick a product phase that actually covers a county.

KyFromAbove phases are flown over several years, so the newest one is missing
for many counties. A county search uses a bounding box, which can still return
a few tiles that belong to a neighbour. Coverage is therefore judged at the
centre of the county, not by whether the search came back empty.
"""

from qgis.core import QgsProcessingException

_PROBE_DEGREES = 0.02  # half-width of the probe, about 2 km


def _covers(abovepy, product, bbox):
    """Return True if the product has tiles at the centre of the bounding box."""
    x = (bbox[0] + bbox[2]) / 2
    y = (bbox[1] + bbox[3]) / 2
    probe = (
        x - _PROBE_DEGREES,
        y - _PROBE_DEGREES,
        x + _PROBE_DEGREES,
        y + _PROBE_DEGREES,
    )
    return not abovepy.search(bbox=probe, product=product, max_items=1).empty


def resolve_product(abovepy, county, product, feedback):
    """Return the product, or its newest older phase that covers the county.

    Parameters
    ----------
    abovepy : module
        The imported abovepy package.
    county : str
        Kentucky county name.
    product : str
        Requested product key, e.g. ``"dem_phase3"``.
    feedback : QgsProcessingFeedback
        Receives a warning when another phase is used.

    Returns
    -------
    str
        Product key to use. The requested one if no older phase covers the
        county either.

    Raises
    ------
    QgsProcessingException
        If the STAC API cannot be queried.
    """
    from abovepy.utils.bbox import get_county_bbox

    kind, _, phase = product.rpartition("_phase")
    try:
        bbox = get_county_bbox(county)
        for candidate_phase in range(int(phase), 0, -1):
            candidate = f"{kind}_phase{candidate_phase}"
            if _covers(abovepy, candidate, bbox):
                break
        else:
            return product
    except Exception as e:
        raise QgsProcessingException(f"Could not check {county} County coverage: {e}") from e

    if candidate != product:
        feedback.pushWarning(
            f"{product} does not cover {county} County (at most part of it). "
            f"Using {candidate} instead. To get {product} tiles where they exist, "
            "use a map extent instead of a county."
        )
    return candidate
