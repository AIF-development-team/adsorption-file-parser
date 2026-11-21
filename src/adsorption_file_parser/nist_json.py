# -*- coding: utf-8 -*-
"""Parse NIST ISODB JSON isotherm files.

The NIST/ARPA-E Database of Novel and Emerging Adsorbent Materials
(https://adsorption.nist.gov/) distributes isotherms as JSON documents.
This module reads those documents into the standard parser dictionaries,
from which an AIF file can be written using
:func:`adsorption_file_parser.write_aif`.

"""

import json
import math

import adsorption_file_parser.utils.common_utils as util
from adsorption_file_parser import ParsingError
from adsorption_file_parser import logger
from adsorption_file_parser.utils import unit_parsing


# Map NIST composition descriptions onto AIF composition types.
_COMPOSITION_TYPE_ALIASES = {
    'molefraction': 'mole_fraction',
    'mole fraction': 'mole_fraction',
    'massfraction': 'mass_fraction',
    'mass fraction': 'mass_fraction',
    'volumefraction': 'volume_fraction',
    'volume fraction': 'volume_fraction',
    'partialpressure': 'partial_pressure',
    'partial presure': 'partial_pressure',
    'partial pressure': 'partial_pressure',
    'relhumidity': 'relative_humidity',
    'relative humidity': 'relative_humidity',
    'massratio': 'mass_ratio',
    'mass ratio': 'mass_ratio',
    'moleratio': 'mole_ratio',
    'mole ratio': 'mole_ratio',
    'concentration': 'concentration',
    'concentration (specify units)': 'concentration',
}

# NIST measurement categories which correspond to the AIF 'simulation' method.
_SIMULATION_CATEGORIES = {'sim', 'simulation', 'qua', 'quantum/ab initio/dft'}

# Isotherm types accepted by the AIF 1.0.0 dictionary.
_ISOTHERM_TYPES = {'absolute', 'excess', 'net'}

# NIST isotherm type values which carry no information.
_UNSPECIFIED_ISOTHERM_TYPES = {'not specified', 'none', 'null'}

# NIST keys with a dedicated mapping in `_parse_metadata`;
# all remaining keys are preserved in the metadata unchanged.
_MAPPED_KEYS = frozenset({
    'DOI',
    'articleSource',
    'adsorbent',
    'temperature',
    'adsorbates',
    'pressureUnits',
    'saturationPressure',
    'adsorptionUnits',
    'compositionType',
    'concentrationUnits',
    'isotherm_type',
    'category',
    'date',
    'digitizer',
    'tabular_data',
    'isotherm_data',
})


def parse(str_or_path):
    """
    Get the isotherm and sample data from a NIST ISODB JSON file.

    Parameters
    ----------
    str_or_path : str or dict
        The isotherm in a JSON string format, a path
        to where one can be read, or a parsed JSON dictionary.

    Returns
    -------
    meta : dict
        Isotherm metadata.
    data : dict
        Isotherm data.

    Raises
    ------
    ParsingError
        If the JSON cannot be parsed.
    """
    return parse_dict(_load_json(str_or_path))


def parse_dict(json_dict):
    """
    Get the isotherm and sample data from a loaded NIST JSON dictionary.

    Parameters
    ----------
    json_dict : dict
        Dictionary representation of the NIST JSON isotherm.

    Returns
    -------
    meta : dict
        Isotherm metadata.
    data : dict
        Isotherm data.

    Raises
    ------
    ParsingError
        If the JSON cannot be parsed.
    """
    if not isinstance(json_dict, dict):
        raise ParsingError("NIST JSON must be a JSON object.")
    if 'isotherm_data' not in json_dict:
        raise ParsingError("NIST JSON does not contain an 'isotherm_data' section.")

    meta = {}
    _parse_metadata(json_dict, meta)
    data = _parse_isotherm_data(json_dict, meta)
    return meta, data


def _load_json(str_or_path):
    """Read a NIST JSON document from a path, a string, or a dictionary."""
    if isinstance(str_or_path, dict):
        return str_or_path
    try:
        with open(str_or_path, encoding='utf-8') as file:
            return json.load(file)
    except (OSError, TypeError, ValueError):
        pass
    try:
        return json.loads(str_or_path)
    except (json.JSONDecodeError, TypeError) as err:
        raise ParsingError(
            "Could not parse NIST JSON. "
            "The `str_or_path` is invalid or does not exist. "
        ) from err


