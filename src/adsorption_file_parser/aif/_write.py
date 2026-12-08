"""AIF 1.0.0 writer."""
from __future__ import annotations

import datetime
import json
import math
import os
import re
from collections.abc import Mapping

from gemmi import cif  # pylint: disable=no-name-in-module

import adsorption_file_parser
from adsorption_file_parser import ParsingError
from adsorption_file_parser import logger
from adsorption_file_parser.aif._schema import _SCHEMA_REGISTRY
from adsorption_file_parser.aif._schema import _UNCERTAINTY_SUFFIXES
from adsorption_file_parser.aif._schema import _VALID_METHODS
from adsorption_file_parser.aif._schema import AIF_VERSION
from adsorption_file_parser.utils.common_utils import parse_finite_number
from adsorption_file_parser.utils.unit_parsing import temperature_scale
from adsorption_file_parser.utils.unit_parsing import time_scale

afp_version = adsorption_file_parser.__version__

# The writer targets the v1.0 schema; its derived write table maps parser
# metadata keys onto AIF 1.0.0 tags.
_METADATA_WRITE = _SCHEMA_REGISTRY['v1.0']['metadata_write']

# Loop columns carrying text values (e.g. timestamps) instead of numbers.
_LOOP_TEXT_COLUMNS = _SCHEMA_REGISTRY['v1.0']['loop_text']

# Data columns the writer handles explicitly; all others pass through as
# extra loop columns.
_KNOWN_DATA_COLUMNS = frozenset({
    'pressure',
    'pressure_relative',
    'pressure_saturation',
    'amount',
    'loading',
    'branch',
    'time_elapsed',
    'date_step',
})

# Numeric fields must be written as unquoted CIF numbers: every scalar tag
# the schema declares as float. Data-loop columns are numeric by construction
# and are written directly by `_write_data_loop`.
_NUMERIC_AIF_TAGS = {
    tag
    for tag, value_type in _SCHEMA_REGISTRY['v1.0']
    ['metadata_write_types'].items()
    if value_type is float
}

# An uncertainty tag (`_exptl_temperature_su`) is numeric whenever the tag it
# qualifies is numeric.
_NUMERIC_UNCERTAINTY_TAGS = {
    f'{tag}{suffix}' for tag in _NUMERIC_AIF_TAGS
    for suffix in _UNCERTAINTY_SUFFIXES
}

# Scalar tag groups in display order; tags are grouped by their second underscore segment.
_TAG_GROUP_ORDER = (
    'audit',
    'exptl',
    'adsnt',
    'adsorptive',
    'units',
    'citation',
    'digitization',
    'analysis',
    'instrument',
    'simltn',
)

# Normalize legacy parser representations before writing typed AIF values.
_MASS_WITH_UNIT = re.compile(
    r'^\s*([-+]?(?:\d+(?:[.,]\d*)?|[.,]\d+)(?:[eE][-+]?\d+)?)\s*'
    r'\(\s*([^()]+?)\s*\)\s*$'
)
_VALUE_WITH_UNIT = re.compile(
    r'^\s*([-+]?(?:\d+(?:[.,]\d*)?|[.,]\d+)(?:[eE][-+]?\d+)?)\s+'
    r'([^\s]+)(?:\s+(.*?))?\s*$'
)

# Valid adsorptive_component fields
_ADSORPTIVE_COMPONENT_FIELDS = (
    'name', 'info', 'inchi', 'inchikey', 'cas', 'smiles', 'formula'
)


def _numeric_value(value, tag):
    """Return a finite numeric value or raise an error naming its AIF tag."""
    return parse_finite_number(value, f"value for '{tag}'")


def _set_pair(block, tag, value):
    """Write a scalar using its dictionary-declared CIF value type."""
    if value is None or value == '':
        return
    tag = _safe_aif_tag(tag)
    if tag in _NUMERIC_AIF_TAGS or tag in _NUMERIC_UNCERTAINTY_TAGS:
        value = repr(_numeric_value(value, tag))
    else:
        value = _quote_text(value)
    block.set_pair(tag, value)


def _safe_aif_tag(tag):
    """Encode invalid tag characters as ASCII while keeping the original key reversible."""
    if re.fullmatch(r'_[A-Za-z0-9][A-Za-z0-9_]*', tag):
        return tag
    encoded = ''.join(
        char if char.isascii() and
        (char.isalnum() or char == '_') else f'_u{ord(char):04X}_'
        for char in tag
    )
    logger.warning(
        "Encoded non-standard CIF data name %r as %r.", tag, encoded
    )
    return encoded


