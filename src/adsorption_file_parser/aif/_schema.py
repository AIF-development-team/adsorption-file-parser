# -*- coding: utf-8 -*-
"""AIF schema versions, metadata aliases and data-loop column tables.

The tables drive both the AIF reader (which recognizes legacy ``d546195``
and ``v1.0`` files) and the writer (which emits ``1.0.0``). Each known
schema version has one self-contained alias table; derived read tables
fall back to the tags of older versions, so mixed-convention files parse.
"""
from __future__ import annotations

# AIF versions
_AIF_VERSION_LEGACY = 'd546195'
_AIF_VERSION_V1P0 = 'v1.0'
_AIF_VERSION_LATEST = _AIF_VERSION_V1P0

# Version string emitted by the writer; the registry key for the same schema
# is `_AIF_VERSION_V1P0` (the reader accepts both spellings, see
# `_VERSION_ALIASES`).
AIF_VERSION = '1.0.0'

# Version strings accepted by the reader, mapped onto registered versions.
_VERSION_ALIASES = {
    'd546195': _AIF_VERSION_LEGACY,
    'v1.0': _AIF_VERSION_V1P0,
    '1.0': _AIF_VERSION_V1P0,
    '1.0.0': _AIF_VERSION_V1P0,
    'v1.0.0': _AIF_VERSION_V1P0,
}

# --- Metadata aliases ---------------------------------------------------
#
# Each known AIF schema version gets ONE complete, self-contained table
# (`_METADATA_ALIASES_xxx`), mapping `afp_key -> {'tag': aif_tag, 'type': type}`.
# This single table drives both directions, derived once below via
# `_metadata_write_aliases`/`_metadata_read_aliases`.
#
# The writer targets one version, so it looks up that version's derived
# write table via `_SCHEMA_REGISTRY[version]['metadata_write']` - a single
# dict access, no merging step at lookup time.
#
# Adding a future AIF version is then a matter of adding one more
# `_METADATA_ALIASES_*` table plus one more `_SCHEMA_REGISTRY` entry.

# NOTE: '_audit_aif_version' is intentionally absent from every alias table;
# it is consumed separately (as the schema version check) before any alias
# table is used, so it is never treated as generic metadata.

# Tags used by pre-release AIF files (before d546195), only ever read.
_METADATA_READ_PRERELEASE = {
    '_sample_material_id': {
        'key': 'adsnt_material_name',
        'type': str
    },
    '_sample_id': {
        'key': 'adsnt_sample_name',
        'type': str
    },
    '_exptl_sample_mass': {
        'key': 'adsnt_sample_mass',
        'type': float
    },
    '_exptl_activation_temperature': {
        'key': 'adsnt_degas_temperature',
        'type': float
    },
}

