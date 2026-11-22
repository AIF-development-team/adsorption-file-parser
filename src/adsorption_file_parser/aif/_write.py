"""AIF 1.0.0 writer."""

import math
import os
import re
from collections.abc import Mapping

from gemmi import cif  # pylint: disable=no-name-in-module

from adsorption_file_parser import ParsingError
from adsorption_file_parser import logger
from adsorption_file_parser.aif._schema import AIF_VERSION, _SCHEMA_REGISTRY
from adsorption_file_parser.utils.common_utils import normalize_metadata
from adsorption_file_parser.utils.common_utils import parse_finite_number
from adsorption_file_parser.utils.unit_parsing import temperature_scale
from adsorption_file_parser.utils.unit_parsing import time_scale

# The writer targets the v1.0 schema; its derived write table maps parser
# metadata keys onto AIF 1.0.0 tags.
_METADATA_WRITE = _SCHEMA_REGISTRY['v1.0']['metadata_write']

# Numeric fields must be written as unquoted CIF numbers: every scalar tag
# the schema declares as float. Data-loop columns are numeric by construction
# and are written directly by `_write_data_loop`.
_NUMERIC_AIF_TAGS = {
    tag
    for tag, value_type in _SCHEMA_REGISTRY['v1.0']
    ['metadata_write_types'].items()
    if value_type is float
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

_ADSORPTIVE_COMPONENT_FIELDS = (
    'name', 'info', 'inchi', 'inchikey', 'cas', 'smiles', 'formula'
)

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
    return parse_finite_number(value, f"value for '{tag}'")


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
    columns = _extract_columns(meta, data)
    _validate_column_lengths(columns)
    columns = _filter_complete_points(columns)
    _derive_pressures(meta, columns)
    _resolve_pressure_units(meta, columns)
    turnp = _find_branch_boundary(columns)
    return meta, _split_columns(columns, turnp)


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
    loading = _as_values(data, 'amount')
    if loading is None:
        loading = _as_values(data, 'loading')
    # Multicomponent isotherms carry per-component amounts instead of a total.
    component_columns = {
        key: _as_values(data, key)
        for key in data
        if isinstance(key, str) and
        re.fullmatch(r'(?:amount|composition|fugacity)_component_\d+', key)
    }
    branch = _as_values(data, 'branch')

    if loading is None and not component_columns:
        raise ParsingError(
            "Isotherm data must contain an 'amount' column or per-component "
            "'amount_component_N' columns."
        )
    if pressure is None:
        if relative_pressure is None:
            raise ParsingError(
                "Isotherm data must contain 'pressure' or 'pressure_relative'."
            )
        point_count = len(relative_pressure)
    else:
        point_count = len(pressure)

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
        scalar_saturation = meta.pop('_adsorptive_pressure_saturation', None)
        if scalar_saturation is not None:
            saturation_pressure = [scalar_saturation] * point_count

    return {
        'pressure': pressure,
        'relative_pressure': relative_pressure,
        'saturation_pressure': saturation_pressure,
        'saturation_unit': saturation_unit,
        'pressure_mode': pressure_mode,
        'loading': loading,
        'component_columns': component_columns,
        'branch': branch,
        'point_count': point_count,
    }


def _validate_column_lengths(columns):
    """Check that all extracted columns have aligned lengths."""
    point_count = columns['point_count']
    loading = columns['loading']
    if loading is not None and len(loading) != point_count:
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
    """Remove isotherm points with missing numeric values."""
    point_count = columns['point_count']
    pressure = columns['pressure']
    relative_pressure = columns['relative_pressure']
    saturation_pressure = columns['saturation_pressure']
    loading = columns['loading']
    component_columns = columns['component_columns']
    branch = columns['branch']

    relative_used_for_saturation = (
        pressure is not None and saturation_pressure is None
        and relative_pressure is not None
        and len(relative_pressure) == point_count
    )
    complete_points = [
        index for index in range(point_count) if not any(
            _is_missing_numeric(values[index]) for values in
            ([pressure] if pressure is not None else [relative_pressure]) +
            ([loading] if loading is not None else []) +
            list(component_columns.values()) +
            ([saturation_pressure] if saturation_pressure is not None else []
             ) + ([relative_pressure] if relative_used_for_saturation else [])
        )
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
        if loading is not None:
            loading = [loading[index] for index in complete_points]
        component_columns = {
            key: [values[index]
                  for index in complete_points]
            for key, values in component_columns.items()
        }
        if branch is not None:
            branch = [branch[index] for index in complete_points]

    if loading is None and not component_columns:
        raise ParsingError(
            "No complete isotherm points remain after omitting missing values."
        )
    columns.update(
        pressure=pressure,
        relative_pressure=relative_pressure,
        saturation_pressure=saturation_pressure,
        loading=loading,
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
            meta['units_pressure'] = original_pressure or pressure_mode
    elif original_pressure:
        meta['units_pressure'] = original_pressure
    if not meta.get('units_pressure'):
        meta['units_pressure'] = 'unknown'

    if not meta.get('units_sorbed_amount'
                    ) and meta.get('loading_basis') == 'percent':
        meta['units_sorbed_amount'] = 'wt%'

    meta.pop('pressure_mode', None)
    meta.pop('loading_basis', None)
    meta.pop('material_basis', None)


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


def _find_branch_boundary(columns):
    """Find the adsorption/desorption boundary after aligned rows have been filtered."""
    branch = columns['branch']
    pressure = columns['pressure']
    if branch is not None:
        return branch.index(1) if 1 in branch else len(branch)
    return max(
        range(len(pressure)),
        key=lambda index: _numeric_value(pressure[index], 'pressure')
    ) + 1


def _split_columns(columns, turnp):
    """Split the aligned columns into adsorption and desorption branches."""
    pressure = columns['pressure']
    loading = columns['loading']
    component_columns = columns['component_columns']
    saturation_pressure = columns['saturation_pressure']

    adsorption = {'pressure': pressure[:turnp]}
    desorption = {'pressure': pressure[turnp:]}
    if loading is not None:
        adsorption['amount'] = loading[:turnp]
        desorption['amount'] = loading[turnp:]
    for key, values in component_columns.items():
        adsorption[key] = values[:turnp]
        desorption[key] = values[turnp:]
    if saturation_pressure is not None:
        adsorption['pressure_saturation'] = saturation_pressure[:turnp]
        desorption['pressure_saturation'] = saturation_pressure[turnp:]
    return adsorption, desorption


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
        repr(_numeric_value(value, f'_{prefix}_{write_columns.get(key, key)}'))
        for value in data[key]
    ] for key in ordered])