def _quote_text(value):
    """Quote every string value so punctuation cannot create invalid CIF tokens."""
    value = str(value)
    if '\n' in value or '\r' in value or ("'" in value and '"' in value):
        return cif.quote(value)
    delimiter = "'" if "'" not in value else '"'
    return f'{delimiter}{value}{delimiter}'


def _as_values(data, key):
    """Return a data column as a list, raising an error for scalar columns."""
    values = data.get(key)
    if values is None:
        return None
    if isinstance(values, (str, bytes)):
        raise ParsingError(
            f"Isotherm column '{key}' must contain a sequence of values."
        )
    try:
        return list(values)
    except TypeError as err:
        raise ParsingError(
            f"Isotherm column '{key}' must contain a sequence of values."
        ) from err


def _is_missing_numeric(value):
    """Return whether a numeric isotherm value represents missing data."""
    if value is None or isinstance(value, str) and not value.strip():
        return True
    try:
        return math.isnan(float(value))
    except (TypeError, ValueError):
        return False


def _split_branches(meta, data):
    """Return prepared metadata and adsorption/desorption column dicts."""
    meta = dict(meta)
    if isinstance(data, Mapping) and not data:
        return meta, None
    prepared_meta = dict(meta)
    columns = _extract_columns(prepared_meta, data)
    _validate_column_lengths(columns)
    if columns['point_count'] == 0:
        relative_pressure = columns['relative_pressure']
        if relative_pressure is not None and len(relative_pressure) != 0:
            raise ParsingError(
                "Pressure and relative-pressure columns must have equal lengths."
            )
        return meta, None
    meta = prepared_meta
    columns = _filter_complete_points(columns)
    _derive_pressures(meta, columns)
    _resolve_pressure_units(meta, columns)
    return meta, _split_columns(columns)


def _extract_columns(meta, data):
    """Extract and align the isotherm columns from the caller's data."""

    # Use absolute pressure, deriving it from relative pressure when possible.
    pressure = _as_values(data, 'pressure')
    relative_pressure = _as_values(data, 'pressure_relative')
    saturation_pressure = _as_values(data, 'pressure_saturation')
    pressure_mode = meta.get('pressure_mode')
    if pressure_mode in (
        'relative', 'relative%'
    ) and pressure is not None and relative_pressure is None:
        relative_pressure = pressure
        pressure = None

    if pressure is None:
        if relative_pressure is None:
            raise ParsingError(
                "Isotherm data must contain 'pressure' or 'pressure_relative'."
            )
        point_count = len(relative_pressure)
    else:
        point_count = len(pressure)

    # Multicomponent isotherms carry per-component amounts instead of a total.
    sorbed_amount = _as_values(data, 'amount')
    if sorbed_amount is None:
        sorbed_amount = _as_values(data, 'loading')
    component_columns = {
        key: _as_values(data, key)
        for key in data
        if isinstance(key, str) and
        re.fullmatch(r'(?:amount|composition|fugacity)_component_\d+', key)
    }
    branch = _as_values(data, 'branch')

    # Cumulative time and per-step timestamps are transmitted as extra loop
    # columns when present.
    time_elapsed = _as_values(data, 'time_elapsed')
    date_step = _as_values(data, 'date_step')

    # Any remaining aligned column is passed through as an extra loop column.
    # `relative_pressure` is consumed above (to derive absolute pressure) and
    # is not itself an AIF loop column.
    extra_columns = {
        key: _as_values(data, key)
        for key in data
        if isinstance(key, str) and key not in _KNOWN_DATA_COLUMNS
        and key != 'relative_pressure' and key not in component_columns
    }

    if sorbed_amount is None and not component_columns:
        raise ParsingError(
            "Isotherm data must contain an 'amount' column or per-component "
            "'amount_component_N' columns."
        )

    # units
    saturation_unit = meta.pop('pressure_saturation_unit', None)
    source_pressure_unit = meta.get('units_pressure')
    if (
        saturation_unit is not None and source_pressure_unit
        and source_pressure_unit != saturation_unit
    ):
        raise ParsingError(
            f"Pressure unit '{source_pressure_unit}' does not match the saturation "
            f"pressure unit '{saturation_unit}'."
        )
    if saturation_pressure is None:
        # A single source saturation pressure applies to every loop point.
        scalar_saturation = meta.pop('adsorptive_pressure_saturation', None)
        if scalar_saturation is not None:
            saturation_pressure = [scalar_saturation] * point_count
            # The scalar saturation pressure carries no unit of its own, so it
            # inherits the source pressure unit; that unit then applies to the
            # absolute pressures derived from it.
            if saturation_unit is None:
                saturation_unit = source_pressure_unit

    return {
        'pressure': pressure,
        'relative_pressure': relative_pressure,
        'saturation_pressure': saturation_pressure,
        'saturation_unit': saturation_unit,
        'pressure_mode': pressure_mode,
        # The sorbed amount is always carried as `amount`, the AIF loop column
        # name, whatever the source dictionary called it.
        'amount': sorbed_amount,
        'component_columns': component_columns,
        'branch': branch,
        'time_elapsed': time_elapsed,
        'date_step': date_step,
        'extra_columns': extra_columns,
        'point_count': point_count,
    }