_METADATA_ALIASES_LEGACY = {
    # audit
    'audit_creation_method': {
        'tag': '_audit_creation_method',
        'type': str
    },
    # exptl
    'exptl_operator': {
        'tag': '_exptl_operator',
        'type': str
    },
    'exptl_date': {
        'tag': '_exptl_date',
        'type': str
    },
    'exptl_instrument': {
        'tag': '_exptl_instrument',
        'type': str
    },
    'adsorptive_name': {
        'tag': '_exptl_adsorptive',
        'type': str
    },
    'exptl_temperature': {
        'tag': '_exptl_temperature',
        'type': float
    },
    'exptl_method': {
        'tag': '_exptl_method',
        'type': str
    },
    'exptl_isotherm_type': {
        'tag': '_exptl_isotherm_type',
        'type': str
    },
    'exptl_p0': {
        'tag': '_exptl_p0',
        'type': str
    },
    'exptl_digitizer': {
        'tag': '_exptl_digitizer',
        'type': str
    },
    # adsorbent
    'adsnt_material_name': {
        'tag': '_adsnt_material_id',
        'type': str
    },
    'adsnt_info': {
        'tag': '_adsnt_info',
        'type': str
    },
    'adsnt_sample_name': {
        'tag': '_adsnt_sample_id',
        'type': str
    },
    'adsnt_hashkey': {
        'tag': '_adsnt_hashkey',
        'type': str
    },
    'adsnt_sample_mass': {
        'tag': '_adsnt_sample_mass',
        'type': float
    },
    'adsnt_sample_density': {
        'tag': '_adsnt_sample_density',
        'type': float
    },
    'adsnt_degas_summary': {
        'tag': '_adsnt_degas_summary',
        'type': str
    },
    'adsnt_degas_temperature': {
        'tag': '_adsnt_degas_temperature',
        'type': float
    },
    'adsnt_degas_time': {
        'tag': '_adsnt_degas_time',
        'type': str
    },
    # simulation
    'simltn_code': {
        'tag': '_simltn_code',
        'type': str
    },
    'simltn_date': {
        'tag': '_simltn_date',
        'type': str
    },
    'simltn_forcefield_adsorbent': {
        'tag': '_simltn_forcefield_adsorbent',
        'type': str
    },
    'simltn_forcefield_adsorptive': {
        'tag': '_simltn_forcefield_adsorptive',
        'type': str
    },
    'simltn_input_files': {
        'tag': '_simltn_input_files',
        'type': str
    },
    'simltn_lot': {
        'tag': '_simltn_lot',
        'type': str
    },
    'simltn_sampling': {
        'tag': '_simltn_sampling',
        'type': str
    },
    'simltn_size': {
        'tag': '_simltn_size',
        'type': str
    },
    # citation
    'citation_doi': {
        'tag': '_citation_doi',
        'type': str
    },
    'citation_source': {
        'tag': '_citation_source',
        'type': str
    },
    # units
    'units_pressure': {
        'tag': '_units_pressure',
        'type': str
    },
    'units_temperature': {
        'tag': '_units_temperature',
        'type': str
    },
    'units_mass': {
        'tag': '_units_mass',
        'type': str
    },
    'units_sorbed_amount': {
        'tag': '_units_loading',
        'type': str
    },
    'units_density': {
        'tag': '_units_density',
        'type': str
    },
    'units_time': {
        'tag': '_units_time',
        'type': str
    },
    'units_enthalpy': {
        'tag': '_units_enthalpy',
        'type': str
    },
    'units_composition_type': {
        'tag': '_units_composition_type',
        'type': str
    },
}

