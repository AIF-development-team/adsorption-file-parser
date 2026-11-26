# -*- coding: utf-8 -*-
"""Tests 3P excel parsing."""

import json

import openpyxl
import pytest

import adsorption_file_parser as afp

from .conftest import DATA_3P_XL
from .conftest import DATA_3P_XML
from .conftest import RECREATE
from .conftest import assert_aif_matches_current_reference


class Test3P():
    """Test parsing of 3p files"""

    @pytest.mark.parametrize('path', DATA_3P_XL)
    @pytest.mark.parametrize(
        'temperature, unit',
        [(87.0, None), (0.0, 'C'), ('87,0', 'K')],
    )
    def test_read_excel_3p(self, path, tmp_path, temperature, unit):
        """Test reading of 3P report files."""
        with pytest.raises(afp.ParsingError, match='does not contain a measurement temperature'):
            afp.read(path=path, manufacturer='3p', fmt='xl')

        workbook = openpyxl.load_workbook(path)
        sheet = workbook['Info'] if 'Info' in workbook.sheetnames else workbook['Summary']
        sheet.append(['Temperature', temperature])
        if unit is not None:
            sheet.append(['Temperature unit', unit])
        source_path = tmp_path / path.name
        workbook.save(source_path)
        workbook.close()
        meta, data = afp.read(path=source_path, manufacturer='3p', fmt='xl')
        result_dict = {'meta': meta, 'data': data}
        json_path = path.with_suffix('.json')

        if RECREATE:
            with open(json_path, 'w', encoding='utf8') as file:
                json.dump(result_dict, file, indent=4)

        with open(json_path, 'r', encoding='utf8') as file:
            result_dict_json = json.load(file)

        result_dict_json['meta']['exptl_temperature'] = float(str(temperature).replace(',', '.'))
        result_dict_json['meta']['units_temperature'] = '°C' if unit == 'C' else 'K'
        assert result_dict == result_dict_json

        aif_path = path.with_suffix('.aif')
        # test against aif; the reference AIF is written with the canonical
        # 87.0 K parametrization, so other injected temperatures skip it.
        if temperature == 87.0 and unit is None:
            aif_new_path = tmp_path / path.with_suffix('.aif').name
            afp.write_aif(aif_new_path, meta, data)
            with open(aif_new_path, 'r', encoding='utf8') as written_file:
                written_content = written_file.read()

            if RECREATE:
                with open(aif_path, 'w', encoding='utf8') as reference_file:
                    reference_file.write(written_content)

            assert_aif_matches_current_reference(written_content, aif_path)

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

        assert result_dict == result_dict_json
