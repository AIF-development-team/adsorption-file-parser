# -*- coding: utf-8 -*-
"""Parse SMS DVS (.xlsx) output files."""
from __future__ import annotations

import dateutil.parser
import openpyxl

from adsorption_file_parser.utils import common_utils as util
from adsorption_file_parser.utils.unit_parsing import parse_temperature_string

# Ordered by AIF tag group: exptl, adsnt, adsorptive, instrument, units,
# then parser-internal keys.
_META_DICT = {
    # exptl
    'exptl_operator': {
        'text': ('user name:', ),
        'type': 'string',
        'xl_ref': (0, 1)
    },
    'exptl_date': {
        'text': ('raw data file created:', ),
        'type': 'date',
        'xl_ref': (0, 1)
    },
    'exptl_temperature': {
        'text': [],
        'type': 'numeric',
    },
    'exptl_method': {
        'text': [],
        'type': 'string',
    },
    'exptl_data_save_interval': {
        'text': ('data saving interval [seconds]:', ),
        'type': 'numeric',
        'xl_ref': (0, 1)
    },
    # adsnt
    'adsnt_sample_name': {
        'text': ('sample name:', ),
        'type': 'string',
        'xl_ref': (0, 1)  # row, column
    },
    'adsnt_material_name': {
        'text': [],
        'type': 'string',
    },
    'adsnt_sample_mass': {
        'text': ('ref. mass', ),
        'type': 'numeric',
        'xl_ref': (0, 1)
    },
    'adsnt_sample_mass_before_degas': {
        'text': ('initial mass [mg]:', ),  # TODO not only mg?
        'type': 'numeric',
        'xl_ref': (0, 1)
    },
    'adsnt_info': {
        'text': ('sample description:', ),
        'type': 'string',
        'xl_ref': (0, 1)
    },
    'adsnt_basis': {
        'text': [],
        'type': 'string',
    },
    # adsorptive
    'adsorptive_name': {
        'text': ('vapour:', ),
        'type': 'string',
        'xl_ref': (0, 1)
    },
    'adsorptive_pressure_saturation': {
        'text': ('vapour pressure [torr]:', ),
        'type': 'numeric',
        'xl_ref': (0, 1)
    },
    # instrument
    'instrument_file_version': {
        'text': ('file version:', ),
        'type': 'string',
        'xl_ref': (0, 1)
    },
    'instrument_sequence_name': {
        'text': ('sequence name:', ),
        'type': 'string',
        'xl_ref': (0, 1)
    },
    'instrument_sequence_creation_date': {
        'text': ('sequence created:', ),
        'type': 'date',
        'xl_ref': (0, 1)
    },
    'instrument_method_name': {
        'text': ('method name:', ),
        'type': 'string',
        'xl_ref': (0, 1)
    },
    'instrument_method_creation_date': {
        'text': ('method created:', ),
        'type': 'date',
        'xl_ref': (0, 1)
    },
    'instrument_method_modified': {
        'text': ('method modified:', ),
        'type': 'numeric',
        'xl_ref': (0, 1)
    },
    'instrument_sample_number': {
        'text': ('sample number:', ),
        'type': 'numeric',
        'xl_ref': (0, 1)
    },
    'instrument_control_mode': {
        'text': ('control mode', ),
        'type': 'string',
        'xl_ref': (0, 1)
    },
    'instrument_material_mass_determination': {
        'text': ('ref. mass option', ),
        'type': 'string',
        'xl_ref': (0, 1)
    },
    'instrument_imported_by_dll': {
        'text': ('importbydllseries', ),
        'type': 'string',
        'xl_ref': (0, 1)
    },
    # units
    'units_temperature': {
        'text': [],
        'type': 'string',
    },
    'units_mass': {
        'text': [],
        'type': 'string',
    },
    'units_pressure': {
        'text': [],
        'type': 'string',
    },
    'units_sorbed_amount': {
        'text': [],
        'type': 'string',
    },
    # parser-internal
    'pressure_mode': {
        'text': [],
        'type': 'string',
    },
    'sorbed_amount_basis': {
        'text': [],
        'type': 'string',
    },
}

_DATA_DICT = {
    'branch': {
        'text': (),
    },
    'pressure_target': {
        'text': (),
    },
    'pressure_actual_ads': {
        'text': (),
    },
    'amount_ads': {
        'text': (),
    },
    'pressure_actual_des': {
        'text': (),
    },
    'amount_des': {
        'text': (),
    },
    'pressure': {
        'text': (),
    },
    'amount': {
        'text': (),
    },
}


