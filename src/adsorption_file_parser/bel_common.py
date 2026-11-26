# -*- coding: utf-8 -*-
"""Common BEL file utilities."""

import dateutil.parser

import adsorption_file_parser.utils.common_utils as util
from adsorption_file_parser import logger
from adsorption_file_parser.utils import unit_parsing

_META_DICT = {
    'adsnt_sample_name': {
        'text': ('comment1', 'コメント１'),
        'type': 'string',
        'xl_ref': (0, 2),
    },
    'adsorptive_name': {
        'text': ('adsorptive', '吸着質名称'),
        'type': 'string',
        'xl_ref': (0, 2),
    },
    'exptl_temperature': {
        'text': (
            'adsorption temperature',
            'adsorption temperature',
            'meas. temp.',
            '吸着温度',
        ),
        'type': 'numeric',
        'unit': 'units_temperature',
        'xl_ref': (0, 2),
    },
    'exptl_operator': {
        'text': ('comment2', 'コメント２'),
        'type': 'string',
        'xl_ref': (0, 2),
    },
    'exptl_date': {
        'text': ('date of measurement', '測定日', '測定開始日'),
        'type': 'datetime',
        'xl_ref': (0, 2),
    },
    'adsnt_sample_mass': {
        'text': ('sample weight', 'サンプル質量', '試料重量'),
        'unit': 'units_mass',
        'type': 'numeric',
        'xl_ref': (0, 2),
    },
    'exptl_measurement_duration': {
        'text': ('time of measurement', '測定時間'),
        'type': 'timedelta',
        'xl_ref': (0, 2),
    },
    'instrument_serialnumber': {
        'text': ('serial number', 's/n', 'instrument', 'シリアルナンバー', '装置ｓ／ｎ'),
        'type': 'string',
        'xl_ref': (0, 2),
    },
    'instrument_errors': {
        'text': ('primary data', ),
        'type': 'error',
        'xl_ref': (0, 2),
    },
    'instrument_comment3': {
        'text': ('comment3', 'コメント３'),
        'type': 'string',
        'xl_ref': (0, 2),
    },
    'instrument_comment4': {
        'text': ('comment4', 'コメント４'),
        'type': 'string',
        'xl_ref': (0, 2),
    },
    'exptl_volume_sample_cell': {
        'text': ('vs/', 'standard volume', '基準容積', '装置本体基準容積'),
        'type': 'numeric',
        'unit': 'units_volume',
        'xl_ref': (0, 2),
    },
    'exptl_volume_void': {
        'text': ('dead volume', 'サンプル部死容積'),
        'type': 'numeric',
        'unit': 'units_volume',
        'xl_ref': (0, 2),
    },
    'exptl_volume_void_initial': {
        'text': ('initial dead volume', '初期死容積'),
        'type': 'numeric',
        'unit': 'units_volume',
        'xl_ref': (0, 2),
    },
    'exptl_volume_void_average': {
        'text': ('average dead volume', '死容積平均'),
        'type': 'numeric',
        'xl_ref': (0, 2),
    },
    'exptl_volume_void_slope': {
        'text': ('slope of dead volume', '死容積傾き'),
        'type': 'numeric',
        'xl_ref': (0, 2),
    },
    'exptl_volume_void_intercept': {
        'text': ('intercept of dead volume', '死容積切片'),
        'type': 'numeric',
        'xl_ref': (0, 2),
    },
    'adsorptive_cross_sectional_area': {
        'text': (
            'molecular cross-sectional area',
            'adsorptive cross section area',
            'adsorptive cross-sectional area',
            'adsorptive surface area',
            '吸着断面積',
        ),
        'type': 'string',
        'xl_ref': (0, 2),
    },
    'adsorptive_pressure_saturation': {
        'text': ('saturated vapor pressure', '飽和蒸気圧'),
        'type': 'numeric',
        'unit': 'pressure_saturation_unit',
        'xl_ref': (0, 2),
    },
    'analysis_bet_area': {
        'text': ('as/', 'sample surface area',),
        'type': 'numeric',
        'xl_ref': (0, 2),
    },
    'instrument_software_version': {
        'text': ('software version', ),
        'type': 'string',
        'xl_ref': (0, 2),
    },
    'instrument_temperature_manifold': {
        'text': ('apparatus temperature', ),
        'type': 'string',
        'xl_ref': (0, 2),
    },
    'adsnt_molecular_weight': {
        'text': ('sample molecular weight', ),
        'type': 'numeric',
        'xl_ref': (0, 2),
    },
    'exptl_equilibration_time': {
        'text': ('equilibrium time', '平衡時間'),
        'type': 'numeric',
        'unit': 'units_time',
        'xl_ref': (0, 2),
    },
}


