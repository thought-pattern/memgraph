"""Public API for the models package."""

from mage.link_prediction.models.gat import GAT
from mage.link_prediction.models.graph_sage import GraphSAGE

__all__ = [
    "GAT",
    "GraphSAGE",
]