def _validate_column_lengths(columns):
    """Check that all extracted columns have aligned lengths."""
    point_count = columns['point_count']
    sorbed_amount = columns['amount']
    if sorbed_amount is not None and len(sorbed_amount) != point_count:
        raise ParsingError(
            "Pressure and loading columns must have equal lengths."
        )
    for key, values in columns['component_columns'].items():
        if len(values) != point_count:
            raise ParsingError(
                f"Pressure and '{key}' columns must have equal lengths."
            )
    branch = columns['branch']
    if branch is not None and len(branch) != point_count:
        raise ParsingError(
            "Branch and isotherm columns must have equal lengths."
        )
    for key in ('time_elapsed', 'date_step'):
        values = columns[key]
        if values is not None and len(values) != point_count:
            raise ParsingError(
                f"Pressure and '{key}' columns must have equal lengths."
            )
    for key, values in columns['extra_columns'].items():
        if len(values) != point_count:
            raise ParsingError(
                f"Pressure and '{key}' columns must have equal lengths."
            )
    saturation_pressure = columns['saturation_pressure']
    if saturation_pressure is not None:
        if columns['pressure'] is None and len(
            columns['relative_pressure']
        ) != len(saturation_pressure):
            raise ParsingError(
                "Relative and saturation pressure columns must have equal lengths."
            )
        if columns['pressure'] is not None and len(
            saturation_pressure
        ) == 1 and point_count > 1:
            columns['saturation_pressure'] = saturation_pressure * point_count
        elif len(saturation_pressure) != point_count:
            raise ParsingError(
                "Pressure and saturation-pressure columns must have equal lengths."
            )


def _filter_complete_points(columns):
    """Remove isotherm points whose primary measurement is missing.

    A missing value in an auxiliary column (excess/absolute amount, enthalpy,
    a per-component column, ...) is not a reason to discard the point: the
    AIF writer emits it as a null loop value. Only a missing pressure or a
    missing sorbed amount makes a point unusable.
    """
    point_count = columns['point_count']
    pressure = columns['pressure']
    relative_pressure = columns['relative_pressure']
    saturation_pressure = columns['saturation_pressure']
    sorbed_amount = columns['amount']
    component_columns = columns['component_columns']
    branch = columns['branch']

    relative_used_for_saturation = (
        pressure is not None and saturation_pressure is None
        and relative_pressure is not None
        and len(relative_pressure) == point_count
    )
    # The pressure column, or the relative pressure when no absolute pressure
    # is available, is always required.
    primary = [pressure] if pressure is not None else [relative_pressure]
    # The total sorbed amount is required unless per-component amounts carry it.
    if sorbed_amount is not None:
        primary.append(sorbed_amount)
    primary.extend(component_columns.values())
    if relative_used_for_saturation:
        primary.append(relative_pressure)

    complete_points = [
        index for index in range(point_count)
        if not any(_is_missing_numeric(values[index]) for values in primary)
    ]
    omitted_points = point_count - len(complete_points)
    if omitted_points:
        logger.warning(
            "Omitting %d isotherm point(s) with missing numeric values.",
            omitted_points
        )
        if pressure is not None:
            pressure = [pressure[index] for index in complete_points]
        if relative_pressure is not None:
            relative_pressure = [
                relative_pressure[index] for index in complete_points
            ]
        if saturation_pressure is not None:
            saturation_pressure = [
                saturation_pressure[index] for index in complete_points
            ]
        if sorbed_amount is not None:
            sorbed_amount = [sorbed_amount[index] for index in complete_points]
        component_columns = {
            key: [values[index]
                  for index in complete_points]
            for key, values in component_columns.items()
        }
        if branch is not None:
            branch = [branch[index] for index in complete_points]
        for key in ('time_elapsed', 'date_step'):
            if columns[key] is not None:
                columns[key] = [columns[key][index] for index in complete_points]
        columns['extra_columns'] = {
            key: [values[index] for index in complete_points]
            for key, values in columns['extra_columns'].items()
        }

    if sorbed_amount is None and not component_columns:
        raise ParsingError(
            "No complete isotherm points remain after omitting missing values."
        )
    columns.update(
        pressure=pressure,
        relative_pressure=relative_pressure,
        saturation_pressure=saturation_pressure,
        amount=sorbed_amount,
        component_columns=component_columns,
        branch=branch,
        relative_used_for_saturation=relative_used_for_saturation,
    )
    return columns