def _parse_metadata(json_dict, meta):
    """Map NIST JSON metadata onto parser metadata."""

    # adsorbent
    adsorbent = json_dict.get('adsorbent') or {}
    if not isinstance(adsorbent, dict):
        raise ParsingError("NIST JSON 'adsorbent' must be an object.")
    if adsorbent.get('name'):
        meta['adsnt_material_name'] = str(adsorbent['name'])
    if adsorbent.get('hashkey'):
        meta['_adsnt_hashkey'] = str(adsorbent['hashkey'])

    # adsorbates
    names = _parse_adsorbates(json_dict, meta)

    # adsorbates - multicomponent
    if len(names) > 1:
        composition = json_dict.get('compositionType')
        if composition:
            meta['_units_composition_type'] = _COMPOSITION_TYPE_ALIASES.get(
                str(composition).casefold(), str(composition)
            )
        concentration = json_dict.get('concentrationUnits')
        if concentration:
            meta['_units_concentration'] = str(concentration)
            meta.setdefault('_units_composition_type', 'concentration')

    # units
    if json_dict.get('temperature') is not None:
        meta['exptl_temperature'] = _numeric(json_dict['temperature'], 'temperature')
        meta['units_temperature'] = 'K'

    _parse_pressure_units(json_dict, meta)
    _parse_loading_units(json_dict, meta)

    # isotherm type and other experimental metadata
    isotherm_type = json_dict.get('isotherm_type')
    if isotherm_type:
        isotherm_type = str(isotherm_type).casefold()
        if isotherm_type in _UNSPECIFIED_ISOTHERM_TYPES:
            pass
        elif isotherm_type in _ISOTHERM_TYPES:
            meta['isotherm_type'] = isotherm_type
        else:
            logger.warning(f"Unknown NIST isotherm type '{isotherm_type}'.")
            meta['_nist_isotherm_type'] = isotherm_type

    category = json_dict.get('category')
    if category:
        meta['category'] = str(category)
        if str(category).casefold() in _SIMULATION_CATEGORIES:
            meta['exptl_method'] = 'simulation'

    # citation and digitization metadata
    for key, tag in (('DOI', '_citation_doi'), ('articleSource', '_citation_figure')):
        if json_dict.get(key):
            meta[tag] = str(json_dict[key])

    if json_dict.get('digitizer'):
        meta['_digitization_author'] = str(json_dict['digitizer'])
    if json_dict.get('date'):
        meta['_digitization_date'] = util.handle_string_date(str(json_dict['date']))
    if json_dict.get('tabular_data') is not None:
        meta['_digitization_source_type'] = (
            'tabular' if json_dict['tabular_data'] else 'graphical'
        )

    for key, value in json_dict.items():
        if key in _MAPPED_KEYS or value in (None, '', [], {}):
            continue
        meta[key] = value


def _parse_adsorbates(json_dict, meta):
    """Map the NIST adsorbate list onto adsorptive metadata."""
    adsorbates = json_dict.get('adsorbates')
    if not isinstance(adsorbates, list) or not adsorbates:
        raise ParsingError("NIST JSON must contain a non-empty 'adsorbates' list.")

    names = []
    components = []
    for index, adsorbate in enumerate(adsorbates, start=1):
        if not isinstance(adsorbate, dict):
            raise ParsingError(f"NIST JSON adsorbate {index} must be an object.")
        name = adsorbate.get('name') or adsorbate.get('InChIKey')
        if not name:
            raise ParsingError(f"NIST JSON adsorbate {index} has no name or InChIKey.")
        names.append(str(name))
        component = {'name': str(name)}
        if adsorbate.get('InChIKey'):
            component['inchikey'] = str(adsorbate['InChIKey'])
        components.append(component)

    if len(names) == 1:
        meta['adsorptive_name'] = names[0]
        if components[0].get('inchikey'):
            meta['_adsorptive_inchikey'] = components[0]['inchikey']
    else:
        meta['adsorptive_components'] = components
    return names


def _parse_pressure_units(json_dict, meta):
    """Map NIST pressure units and saturation pressure onto parser metadata."""
    p_units = json_dict.get('pressureUnits')
    if not p_units:
        raise ParsingError("NIST JSON does not specify 'pressureUnits'.")
    p_units = str(p_units)

    saturation = json_dict.get('saturationPressure')
    if saturation is not None:
        meta['_adsorptive_pressure_saturation'] = _numeric(saturation, 'saturationPressure')

    if p_units.casefold().startswith('relative'):
        meta['pressure_mode'] = 'relative'
        return

    meta['pressure_mode'] = 'absolute'
    meta['units_pressure'] = p_units


def _parse_loading_units(json_dict, meta):
    """Map NIST adsorption units onto parser loading metadata."""
    units = json_dict.get('adsorptionUnits')
    if not units:
        raise ParsingError("NIST JSON does not specify 'adsorptionUnits'.")
    try:
        meta.update(unit_parsing.parse_loading_string(str(units)))
    except (ParsingError, IndexError):
        logger.warning(f"Could not parse NIST adsorption units '{units}'.")
        meta['units_sorbed_amount'] = str(units)


