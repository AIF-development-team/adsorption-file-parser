"""AIF 1.0.0 writer."""

import math
import os
import re
from collections.abc import Mapping

from gemmi import cif

from adsorption_file_parser import ParsingError
from adsorption_file_parser import logger
from adsorption_file_parser.utils.common_utils import normalize_metadata

AIF_VERSION = '1.0.0'

# Mapping of parser metadata keys to AIF 1.0.0 tags
META_TO_AIF_MAPPING = {
    '_exptl_operator': 'exptl_operator',
    '_exptl_date': 'exptl_date',
    '_exptl_instrument': 'exptl_instrument',
    '_exptl_temperature': 'exptl_temperature',
    '_adsorptive_name': 'adsorptive_name',
    '_adsnt_material_name': 'adsnt_material_name',
    '_adsnt_sample_name': 'adsnt_sample_name',
    '_adsnt_sample_mass': 'adsnt_sample_mass',
    '_adsnt_degas_time': 'adsnt_degas_time',
    '_adsnt_degas_temperature': 'adsnt_degas_temperature',
    '_units_temperature': 'units_temperature',
    '_units_pressure': 'units_pressure',
    '_units_mass': 'units_mass',
    '_units_sorbed_amount': 'units_sorbed_amount',
    '_units_time': 'units_time',
    '_units_volume': 'units_volume',
    '_exptl_isotherm_type': 'isotherm_type',
    '_exptl_volume_sample_cell': 'exptl_volume_sample_cell',
    '_exptl_volume_void': 'exptl_volume_void',
    '_exptl_volume_void_initial': 'exptl_volume_void_initial',
    '_exptl_volume_void_average': 'exptl_volume_void_average',
    '_exptl_volume_void_slope': 'exptl_volume_void_slope',
    '_exptl_volume_void_intercept': 'exptl_volume_void_intercept',
    '_instrument_serialnumber': 'instrument_serialnumber',
    '_adsorptive_cross_sectional_area': 'adsorptive_cross_sectional_area',
    '_adsorptive_pressure_saturation': 'adsorptive_pressure_saturation',
    '_analysis_surface_area': 'analysis_surface_area',
}

# Numeric fields must be written as unquoted CIF numbers.
_NUMERIC_AIF_TAGS = {
    '_exptl_temperature',
    '_adsnt_sample_mass',
    '_adsnt_degas_time',
    '_adsnt_degas_temperature',
    '_exptl_volume_sample_cell',
    '_exptl_volume_void',
    '_exptl_volume_void_initial',
    '_exptl_volume_void_average',
    '_exptl_volume_void_slope',
    '_exptl_volume_void_intercept',
    '_adsorptive_pressure_saturation',
    '_adsorp_index',
    '_adsorp_pressure',
    '_adsorp_p0',
    '_adsorp_amount',
    '_desorp_index',
    '_desorp_pressure',
    '_desorp_p0',
    '_desorp_amount',
}

# Normalize legacy parser representations before writing typed AIF values.
_MASS_WITH_UNIT = re.compile(
    r'^\s*([-+]?(?:\d+(?:[.,]\d*)?|[.,]\d+)(?:[eE][-+]?\d+)?)\s*'
    r'\(\s*([^()]+?)\s*\)\s*$'
)
_VALUE_WITH_UNIT = re.compile(
    r'^\s*([-+]?(?:\d+(?:[.,]\d*)?|[.,]\d+)(?:[eE][-+]?\d+)?)\s+'
    r'([^\s]+)(?:\s+(.*?))?\s*$'
)

_ADSORPTIVE_COMPONENT_FIELDS = ('name', 'info', 'inchi', 'inchikey', 'cas', 'smiles', 'formula')

# Infer the experimental method when the source does not provide one.
_METHOD_BY_FILETYPE = {
    '3p': 'volumetric',
    'bel': 'volumetric',
    'generic': 'unspecified',
    'mic': 'volumetric',
    'qnt': 'volumetric',
    'smsdvs': 'gravimetric',
}
_METHOD_ALIASES = {
    'calorimetrie': 'other',
    'isotherm': 'unspecified',
}