def _resolve_pressure_units(meta, columns):
    """Preserve the source's preferred unit strings and discard parser-only fields."""
    pressure_mode = columns['pressure_mode']
    saturation_unit = columns['saturation_unit']

    original_pressure = meta.pop('original_pressure_string', None)
    original_loading = meta.pop('original_loading_string', None)

    if original_loading:
        meta['units_sorbed_amount'] = original_loading
    if pressure_mode in ('relative', 'relative%'):
        if columns['saturation_pressure'] is not None:
            meta['units_pressure'
                 ] = saturation_unit or meta.get('units_pressure')
        else:
            meta['units_pressure'] = original_pressure
    elif original_pressure:
        meta['units_pressure'] = original_pressure
    if not meta.get('units_pressure'):
        raise ParsingError(
            "Cannot write AIF: the isotherm pressure unit is unknown. "
            "Supply 'units_pressure' in the metadata or an "
            "'original_pressure_string' from the source file."
        )

    if not meta.get('units_sorbed_amount'
                    ) and meta.get('sorbed_amount_basis') == 'percent':
        meta['units_sorbed_amount'] = 'wt%'

    meta.pop('pressure_mode', None)
    meta.pop('sorbed_amount_basis', None)
    meta.pop('adsnt_basis', None)


def _derive_pressures(meta, columns):
    """Derive absolute or saturation pressure from the supplied columns."""
    relative_pressure = columns['relative_pressure']
    saturation_pressure = columns['saturation_pressure']

    # Use absolute pressure, deriving it from relative pressure when possible.
    if columns['pressure'] is None:
        if saturation_pressure is None:
            raise ParsingError(
                "Relative pressure data requires saturation pressure to write AIF absolute pressure."
            )
        columns['pressure'] = [
            _numeric_value(relative, 'pressure_relative') *
            _numeric_value(saturation, 'pressure_saturation') for relative,
            saturation in zip(relative_pressure, saturation_pressure)
        ]
        meta['units_pressure'] = (
            columns['saturation_unit'] or meta.get('units_pressure')
        )

    # Derive saturation pressure when both absolute and relative pressure are supplied.
    if columns['relative_used_for_saturation']:
        saturation_pressure = []
        for absolute, relative in zip(columns['pressure'], relative_pressure):
            relative_value = _numeric_value(relative, 'pressure_relative')
            if relative_value == 0:
                saturation_pressure = None
                break
            saturation_pressure.append(
                _numeric_value(absolute, 'pressure') / relative_value
            )
        columns['saturation_pressure'] = saturation_pressure


def _branch_labels(columns):
    """Return the branch index of every aligned isotherm point.

    An explicit `branch` column is used as-is. Without one, the branch is
    inferred from the pressure profile: the highest-pressure point ends the
    adsorption branch, and only a strictly descending tail after it counts as
    desorption. An isotherm that never descends is adsorption-only, so no
    desorption branch is invented.
    """
    branch = columns['branch']
    if branch is not None:
        return list(branch)

    pressure = columns['pressure']
    if not pressure:
        return []

    peak = max(
        range(len(pressure)),
        key=lambda index: _numeric_value(pressure[index], 'pressure')
    )
    labels = [0] * (peak + 1)
    for index in range(peak + 1, len(pressure)):
        previous = _numeric_value(pressure[index - 1], 'pressure')
        current = _numeric_value(pressure[index], 'pressure')
        if current < previous:
            labels.append(1)
        else:
            # Pressure rose again: a new adsorption branch starts here.
            labels.append(0)
    return labels