def _normalize_adsorptive_components(components):
    """Validate component mappings and normalize their supported fields."""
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
    accepted_keys = {
        key
        for field in _ADSORPTIVE_COMPONENT_FIELDS
        for key in (field, f'_adsorptive_component_{field}')
    } | {'index', '_adsorptive_component_index'}
    for index, component in enumerate(components, start=1):
        if not isinstance(component, Mapping):
            raise ParsingError(
                f"Adsorptive component {index} must be a mapping."
            )
        unexpected_keys = set(component) - accepted_keys
        if unexpected_keys:
            raise ParsingError(
                f"Unsupported field(s) in adsorptive component {index}: "
                f"{', '.join(sorted(unexpected_keys))}."
            )
        values = {}
        for field in _ADSORPTIVE_COMPONENT_FIELDS:
            tag = f'_adsorptive_component_{field}'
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
            cif.quote(component[field])
            if component[field] is not None else '.'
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


def _write_metadata(block, meta):
    """Map parser metadata to AIF 1.0.0 data names."""
    meta = dict(meta)
    filetype = str(meta.pop('filetype', 'afp')).lower()
    has_mixture = _write_adsorptive(block, meta)
    _write_method(block, meta, filetype)
    _normalize_sample_identity(meta)
    _normalize_temperature_time(meta)
    _check_requirements(meta, has_mixture)
    _write_scalar_metadata(block, meta, filetype)


def _write_adsorptive(block, meta):
    """Write the adsorptive metadata; return whether a mixture loop was written."""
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
        return False

    components = _normalize_adsorptive_components(components)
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
        return False

    if meta.get('adsorptive_name'):
        raise ParsingError(
            "Specify either 'adsorbate' or 'adsorptive_components', not both."
        )
    _write_adsorptive_components(block, components)
    return True


def _write_method(block, meta, filetype):
    """Use an explicit method when supplied; otherwise infer it from the parser."""
    method = meta.pop('exptl_method', None) or _METHOD_BY_FILETYPE.get(
        filetype, 'unspecified'
    )
    if isinstance(method, str):
        method = method.strip().lower()
        method = _METHOD_ALIASES.get(method, method)
    if method not in _VALID_METHODS:
        raise ParsingError(f"Unsupported AIF experimental method: {method!r}.")
    _set_pair(block, '_exptl_method', method)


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


def _check_requirements(meta, has_mixture):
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
    if meta.get('units_sorbed_amount') is None:
        raise ParsingError(
            "An isotherm loading requires a sorbed-amount unit."
        )


def _write_scalar_metadata(block, meta, filetype):
    """Write recognized parser metadata under canonical AIF tags."""
    _set_pair(block, '_adsnt_material_name', meta.pop('adsnt_material_name'))
    _set_pair(block, '_adsnt_sample_name', meta.pop('adsnt_sample_name'))

    for key, tag in _METADATA_WRITE.items():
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
        if key == 'pressure_saturation_unit':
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
    scalars = [item.pair[0] for item in block if item.pair is not None]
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
    meta, (data_ads, data_des) = _split_branches(
        normalize_metadata(meta), data
    )

    # Initialize the AIF data block, then write metadata and branch loops.
    aif = cif.Document()
    aif.add_new_block('afp_aif')
    block = aif.sole_block()
    _set_pair(block, '_audit_aif_version', AIF_VERSION)
    _write_metadata(block, meta)
    _write_data_loop(block, 'adsorp', data_ads)
    _write_data_loop(block, 'desorp', data_des)

    outputfilename = os.path.splitext(os.fspath(filename))[0] + '.aif'
    with open(
        outputfilename, 'w', encoding='utf8', newline='\n'
    ) as written_file:
        written_file.write(_format_aif_text(aif, block))