# Values accepted by the AIF 1.0.0 experimental-method field.
_VALID_METHODS = {
    'volumetric',
    'gravimetric',
    'chromatographic',
    'simulation',
    'other',
    'unspecified',
}


def _numeric_value(value, tag):
    """Return a finite numeric value or raise an error naming its AIF tag."""
    try:
        number = float(value)
    except (TypeError, ValueError) as err:
        raise ParsingError(f"Value for '{tag}' must be numeric, got {value!r}.") from err
    if not math.isfinite(number):
        raise ParsingError(f"Value for '{tag}' must be finite, got {value!r}.")
    return number


def _set_pair(block, tag, value):
    """Write a scalar using its dictionary-declared CIF value type."""
    if value is None or value == '':
        return
    tag = _safe_aif_tag(tag)
    if tag in _NUMERIC_AIF_TAGS:
        value = repr(_numeric_value(value, tag))
    else:
        value = _quote_text(value)
    block.set_pair(tag, value)


def _safe_aif_tag(tag):
    """Encode invalid tag characters as ASCII while keeping the original key reversible."""
    if re.fullmatch(r'_[A-Za-z0-9][A-Za-z0-9_]*', tag):
        return tag
    encoded = ''.join(
        char if char.isascii() and (char.isalnum() or char == '_')
        else f'_u{ord(char):04X}_'
        for char in tag
    )
    logger.warning("Encoded non-standard CIF data name %r as %r.", tag, encoded)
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
        raise ParsingError(f"Isotherm column '{key}' must contain a sequence of values.")
    try:
        return list(values)
    except TypeError as err:
        raise ParsingError(f"Isotherm column '{key}' must contain a sequence of values.") from err


def _is_missing_numeric(value):
    """Return whether a numeric isotherm value represents missing data."""
    if value is None or isinstance(value, str) and not value.strip():
        return True
    try:
        return math.isnan(float(value))
    except (TypeError, ValueError):
        return False


