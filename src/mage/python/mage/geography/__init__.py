"""Public API for the geography package."""

from mage.geography.distance_calculator import (
    LATITUDE,
    LONGITUDE,
    InvalidCoordinatesException,
    InvalidMetricException,
    calculate_distance_between_points,
)
from mage.geography.travelling_salesman import create_distance_matrix, solve_1_5_approx, solve_2_approx, solve_greedy
from mage.geography.vehicle_routing import InvalidDepotException, VRPSolver

__all__ = [
    "calculate_distance_between_points",
    "create_distance_matrix",
    "InvalidCoordinatesException",
    "InvalidDepotException",
    "InvalidMetricException",
    "LATITUDE",
    "LONGITUDE",
    "solve_1_5_approx",
    "solve_2_approx",
    "solve_greedy",
    "VRPSolver",
]
