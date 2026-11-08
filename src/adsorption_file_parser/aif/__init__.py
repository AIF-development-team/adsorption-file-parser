"""AIF 1.0.0 writer."""

import math
import os
import re
from collections.abc import Mapping

from gemmi import cif

from adsorption_file_parser import ParsingError
from adsorption_file_parser import logger

AIF_VERSION = '1.0.0'

# Mapping of parser metadata keys to AIF 1.0.0 tags
META_TO_AIF_MAPPING = {
    '_exptl_operator': 'operator',
    '_exptl_date': 'date',
    '_exptl_instrument': 'instrument',
    '_exptl_temperature': 'temperature',
    '_adsorptive_name': 'adsorbate',
    '_adsnt_material_name': 'material_name',
    '_adsnt_sample_name': 'sample_name',
    '_adsnt_sample_mass': 'material_mass',
    '_adsnt_degas_time': 'outgas_time',
    '_adsnt_degas_temperature': 'outgas_temperature',
    '_units_temperature': 'temperature_unit',
    '_units_pressure': 'pressure_unit',
    '_units_mass': 'material_unit',
    '_units_sorbed_amount': 'loading_unit',
    '_units_time': 'outgas_time_unit',
    '_exptl_isotherm_type': 'isotherm_type',
}

# Numeric fields must be written as unquoted CIF numbers.
_NUMERIC_AIF_TAGS = {
    '_exptl_temperature',
    '_adsnt_sample_mass',
    '_adsnt_degas_time',
    '_adsnt_degas_temperature',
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

# Older inputs may already contain AIF-style names from the previous dictionary.
_LEGACY_AIF_TAG_ALIASES = {
    '_adsnt_material_id': 'material_name',
    '_adsnt_sample_id': 'sample_name',
    '_exptl_adsorptive': '_adsorptive_name',
    '_units_loading': '_units_sorbed_amount',
}
_ADSORPTIVE_COMPONENT_FIELDS = ('name', 'info', 'inchi', 'cas', 'smiles', 'formula')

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
    loading = _as_values(data, 'loading')
    branch = _as_values(data, 'branch')

    # Validate aligned columns before removing incomplete measurement rows.
    if loading is None:
        raise ParsingError("Isotherm data must contain a 'loading' column.")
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
        meta['pressure_unit'] = saturation_unit or meta.get('pressure_unit')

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
        meta['loading_unit'] = original_loading
    if pressure_mode in ('relative', 'relative%'):
        if saturation_pressure is not None:
            meta['pressure_unit'] = saturation_unit or meta.get('pressure_unit')
        else:
            meta['pressure_unit'] = original_pressure or pressure_mode
    elif original_pressure:
        meta['pressure_unit'] = original_pressure
    if not meta.get('pressure_unit'):
        meta['pressure_unit'] = 'unknown'

    if not meta.get('loading_unit') and meta.get('loading_basis') == 'percent':
        meta['loading_unit'] = 'wt%'

    meta.pop('pressure_mode', None)
    meta.pop('loading_basis', None)
    meta.pop('material_basis', None)

    # Split the aligned columns without modifying the caller's data.
    adsorption = {'pressure': pressure[:turnp], 'loading': loading[:turnp]}
    desorption = {'pressure': pressure[turnp:], 'loading': loading[turnp:]}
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
    columns.append(data['loading'])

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


def _write_metadata(block, meta):
    """Map parser metadata to AIF 1.0.0 data names."""
    meta = dict(meta)
    filetype = str(meta.pop('filetype', 'afp')).lower()
    components = meta.pop('adsorptive_components', None)
    has_mixture = False

    # Translate legacy AIF-style names to their current dictionary equivalents.
    for legacy_tag, canonical_tag in _LEGACY_AIF_TAG_ALIASES.items():
        if legacy_tag in meta:
            meta.setdefault(canonical_tag, meta.pop(legacy_tag))

    # Keep one-component inputs on the existing scalar adsorptive representation.
    if components is not None:
        components = _normalize_adsorptive_components(components)
        if len(components) == 1:
            component = components[0]
            existing_name = meta.pop('_adsorptive_name', None)
            if existing_name and meta.get('adsorbate') and existing_name != meta['adsorbate']:
                raise ParsingError("Conflicting values for the adsorptive name.")
            if existing_name and not meta.get('adsorbate'):
                meta['adsorbate'] = existing_name
            if meta.get('adsorbate') and meta['adsorbate'] != component['name']:
                raise ParsingError(
                    "A single adsorptive component conflicts with the supplied adsorbate."
                )
            meta.setdefault('adsorbate', component['name'])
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
            if meta.get('adsorbate') or meta.get('_adsorptive_name'):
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
        meta.pop('sample_name', None) or meta.pop('_adsnt_sample_name', None) or
        meta.pop('_adsnt_sample_id', None) or material
    )
    material_name = (
        meta.pop('material_name', None) or meta.pop('_adsnt_material_name', None) or material or
        'unknown'
    )
    # Normalize legacy unit-bearing values while retaining their units and notes.
    material_mass = meta.get('material_mass')
    if isinstance(material_mass, str):
        mass_with_unit = _MASS_WITH_UNIT.fullmatch(material_mass)
        if mass_with_unit:
            meta['material_mass'] = mass_with_unit.group(1).replace(',', '.')
            meta.setdefault('material_unit', mass_with_unit.group(2))

    outgas_time = meta.get('outgas_time')
    if isinstance(outgas_time, str):
        time_with_unit = _VALUE_WITH_UNIT.fullmatch(outgas_time)
        if time_with_unit:
            meta['outgas_time'] = time_with_unit.group(1).replace(',', '.')
            meta.setdefault('outgas_time_unit', time_with_unit.group(2))
            if time_with_unit.group(3):
                meta['outgas_time_note'] = time_with_unit.group(3)

    outgas_temperature = meta.get('outgas_temperature')
    if isinstance(outgas_temperature, str):
        temperature_with_unit = _VALUE_WITH_UNIT.fullmatch(outgas_temperature)
        if temperature_with_unit:
            value = _numeric_value(temperature_with_unit.group(1), '_adsnt_degas_temperature')
            degree_sign = '\N{DEGREE SIGN}'
            source_unit = temperature_with_unit.group(2).casefold().replace('\ufffd', degree_sign)
            target_unit = (
                meta.get('temperature_unit') or meta.get('_units_temperature') or
                ('K' if source_unit in ('k', 'kelvin') else 'C')
            )
            target_unit_normalized = str(target_unit).casefold().replace('\ufffd', degree_sign)
            if source_unit in ('c', f'{degree_sign}c', 'degc', 'celsius'):
                if target_unit_normalized in ('k', 'kelvin'):
                    value += 273.15
                elif target_unit_normalized not in ('c', f'{degree_sign}c', 'degc', 'celsius'):
                    raise ParsingError(
                        f"Cannot convert degassing temperature from {source_unit!r} "
                        f"to {target_unit!r}."
                    )
            elif source_unit in ('k', 'kelvin'):
                if target_unit_normalized in ('c', f'{degree_sign}c', 'degc', 'celsius'):
                    value -= 273.15
                elif target_unit_normalized not in ('k', 'kelvin'):
                    raise ParsingError(
                        f"Cannot convert degassing temperature from {source_unit!r} "
                        f"to {target_unit!r}."
                    )
            else:
                raise ParsingError(
                    f"Cannot convert degassing temperature from {source_unit!r} "
                    f"to {target_unit!r}."
                )
            meta['outgas_temperature'] = value
            if temperature_with_unit.group(3):
                meta['outgas_temperature_note'] = temperature_with_unit.group(3)

    # Write required material and adsorptive metadata using canonical tags.
    _set_pair(block, '_adsnt_material_name', material_name)
    _set_pair(block, '_adsnt_sample_name', sample_name)

    # Check dictionary requirements and unit dependencies before serializing.
    if not has_mixture and not meta.get('adsorbate') and not meta.get('_adsorptive_name'):
        raise ParsingError("AIF 1.0.0 requires an adsorptive name.")
    if not meta.get('temperature') and meta.get('temperature') != 0:
        if not meta.get('_exptl_temperature') and meta.get('_exptl_temperature') != 0:
            raise ParsingError("AIF 1.0.0 requires an experimental temperature.")

    if meta.get('material_mass') is not None and not meta.get('material_unit'):
        raise ParsingError("A material mass requires a material mass unit.")
    if meta.get('outgas_time') is not None and not meta.get('outgas_time_unit'):
        raise ParsingError("A degassing time requires a time unit.")
    if meta.get('temperature') is not None and not meta.get('temperature_unit'):
        if not meta.get('_units_temperature'):
            raise ParsingError("An experimental temperature requires a temperature unit.")
    if meta.get('loading_unit') is None and meta.get('_units_sorbed_amount') is None:
        raise ParsingError("An isotherm loading requires a sorbed-amount unit.")

    # Write recognized parser metadata under canonical AIF tags.
    for tag, key in META_TO_AIF_MAPPING.items():
        if key in ('material_name', 'sample_name'):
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


def make_aif(filename, meta, data):
    """Compose an AIF file from parser metadata and isotherm data."""
    meta, data_ads, data_des = _split_branches(meta, data)

    # Initialize the AIF data block, then write metadata and branch loops.
    aif = cif.Document()
    aif.add_new_block('afp_aif')
    block = aif.sole_block()
    _set_pair(block, '_audit_aif_version', AIF_VERSION)
    _write_metadata(block, meta)
    _write_data_loop(block, 'adsorp', data_ads)
    _write_data_loop(block, 'desorp', data_des)

    outputfilename = os.path.splitext(os.fspath(filename))[0] + '.aif'
    aif.write_file(outputfilename)