def _split_columns(columns):
    """Split the aligned columns into adsorption and desorption branches.

    Every point is kept: an `ads/des/ads` sequence is grouped into two runs
    rather than truncated at the first desorption point. AIF has a single
    adsorption and a single desorption loop, so a branch that appears in more
    than one run is rejected instead of being silently reordered.
    """
    labels = _branch_labels(columns)
    # Only an explicit `branch` column is authoritative. Inferred labels come
    # from noisy pressure profiles, where a plateau can produce several runs
    # that all belong to the same physical branch.
    if columns['branch'] is not None:
        runs = []
        for label in labels:
            if not runs or runs[-1] != label:
                runs.append(label)
        for label in (0, 1):
            if runs.count(label) > 1:
                raise ParsingError(
                    f"The isotherm has {runs.count(label)} separate branch {label} "
                    "runs; AIF stores one adsorption and one desorption loop, so "
                    "the branches cannot be written in their original order."
                )

    # Flatten the nested per-point groups so every aligned column is split the
    # same way; `component_columns` and `extra_columns` are mappings of
    # per-point lists, the rest are plain scalars or per-point lists.
    flat = {
        key: values
        for key, values in columns.items()
        if key not in ('component_columns', 'extra_columns')
    }
    for key, values in columns['component_columns'].items():
        flat[key] = values
    for key, values in columns['extra_columns'].items():
        flat[key] = values
    # The internal names of the relative and saturation pressure columns are
    # not AIF loop columns; the latter is written as `p0`. `branch` selects the
    # loop a point belongs to and is not itself written.
    if 'saturation_pressure' in flat:
        flat['pressure_saturation'] = flat.pop('saturation_pressure')
    flat.pop('relative_pressure', None)
    flat.pop('branch', None)

    branches = []
    for label in (0, 1):
        selected = {}
        for key, values in flat.items():
            # Only aligned per-point columns are split; scalars such as
            # `point_count` or `pressure_mode` are not per-point data.
            if isinstance(values, list) and len(values) == len(labels):
                selected[key] = [
                    values[position]
                    for position, branch in enumerate(labels)
                    if branch == label
                ]
        branches.append(selected)
    return branches[0], branches[1]


def _write_data_loop(block, prefix, data):
    """Write one adsorption or desorption branch as a typed STAR loop."""
    if not data['pressure']:
        return

    # Column order follows the schema's `loop_write` table: index, pressure,
    # fugacity, p0, amount, then the remaining columns in table order.
    write_columns = _SCHEMA_REGISTRY['v1.0']['loop_write']
    ordered = [key for key in write_columns if key in data]
    ordered.extend(key for key in data if key not in write_columns)
    if 'index' not in data:
        ordered.insert(0, 'index')
        data = {'index': list(range(1, len(data['pressure']) + 1)), **data}

    loop = block.init_loop(
        f'_{prefix}_', [write_columns.get(key, key) for key in ordered]
    )
    loop.set_all_values([[
        _loop_value(value, key, prefix, write_columns)
        for value in data[key]
    ] for key in ordered])


def _loop_value(value, key, prefix, write_columns):
    """Render one loop cell, writing a null token for a missing value.

    A missing auxiliary value (e.g. an excess amount reported only on the
    adsorption branch) is written as the CIF null token so the point is kept.
    The index column is a point counter, so it is written as an integer.
    """
    if _is_missing_numeric(value):
        return '.'
    if key in _LOOP_TEXT_COLUMNS or _is_text_column([value]):
        return _quote_text(value)
    if key == 'index':
        return str(int(_numeric_value(value, f'_{prefix}_index')))
    return repr(_numeric_value(value, f'_{prefix}_{write_columns.get(key, key)}'))


def _is_text_column(values):
    """Return whether an extra loop column holds non-numeric (text) values."""
    return any(
        value is not None and not isinstance(value, (int, float))
        and not _is_missing_numeric(value)
        for value in values
    )


def _normalize_adsorptive_components(components):
    """Validate component mappings and normalize their fields.

    """
    if isinstance(components, (str, bytes, Mapping)):
        raise ParsingError(
            "'adsorptive_components' must be a sequence of mappings."
        )
    try:
        components = list(components)
    except TypeError as err:
        raise ParsingError(
            "'adsorptive_components' must be a sequence of mappings."
        ) from err
    if not components:
        raise ParsingError("'adsorptive_components' cannot be empty.")

    normalized = []
    extra_fields = []
    prefix = '_adsorptive_component_'
    for index, component in enumerate(components, start=1):
        if not isinstance(component, Mapping):
            raise ParsingError(
                f"Adsorptive component {index} must be a mapping."
            )
        extras = {}
        for key, value in component.items():
            field = key[len(prefix):] if key.startswith(prefix) else key
            if field in _ADSORPTIVE_COMPONENT_FIELDS or field == 'index':
                continue
            if field in extras and extras[field] != value:
                raise ParsingError(
                    f"Conflicting values for adsorptive component field '{field}'."
                )
            extras[field] = _stringify_component_value(value)
            if field not in extra_fields:
                extra_fields.append(field)
        values = dict(extras)
        for field in _ADSORPTIVE_COMPONENT_FIELDS:
            tag = f'{prefix}{field}'
            conflicting = (
                field in component and tag in component
                and component[field] != component[tag]
            )
            if conflicting:
                raise ParsingError(
                    f"Conflicting values for adsorptive component field '{field}'."
                )
            value = component.get(field, component.get(tag))
            if value is not None:
                if not isinstance(value, str):
                    raise ParsingError(
                        f"Adsorptive component field '{field}' must be a string."
                    )
                value = value.strip()
            values[field] = value or None
        if not values['name']:
            raise ParsingError(
                f"Adsorptive component {index} requires a name."
            )
        normalized.append(values)
    # `extra_fields` carries the ordered union of extra field names so
    # callers can build stable loop/scalar output columns.
    return normalized, extra_fields