def parse(path):
    """
    Parse an xlsx file analysed through SMS DVS software
    to obtain the isotherm.

    Parameters
    ----------
    path: str
        The location of a processed isotherm in Excel.

    Returns
    -------
    meta : dict
        Isotherm metadata.
    data : dict
        Isotherm data.
    """
    meta = {}
    data = {}

    # open the workbook
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)

    # local for efficiency
    meta_dict = _META_DICT.copy()

    # First get metadata/kinetics
    rawdata_sheet = workbook['DVS Data']
    # we know data is left-aligned
    # so we only iterate rows
    for row in rawdata_sheet.rows:

        # if first cell is not filled -> blank row
        cell_value = row[0]
        if not cell_value.value:
            continue

        # We do not take kinetics for the moment
        if cell_value.value == 'Time [minutes]':  # If "kinetic data" section
            break

        key = cell_value.value.lower()
        try:
            key = util.search_key_in_def_dict(key, meta_dict)
        except StopIteration:
            continue

        ref = meta_dict[key]['xl_ref']
        tp = meta_dict[key]['type']

        # handle different data types
        val = rawdata_sheet.cell(cell_value.row + ref[0], cell_value.column + ref[1]).value
        if val == '':
            meta[key] = None
        elif tp == 'numeric':
            meta[key] = val
        elif tp == 'string':
            meta[key] = util.handle_excel_string(val)
        elif tp == 'date':
            meta[key] = _handle_dvs_date(val)

        del meta_dict[key]  # delete for efficiency

    # Then get data and some remaining metadata
    book = None
    if 'Iso Report' in workbook:
        book = 'Iso Report'
    elif 'Iso Report (Torr)' in workbook:
        book = 'Iso Report (Torr)'
    else:
        raise Exception('Could not find a processed isotherm in the file.')

    iso_sheet = workbook[book]

    # data is randomly distributed
    # all has to be iterated
    for row in iso_sheet.rows:
        for cell in row:
            if not cell.value:
                continue

            if cell.value == 'Temp:':
                temp = iso_sheet.cell(cell.row, cell.column + 1).value
                comp = temp.split()
                meta['exptl_temperature'] = float(comp[0])
                meta['units_temperature'] = parse_temperature_string(comp[1])

            elif cell.value == 'Cycle 1':
                head, unit = _parse_header(iso_sheet, cell.row - 2, cell.column + 1)
                meta.update(unit)
                data = _parse_data(iso_sheet, cell.row, head)
                data = _sort_data(data, head)

                # TODO other cycles
                # Finished for now
                break

    # Set extra metadata
    meta['units_mass'] = 'mg'
    meta['adsnt_basis'] = 'mass'
    meta['adsnt_material_name'] = meta.get('adsnt_sample_name')
    meta['exptl_method'] = 'gravimetric'

    # Manufacturer-specific keys are namespaced at parse time; the writer
    # stays agnostic of manufacturer key provenance.
    util.namespace_unknown_keys(meta, _META_DICT, '_smsdvs_')

    return meta, data


def _parse_header(sheet, row, col):
    """
    Parse a header DVS header.

    Starts at the upper left corner (at "Target").

    """

    headers = {}
    units = {}

    # determine pressure mode
    pressure_mode = sheet.cell(row + 1, col).value
    if pressure_mode == '% P/Po':
        units['pressure_mode'] = 'relative%'
        units['units_pressure'] = None
    elif pressure_mode == 'Pres.':
        units['pressure_mode'] = 'absolute'
        units['units_pressure'] = 'torr'
    headers['pressure_target'] = col

    # determine target/actual display
    pressure_output = sheet.cell(row, col + 1).value
    if pressure_output == 'Actual':
        headers['pressure_actual_ads'] = col + 1
        headers['amount_ads'] = col + 2
        headers['pressure_actual_des'] = col + 3
        headers['amount_des'] = col + 4
    else:
        headers['amount_ads'] = col + 1
        headers['amount_des'] = col + 2

    # TODO does this change?
    units['sorbed_amount_basis'] = 'percent'
    units['units_sorbed_amount'] = None

    return headers, units


def _parse_data(sheet, row, head):
    """Return start and stop points for adsorption and desorption."""

    data = {k: [] for k in head}

    # pressure_target column
    col = head['pressure_target']
    while True:
        text = sheet.cell(row, col).value
        if text is None:
            break

        rowdata = sheet[row]
        for key, kcol in head.items():
            data[key].append(rowdata[kcol - 1].value)

        row += 1

    return data


def _sort_data(data, head):

    ds = {}
    ds['branch'] = ([0] * len(data['pressure_target']) + [1] * len(data['pressure_target']))
    ds['amount'] = (data['amount_ads'] + data['amount_des'][::-1])

    if 'pressure_actual_ads' in head:
        ds['pressure_target'] = data['pressure_target'] + data['pressure_target'][::-1]
        ds['pressure'] = data['pressure_actual_ads'] + data['pressure_actual_des'][::-1]
    else:
        ds['pressure'] = data['pressure_target'] + data['pressure_target'][::-1]

    # Remove points where either the pressure or the loading is missing, so a
    # gap in one column cannot leave a half-populated point behind.
    indices = [
        i for i in range(len(ds['pressure']))
        if ds['pressure'][i] is None or ds['amount'][i] is None
    ]

    # remove empty data
    indices = indices[::-1]
    for v in ds.values():
        for index in indices:
            del v[index]

    return ds


def _handle_dvs_date(text):
    if text == 'N/A':
        return None
    return dateutil.parser.parse(text.replace(' UTC ', '')).isoformat()