def _split_branches(meta, data):
    """Prepare independent metadata and adsorption/desorption columns."""
    meta = dict(meta)

    # Use absolute pressure, deriving it from relative pressure when possible.
    pressure = _as_values(data, 'pressure')
    relative_pressure = _as_values(data, 'pressure_relative')
    saturation_pressure = _as_values(data, 'pressure_saturation')
    pressure_mode = meta.get('pressure_mode')
    if pressure_mode in ('relative', 'relative%') and pressure is not None and relative_pressure is None:
        relative_pressure = pressure
        pressure = None
    loading = _as_values(data, 'amount')
    if loading is None:
        loading = _as_values(data, 'loading')
    if loading is not None and 'amount' not in data and isinstance(data, dict):
        data = dict(data)
    branch = _as_values(data, 'branch')

    # Validate aligned columns before removing incomplete measurement rows.
    if loading is None:
        raise ParsingError("Isotherm data must contain an 'amount' column.")
    if pressure is None:
        if relative_pressure is None:
            raise ParsingError("Isotherm data must contain 'pressure' or 'pressure_relative'.")
        point_count = len(relative_pressure)
    else:
        point_count = len(pressure)
    if len(loading) != point_count:
        raise ParsingError("Pressure and loading columns must have equal lengths.")
    if branch is not None and len(branch) != point_count:
        raise ParsingError("Branch and isotherm columns must have equal lengths.")

    saturation_unit = meta.pop('pressure_saturation_unit', None)
    source_pressure_unit = meta.get('units_pressure')
    if (
        saturation_unit is not None
        and source_pressure_unit and source_pressure_unit != saturation_unit
    ):
        raise ParsingError(
            f"Pressure unit '{source_pressure_unit}' does not match the saturation "
            f"pressure unit '{saturation_unit}'."
        )
    if saturation_pressure is None:
        # A single source saturation pressure applies to every loop point.
        scalar_saturation = meta.pop('_adsorptive_pressure_saturation', None)
        if scalar_saturation is not None:
            saturation_pressure = [scalar_saturation] * point_count
    if saturation_pressure is not None:
        if pressure is None and len(relative_pressure) != len(saturation_pressure):
            raise ParsingError("Relative and saturation pressure columns must have equal lengths.")
        if pressure is not None and len(saturation_pressure) == 1 and point_count > 1:
            saturation_pressure = saturation_pressure * point_count
        elif len(saturation_pressure) != point_count:
            raise ParsingError("Pressure and saturation-pressure columns must have equal lengths.")

    relative_used_for_saturation = (
        pressure is not None and saturation_pressure is None and
        relative_pressure is not None and len(relative_pressure) == point_count
    )
    complete_points = [
        index for index in range(point_count)
        if not any(
            _is_missing_numeric(values[index])
            for values in (
                [pressure] if pressure is not None else [relative_pressure]
            ) + (
                [loading] +
                ([saturation_pressure] if saturation_pressure is not None else []) +
                ([relative_pressure] if relative_used_for_saturation else [])
            )
        )
    ]
    omitted_points = point_count - len(complete_points)
    if omitted_points:
        logger.warning(
            "Omitting %d isotherm point(s) with missing numeric values.", omitted_points
        )
        if pressure is not None:
            pressure = [pressure[index] for index in complete_points]
        if relative_pressure is not None:
            relative_pressure = [relative_pressure[index] for index in complete_points]
        if saturation_pressure is not None:
            saturation_pressure = [
                saturation_pressure[index] for index in complete_points
            ]
        loading = [loading[index] for index in complete_points]
        if branch is not None:
            branch = [branch[index] for index in complete_points]

    if not loading:
        raise ParsingError("No complete isotherm points remain after omitting missing values.")

    # Use absolute pressure, deriving it from relative pressure when possible.
    if pressure is None:
        if saturation_pressure is None:
            raise ParsingError(
                "Relative pressure data requires saturation pressure to write AIF absolute pressure."
            )
        pressure = [
            _numeric_value(relative, 'pressure_relative') *
            _numeric_value(saturation, 'pressure_saturation')
            for relative, saturation in zip(relative_pressure, saturation_pressure)
        ]
        meta['units_pressure'] = saturation_unit or meta.get('units_pressure')

    # Derive saturation pressure when both absolute and relative pressure are supplied.
    if relative_used_for_saturation:
        saturation_pressure = []
        for absolute, relative in zip(pressure, relative_pressure):
            relative_value = _numeric_value(relative, 'pressure_relative')
            if relative_value == 0:
                saturation_pressure = None
                break
            saturation_pressure.append(
                _numeric_value(absolute, 'pressure') / relative_value
            )

    # Find the adsorption/desorption boundary after aligned rows have been filtered.
    if branch is not None:
        turnp = branch.index(1) if 1 in branch else len(branch)
    else:
        turnp = max(
            range(len(pressure)),
            key=lambda index: _numeric_value(pressure[index], 'pressure')
        ) + 1

    # Preserve the source's preferred unit strings and discard parser-only fields.
    original_pressure = meta.pop('original_pressure_string', None)
    original_loading = meta.pop('original_loading_string', None)

    if original_loading:
        meta['units_sorbed_amount'] = original_loading
    if pressure_mode in ('relative', 'relative%'):
        if saturation_pressure is not None:
            meta['units_pressure'] = saturation_unit or meta.get('units_pressure')
        else:
            meta['units_pressure'] = original_pressure or pressure_mode
    elif original_pressure:
        meta['units_pressure'] = original_pressure
    if not meta.get('units_pressure'):
        meta['units_pressure'] = 'unknown'

    if not meta.get('units_sorbed_amount') and meta.get('loading_basis') == 'percent':
        meta['units_sorbed_amount'] = 'wt%'

    meta.pop('pressure_mode', None)
    meta.pop('loading_basis', None)
    meta.pop('material_basis', None)

    # Split the aligned columns without modifying the caller's data.
    adsorption = {'pressure': pressure[:turnp], 'amount': loading[:turnp]}
    desorption = {'pressure': pressure[turnp:], 'amount': loading[turnp:]}
    if saturation_pressure is not None:
        adsorption['pressure_saturation'] = saturation_pressure[:turnp]
        desorption['pressure_saturation'] = saturation_pressure[turnp:]

    return meta, adsorption, desorption