def _stringify_component_value(value):
    """Render an extra component field as text the AIF reader round-trips."""
    if value is None:
        return None
    if isinstance(value, str):
        return value.strip()
    # Non-strings (numbers, lists, dicts) are serialized as JSON; the reader's
    # `_from_text` decodes them back into Python values on the next read.
    return json.dumps(value)


def _write_adsorptive_components(block, components, extra_fields):
    """Write a multicomponent adsorptive as an indexed STAR loop."""
    fields = ['index', 'name']
    fields.extend(
        field for field in _ADSORPTIVE_COMPONENT_FIELDS[1:]
        if any(component.get(field) is not None for component in components)
    )
    fields.extend(extra_fields)
    loop = block.init_loop('_adsorptive_component_', fields)
    columns = [[str(index) for index in range(1, len(components) + 1)]]
    for field in fields[1:]:
        columns.append([
            cif.quote(component.get(field))
            if component.get(field) is not None else '.'
            for component in components
        ])
    loop.set_all_values(columns)


def _normalize_temperature_time(meta):
    """Align embedded units with the shared AIF temperature and time units."""
    for key, unit_key, note_key in (
        ('exptl_temperature', 'units_temperature', 'temperature_note'),
        (
            'adsnt_degas_temperature', 'units_temperature',
            'outgas_temperature_note'
        ),
        ('adsnt_degas_time', 'units_time', 'outgas_time_note'),
    ):
        value = meta.get(key)
        if value is None:
            continue
        embedded = _VALUE_WITH_UNIT.fullmatch(value) if isinstance(
            value, str
        ) else None
        target_unit = meta.get(unit_key)
        source_unit = target_unit
        if embedded:
            value = embedded.group(1).replace(',', '.')
            source_unit = embedded.group(2)
            if not target_unit:
                target_unit = source_unit
                meta[unit_key] = target_unit
            if embedded.group(3):
                meta[note_key] = embedded.group(3)
        if not target_unit:
            raise ParsingError(f"'{key}' requires '{unit_key}'.")
        number = _numeric_value(value, f'_{key}')
        if unit_key == 'units_temperature':
            source_scale, source_offset = temperature_scale(source_unit)
            target_scale, target_offset = temperature_scale(target_unit)
            if (source_scale, source_offset) != (target_scale, target_offset):
                number = (
                    number * source_scale + source_offset - target_offset
                ) / target_scale
        else:
            number *= time_scale(source_unit) / time_scale(target_unit)
        meta[key] = _numeric_value(number, f'_{key}')


def _normalize_metadata(meta, has_data):
    """Normalize parser metadata into AIF 1.0.0 data names without writing."""
    meta = dict(meta)
    filetype = meta.pop('filetype', None)
    # ensure these are dropped and not written to the AIF.
    meta.pop('_audit_aif_version', None)
    _stamp_audit(meta, filetype)
    mixture = _normalize_adsorptive(meta)
    _normalize_method(meta)
    _normalize_sample_identity(meta)
    _normalize_temperature_time(meta)
    _warn_on_naive_dates(meta)
    _check_requirements(meta, mixture, has_data)
    return meta, mixture


# Metadata keys the dictionary declares as date-time values.
_DATE_METADATA_KEYS = (
    'audit_creation_date',
    'digitization_date',
    'exptl_date',
    'simltn_date',
)

# A timezone-aware ISO 8601 stamp, e.g. `2024-01-02T03:04:05+00:00`.
_RE_AWARE_DATETIME = re.compile(r'^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2})?([+-]\d{2}:?\d{2}|Z)$')


def _warn_on_naive_dates(meta):
    """Warn when a date metadata value carries no timezone offset.

    The dictionary asks for a date-time with an offset, but a source file may
    only record local wall-clock time. The value is written unchanged rather
    than being given an invented offset.
    """
    for key in _DATE_METADATA_KEYS:
        value = meta.get(key)
        if not isinstance(value, str) or not value.strip():
            continue
        if not _RE_AWARE_DATETIME.match(value.strip()):
            logger.warning(
                "Metadata '%s' has no timezone offset (%r); writing it "
                "unchanged. Add an offset to make it a valid AIF date-time.",
                key, value
            )


