# -*- coding: utf-8 -*-
"""Tests parsing of various units."""

import pytest

from adsorption_file_parser import ParsingError
from adsorption_file_parser.utils import unit_parsing


@pytest.mark.parametrize(
    'text, expected',
    [
        ('1 K', (1.0, 'K')),
        ('0 g', (0.0, 'g')),
        ('-5 C', (-5.0, 'C')),
        ('+2 kPa', (2.0, 'kPa')),
        ('87.0 K', (87.0, 'K')),
        ('1,5 g', (1.5, 'g')),
        ('.5 g', (0.5, 'g')),
        ('1. g', (1.0, 'g')),
        ('1e-3 g', (0.001, 'g')),
        ('  1 K  ', (1.0, 'K')),
    ],
)
def test_parse_number_unit_string(text, expected):
    """Parse the entire numeric token without truncation."""
    assert unit_parsing.parse_number_unit_string(text) == expected


@pytest.mark.parametrize(
    'text',
    ['', '1', 'K', 'one K', '1x2 K', '1e K', '1.2.3 K', '1 K extra',
     'nan K', 'inf K', '1e999 K'],
)
def test_parse_number_unit_string_rejects_invalid_values(text):
    """Report malformed or non-finite measurements as parsing errors."""
    with pytest.raises(ParsingError, match='number.*unit'):
        unit_parsing.parse_number_unit_string(text)


@pytest.mark.parametrize(
    "test, res", [
        ("\" mmol  / g \"", "mmol / g"),
        ("mmol g^(-1)", "mmol g-1"),
        ("cm³(STP)/g", "cm3stp/g"),
        ("cm³_{STP} g^{-1}", "cm3stp g-1"),
        ("ml  g-1 STP", "ml g-1 stp"),
        ("wt%", "wt%"),
    ]
)
def test_clean_string(test, res):
    out = unit_parsing.clean_string(test, unit_parsing.pre_proc_sub)
    assert out == res


@pytest.mark.parametrize(
    "test, res", [
        ("degC", "°C"),
        ("°C", "°C"),
        ("C", "°C"),
        ("degK", "K"),
        ("K", "K"),
    ]
)
def test_parse_temperature_string(test, res):
    out = unit_parsing.parse_temperature_string(test)
    assert out == res


@pytest.mark.parametrize(
    "test, res", [
        ("relative", ["relative", None]),
        ("relative%", ["relative%", None]),
        ("mbar", ["absolute", "mbar"]),
        ("kPa", ["absolute", "kPa"]),
        ("torr", ["absolute", "torr"]),
    ]
)
def test_parse_pressure_string(test, res):
    out = unit_parsing.parse_pressure_string(test)
    assert list(out.values()) == res


@pytest.mark.parametrize(
    "test, res", [
        ("wt%", ["percent", None, "mass", None]),
        ("molar%", ["percent", None, "molar", None]),
        ("%mol", ["percent", None, "molar", None]),
        ("fractional volume", ["fraction", None, "volume", None]),
        ("mass fraction", ["fraction", None, "mass", None]),
        ("mmol/g", ["molar", "mmol", "mass", "g"]),
        ("mmol g^-1", ["molar", "mmol", "mass", "g"]),
        ("mmol /g", ["molar", "mmol", "mass", "g"]),
        ("mol kg^{-1}", ["molar", "mol", "mass", "kg"]),
        ("cc STP / g", ["molar", "cc(STP)", "mass", "g"]),
        ("cm3 STP g-1", ["molar", "cm3(STP)", "mass", "g"]),
        ("cm³_{STP} g^{-1}", ["molar", "cm3(STP)", "mass", "g"]),
        ("ml(STP) / g", ["molar", "mL(STP)", "mass", "g"]),
        ("cc STP /g", ["molar", "cc(STP)", "mass", "g"]),
        ("cm3 g^-1 (STP)", ["molar", "cm3(STP)", "mass", "g"]),
        ("cm3 g^(-1), (STP)", ["molar", "cm3(STP)", "mass", "g"]),
        ("cc /cm3", ["volume_gas", "cc", "volume", "cm3"]),
        ("g /cm3", ["mass", "g", "volume", "cm3"]),
        ("ml L-1", ["volume_gas", "mL", "volume", "L"]),
    ]
)
def test_parse_loading_string(test, res):
    out = unit_parsing.parse_loading_string(test)
    assert list(out.values()) == res
