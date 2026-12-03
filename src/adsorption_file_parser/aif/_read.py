# -*- coding: utf-8 -*-
"""AIF reader for legacy (d546195) and v1.0 files.

Format developed in this publication:

Evans, Jack D., Volodymyr Bon, Irena Senkovska, and Stefan Kaskel.
'A Universal Standard Archive File for Adsorption Data'. Langmuir, 2 April 2021,
acs.langmuir.1c00122. https://doi.org/10.1021/acs.langmuir.1c00122.

"""
from __future__ import annotations

import json
import os
import pathlib

from gemmi import cif  # pylint: disable=no-name-in-module

from adsorption_file_parser import ParsingError
from adsorption_file_parser import logger
from adsorption_file_parser.aif._schema import _AIF_VERSION_LATEST
from adsorption_file_parser.aif._schema import _AIF_VERSION_LEGACY
from adsorption_file_parser.aif._schema import _SCHEMA_REGISTRY
from adsorption_file_parser.aif._schema import _UNCERTAINTY_SUFFIXES
from adsorption_file_parser.aif._schema import normalize_version
from adsorption_file_parser.utils.common_utils import parse_finite_number


def _unquote(value):
    """Return the text of a raw STAR value, or None for null (`?`/`.`) values."""
    if value is None or cif.is_null(value):
        return None
    return cif.as_string(value)


def _from_text(value):
    """Cast AIF text back to a value, decoding JSON containers where possible."""
    if value[:1] in ('[', '{'):
        try:
            return json.loads(value)
        except ValueError:
            pass
    try:
        return int(value)
    except ValueError:
        pass
    try:
        return float(value)
    except ValueError:
        pass
    return value


def _cast_value(value, value_type):
    """Cast a raw STAR value to the declared type, falling back to text."""
    if value_type is str:
        return value
    try:
        return value_type(value)
    except (TypeError, ValueError):
        logger.warning(f"Could not parse parameter with value {value!r}")
        return value


def _numeric(value, description):
    """Convert a STAR value to a finite float."""
    return parse_finite_number(value, description)


def _read_loop_column(name, schema):
    """Map an AIF data loop column (without `_adsorp_`/`_desorp_`) to an afp column."""
    for ending in _UNCERTAINTY_SUFFIXES:
        if name.endswith(ending) and len(name) > len(ending):
            return _read_loop_column(name[:-len(ending)], schema) + ending

    if name in schema['loop_read']:
        return schema['loop_read'][name]

    for aif_prefix, key_prefix in schema['loop_read_prefixes'].items():
        if name.startswith(aif_prefix):
            return key_prefix + name[len(aif_prefix):]

    return name


def _is_known_loop_column(name, schema):
    """Return whether a data-loop column has a defined numeric schema."""
    for ending in _UNCERTAINTY_SUFFIXES:
        if name.endswith(ending) and len(name) > len(ending):
            return _is_known_loop_column(name[:-len(ending)], schema)

    return (
        name in schema['loop_read'].values()
        or any(
            name.startswith(prefix)
            for prefix in schema['loop_read_prefixes'].values()
        )
    )


def _read_loop_rows(block, loop):
    """Return the unquoted loop values as a list of rows."""
    return [[_unquote(value)
             for value in row]
            for row in block.find(loop.tags)]