def _write_data_loop(block, prefix, data):
    """Write one adsorption or desorption branch as a typed STAR loop."""
    if not data['pressure']:
        return

    # Include a saturation-pressure column only when it is available.
    column_names = ['index', 'pressure']
    columns = [list(range(1, len(data['pressure']) + 1)), data['pressure']]
    if 'pressure_saturation' in data:
        column_names.append('p0')
        columns.append(data['pressure_saturation'])
    column_names.append('amount')
    columns.append(data['amount'])

    loop = block.init_loop(f'_{prefix}_', column_names)
    loop.set_all_values([
        [repr(_numeric_value(value, f'_{prefix}_{name}')) for value in column]
        for name, column in zip(column_names, columns)
    ])


def _normalize_adsorptive_components(components):
    """Validate component mappings and normalize their supported fields."""
    if isinstance(components, (str, bytes, Mapping)):
        raise ParsingError("'adsorptive_components' must be a sequence of mappings.")
    try:
        components = list(components)
    except TypeError as err:
        raise ParsingError("'adsorptive_components' must be a sequence of mappings.") from err
    if not components:
        raise ParsingError("'adsorptive_components' cannot be empty.")

    normalized = []
    accepted_keys = {
        key
        for field in _ADSORPTIVE_COMPONENT_FIELDS
        for key in (field, f'_adsorptive_component_{field}')
    }
    for index, component in enumerate(components, start=1):
        if not isinstance(component, Mapping):
            raise ParsingError(f"Adsorptive component {index} must be a mapping.")
        unexpected_keys = set(component) - accepted_keys
        if unexpected_keys:
            raise ParsingError(
                f"Unsupported field(s) in adsorptive component {index}: "
                f"{', '.join(sorted(unexpected_keys))}."
            )
        values = {}
        for field in _ADSORPTIVE_COMPONENT_FIELDS:
            tag = f'_adsorptive_component_{field}'
            if field in component and tag in component and component[field] != component[tag]:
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
            raise ParsingError(f"Adsorptive component {index} requires a name.")
        normalized.append(values)
    return normalized


def _write_adsorptive_components(block, components):
    """Write a multicomponent adsorptive as an indexed STAR loop."""
    fields = ['index', 'name']
    fields.extend(
        field for field in _ADSORPTIVE_COMPONENT_FIELDS[1:]
        if any(component[field] is not None for component in components)
    )
    loop = block.init_loop('_adsorptive_component_', fields)
    columns = [[str(index) for index in range(1, len(components) + 1)]]
    for field in fields[1:]:
        columns.append([
            cif.quote(component[field]) if component[field] is not None else '.'
            for component in components
        ])
    loop.set_all_values(columns)


def _temperature_scale(unit):
    """Return the scale and offset for conversion to Kelvin."""
    normalized = str(unit).casefold().replace('\ufffd', '\N{DEGREE SIGN}')
    if normalized in ('k', 'kelvin', 'degk'):
        return 1.0, 0.0
    if normalized in ('c', '\N{DEGREE SIGN}c', 'degc', 'celsius'):
        return 1.0, 273.15
    if normalized in ('f', '\N{DEGREE SIGN}f', 'degf', 'fahrenheit'):
        return 5.0 / 9.0, 273.15 - 32.0 * 5.0 / 9.0
    raise ParsingError(f"Unsupported temperature unit: {unit!r}.")