_METADATA_ALIASES_V1P0 = {
    # audit
    'audit_author': {
        'tag': '_audit_author',
        'type': str
    },
    'audit_creation_date': {
        'tag': '_audit_creation_date',
        'type': str
    },
    'audit_creation_method': {
        'tag': '_audit_creation_method',
        'type': str
    },
    'audit_creation_software': {
        'tag': '_audit_creation_software',
        'type': str
    },
    # experimental
    'exptl_operator': {
        'tag': '_exptl_operator',
        'type': str
    },
    'exptl_date': {
        'tag': '_exptl_date',
        'type': str
    },
    'exptl_instrument': {
        'tag': '_exptl_instrument',
        'type': str
    },
    'exptl_temperature': {
        'tag': '_exptl_temperature',
        'type': float
    },
    'exptl_method': {
        'tag': '_exptl_method',
        'type': str
    },
    'exptl_isotherm_type': {
        'tag': '_exptl_isotherm_type',
        'type': str
    },
    # NIST ISODB emits the isotherm type under this bare key.
    'isotherm_type': {
        'tag': '_exptl_isotherm_type',
        'type': str
    },
    'exptl_volume_sample_cell': {
        'tag': '_exptl_volume_sample_cell',
        'type': float
    },
    'exptl_volume_void': {
        'tag': '_exptl_volume_void',
        'type': float
    },
    'exptl_volume_void_initial': {
        'tag': '_exptl_volume_void_initial',
        'type': float
    },
    'exptl_volume_void_average': {
        'tag': '_exptl_volume_void_average',
        'type': float
    },
    'exptl_volume_void_slope': {
        'tag': '_exptl_volume_void_slope',
        'type': float
    },
    'exptl_volume_void_intercept': {
        'tag': '_exptl_volume_void_intercept',
        'type': float
    },
    'instrument_serialnumber': {
        'tag': '_instrument_serialnumber',
        'type': str
    },
    # adsorbent
    'adsnt_material_name': {
        'tag': '_adsnt_material_name',
        'type': str
    },
    'adsnt_info': {
        'tag': '_adsnt_info',
        'type': str
    },
    'adsnt_sample_name': {
        'tag': '_adsnt_sample_name',
        'type': str
    },
    'adsnt_hashkey': {
        'tag': '_adsnt_hashkey',
        'type': str
    },
    'adsnt_structure_csd_refcode': {
        'tag': '_adsnt_structure_csd_refcode',
        'type': str
    },
    'adsnt_structure_topology': {
        'tag': '_adsnt_structure_topology',
        'type': str
    },
    'adsnt_structure_smiles': {
        'tag': '_adsnt_structure_smiles',
        'type': str
    },
    'adsnt_composition': {
        'tag': '_adsnt_composition',
        'type': str
    },
    'adsnt_molar_mass': {
        'tag': '_adsnt_molar_mass',
        'type': float
    },
    'adsnt_synthesis': {
        'tag': '_adsnt_synthesis',
        'type': str
    },
    'adsnt_sample_mass': {
        'tag': '_adsnt_sample_mass',
        'type': float
    },
    'adsnt_sample_density': {
        'tag': '_adsnt_sample_density',
        'type': float
    },
    'adsnt_degas_summary': {
        'tag': '_adsnt_degas_summary',
        'type': str
    },
    'adsnt_degas_temperature': {
        'tag': '_adsnt_degas_temperature',
        'type': float
    },
    'adsnt_degas_time': {
        'tag': '_adsnt_degas_time',
        'type': float
    },
    # adsorptive
    'adsorptive_name': {
        'tag': '_adsorptive_name',
        'type': str
    },
    'adsorptive_info': {
        'tag': '_adsorptive_info',
        'type': str
    },
    'adsorptive_inchi': {
        'tag': '_adsorptive_inchi',
        'type': str
    },
    'adsorptive_inchikey': {
        'tag': '_adsorptive_inchikey',
        'type': str
    },
    'adsorptive_cas': {
        'tag': '_adsorptive_cas',
        'type': str
    },
    'adsorptive_smiles': {
        'tag': '_adsorptive_smiles',
        'type': str
    },
    'adsorptive_formula': {
        'tag': '_adsorptive_formula',
        'type': str
    },
    'adsorptive_cross_sectional_area': {
        'tag': '_adsorptive_cross_sectional_area',
        'type': str
    },
    'adsorptive_pressure_saturation': {
        'tag': '_adsorptive_pressure_saturation',
        'type': float
    },
    'adsorptive_molar_mass': {
        'tag': '_adsorptive_molar_mass',
        'type': float
    },
    'adsorptive_kinetic_diameter': {
        'tag': '_adsorptive_kinetic_diameter',
        'type': float
    },
    'adsorptive_quadrupole_moment': {
        'tag': '_adsorptive_quadrupole_moment',
        'type': float
    },
    # `_adsorptive_component_*` is a loop, kept as raw rows by the reader.
    # simulation
    'simltn_code': {
        'tag': '_simltn_code',
        'type': str
    },
    'simltn_date': {
        'tag': '_simltn_date',
        'type': str
    },
    'simltn_size': {
        'tag': '_simltn_size',
        'type': str
    },
    'simltn_forcefield_adsorptive': {
        'tag': '_simltn_forcefield_adsorptive',
        'type': str
    },
    'simltn_forcefield_adsorbent': {
        'tag': '_simltn_forcefield_adsorbent',
        'type': str
    },
    'simltn_input_files': {
        'tag': '_simltn_input_files',
        'type': str
    },
    'simltn_sampling': {
        'tag': '_simltn_sampling',
        'type': str
    },
    'simltn_lot': {
        'tag': '_simltn_lot',
        'type': str
    },
    # digitization
    'digitization_author': {
        'tag': '_digitization_author',
        'type': str
    },
    'digitization_date': {
        'tag': '_digitization_date',
        'type': str
    },
    'digitization_method': {
        'tag': '_digitization_method',
        'type': str
    },
    'digitization_software': {
        'tag': '_digitization_software',
        'type': str
    },
    'digitization_notes': {
        'tag': '_digitization_notes',
        'type': str
    },
    # citation
    'citation_doi': {
        'tag': '_citation_doi',
        'type': str
    },
    'citation_source': {
        'tag': '_citation_source',
        'type': str
    },
    'citation_figure': {
        'tag': '_citation_figure',
        'type': str
    },
    'citation_page': {
        'tag': '_citation_page',
        'type': str
    },
    'citation_url': {
        'tag': '_citation_url',
        'type': str
    },
    # analysis
    'analysis_method': {
        'tag': '_analysis_method',
        'type': str
    },
    'analysis_bet_area': {
        'tag': '_analysis_bet_area',
        'type': float
    },
    'analysis_bet_c_constant': {
        'tag': '_analysis_bet_c_constant',
        'type': float
    },
    'analysis_bet_pressure_range_min': {
        'tag': '_analysis_bet_pressure_range_min',
        'type': float
    },
    'analysis_bet_pressure_range_max': {
        'tag': '_analysis_bet_pressure_range_max',
        'type': float
    },
    'analysis_langmuir_area': {
        'tag': '_analysis_langmuir_area',
        'type': float
    },
    'analysis_langmuir_pressure_range_min': {
        'tag': '_analysis_langmuir_pressure_range_min',
        'type': float
    },
    'analysis_langmuir_pressure_range_max': {
        'tag': '_analysis_langmuir_pressure_range_max',
        'type': float
    },
    'analysis_total_pore_volume': {
        'tag': '_analysis_total_pore_volume',
        'type': float
    },
    'analysis_total_pore_volume_pressure': {
        'tag': '_analysis_total_pore_volume_pressure',
        'type': float
    },
    'analysis_psd_method_name': {
        'tag': '_analysis_psd_method_name',
        'type': str
    },
    'analysis_psd_method_branch': {
        'tag': '_analysis_psd_method_branch',
        'type': str
    },
    'analysis_psd_method_geometry': {
        'tag': '_analysis_psd_method_geometry',
        'type': str
    },
    'analysis_psd_method_details': {
        'tag': '_analysis_psd_method_details',
        'type': str
    },
    # `_analysis_psd_*`/`_analysis_fit_*`/`_analysis_fit_param_*` are loops, see `_LOOP_CATEGORIES_V1P0`.
    # units
    'units_temperature': {
        'tag': '_units_temperature',
        'type': str
    },
    'units_pressure': {
        'tag': '_units_pressure',
        'type': str
    },
    'units_mass': {
        'tag': '_units_mass',
        'type': str
    },
    'units_sorbed_amount': {
        'tag': '_units_sorbed_amount',
        'type': str
    },
    'units_volume': {
        'tag': '_units_volume',
        'type': str
    },
    'units_density': {
        'tag': '_units_density',
        'type': str
    },
    'units_time': {
        'tag': '_units_time',
        'type': str
    },
    'units_molar_mass': {
        'tag': '_units_molar_mass',
        'type': str
    },
    'units_enthalpy': {
        'tag': '_units_enthalpy',
        'type': str
    },
    'units_composition_type': {
        'tag': '_units_composition_type',
        'type': str
    },
    'units_concentration': {
        'tag': '_units_concentration',
        'type': str
    },
    'units_surface_area': {
        'tag': '_units_surface_area',
        'type': str
    },
    'units_pore_volume': {
        'tag': '_units_pore_volume',
        'type': str
    },
    'units_pore_size': {
        'tag': '_units_pore_size',
        'type': str
    },
    'units_kinetic_diameter': {
        'tag': '_units_kinetic_diameter',
        'type': str
    },
    'units_quadrupole_moment': {
        'tag': '_units_quadrupole_moment',
        'type': str
    },
}

