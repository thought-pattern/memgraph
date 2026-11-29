"""Public API for the predictors package."""

from mage.link_prediction.predictors.DotPredictor import DotPredictor
from mage.link_prediction.predictors.MLPPredictor import MLPPredictor

__all__ = [
    "DotPredictor",
    "MLPPredictor",
]