def _time_scale(unit):
    """Return the number of seconds per declared duration unit."""
    normalized = str(unit).casefold()
    for aliases, scale in (
        (('ms', 'millisecond', 'milliseconds'), 0.001),
        (('s', 'sec', 'secs', 'second', 'seconds'), 1.0),
        (('min', 'mins', 'minute', 'minutes'), 60.0),
        (('h', 'hr', 'hrs', 'hour', 'hours'), 3600.0),
        (('d', 'day', 'days'), 86400.0),
    ):
        if normalized in aliases:
            return scale
    raise ParsingError(f"Unsupported time unit: {unit!r}.")


def _normalize_temperature_time(meta):
    """Align embedded units with the shared AIF temperature and time units."""
    for key, unit_key, note_key in (
        ('exptl_temperature', 'units_temperature', 'temperature_note'),
        ('adsnt_degas_temperature', 'units_temperature', 'outgas_temperature_note'),
        ('adsnt_degas_time', 'units_time', 'outgas_time_note'),
    ):
        value = meta.get(key)
        if value is None:
            continue
        embedded = _VALUE_WITH_UNIT.fullmatch(value) if isinstance(value, str) else None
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
            source_scale, source_offset = _temperature_scale(source_unit)
            target_scale, target_offset = _temperature_scale(target_unit)
            if (source_scale, source_offset) != (target_scale, target_offset):
                number = (number * source_scale + source_offset - target_offset) / target_scale
        else:
            number *= _time_scale(source_unit) / _time_scale(target_unit)
        meta[key] = _numeric_value(number, f'_{key}')