def _read_data_loop(block, loop, prefix, branch, schema):
    """Read an adsorption/desorption loop into a dict of columns."""
    columns = [
        _read_loop_column(tag.lower()[len(prefix):], schema)
        for tag in loop.tags
    ]
    text_columns = schema['loop_text']

    missing = [
        f"{prefix}{suffix}" for column, suffix in (('pressure', 'pressure'),
                                                   ('amount', 'amount'))
        if column not in columns
    ]
    if missing:
        # Per-component amounts (e.g. `_adsorp_amount_component_1`) are a
        # valid v1.0 representation of the sorbed amount.
        if not any(
            column.startswith('amount_component_') for column in columns
        ):
            raise ParsingError(
                f"The AIF {'adsorption' if branch == 0 else 'desorption'} data loop is missing "
                f"the required column(s) {', '.join(missing)} (found: {', '.join(loop.tags)}). "
                "Isotherms given only as fugacity, excess/absolute/net amount or per-component "
                "amount are not supported."
            )

    rows = _read_loop_rows(block, loop)
    data = {column: [] for column in columns}
    for row in rows:
        for column, value in zip(columns, row):
            if value is None or column in text_columns:
                parsed_value = value
            else:
                try:
                    parsed_value = _numeric(value, f'{prefix}{column} value')
                except ParsingError:
                    if _is_known_loop_column(column, schema):
                        raise
                    parsed_value = value
            data[column].append(parsed_value)

    # v1.0 onwards: points are ordered by the index column
    if 'index' in data:
        order = sorted(
            range(len(rows)), key=lambda position: data['index'][position]
        )
        for column in data:
            data[column] = [data[column][position] for position in order]
        del data['index']

    data['branch'] = [branch] * len(rows)
    return data


def _loop_category(tags):
    """Return the `_category_` prefix of a set of loop tags."""
    ltags = [tag.lower() for tag in tags]
    for category in _SCHEMA_REGISTRY[_AIF_VERSION_LATEST]['loop_categories']:
        prefix = f"_{category}_"
        if all(tag.startswith(prefix) for tag in ltags):
            return prefix

    prefix = os.path.commonprefix(ltags)
    if len(tags) == 1 or not prefix.endswith('_'):
        prefix = prefix[:prefix.rfind('_') + 1]
    return prefix


def _read_other_loop(block, loop):
    """Read any non-isotherm loop as a list of row dictionaries.

    Returns the property name to store the rows under and the rows themselves.
    """
    prefix = _loop_category(loop.tags)
    name = prefix.strip('_')
    columns = [tag.lower()[len(prefix):] for tag in loop.tags]

    rows = [{
        column: (_from_text(value) if value is not None else None)
        for column, value in zip(columns, row)
    }
            for row in _read_loop_rows(block, loop)]

    return name, rows


def _merge_branches(branches):
    """Merge adsorption and desorption column dicts into one, aligned by row."""
    ads_branch = branches.get(0)
    des_branch = branches.get(1)
    if ads_branch is None:
        return des_branch
    if des_branch is None:
        return ads_branch

    merged = {}
    for column in ads_branch:
        if column == 'branch':
            merged[column] = ads_branch[column] + des_branch[column]
        elif column in des_branch:
            merged[column] = ads_branch[column] + des_branch[column]
        else:
            # Column present only in one branch; missing rows are null.
            merged[column] = ads_branch[column] + [None] * len(
                des_branch['pressure']
            )
    for column in des_branch:
        if column not in merged:
            merged[column] = [None] * len(ads_branch['pressure']
                                          ) + des_branch[column]
    return merged


def _split_uncertainty(lkey):
    """Return the base tag and suffix if `lkey` carries an uncertainty suffix."""
    for suffix in _UNCERTAINTY_SUFFIXES:
        if lkey.endswith(suffix) and len(lkey) > len(suffix):
            return lkey[:-len(suffix)], suffix
    return None, None


def _read_metadata(block, schema):
    """Read scalar metadata pairs into a dictionary.
    """
    metadata_read = schema['metadata_read']
    raw_dict = {}

    for item in block:
        if item.pair is None:
            continue
        key, val = item.pair
        lkey = key.lower()
        val = _unquote(val)

        # unknown/inapplicable values carry no information
        if val is None or lkey == '_audit_aif_version':
            continue

        base_lkey, suffix = _split_uncertainty(lkey)
        # Without a suffix the tag itself is the key to look up.
        lookup = base_lkey if suffix is not None else lkey
        base_info = metadata_read.get(lookup)

        # Handle known metadata keys, including their uncertainties
        if base_info is not None:
            if suffix is None:
                raw_dict[base_info['key']] = _cast_value(val, base_info['type'])
            else:
                raw_dict[base_info['key'] + '_su'] = _cast_value(
                    val, base_info['type']
                )

        # Handle other keys by saving them verbatim
        else:
            raw_dict[key] = _from_text(val)

    return raw_dict