def _parse_isotherm_data(json_dict, meta):
    """Map the NIST isotherm points onto parser data columns."""
    points = json_dict['isotherm_data']
    if not isinstance(points, list) or not points:
        raise ParsingError("NIST JSON 'isotherm_data' must be a non-empty list.")

    multicomponent = 'adsorptive_components' in meta
    data = {'pressure': [], 'amount': []}
    branches = []
    saturation_pressures = []
    composition_columns = []
    amount_columns = []
    component_count = None

    for index, point in enumerate(points, start=1):
        if not isinstance(point, dict):
            raise ParsingError(f"NIST isotherm point {index} is not a JSON object.")
        if point.get('pressure') is None:
            raise ParsingError(f"NIST isotherm point {index} has no pressure.")
        data['pressure'].append(
            _numeric(point['pressure'], f'isotherm point {index} pressure')
        )

        species = point.get('species_data') or []
        total = point.get('total_adsorption')

        if multicomponent:
            if not species:
                raise ParsingError(f"NIST isotherm point {index} has no species data.")
            if component_count is None:
                component_count = len(species)
                composition_columns = [[] for _ in range(component_count)]
                amount_columns = [[] for _ in range(component_count)]
            elif len(species) != component_count:
                raise ParsingError(
                    f"NIST isotherm point {index} has {len(species)} species "
                    f"but the first point had {component_count}."
                )
            point_amounts = []
            for component, (composition_column, amount_column, species_data) in enumerate(
                zip(composition_columns, amount_columns, species), start=1
            ):
                composition = species_data.get('composition')
                composition_column.append(
                    1.0 if composition is None else
                    _numeric(
                        composition,
                        f'isotherm point {index} component {component} composition',
                    )
                )
                if species_data.get('adsorption') is None:
                    raise ParsingError(
                        f"NIST isotherm point {index} component {component} has no adsorption."
                    )
                amount = _numeric(
                    species_data['adsorption'],
                    f'isotherm point {index} component {component} adsorption',
                )
                amount_column.append(amount)
                point_amounts.append(amount)
            if total is not None:
                data['amount'].append(
                    _numeric(total, f'isotherm point {index} total adsorption')
                )
            else:
                logger.warning(
                    f"NIST isotherm point {index} has no total adsorption, "
                    "using the component sum."
                )
                data['amount'].append(sum(point_amounts))
        else:
            if species and species[0].get('adsorption') is not None:
                data['amount'].append(
                    _numeric(species[0]['adsorption'], f'isotherm point {index} adsorption')
                )
            elif total is not None:
                data['amount'].append(
                    _numeric(total, f'isotherm point {index} total adsorption')
                )
            else:
                raise ParsingError(f"NIST isotherm point {index} has no adsorption data.")
            if len(species) > 1:
                logger.warning(
                    f"NIST isotherm point {index} has {len(species)} species entries "
                    "but the isotherm is single-component, using the first."
                )

        branches.append(_branch_index(point.get('branch')))
        p0 = point.get('p0')
        saturation_pressures.append(
            None if p0 is None else _numeric(p0, f'isotherm point {index} p0')
        )

    if component_count is not None:
        if len(meta['adsorptive_components']) != component_count:
            logger.warning(
                f"NIST JSON lists {len(meta['adsorptive_components'])} adsorbates "
                f"but the isotherm data has {component_count} species per point."
            )
        for component, (composition_column, amount_column) in enumerate(
            zip(composition_columns, amount_columns), start=1
        ):
            data[f'composition_component_{component}'] = composition_column
            data[f'amount_component_{component}'] = amount_column
    if any(value is not None for value in branches):
        # The NIST format has no branch field; treat unlabelled points as
        # adsorption when any point carries an explicit branch label.
        if not all(value is not None for value in branches):
            logger.warning(
                "Assuming unlabelled NIST isotherm points belong to the adsorption branch."
            )
        data['branch'] = [0 if value is None else value for value in branches]
    if any(value is not None for value in saturation_pressures):
        data['pressure_saturation'] = saturation_pressures
    return data


def _branch_index(value):
    """Convert a branch label to the parser's branch index."""
    if value is None:
        return None
    text = str(value).casefold()
    if text.startswith('ads'):
        return 0
    if text.startswith('des'):
        return 1
    raise ParsingError(f"Unknown isotherm branch '{value}'.")


def _numeric(value, description):
    """Convert a JSON value to a finite float."""
    try:
        number = float(value)
    except (TypeError, ValueError) as err:
        raise ParsingError(f"Could not interpret {description}: {value!r}.") from err
    if not math.isfinite(number):
        raise ParsingError(f"Non-finite {description}: {value!r}.")
    return number