# Isotherm types accepted by the AIF 1.0.0 dictionary.
_ISOTHERM_TYPES_v1p0 = {'absolute', 'excess', 'net'}


# Values accepted by the AIF 1.0.0 experimental-method field.
_VALID_METHODS = {
    'volumetric',
    'gravimetric',
    'chromatographic',
    'simulation',
    'other',
    'unspecified',
}

# --- Data loop columns --------------------------------------------------
#
# `afp_column -> aif_suffix`, where the full AIF tag is
# `_adsorp_<suffix>` or `_desorp_<suffix>`.

_LOOP_COLUMNS_LEGACY = {
    'pressure': 'pressure',
    'fugacity': 'fugacity',
    'pressure_saturation': 'p0',
    'amount': 'amount',
    'amount_excess': 'amount_excess',
    'amount_absolute': 'amount_absolute',
    'amount_net': 'amount_net',
    'henry': 'henry',
    'enthalpy': 'enthalpy',
    'molefraction': 'molefraction',
    'selectivity': 'selectivity',
}

_LOOP_COLUMNS_V1P0 = {
    'index': 'index',
    'pressure': 'pressure',
    'fugacity': 'fugacity',
    'pressure_saturation': 'p0',
    'amount': 'amount',
    'amount_excess': 'amount_excess',
    'amount_absolute': 'amount_absolute',
    'amount_net': 'amount_net',
    'enthalpy': 'enthalpy_differential',
    'enthalpy_integral': 'enthalpy_integral',
    'time_elapsed': 'time_elapsed',
    'date_step': 'date_step',
}