def read_aif(str_or_path, version=None, **options):
    """
    Get the isotherm and sample data from an AIF file or string.

    Both legacy (d546195) and v1.0 schema are read. The version is
    taken from the `_audit_aif_version` tag unless explicitly overridden.

    Parameters
    ----------
    str_or_path : str
        The isotherm in AIF string format or a path
        to where one can be read.
    version : str, optional
        The version of the AIF format to use for parsing.
    options : dict
        Any other options. Currently unused.

    Returns
    -------
    meta : dict
        the metadata
    data : dict
        all available data, with a `branch` column (0 adsorption, 1 desorption)

    Raises
    ------
    ParsingError
        If the AIF document does not contain exactly one data block, or a
        data loop lacks the pressure or amount column needed by the parser.
    """
    # Get the contents from either a filepath or a string containing the AIF data.
    isfile = False
    try:
        if pathlib.Path(str_or_path).is_file():
            isfile = True
    except OSError:
        pass

    if isfile:
        aif = cif.read_file(str(str_or_path))
    else:
        try:
            aif = cif.read_string(str(str_or_path))
        except (RuntimeError, ValueError) as ex:
            raise ParsingError(
                "Could not parse AIF isotherm. The `path/string` is invalid or does not exist. "
            ) from ex

    # Check for a single block #TODO may need to change in the future
    if len(aif) != 1:
        raise ParsingError(
            f"The AIF file should have a single block; found {len(aif)}."
        )
    block = aif.sole_block()

    # Use the provided version if given, otherwise read the version from the file or set it to the latest.
    if not version:
        version = _unquote(block.find_value('_audit_aif_version'))
        if not version:
            # Files without a version tag predate version tagging: assume legacy.
            version = _AIF_VERSION_LEGACY
            logger.warning(
                "There is no AIF version specified in the file. "
                f"The parser will assume the legacy schema ({_AIF_VERSION_LEGACY})."
            )
    version = normalize_version(version)
    if version not in _SCHEMA_REGISTRY:
        logger.warning(
            f"The file aif version is {version} while the parser knows "
            f"{sorted(_SCHEMA_REGISTRY)}. "
            f"The parser will still attempt to read it using the latest schema ({_AIF_VERSION_LATEST})."
        )
        version = _AIF_VERSION_LATEST

    # check for missing required tags
    schema = _SCHEMA_REGISTRY[version]
    missing = [
        tag for tag in schema['required'] if block.find_value(tag) is None
    ]
    if missing:
        logger.warning(
            f"File declares AIF version {version} ({schema['name']}) but is missing "
            f"required tag(s): {', '.join(missing)}. Parsing will continue on a "
            "best-effort basis."
        )

    meta = _read_metadata(block, schema)

    # Handle the STAR loops
    data_branches = {}
    other_loops = {}
    for item in block:
        if item.loop is None:
            continue
        loop = item.loop
        first_tag = loop.tags[0].lower()

        if first_tag.startswith(
            '_adsorp_'
        ) and not first_tag.startswith('_adsorp_transient_'):
            data_branches[0] = _read_data_loop(
                block, loop, '_adsorp_', 0, schema
            )
        elif first_tag.startswith(
            '_desorp_'
        ) and not first_tag.startswith('_desorp_transient_'):
            data_branches[1] = _read_data_loop(
                block, loop, '_desorp_', 1, schema
            )
        else:
            # kept as raw rows, to be interpreted later
            name, rows = _read_other_loop(block, loop)
            other_loops[name] = rows

    data = _merge_branches(data_branches)
    if data is None:
        raise ParsingError(
            "The AIF file contains no adsorption or desorption data loop."
        )

    # Relative pressure is recorded in the pressure column with a pressure mode.
    # This section is to address non-compliant AIF files.
    units_pressure = meta.get('units_pressure')
    if units_pressure and str(units_pressure
                              ).casefold() in ('relative', 'p/p0'):
        meta['pressure_mode'] = 'relative'
    elif units_pressure and str(units_pressure).casefold() == 'relative%':
        meta['pressure_mode'] = 'relative%'

    meta.update(other_loops)
    return meta, data
