"""Hand rasters to QGIS for loading once an algorithm has finished.

Algorithms run in a worker thread, where touching ``QgsProject`` is not
allowed. Registering the path on the context instead lets Processing create
the layer and add it to the project on the main thread.
"""

from qgis.core import (
    QgsHillshadeRenderer,
    QgsProcessingContext,
    QgsProcessingLayerPostProcessorInterface,
    QgsProcessingUtils,
)
from qgis.PyQt import sip


class _HillshadePostProcessor(QgsProcessingLayerPostProcessorInterface):
    """Apply hillshade symbology after the layer was added to the project."""

    def postProcessLayer(self, layer, context, feedback):  # noqa: N802
        layer.setRenderer(QgsHillshadeRenderer(layer.dataProvider(), 1, 315.0, 45.0))
        layer.triggerRepaint()


# QGIS takes ownership of each post-processor and deletes it with the context, so
# every layer needs its own (sharing one is a double free). Python must still
# hold a reference until then, or postProcessLayer() is lost before it is called.
_processors = []


def _new_hillshade_processor():
    """Create a post-processor and keep it alive until QGIS deletes it."""
    _processors[:] = [p for p in _processors if not sip.isdeleted(p)]
    processor = _HillshadePostProcessor()
    _processors.append(processor)
    return processor


def load_raster_on_completion(context, source, name, hillshade=False):
    """Queue a raster to be added to the project on the main thread.

    Parameters
    ----------
    context : QgsProcessingContext
        Context of the running algorithm.
    source : str
        File path or GDAL ``/vsi`` path.
    name : str
        Layer name.
    hillshade : bool
        Style the layer as hillshade.
    """
    details = QgsProcessingContext.LayerDetails(name, context.project(), "")
    details.layerTypeHint = QgsProcessingUtils.LayerHint.Raster
    details.forceName = True
    if hillshade:
        details.setPostProcessor(_new_hillshade_processor())
    context.addLayerToLoadOnCompletion(source, details)
