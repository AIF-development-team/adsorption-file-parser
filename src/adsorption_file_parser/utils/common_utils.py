# -*- coding: utf-8 -*-
"""Common python utilities."""
import ast
import math
import re

import dateutil.parser

from adsorption_file_parser import ParsingError
from adsorption_file_parser import logger

# regexes

RE_PUNCTUATION = re.compile(r"['\"_,\^]")  # quotes, underscores, commas, superscript
RE_SPACES = re.compile(r'\s+')  # spaces/tabs
# unicode superscripts
RE_SUPERSCRIPT2 = re.compile('²')
RE_SUPERSCRIPT3 = re.compile('³')
RE_BRACKETS = re.compile(r'[\{\[\(\)\]\}]')  # all bracket type

RE_BETWEEN_BRACKETS = re.compile(r'(?<=\().+?(?=\))')

METADATA_ALIASES = {
    'operator': 'exptl_operator',
    'date': 'exptl_date',
    'instrument': 'exptl_instrument',
    'temperature': 'exptl_temperature',
    'adsorbate': 'adsorptive_name',
    'material_name': 'adsnt_material_name',
    'sample_name': 'adsnt_sample_name',
    'material_mass': 'adsnt_sample_mass',
    'outgas_time': 'adsnt_degas_time',
    'outgas_temperature': 'adsnt_degas_temperature',
    'temperature_unit': 'units_temperature',
    'pressure_unit': 'units_pressure',
    'material_unit': 'units_mass',
    'material_mass_unit': 'units_mass',
    'loading_unit': 'units_sorbed_amount',
    'outgas_time_unit': 'units_time',
    'method': 'exptl_method',
    '_exptl_adsorptive': 'adsorptive_name',
    '_units_loading': 'units_sorbed_amount',
    '_adsnt_material_id': 'adsnt_material_name',
    '_adsnt_sample_id': 'adsnt_sample_name',
}


def normalize_metadata(meta):
    """Return canonical metadata names without modifying the input."""
    result = {}
    canonical_names = set(METADATA_ALIASES.values())
    for key, value in meta.items():
        canonical = METADATA_ALIASES.get(key, key)
        if key.startswith('_') and key[1:] in canonical_names:
            canonical = key[1:]
        if canonical in result and result[canonical] != value:
            raise ParsingError(f"Conflicting values for metadata '{canonical}'.")
        result[canonical] = value
    return result


# Reverse of METADATA_ALIASES for the legacy interface.
# Where several legacy names mapped to one AIF name, the plain
# canonical name is chosen (prefer_plain policy).
REVERT_ALIASES = {
    'exptl_operator': 'operator',
    'exptl_date': 'date',
    'exptl_instrument': 'instrument',
    'exptl_temperature': 'temperature',
    'exptl_method': 'method',
    'adsorptive_name': 'adsorbate',
    'adsnt_material_name': 'material_name',
    'adsnt_sample_name': 'sample_name',
    'adsnt_sample_mass': 'material_mass',
    'adsnt_degas_time': 'outgas_time',
    'adsnt_degas_temperature': 'outgas_temperature',
    'units_temperature': 'temperature_unit',
    'units_pressure': 'pressure_unit',
    'units_mass': 'material_unit',
    'units_sorbed_amount': 'loading_unit',
    'units_time': 'outgas_time_unit',
}


def revert_metadata(meta):
    """Return legacy canonical metadata names without modifying the input.

    Unknown keys are passed through unchanged.
    """
    result = {}
    for key, value in meta.items():
        canonical = REVERT_ALIASES.get(key, key)
        if canonical in result and result[canonical] != value:
            raise ParsingError(f"Conflicting values for metadata '{canonical}'.")
        result[canonical] = value
    return result


def search_key_in_def_dict(key, def_dict):
    """Finds key in the dictionary, provided it exists in the value ["text"] list"""
    return next(k for k, v in def_dict.items() if any(key == n for n in v.get('text', [])))


def search_key_starts_def_dict(key, def_dict):
    """Finds key in the dictionary, provided it starts in the value ["text"] list"""
    return next(k for k, v in def_dict.items() if any(key.startswith(n) for n in v.get('text', [])))


def _is_none(s: str) -> bool:
    """Check if a value is a text None."""
    if not s:
        return True
    if s.lower() == 'none':
        return True
    return False


def _is_bool(s: str) -> bool:
    """Check a value is a text bool."""
    if s.lower() in ['true', 'false']:
        return True
    return False


def _from_bool(s: str) -> bool:
    """Convert a string into a boolean."""
    if s.lower() == 'true':
        return True
    if s.lower() == 'false':
        return False
    raise ValueError('String cannot be converted to bool')


def _is_int(s: str) -> bool:
    """Check if a value is a int."""
    try:
        int(s)
        return True
    except ValueError:
        return False


def _is_float(s: str) -> bool:
    """Check if a value is a float."""
    try:
        float(s)
        return True
    except ValueError:
        return False


def _is_list(s: str) -> bool:
    """Check a value is a simple list."""
    if s.startswith('[') and s.endswith(']'):
        return True
    return False


def _from_list(s: str):
    """Convert a value into a list/tuple/dict."""
    # note that the function will fail if the list has other spaces
    return ast.literal_eval(s.replace(' ', ","))


def cast_string(s):
    """Check and cast strings of various data types."""
    if _is_none(s):
        return None
    if _is_bool(s):
        return _from_bool(s)
    if s.isnumeric():
        return int(s)
    if _is_int(s):
        return int(s)
    if _is_float(s):
        return float(s)
    if _is_list(s):
        return _from_list(s)
    if isinstance(s, str):
        return s
    raise ParsingError(f"Could not parse value '{s}'")


def handle_string_numeric(text):
    """Convert string to an int or a float."""
    if isinstance(text, str):
        if _is_int(text):
            return int(text)
        return float(text)
    return text


def handle_string_date(text):
    """Convert general date string to ISO format."""
    try:
        return dateutil.parser.parse(text).isoformat()
    except dateutil.parser.ParserError:
        if '午' in text:
            text = text.replace('下午', '')
            text = text.replace('上午', '')
            return handle_string_date(text)
        logger.warning(f"Could not parse date '{text}'")
        return text


def parse_finite_number(value, description):
    """Convert a value to a finite float, raising an error naming its source."""
    try:
        number = float(value)
    except (TypeError, ValueError) as err:
        raise ParsingError(
            f"Could not interpret {description}: {value!r}."
        ) from err
    if not math.isfinite(number):
        raise ParsingError(f"Non-finite {description}: {value!r}.")
    return number


def handle_xlrd_datetime(text, sheet):
    """Convert datetime cell from xlrd to ISO format."""
    from xlrd.xldate import xldate_as_datetime
    return xldate_as_datetime(text, sheet.book.datemode).isoformat()


def handle_xlrd_date(text, sheet):
    """Convert date cell from xlrd to a simple format."""
    from xlrd.xldate import xldate_as_datetime
    return xldate_as_datetime(text, sheet.book.datemode).strftime('%Y-%m-%d')


def handle_xlrd_time(text, sheet):
    """Convert time cell from xlrd to a simple format."""
    from xlrd.xldate import xldate_as_datetime
    return xldate_as_datetime(text, sheet.book.datemode).strftime('%H:%M:%S')


def handle_excel_string(text):
    """
    Replace any newline found.

    Input is a cell of type 'string'.
    """
    if text:
        return str(text).replace('\r\n', ' ')
    return None


def handle_string_time_minutes(text):
    """Convert time points from HH:MM format to minutes."""
    hours, mins = str(text).split(':')
    return int(hours) * 60 + int(mins)
