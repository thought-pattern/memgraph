import pytest

from mage.date.constants import Units
from mage.date.unit_conversion import to_int, to_timedelta

POSITIVE_VALUE = 12345
NEGATIVE_VALUE = -12345
UNIT_NAMES = list(Units.MILLISECOND | Units.SECOND | Units.MINUTE | Units.HOUR | Units.DAY)


@pytest.mark.parametrize("unit", UNIT_NAMES)
def test_roundtrip_positive(unit):
    result = to_int(to_timedelta(POSITIVE_VALUE, unit), unit)
    assert type(result) is int
    assert POSITIVE_VALUE == result


@pytest.mark.parametrize("unit", UNIT_NAMES)
def test_roundtrip_negative(unit):
    result = to_int(to_timedelta(NEGATIVE_VALUE, unit), unit)
    assert type(result) is int
    assert NEGATIVE_VALUE == result


def test_incorrect_unit_to_int():
    incorrect_unit = "year"
    with pytest.raises(TypeError, match=f"The unit {incorrect_unit} is not correct.") as _:
        to_int(POSITIVE_VALUE, incorrect_unit)


def test_incorrect_unit_to_timedelta():
    incorrect_unit = "year"
    with pytest.raises(TypeError, match=f"The unit {incorrect_unit} is not correct.") as _:
        to_timedelta(POSITIVE_VALUE, incorrect_unit)
