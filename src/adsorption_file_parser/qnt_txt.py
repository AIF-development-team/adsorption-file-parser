# -*- coding: utf-8 -*-
"""Parse Quantachrome txt output files."""
from __future__ import annotations

import re

import adsorption_file_parser.utils.common_utils as util
from adsorption_file_parser.utils import unit_parsing

# Ordered by AIF tag group: audit, exptl, adsnt, adsorptive, analysis,
# instrument, units, then parser-internal keys.
_META_DICT = {
    # audit
    'audit_filename': {
        'text': [],
        'type': 'string',
    },
    # exptl
    'exptl_operator': {
        'text': [],
        'type': 'string',
    },
    'exptl_date': {
        'text': [],
        'type': 'string',
    },
    'exptl_instrument': {
        'text': ('instrument:', ),
        'type': 'string',
    },
    'exptl_temperature': {
        'text': ('bath temp:', 'bath temp.:'),
        'type': 'numeric',
    },
    'exptl_method': {
        'text': [],
        'type': 'string',
    },
    'exptl_measurement_duration': {
        'text': ('analysis time:', ),
        'type': 'numeric',
    },
    'exptl_pressure_tolerance': {
        'text': ('press. tolerance:', ),
        'type': 'string',
    },
    'exptl_equilibration_time': {
        'text': ('equil time:', ),
        'type': 'string',
    },
    'exptl_equilibration_timeout': {
        'text': ('equil timeout:', ),
        'type': 'string',
    },
    'exptl_volume_void_method': {
        'text': ('void vol.:', ),
        'type': 'numeric',
    },
    'exptl_cell_type': {
        'text': ('cell:', 'celltype:'),
        'type': 'string',
    },
    'exptl_cell_id': {
        'text': ('cell id:', ),
        'type': 'string',
    },
    'exptl_run_mode': {
        'text': ('run mode:', ),
        'type': 'string',
    },
    'exptl_date_finished': {
        'text': ('end of run:', ),
        'type': 'datetime',
    },
    'exptl_extended_info': {
        'text': ('extended info:', ),
        'type': 'string',
    },
    # adsnt
    'adsnt_sample_name': {
        'text': [],
        'type': 'string',
    },
    'adsnt_material_name': {
        'text': [],
        'type': 'string',
    },
    'adsnt_sample_mass': {
        'text': ('sample weight:', ),
        'type': 'numeric',
    },
    'adsnt_volume': {
        'text': ('sample volume:', ),
        'type': 'numeric',
    },
    'adsnt_degas_time': {
        'text': ('outgas time:', ),
        'type': 'string',
    },
    'adsnt_degas_temperature': {
        'text': ('outgas temp:', 'outgastemp:', 'outgas temp.:'),
        'type': 'numeric',
    },
    'adsnt_info': {
        'text': [],
        'type': 'string',
    },
    'comment': {
        'text': [],
        'type': 'string',
    },
    # adsorptive
    'adsorptive_name': {
        'text': ('analysis gas:', ),
        'type': 'string',
    },
    'adsorptive_molar_mass': {
        'text': ('molec. wt:', ),
        'type': 'numeric',
    },
    'adsorptive_non_ideality': {
        'text': ('non-ideality:', ),
        'type': 'numeric',
    },
    # analysis
    'analysis_report_operator': {
        'text': [],
        'type': 'string',
    },
    'analysis_report_date': {
        'text': [],
        'type': 'string',
    },
    # instrument
    'instrument_version': {
        'text': ('instrument version:', ),
        'type': 'string',
    },
    # units
    'units_mass': {
        'text': [],
        'type': 'string',
    },
    'units_sorbed_amount': {
        'text': [],
        'type': 'string',
    },
    'units_molar_mass': {
        'text': [],
        'type': 'string',
    },
    'units_time_elapsed': {
        'text': [],
        'type': 'string',
    },
}

_DATA_DICT = {
    'branch': {
        'text': (),
    },
    'pressure': {
        'text': ('press', )
    },
    'pressure_relative': {
        'text': ('p/p0', 'p/po')
    },
    'pressure_saturation': {
        'text': ('p0', 'po')
    },
    'amount': {
        'text': ('volume @ stp', )
    },
    'time_elapsed': {
        'text': ('time', )
    },
    'pressure_tolerance': {
        'text': ('tol', )
    },
    'equilibration_timeout': {
        'text': ('timeout', )
    },
    'equilibration_time': {
        'text': ('equ', 'equlibration')
    },
}


