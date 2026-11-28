# -*- coding: utf-8 -*-
"""Common python utilities."""
from __future__ import annotations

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


def search_key_in_def_dict(key, def_dict):
    """Finds key in the dictionary, provided it exists in the value ["text"] list"""
    return next(k for k, v in def_dict.items() if any(key == n for n in v.get('text', [])))


def search_key_starts_def_dict(key, def_dict):
    """Finds key in the dictionary, provided it starts in the value ["text"] list"""
    return next(k for k, v in def_dict.items() if any(key.startswith(n) for n in v.get('text', [])))


def clean_key_text(text):
    """Lower-case a raw file label and strip trailing `:`/`;`/`,`/`=` punctuation."""
    return text.strip().lower().rstrip(':;,=')


def search_key_clean_in_def_dict(text, def_dict):
    """Find a dict key whose declared text matches the cleaned raw label.

    Both sides are cleaned (lower-cased, trailing punctuation removed), so
    file spellings like `BET surface area:` or `c:` map onto the declared
    `bet surface area` / `c` entries.
    """
    cleaned = clean_key_text(text)
    return next(
        k for k, v in def_dict.items()
        if any(cleaned == clean_key_text(n) for n in v.get('text', []))
    )


def namespace_unknown_keys(meta, known_keys, prefix):
    """Prefix metadata keys outside the parser's known set with `_{prefix}_`.

    Keys the parser explicitly defines (its `_META_DICT`) or derives itself
    (the shared parser-internal keys in `PARSER_INTERNAL_KEYS`) pass through
    unchanged; every other key is namespaced so it stays traceable to its
    source without clashing with AIF names. Keys already carrying the prefix
    or a leading underscore are left untouched.
    """
    known = set(known_keys) | PARSER_INTERNAL_KEYS
    for key in list(meta):
        if key in known or key.startswith('_') or key.startswith(prefix):
            continue
        meta[prefix + key] = meta.pop(key)


# Keys the parsers derive themselves (units, method, sample identity, basis
# bookkeeping). They are not file metadata and must never be namespaced.
PARSER_INTERNAL_KEYS = frozenset({
    'filetype',
    'exptl_method',
    'exptl_instrument',
    'adsnt_material_name',
    'units_pressure',
    'units_temperature',
    'units_mass',
    'units_volume',
    'units_time',
    'units_sorbed_amount',
    'units_surface_area',
    'units_pore_volume',
    'units_pore_size',
    'units_molar_mass',
    'pressure_saturation_unit',
    'pressure_mode',
    'original_pressure_string',
    'original_loading_string',
    'sorbed_amount_basis',
    'adsnt_basis',
})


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
    try:
        return ast.literal_eval(s.replace(' ', ","))
    except (SyntaxError, ValueError) as err:
        raise ParsingError(f"Could not parse list value '{s}'") from err


# A decimal comma is a decimal point in many locales; only a single comma
# between digits is treated as one, so `1,2,3` stays a string.
_RE_DECIMAL_COMMA = re.compile(r'^\s*[-+]?\d+,\d+\s*$')


def _normalize_decimal_comma(s: str) -> str:
    """Replace a single decimal comma with a point."""
    if _RE_DECIMAL_COMMA.match(s):
        return s.replace(',', '.')
    return s


def cast_string(s):
    """Check and cast strings of various data types."""
    if _is_none(s):
        return None
    if _is_bool(s):
        return _from_bool(s)
    if not isinstance(s, str):
        return s
    s = _normalize_decimal_comma(s)
    if s.isnumeric():
        return int(s)
    if _is_int(s):
        return int(s)
    if _is_float(s):
        number = float(s)
        # Non-finite floats are not usable measurements.
        if not math.isfinite(number):
            raise ParsingError(f"Could not parse value '{s}'")
        return number
    if _is_list(s):
        return _from_list(s)
    return s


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