def _stamp_audit(meta, filetype):
    """Stamp audit fields describing how this AIF was created.

    Caller-supplied audit values are preserved; only missing fields are
    filled in. The creation date is stamped for every filetype, while the
    method/software describe the parser conversion itself.
    """
    if not meta.get('audit_creation_date'):
        stamp = os.environ.get('AFP_AUDIT_CREATION_DATE')
        if not stamp:
            stamp = datetime.datetime.now(
                datetime.timezone.utc
            ).strftime('%Y-%m-%dT%H:%M:%S%z')[:22] + ':00'
        meta['audit_creation_date'] = stamp
    if filetype in ('aif', 'nist', 'generic'):
        return
    meta.setdefault('audit_creation_method', 'parsed from source file')
    version = os.environ.get('AFP_AUDIT_SOFTWARE_VERSION', afp_version)
    meta.setdefault(
        'audit_creation_software',
        f'adsorption-file-parser {version}'
    )


def _normalize_adsorptive(meta):
    """Normalize the adsorptive metadata; return mixture components or None."""
    components = meta.pop('adsorptive_components', None)
    if components is None:
        # The reader stores the component loop under `adsorptive_component`;
        # accept it so a parsed AIF can be written back unchanged.
        read_rows = meta.pop('adsorptive_component', None)
        if read_rows is not None:
            components = [{
                key: value
                for key, value in row.items()
                if key != 'index'
            }
                          for row in read_rows]
    if components is None:
        return None

    components, extra_fields = _normalize_adsorptive_components(components)
    if len(components) == 1:
        # Keep one-component inputs on the existing scalar adsorptive representation.
        component = components[0]
        if meta.get('adsorptive_name'
                    ) and meta['adsorptive_name'] != component['name']:
            raise ParsingError(
                "A single adsorptive component conflicts with the supplied adsorbate."
            )
        meta.setdefault('adsorptive_name', component['name'])
        for field in _ADSORPTIVE_COMPONENT_FIELDS[1:]:
            tag = f'_adsorptive_{field}'
            value = component[field]
            if value is not None:
                if tag in meta and meta[tag] != value:
                    raise ParsingError(
                        f"Single-component field '{tag}' conflicts with supplied metadata."
                    )
                meta[tag] = value
        # Store extra fields as scalar `_adsorptive_<field>` tags
        for field in extra_fields:
            value = component.get(field)
            if value is not None:
                tag = _safe_aif_tag(f'_adsorptive_{field}')
                existing = meta.get(tag)
                if existing is not None and existing != value:
                    raise ParsingError(
                        f"Single-component field '{tag}' conflicts with supplied metadata."
                    )
                meta[tag] = value
        return None

    if meta.get('adsorptive_name'):
        raise ParsingError(
            "Specify either 'adsorptive_name' or 'adsorptive_components', not both."
        )
    return components, extra_fields


def _normalize_method(meta):
    """Use an explicit method when supplied; otherwise write 'unspecified'."""
    method = meta.pop('exptl_method', None)
    if not method:
        method = 'unspecified'
    if method not in _VALID_METHODS:
        raise ParsingError(f"Unsupported AIF experimental method: {method!r}.")
    meta['exptl_method'] = method


def _normalize_sample_identity(meta):
    """Keep sample identity distinct from material identity when both are available."""
    material = meta.pop('material', None)
    meta['adsnt_sample_name'] = (
        meta.pop('adsnt_sample_name', None) or material
    )
    meta['adsnt_material_name'] = (
        meta.pop('adsnt_material_name', None) or material or 'unknown'
    )
    # Normalize legacy unit-bearing values while retaining their units and notes.
    material_mass = meta.get('adsnt_sample_mass')
    if isinstance(material_mass, str):
        mass_with_unit = _MASS_WITH_UNIT.fullmatch(material_mass)
        if mass_with_unit:
            meta['adsnt_sample_mass'] = mass_with_unit.group(1).replace(
                ',', '.'
            )
            meta.setdefault('units_mass', mass_with_unit.group(2))