# Loop columns carrying text values (e.g. timestamps) instead of numbers.
_LOOP_TEXT_COLUMNS_V1P0 = frozenset({'date_step'})

# Numbered per-component columns, e.g. `_adsorp_amount_component_2`.
_LOOP_COLUMN_PREFIXES_V1P0 = {
    'fugacity_component_': 'fugacity_component_',
    'composition_component_': 'composition_component_',
    'amount_component_': 'amount_component_',
}

# Any data name ending with these is the uncertainty of the base data name.
_UNCERTAINTY_SUFFIXES = ('_uncertainty', '_su')

# Non-isotherm AIF loops, kept as a list of row dicts under the category name.
# Longest first, so e.g. `analysis_fit_param` wins over `analysis_fit`.
_LOOP_CATEGORIES_V1P0 = (
    'adsorptive_component',
    'adsorp_transient',
    'desorp_transient',
    'analysis_fit_param',
    'analysis_fit',
    'analysis_psd',
)


def _metadata_write_aliases(table):
    """Derive the `afp_key -> aif_tag` write table from a unified alias table."""
    return {key: info['tag'] for key, info in table.items()}


def _metadata_write_types(table):
    """Derive the `aif_tag -> type` table for tags written by a version.

    Tags mapped by several keys keep the first declared type.
    """
    types = {}
    for info in table.values():
        types.setdefault(info['tag'], info['type'])
    return types


def _metadata_read_aliases(table, fallback=None):
    """Derive the `aif_tag -> {'key': afp_key, 'type': type}` read table from a unified alias table.

    `fallback`, if given, is an already derived read table (e.g. from an older
    version) whose tags are recognized unless redefined by `table`.
    """
    aliases = dict(fallback or {})
    aliases.update({info['tag']: {'key': key, 'type': info['type']} for key, info in table.items()})
    return aliases


def _loop_read_aliases(table, fallback=None):
    """Derive the `aif_suffix -> afp_column` read table for data loops."""
    aliases = dict(fallback or {})
    aliases.update({suffix: key for key, suffix in table.items()})
    return aliases


_METADATA_READ_LEGACY = _metadata_read_aliases(
    _METADATA_ALIASES_LEGACY, _METADATA_READ_PRERELEASE
)
_LOOP_READ_LEGACY = _loop_read_aliases(_LOOP_COLUMNS_LEGACY)

_SCHEMA_REGISTRY = {
    _AIF_VERSION_LEGACY: {
        'name': 'legacy d546195',
        'metadata_write': _metadata_write_aliases(_METADATA_ALIASES_LEGACY),
        'metadata_read': _METADATA_READ_LEGACY,
        'loop_write': dict(_LOOP_COLUMNS_LEGACY),
        'loop_text': frozenset(),
        'loop_read': _LOOP_READ_LEGACY,
        'loop_read_prefixes': {},
        'loop_categories': (),
        'required': ('_exptl_adsorptive', '_exptl_temperature', '_adsnt_material_id'),
    },
    _AIF_VERSION_V1P0: {
        'name': 'AIF v1.0',
        'metadata_write': _metadata_write_aliases(_METADATA_ALIASES_V1P0),
        'metadata_write_types': _metadata_write_types(_METADATA_ALIASES_V1P0),
        # older tags are still recognized when reading v1.0 (or unversioned) files
        'metadata_read': _metadata_read_aliases(_METADATA_ALIASES_V1P0, _METADATA_READ_LEGACY),
        'loop_write': dict(_LOOP_COLUMNS_V1P0),
        'loop_text': _LOOP_TEXT_COLUMNS_V1P0,
        'loop_read': _loop_read_aliases(_LOOP_COLUMNS_V1P0, _LOOP_READ_LEGACY),
        'loop_read_prefixes': {
            suffix: key
            for key, suffix in _LOOP_COLUMN_PREFIXES_V1P0.items()
        },
        'loop_categories': _LOOP_CATEGORIES_V1P0,
        'required': ('_adsnt_material_name', '_exptl_method'),
    },
}


def normalize_version(value):
    """Return the registered version name, accepting e.g. `1.0.0` for `v1.0`."""
    if value and value not in _SCHEMA_REGISTRY and value in _VERSION_ALIASES:
        return _VERSION_ALIASES[value]
    return value
