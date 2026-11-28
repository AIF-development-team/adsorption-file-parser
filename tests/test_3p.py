# -*- coding: utf-8 -*-
"""Tests 3P excel parsing."""

import io
import json

import openpyxl
import pytest

import adsorption_file_parser as afp

from .conftest import DATA_3P_XL
from .conftest import DATA_3P_XML
from .conftest import RECREATE
from .conftest import write_and_compare_aif

# The source workbooks are read once and their bytes cached; each parametrized
# case loads a fresh workbook from the cached bytes so appended temperature
# rows never leak between cases.
_ORIGINAL_WORKBOOK_BYTES = {}


def _prepared_workbook(path, temperature, unit):
    """Load `path` once, then return a fresh workbook with the rows appended."""
    key = str(path)
    if key not in _ORIGINAL_WORKBOOK_BYTES:
        _ORIGINAL_WORKBOOK_BYTES[key] = path.read_bytes()

    workbook = openpyxl.load_workbook(io.BytesIO(_ORIGINAL_WORKBOOK_BYTES[key]))
    sheet = workbook['Info'] if 'Info' in workbook.sheetnames else workbook['Summary']
    sheet.append(['Temperature', temperature])
    if unit is not None:
        sheet.append(['Temperature unit', unit])
    return workbook


class Test3P():
    """Test parsing of 3p files"""

    @pytest.mark.parametrize('path', DATA_3P_XL)
    @pytest.mark.parametrize(
        'temperature, unit',
        [(87.0, None), (0.0, 'C'), ('87,0', 'K')],
    )
    def test_read_excel_3p(self, path, tmp_path, temperature, unit):
        """Test reading of 3P report files."""
        with pytest.raises(
            afp.ParsingError, match='does not contain a measurement temperature'
        ):
            afp.read(path=path, manufacturer='3p', fmt='xl')

        workbook = _prepared_workbook(path, temperature, unit)
        source_path = tmp_path / path.name
        workbook.save(source_path)
        workbook.close()
        meta, data = afp.read(path=source_path, manufacturer='3p', fmt='xl')
        json_path = path.with_suffix('.json')

        if RECREATE:
            with open(json_path, 'w', encoding='utf8') as file:
                json.dump({'meta': meta, 'data': data}, file, indent=4)

        with open(json_path, 'r', encoding='utf8') as file:
            result_dict_json = json.load(file)

        # The reference records the canonical 87 K parametrization; the other
        # injected temperatures must land on the same parsed values.
        result_dict_json['meta']['exptl_temperature'] = float(
            str(temperature).replace(',', '.')
        )
        result_dict_json['meta']['units_temperature'] = '°C' if unit == 'C' else 'K'
        assert json.dumps({'meta': meta, 'data': data}, sort_keys=True) == json.dumps(
            result_dict_json, sort_keys=True
        )

        aif_path = path.with_suffix('.aif')
        # test against aif; the reference AIF is written with the canonical
        # 87.0 K parametrization, so other injected temperatures skip it.
        if temperature == 87.0 and unit is None:
            write_and_compare_aif(tmp_path, meta, data, aif_path)

    @pytest.mark.parametrize('temperature', ['invalid', float('inf'), float('nan')])
    def test_read_excel_3p_rejects_invalid_temperature(self, tmp_path, temperature):
        """Reject malformed or non-finite source temperatures."""
        workbook = openpyxl.Workbook()
        workbook.active.title = 'Info'
        workbook.active.append(['Temperature', str(temperature)])
        path = tmp_path / 'invalid-temperature.xlsx'
        workbook.save(path)
        workbook.close()

        with pytest.raises(afp.ParsingError, match='temperature'):
            afp.read(path=path, manufacturer='3p', fmt='xl')

    @pytest.mark.parametrize('path', DATA_3P_XML)
    def test_read_xml_3p(self, path):
        """Test reading of 3P xml (.jwgbt) files."""
        meta, data = afp.read(path=path, manufacturer='3p', fmt='jwgbt')
        result_dict = {'meta': meta, 'data': data}
        json_path = path.with_name(path.stem + '_xml.json')

        if RECREATE:
            with open(json_path, 'w', encoding='utf8') as file:
                json.dump(result_dict, file, indent=4)

        with open(json_path, 'r', encoding='utf8') as file:
            result_dict_json = json.load(file)

        assert json.dumps(result_dict, sort_keys=True) == json.dumps(
            result_dict_json, sort_keys=True
        )