_DATA_DICT = {
    'dose': {
        'text': ('no', ),
    },
    'pressure_internal': {
        'text': ('pi/', ),
    },
    'pressure': {
        'text': ('pe/', ),
    },
    'pressure2': {
        'text': ('pe2/', ),
    },
    'pressure_saturation': {
        'text': ('p0/', ),
    },
    'pressure_relative': {
        'text': ('p/p0', ),
    },
    'volume_dead': {
        'text': ('vd/', ),
    },
    'amount': {
        'text': ('v/', 'va/', 'n/', 'na/'),
    },
}


def _assign_unit(meta, unit_key, unit):
    """Assign a shared unit, warning instead of clobbering an existing value."""
    existing = meta.get(unit_key)
    if existing is not None and str(existing).casefold() != str(unit).casefold():
        logger.warning(
            "Conflicting units for '%s': keeping '%s' and ignoring '%s'.",
            unit_key, existing, unit,
        )
        return
    meta[unit_key] = unit


# Unknown-key metadata whose raw file spellings map to canonical keys.
# These rows carry their unit inside the value, so they are captured through
# the unknown-key path (which appends the unit) and aliased at capture time.
_BEL_PROCESS_UNITS = {
    'instrument_temperature_manifold',
    'adsorptive_cross_sectional_area',
    'analysis_bet_area',
}


def _normalise_bel_meta(meta):
    """Normalise unit-bearing BEL metadata values after parsing."""
    for key in _BEL_PROCESS_UNITS:
        if key in meta:
            value = meta[key]
            try:
                number_text, _, unit = str(value).partition(' ')
                number = float(number_text.replace(',', '.'))
            except ValueError:
                return
            meta[key] = number


def _parse_header(header_split):
    """Parse an adsorption/desorption header to get columns and units."""
    headers = ['branch']
    units = {}

    for h in header_split:
        try:
            text = h.replace(' ', '').lower()
            header = util.search_key_starts_def_dict(text, _DATA_DICT)
        except StopIteration:
            header = h

        headers.append(header)

        if header == 'amount':
            unit_string = h.split('/')[1].strip()
            unit_dict = unit_parsing.parse_loading_string(unit_string)
            units.update(unit_dict)
            units["original_loading_string"
                  ] = unit_string  # TODO discuss unit parsing within AIF group

        elif header == 'pressure':
            unit_string = h.split('/')[1].strip()
            unit_dict = unit_parsing.parse_pressure_string(unit_string)
            units.update(unit_dict)
            units["original_pressure_string"
                  ] = unit_string  # TODO discuss unit parsing within AIF group

    return headers, units


def _handle_bel_date(text):
    return dateutil.parser.parse(text, yearfirst=True).isoformat()


def _check(meta, data, path):
    """
    Check keys in data and logs a warning if a key is empty.

    Also logs a warning for errors found in file.
    """
    if 'amount' in data:
        empties = (k for k, v in data.items() if not v)
        for empty in empties:
            logger.info(f'No data collected for {empty} in file {path}.')
    if 'instrument_errors' in meta:
        logger.warning('\n'.join(meta['instrument_errors']))