def _write_metadata(block, meta):
    """Map parser metadata to AIF 1.0.0 data names."""
    meta = dict(meta)
    filetype = str(meta.pop('filetype', 'afp')).lower()
    components = meta.pop('adsorptive_components', None)
    has_mixture = False

    # Keep one-component inputs on the existing scalar adsorptive representation.
    if components is not None:
        components = _normalize_adsorptive_components(components)
        if len(components) == 1:
            component = components[0]
            existing_name = meta.pop('_adsorptive_name', None)
            if existing_name and meta.get('adsorptive_name') and existing_name != meta['adsorptive_name']:
                raise ParsingError("Conflicting values for the adsorptive name.")
            if existing_name and not meta.get('adsorptive_name'):
                meta['adsorptive_name'] = existing_name
            if meta.get('adsorptive_name') and meta['adsorptive_name'] != component['name']:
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
        else:
            if meta.get('adsorptive_name') or meta.get('_adsorptive_name'):
                raise ParsingError(
                    "Specify either 'adsorbate' or 'adsorptive_components', not both."
                )
            _write_adsorptive_components(block, components)
            has_mixture = True

    # Use an explicit method when supplied; otherwise infer it from the parser.
    explicit_method = meta.pop('exptl_method', None) or meta.pop('method', None)
    if not explicit_method:
        explicit_method = meta.pop('_exptl_method', None)
    method = explicit_method or _METHOD_BY_FILETYPE.get(filetype, 'unspecified')
    if isinstance(method, str):
        method = method.strip().lower()
        method = _METHOD_ALIASES.get(method, method)
    if method not in _VALID_METHODS:
        raise ParsingError(f"Unsupported AIF experimental method: {method!r}.")
    _set_pair(block, '_exptl_method', method)

    # Keep sample identity distinct from material identity when both are available.
    material = meta.pop('material', None)
    sample_name = (
        meta.pop('adsnt_sample_name', None) or meta.pop('_adsnt_sample_name', None) or
        meta.pop('_adsnt_sample_id', None) or material
    )
    material_name = (
        meta.pop('adsnt_material_name', None) or meta.pop('_adsnt_material_name', None) or material or
        'unknown'
    )
    # Normalize legacy unit-bearing values while retaining their units and notes.
    material_mass = meta.get('adsnt_sample_mass')
    if isinstance(material_mass, str):
        mass_with_unit = _MASS_WITH_UNIT.fullmatch(material_mass)
        if mass_with_unit:
            meta['adsnt_sample_mass'] = mass_with_unit.group(1).replace(',', '.')
            meta.setdefault('units_mass', mass_with_unit.group(2))

    _normalize_temperature_time(meta)

    # Write required material and adsorptive metadata using canonical tags.
    _set_pair(block, '_adsnt_material_name', material_name)
    _set_pair(block, '_adsnt_sample_name', sample_name)

    # Check dictionary requirements and unit dependencies before serializing.
    if not has_mixture and not meta.get('adsorptive_name') and not meta.get('_adsorptive_name'):
        raise ParsingError("AIF 1.0.0 requires an adsorptive name.")
    if not meta.get('exptl_temperature') and meta.get('exptl_temperature') != 0:
        if not meta.get('_exptl_temperature') and meta.get('_exptl_temperature') != 0:
            raise ParsingError("AIF 1.0.0 requires an experimental temperature.")

    if meta.get('adsnt_sample_mass') is not None and not meta.get('units_mass'):
        raise ParsingError("A material mass requires a material mass unit.")
    if meta.get('adsnt_degas_time') is not None and not meta.get('units_time'):
        raise ParsingError("A degassing time requires a time unit.")
    if meta.get('exptl_temperature') is not None and not meta.get('units_temperature'):
        if not meta.get('_units_temperature'):
            raise ParsingError("An experimental temperature requires a temperature unit.")
    if meta.get('units_sorbed_amount') is None and meta.get('_units_sorbed_amount') is None:
        raise ParsingError("An isotherm loading requires a sorbed-amount unit.")

    # Write recognized parser metadata under canonical AIF tags.
    for tag, key in META_TO_AIF_MAPPING.items():
        if key in ('adsnt_material_name', 'adsnt_sample_name'):
            continue
        value = meta.pop(key, None)
        if value is not None:
            _set_pair(block, tag, value)

    # Preserve other pre-mapped AIF tags and namespace remaining parser metadata.
    for key in list(meta):
        if key.startswith('_') and key != '_audit_aif_version':
            _set_pair(block, key, meta.pop(key))

    for key, value in meta.items():
        if key in ('pressure_saturation_unit',):
            continue
        _set_pair(block, f'_{filetype}_{key}', value)


# Scalar tag groups in display order; tags are grouped by their second underscore segment.
_TAG_GROUP_ORDER = (
    'audit',
    'exptl',
    'adsnt',
    'adsorptive',
    'units',
    'citation',
    'digitization',
)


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
    # Reorder scalar items into group order, sorted alphabetically within each group.
    # Items are moved one at a time to their target position, since each move shifts
    # the positions of the remaining items.
    scalars = [
        item.pair[0]
        for item in block
        if item.pair is not None
    ]
    desired = sorted(scalars, key=lambda tag: (_group_rank(tag), tag))
    for target, tag in enumerate(desired):
        block.move_item(block.get_index(tag), target)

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


def make_aif(filename, meta, data):
    """Compose an AIF file from parser metadata and isotherm data."""
    meta, data_ads, data_des = _split_branches(normalize_metadata(meta), data)

    # Initialize the AIF data block, then write metadata and branch loops.
    aif = cif.Document()
    aif.add_new_block('afp_aif')
    block = aif.sole_block()
    _set_pair(block, '_audit_aif_version', AIF_VERSION)
    _write_metadata(block, meta)
    _write_data_loop(block, 'adsorp', data_ads)
    _write_data_loop(block, 'desorp', data_des)

    outputfilename = os.path.splitext(os.fspath(filename))[0] + '.aif'
    with open(outputfilename, 'w', encoding='utf8', newline='\n') as written_file:
        written_file.write(_format_aif_text(aif, block))