def _check_requirements(meta, has_mixture, has_data):
    """Check dictionary requirements and unit dependencies before serializing."""
    if not has_mixture and not meta.get('adsorptive_name'):
        raise ParsingError("AIF 1.0.0 requires an adsorptive name.")
    if meta.get('exptl_temperature') is None:
        raise ParsingError("AIF 1.0.0 requires an experimental temperature.")

    if meta.get('adsnt_sample_mass'
                ) is not None and not meta.get('units_mass'):
        raise ParsingError("A material mass requires a material mass unit.")
    if meta.get('adsnt_degas_time') is not None and not meta.get('units_time'):
        raise ParsingError("A degassing time requires a time unit.")
    if meta.get('exptl_temperature'
                ) is not None and not meta.get('units_temperature'):
        raise ParsingError(
            "An experimental temperature requires a temperature unit."
        )
    if has_data and meta.get('units_sorbed_amount') is None:
        raise ParsingError(
            "An isotherm loading requires a sorbed-amount unit."
        )


def _write_scalar_metadata(block, meta, mixture):
    """Write recognized parser metadata under canonical AIF tags, in group order."""
    # Build the tag -> value map in today's precedence order so that later
    # keys override earlier ones (gemmi keeps the last value for a tag).
    pairs = {}
    for key in ('adsnt_material_name', 'adsnt_sample_name'):
        value = meta.pop(key, None)
        if value is not None:
            pairs[_METADATA_WRITE[key]] = value

    for key, tag in _METADATA_WRITE.items():
        if key in ('adsnt_material_name', 'adsnt_sample_name'):
            continue
        value = meta.pop(key, None)
        if value is not None:
            pairs[tag] = value
        # A scalar uncertainty travels with the value it qualifies.
        uncertainty = meta.pop(key + '_su', None)
        if uncertainty is not None:
            pairs[f'{tag}_su'] = uncertainty

    # Preserve other pre-mapped AIF tags and namespace remaining parser metadata.
    # Non-string values are JSON-encoded so the reader's `_from_text` restores
    # them on the next read.
    for key in list(meta):
        if key.startswith('_'):
            pairs[_safe_aif_tag(key)] = _stringify_component_value(meta.pop(key))

    # Write remaining parser metadata as `_key` tags, keeping the key reversible.
    for key, value in meta.items():
        pairs[_safe_aif_tag('_' + key)] = _stringify_component_value(value)

    # Emit pairs in display order: known tag groups first, then the rest.
    # The mixture component loop belongs to the adsorptive group, so it is
    # written once the iteration crosses past that group.
    adsorptive_rank = _TAG_GROUP_ORDER.index('adsorptive')
    loop_written = mixture is None
    for tag in sorted(pairs, key=lambda tag: (_group_rank(tag), tag)):
        if not loop_written and _group_rank(tag) > adsorptive_rank:
            _write_adsorptive_components(block, *mixture)
            loop_written = True
        _set_pair(block, tag, pairs[tag])
    if not loop_written:
        _write_adsorptive_components(block, *mixture)


def _tag_group(tag):
    """Return the display group of a scalar AIF tag."""
    parts = tag.split('_')
    return parts[1] if len(parts) > 1 else ''


def _group_rank(tag):
    """Return the sort rank of a scalar tag: known groups in order, then the rest."""
    group = _tag_group(tag)
    try:
        return _TAG_GROUP_ORDER.index(group)
    except ValueError:
        return len(_TAG_GROUP_ORDER)


def _format_aif_text(document, block):
    """Serialize the AIF document with grouped, aligned scalar metadata."""
    # Insert a blank line whenever the tag group changes between scalar lines.
    lines = document.as_string(cif.Style.Aligned).splitlines(keepends=True)
    output = []
    previous_group = None
    for line in lines:
        stripped = line.strip()
        if stripped.startswith('_'):
            group = _tag_group(stripped.split()[0])
            if previous_group is not None and group != previous_group:
                output.append('\n')
            previous_group = group
        else:
            previous_group = None
        output.append(line)
    return ''.join(output)


def make_aif(filename, meta, data, data_id=None):
    """Compose an AIF file; use data_id as the CIF block name when provided."""
    meta, branches = _split_branches(meta, data)
    meta, mixture = _normalize_metadata(meta, branches is not None)

    # Initialize the AIF data block, then write metadata and branch loops.
    aif = cif.Document()
    if data_id is not None:
        aif.add_new_block(data_id)
    else:
        aif.add_new_block('afp_aif')
    block = aif.sole_block()
    _set_pair(block, '_audit_aif_version', AIF_VERSION)
    _write_scalar_metadata(block, meta, mixture)
    if branches is not None:
        data_ads, data_des = branches
        _write_data_loop(block, 'adsorp', data_ads)
        _write_data_loop(block, 'desorp', data_des)

    outputfilename = os.path.splitext(os.fspath(filename))[0] + '.aif'
    with open(
        outputfilename, 'w', encoding='utf8', newline='\n'
    ) as written_file:
        written_file.write(_format_aif_text(aif, block))
