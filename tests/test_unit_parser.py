# -*- coding: utf-8 -*-
"""Tests parsing of various units."""

import logging

import pytest

from adsorption_file_parser import ParsingError
from adsorption_file_parser.utils import common_utils
from adsorption_file_parser.utils import unit_parsing
from adsorption_file_parser.utils.common_utils import METADATA_ALIASES
from adsorption_file_parser.utils.common_utils import REVERT_ALIASES
from adsorption_file_parser.utils.common_utils import normalize_metadata
from adsorption_file_parser.utils.common_utils import revert_metadata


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


@pytest.mark.parametrize('legacy, canonical', METADATA_ALIASES.items())
def test_metadata_aliases_return_canonical_names(legacy, canonical):
    """Canonicalize each supported alias without changing the source dictionary."""
    meta = {legacy: 0}
    assert normalize_metadata(meta) == {canonical: 0}
    assert meta == {legacy: 0}


def test_metadata_keeps_unknown_fields_and_rejects_conflicts():
    """Keep manufacturer metadata separate and reject conflicting aliases."""
    assert normalize_metadata(
        {'temperature': 77.0, 'exptl_temperature': 77.0, 'material': 'sample'}
    ) == {'exptl_temperature': 77.0, 'material': 'sample'}
    with pytest.raises(ParsingError, match="Conflicting values.*exptl_temperature"):
        normalize_metadata({'temperature': 77.0, '_exptl_temperature': 88.0})


@pytest.mark.parametrize('aif, legacy', REVERT_ALIASES.items())
def test_revert_metadata_returns_legacy_names(aif, legacy):
    """Revert each AIF name to its legacy canonical name."""
    meta = {aif: 0}
    assert revert_metadata(meta) == {legacy: 0}
    assert meta == {aif: 0}


def test_revert_metadata_roundtrip_prefers_plain_names():
    """Reverting AIF names round-trips through the plain canonical names."""
    meta = {
        'exptl_operator': 'User',
        'exptl_date': '2020-01-01',
        'exptl_temperature': 77.0,
        'adsorptive_name': 'N2',
        'adsnt_sample_mass': 0.1,
        'units_temperature': 'K',
        'units_mass': 'g',
        'units_sorbed_amount': 'cm3(STP)',
    }
    reverted = revert_metadata(meta)
    assert reverted == {
        'operator': 'User',
        'date': '2020-01-01',
        'temperature': 77.0,
        'adsorbate': 'N2',
        'material_mass': 0.1,
        'temperature_unit': 'K',
        'material_unit': 'g',
        'loading_unit': 'cm3(STP)',
    }
    assert normalize_metadata(reverted) == meta


def test_revert_metadata_keeps_unknown_fields_and_rejects_conflicts():
    """Pass unknown keys through unchanged and reject conflicting reverts."""
    assert revert_metadata(
        {'material': 'sample', 'filetype': 'bel', 'custom_key': 1}
    ) == {'material': 'sample', 'filetype': 'bel', 'custom_key': 1}
    with pytest.raises(ParsingError, match="Conflicting values.*operator"):
        revert_metadata({'exptl_operator': 'A', 'operator': 'B'})


@pytest.mark.parametrize(
    'text, expected',
    [
        ('None', None),
        ('true', True),
        ('False', False),
        ('-3', -3),
        ('2.5', 2.5),
        ('[1,2]', [1, 2]),
        ('a plain string', 'a plain string'),
    ],
)
def test_cast_string_converts_supported_types(text, expected):
    """Cast strings of bool, int, float, list and plain text values."""
    assert common_utils.cast_string(text) == expected


@pytest.mark.parametrize(
    'text, expected',
    [
        ('2020-01-02 13:14', '2020-01-02T13:14:00'),
        ('下午 2020-01-02 13:14', '2020-01-02T13:14:00'),
    ],
)
def test_handle_string_date_parses_dates(text, expected):
    """Convert date strings to ISO format, with the Chinese AM/PM fallback."""
    assert common_utils.handle_string_date(text) == expected


def test_handle_string_date_warns_on_unparseable_text(caplog):
    """Return the original text and log a warning for undated strings."""
    with caplog.at_level(logging.WARNING):
        assert common_utils.handle_string_date('zzz not a date') == 'zzz not a date'
    assert 'Could not parse date' in caplog.text


class _FakeBook:
    datemode = 0


class _FakeSheet:
    book = _FakeBook()


@pytest.mark.parametrize(
    'handler, value, expected',
    [
        (common_utils.handle_xlrd_datetime, 43831.55, '2020-01-01T13:12:00'),
        (common_utils.handle_xlrd_date, 43831.55, '2020-01-01'),
        (common_utils.handle_xlrd_time, 0.55, '13:12:00'),
    ],
)
def test_handle_xlrd_cells(handler, value, expected):
    """Convert xlrd cell values with a 1900-based datemode."""
    assert handler(value, _FakeSheet()) == expected


def test_handle_xlrd_timedelta():
    """Convert xlrd time fraction cell into an hour-minutes-seconds string."""
    assert common_utils.handle_xlrd_timedelta(0.55, _FakeSheet()) == '13:12:00'
