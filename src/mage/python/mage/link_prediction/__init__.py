"""Public API for the link prediction package."""

from mage.link_prediction.constants import (
    Activations,
    Aggregators,
    Context,
    Devices,
    Metrics,
    Models,
    Optimizers,
    Parameters,
    Predictors,
    Reindex,
)
from mage.link_prediction.link_prediction_util import add_self_loop, classify, inner_train, preprocess, proj_0

__all__ = [
    "Activations",
    "add_self_loop",
    "Aggregators",
    "classify",
    "Context",
    "Devices",
    "inner_train",
    "Metrics",
    "Models",
    "Optimizers",
    "Parameters",
    "Predictors",
    "preprocess",
    "proj_0",
    "Reindex",
]