def parse(path):
    """
    Get the isotherm and sample data from a Quantachrome .txt file.

    Parameters
    ----------
    path : str
        Path to the file to be read.

    Returns
    -------
    meta : dict
        Isotherm metadata.
    data : dict
        Isotherm data.
    """

    meta = {}
    head = []
    data = []

    # local for efficiency
    meta_dict = _META_DICT.copy()

    with open(path, 'r', encoding='cp1252') as file:

        # We skip the header
        for _ in range(6):
            file.readline()

        # metadata section
        #
        # first four lines are always the same
        line7 = file.readline()
        vals = find_key_vals_from_keys(line7, ['Operator:', 'Date:', 'Operator:', 'Date:'])
        meta['exptl_operator'] = vals[0]
        meta['exptl_date'] = vals[1]
        meta['analysis_report_operator'] = vals[2]
        meta['analysis_report_date'] = vals[3]

        line8 = file.readline()
        vals = find_key_vals_from_keys(line8, ['Sample ID:', 'Filename:'])
        meta['adsnt_sample_name'] = vals[0]
        meta['adsnt_material_name'] = vals[0]
        meta['audit_filename'] = vals[1]

        line9 = file.readline()
        vals = find_key_vals_from_keys(line9, ['Sample Desc:', 'Comment:'])
        meta['adsnt_info'] = vals[0]
        meta['comment'] = vals[1]

        # next lines are variable
        for line in file:
            # break if we reach the end of the metadata
            if line == '\n':
                break

            components = []
            line_lower = line.lower()
            for key, names in meta_dict.items():
                # pos = line_lower.find(names["text"])
                for text in names['text']:
                    pos = line_lower.find(text)
                    if pos != -1:
                        components.append((pos, key, text))
                        break
            if components:
                components.sort(key=lambda x: x[0])
                vals = find_key_vals_from_position(
                    line,
                    [x[2] for x in components],
                    [x[0] for x in components],
                )
                for x, y in zip(components, vals):
                    meta[x[1]] = y
                    del meta_dict[x[1]]

        # data section
        #
        # data headers
        line = file.readline()
        file_headers = re.split(r'\s{2,}', line.strip())
        file_header_locations = [line.find(' ' + header) + 1 for header in file_headers]
        for h in file_headers:
            txt = next((k for k, v in _DATA_DICT.items() if h.lower() in v['text']), h)
            head.append(txt)

        # skip line
        file.readline()

        # data header units
        line = file.readline()
        all_units = []
        stated_units = re.split(r'\s{2,}', line.strip())
        for loc in file_header_locations:
            unit = None
            if loc < len(line):
                if not line[loc:loc + 8].isspace():
                    unit = stated_units.pop(0)
            all_units.append(unit)

        # skip line
        file.readline()

        # data
        line = file.readline()
        while line:
            data.append(list(map(float, line.split())))
            line = file.readline()

    # Elaborate and clarify some metadata
    mass, mass_unit = meta['adsnt_sample_mass'].split()
    temp, temp_unit = meta['exptl_temperature'].split()
    mass, temp = map(float, (mass, temp))

    # takes care of pressure, loading and other units
    meta['adsnt_sample_mass'] = mass
    meta['units_mass'] = mass_unit
    meta['adsnt_basis'] = unit_parsing.find_adsorbent_basis(mass_unit)
    mw = meta.get('adsorptive_molar_mass')
    if isinstance(mw, str) and ' ' in mw.strip():
        mw_value, mw_unit = mw.strip().rsplit(' ', 1)
        meta['adsorptive_molar_mass'] = float(mw_value.replace(',', '.'))
        meta['units_molar_mass'] = mw_unit
    meta['exptl_temperature'] = temp
    meta['units_temperature'] = unit_parsing.parse_temperature_unit(temp_unit)
    for i, h in enumerate(head):
        if h == 'pressure_relative':
            meta['units_pressure'] = None
        elif h == 'pressure':
            meta['units_pressure'] = all_units[i]
        elif h == 'amount':
            meta['units_sorbed_amount'] = all_units[i]
        else:
            meta[h + '_unit'] = all_units[i]
    if meta.get('time_elapsed_unit'):
        meta['units_time_elapsed'] = meta.pop('time_elapsed_unit')
    if meta['units_pressure'] is None:
        meta['pressure_mode'] = "relative"
    else:
        meta['pressure_mode'] = "absolute"

    meta["original_pressure_string"] = meta['units_pressure']  # TODO discuss unit parsing
    meta["original_loading_string"] = meta['units_sorbed_amount']  # TODO discuss unit parsing

    if meta['units_sorbed_amount'] in ['cc']:
        meta['units_sorbed_amount'] += '(STP)'
    meta['sorbed_amount_basis'] = unit_parsing.find_sorbed_amount_basis(meta['units_sorbed_amount'])

    if meta.get('exptl_date'):
        meta['exptl_date'] = util.handle_string_date(meta['exptl_date'])

    meta['exptl_method'] = 'volumetric'

    # Manufacturer-specific keys are namespaced at parse time; the writer
    # stays agnostic of manufacturer key provenance.
    util.namespace_unknown_keys(meta, _META_DICT, '_qnt_')

    # pack data
    data = dict(zip(head, map(lambda *x: list(x), *data)))

    return meta, data


def find_key_vals_from_position(line, keys, poss):
    """Find keys of successive key-val pairs, knowing the key position"""
    vals = []
    for i, (key, pos) in enumerate(zip(keys, poss)):
        try:
            vals.append(line[pos + len(key):poss[i + 1]].strip())
        except IndexError:
            vals.append(line[pos + len(key):].strip())
    return vals


def find_key_vals_from_keys(line, keys):
    """Find keys of successive key-val pairs, not knowing the key position"""
    vals = []
    for key in keys:
        start = line.find(key)
        if start != 0:
            vals.append(line[:start].strip())
        line = line[start + len(key):]
    vals.append(line.strip())
    return vals
