"""
Parse to and from a CSV string/file format for isotherms.

The _parser_version variable documents any changes to the format,
and is used to check for any deprecations.

"""
from __future__ import annotations

from io import StringIO

import adsorption_file_parser.utils.common_utils as util
from adsorption_file_parser import ParsingError
from adsorption_file_parser import logger
from adsorption_file_parser.aif._schema import _VALID_METHODS

_parser_version = "2.0"

_META_DICT = {
    'adsorptive_name': {
        'text': ('_adsorptive_name', '_exptl_adsorptive'),
        'type': 'string',
    },
    'adsnt_material_name': {
        'text': ('_adsnt_material_name', '_adsnt_material_id', ),
        'type': 'string',
    },
    'adsnt_sample_name': {
        'text': ('_adsnt_sample_name', '_adsnt_sample_id'),
        'type': 'string',
    },
    'exptl_temperature': {
        'text': ('_exptl_temperature', ),
        'type': 'numeric',
    },
    'adsnt_sample_mass': {
        'text': ('_adsnt_sample_mass', ),
        'type': 'numeric',
    },
    'adsnt_degas_time': {
        'text': ('_adsnt_degas_time', ),
        'type': 'string',
    },
    'adsnt_degas_temperature': {
        'text': ('_adsnt_degas_temperature', ),
        'type': 'numeric',
    },
    'units_temperature': {
        'text': ('_units_temperature', ),
        'type': 'string',
    },
    'units_pressure': {
        'text': ('_units_pressure', ),
        'type': 'string',
    },
    'units_mass': {
        'text': ('_units_mass', ),
        'type': 'string',
    },
    'units_sorbed_amount': {
        'text': ('_units_sorbed_amount', '_units_loading'),
        'type': 'string',
    },
    'sorbed_amount_basis': {
        'text': ('_basis_loading', ),
        'type': 'string',
    },
    'adsnt_basis': {
        'text': ('_basis_material', ),
        'type': 'string',
    },
    'pressure_mode': {
        'text': ('_mode_pressure', ),
        'type': 'string',
    },
    'citation_institution': {
        'text': ('_exptl_source_laboratory', '_citation_institution'),
        'type': 'string',
    },
    'digitization_author': {
        'text': ('_exptl_digitizer', '_digitization_author'),
        'type': 'string',
    },
    'exptl_operator': {
        'text': ('_exptl_operator', ),
        'type': 'string',
    },
    'exptl_method': {
        'text': ('_exptl_method', ),
        'type': 'string',
    },
    'exptl_date': {
        'text': ('_exptl_date', '_digitization_date'),
        'type': 'date',
    },
}


def parse(str_or_path, separator=','):
    """
    Load an isotherm from a CSV file.

    Parameters
    ----------
    str_or_path : str
        The isotherm in a CSV string format or a path
        to where one can be read.
    separator : str, optional
        Separator used int the csv file. Defaults to `,`.
    isotherm_parameters :
        Any other options to be overridden in the isotherm creation.

    Returns
    -------
    Isotherm
        The isotherm contained in the csv string or file.

    """
    try:
        with open(str_or_path, encoding='utf-8') as f:
            raw_csv = StringIO(f.read())
    except (OSError, TypeError, ValueError):
        try:
            if not isinstance(str_or_path, str):
                raise TypeError('not a path or a string')
            raw_csv = StringIO(str_or_path)
        except Exception as err:
            raise ParsingError(
                "Could not parse CSV isotherm. "
                "The `str_or_path` is invalid or does not exist. "
            ) from err

    meta = {}
    head = []
    data = []

    # local for efficiency
    meta_dict = _META_DICT.copy()

    # metadata section
    #
    for line in raw_csv:
        # break if we reach the end of the metadata
        if line.startswith('data') or line == "":
            break

        try:
            values = line.strip().split(sep=separator)
            key, val = values[:2]  # just in case the CSV contains empty vals
            try:
                key = util.search_key_in_def_dict(key, meta_dict)
            except StopIteration:
                if val:
                    key = key.replace(' ', '_')
                    meta[key] = val
                continue

            tp = meta_dict[key]['type']

            if tp == 'date':
                meta[key] = util.handle_string_date(val)
            else:  # assume numeric/string
                meta[key] = util.cast_string(val)

            del meta_dict[key]  # delete for efficiency

        except Exception as err:
            raise ParsingError(
                "Could not parse CSV isotherm. "
                f"The format may be wrong, check for errors in line {line}."
            ) from err

    # version check
    version = meta.pop("_parser_version", None)
    if not version or float(version) < float(_parser_version):
        logger.warning(
            f"The file version is {version} while the parser uses version {_parser_version}. "
            "Strange things might happen, so double check your data."
        )

    # check method
    method = meta.get('exptl_method', None)
    if method is not None and method not in _VALID_METHODS:
        meta['exptl_method'] = 'unspecified'
        logger.warning(
            f"Invalid method '{method}' specified in the metadata. "
            "Setting it to 'unspecified'."
        )

    # data section
    #
    # data headers
    line = raw_csv.readline()
    head = [str.strip(s) for s in line.strip().split(separator)]

    # data
    line = raw_csv.readline()
    while line:
        data.append(line.strip().split(separator))
        line = raw_csv.readline()

    # Pack data. A short row is padded with nulls so the column is kept and
    # the gap is explicit. A trailing empty field is a row terminator, not an
    # extra value, so it is dropped before the length is checked.
    columns = [[] for _ in head]
    for row in data:
        while row and row[-1] == '':
            row.pop()
        if len(row) < len(head):
            logger.warning(
                "Row %r has %d of %d columns; padding with missing values.",
                row, len(row), len(head)
            )
            row = row + [None] * (len(head) - len(row))
        elif len(row) > len(head):
            raise ParsingError(
                f"Row {row!r} has {len(row)} values but the header has "
                f"{len(head)}."
            )
        for column, value in zip(columns, row):
            column.append(value)
    data = dict(zip(head, columns))

    # process isotherm branches if they exist
    for col in data:
        if col == 'branch':
            data['branch'] = [0 if s == 'ads' else 1 for s in data['branch']]
        else:
            data[col] = [
                None if s is None or s == '' else float(s) for s in data[col]
            ]

    # The sorbed amount is always exposed as `amount`, whatever the source
    # column was called.
    if 'loading' in data:
        data['amount'] = data.pop('loading')

    # Generic formats should have underscore removed.
    for key in list(meta.keys()):
        if key.startswith('_'):
            new_key = key[1:]
            meta[new_key] = meta.pop(key)

    return meta, data
