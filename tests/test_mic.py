# -*- coding: utf-8 -*-
"""Tests Micromeritics excel parsing."""

import json
from io import BytesIO

import pytest
import xlrd
import xlwt

import adsorption_file_parser as afp
from adsorption_file_parser import mic_excel

from .conftest import DATA_MIC_XL
from .conftest import RECREATE
from .conftest import assert_aif_matches_current_reference


class TestMicromeritics():
    """Test parsing of Micromeritics files."""

    @pytest.mark.parametrize(
        'values, expected',
        [
            ([0.0, 1.0, 2.0, '', ''], [0.0, 1.0, 2.0]),
            ([1.0, 0.0, 2.0, '', ''], [1.0, 0.0, 2.0]),
            ([1.0, 2.0, 0.0], [1.0, 2.0, 0.0]),
            (['', 0.0, 1.0, '', ''], [0.0, 1.0]),
            ([1.0, '', 0.0, 2.0, '', ''], [1.0, 0.0, 2.0]),
            ([''], []),
        ],
    )
    def test_data_column_preserves_zero_and_report_gaps(self, values, expected):
        """Keep zero readings and the final row while tolerating report gaps."""
        workbook = xlwt.Workbook()
        sheet = workbook.add_sheet('data')
        for row, value in enumerate(values, start=3):
            sheet.write(row, 0, value)
        stream = BytesIO()
        workbook.save(stream)
        parsed_sheet = xlrd.open_workbook(file_contents=stream.getvalue()).sheet_by_index(0)

        assert mic_excel._parse_data(parsed_sheet, 0, 0) == expected

    def test_check_preserves_zero_columns_and_omits_empty_optional(self, caplog):
        """Do not remove aligned measurements containing zero."""
        data = {
            'pressure': [0.0, 1.0, 2.0],
            'amount': [10.0, 0.0, 30.0],
            'pressure_saturation': [],
        }
        mic_excel._check({}, data, 'test.xls')

        assert data == {'pressure': [0.0, 1.0, 2.0], 'amount': [10.0, 0.0, 30.0]}
        assert 'pressure_saturation' in caplog.text
        assert 'omitting column' in caplog.text

    def test_read_excel_preserves_zero_pressure_and_loading(self, tmp_path):
        """Retain every aligned measurement when reading a complete report."""
        workbook = xlwt.Workbook()
        sheet = workbook.add_sheet('Isotherm Tabular Report')
        sheet.write(1, 0, 'Micromeritics')
        sheet.write(2, 1, 'test instrument')
        sheet.write(3, 0, 'Sample mass')
        sheet.write(3, 1, '1.0 g')
        sheet.write(10, 0, 'Isotherm Tabular Report')
        for column, header in enumerate(
            ['Relative Pressure (P/Po)', 'Absolute Pressure (kPa)', 'Quantity Adsorbed (mmol/g)']
        ):
            sheet.write(12, column, header)
        for row, values in enumerate(
            [(0.0, 0.0, 10.0), (0.1, 1.0, 0.0), (0.2, 2.0, 30.0)], start=13
        ):
            for column, value in enumerate(values):
                sheet.write(row, column, value)
        path = tmp_path / 'zero-readings.xls'
        workbook.save(str(path))

        _, data = afp.read(path=path, manufacturer='mic', fmt='xl')

        assert data['pressure'] == [0.0, 1.0, 2.0]
        assert data['pressure_relative'] == [0.0, 0.1, 0.2]
        assert data['amount'] == [10.0, 0.0, 30.0]

    @pytest.mark.parametrize('column', ['pressure_relative', 'pressure_saturation'])
    def test_check_pads_short_optional_columns(self, column, caplog):
        """Pad a short optional column with nulls instead of dropping data."""
        data = {'pressure': [1.0, 2.0, 3.0], 'amount': [10.0, 20.0, 30.0]}
        data[column] = [1.0, 2.0]

        mic_excel._check({}, data, 'test.xls')

        assert data[column] == [1.0, 2.0, None]
        assert data['amount'] == [10.0, 20.0, 30.0]
        assert 'padding with 1 missing value' in caplog.text

    def test_check_rejects_long_optional_columns(self):
        """A column longer than the pressure column is a corrupt report."""
        data = {
            'pressure': [1.0, 2.0, 3.0],
            'amount': [10.0, 20.0, 30.0],
            'time_elapsed': [1.0, 2.0, 3.0, 4.0],
        }

        with pytest.raises(afp.ParsingError, match="Column 'time_elapsed' has 4 values"):
            mic_excel._check({}, data, 'test.xls')

    @pytest.mark.parametrize('path', DATA_MIC_XL)
    def test_read_excel_mic(self, path, tmp_path):
        """Test reading of micromeritics report files."""
        # These reports record more elapsed-time readings than pressures, so
        # the extra times have no matching measurement and cannot be padded.
        overlong_reports = {
            'Sample_D.xls': (70, 66),
            'Sample_E.xls': (67, 66),
            'Sample_F.xls': (70, 66),
        }
        if path.name in overlong_reports:
            time_count, pressure_count = overlong_reports[path.name]
            with pytest.raises(
                afp.ParsingError,
                match=f"Column 'time_elapsed' has {time_count} values but pressure has {pressure_count}",
            ):
                afp.read(path=path, manufacturer='mic', fmt='xl')
            return

        meta, data = afp.read(path=path, manufacturer='mic', fmt='xl')
        result_dict = {'meta': meta, 'data': data}

        json_path = path.with_suffix('.json')
        if RECREATE:
            with open(json_path, 'w', encoding='utf8') as file:
                json.dump(result_dict, file, indent=4)

        # test against json
        with open(json_path, 'r', encoding='utf8') as file:
            result_dict_json = json.load(file)

        assert result_dict == result_dict_json

        if meta.get('pressure_mode') in ('relative', 'relative%') and not data.get(
            'pressure_saturation'
        ):
            with pytest.raises(afp.ParsingError, match='requires saturation pressure'):
                afp.write_aif(tmp_path / path.with_suffix('.aif').name, meta, data)
            return

        aif_path = path.with_suffix('.aif')
        if RECREATE:
            afp.write_aif(aif_path, meta, data)

        # test against aif
        aif_new_path = tmp_path / path.with_suffix('.aif').name
        afp.write_aif(aif_new_path, meta, data)
        with open(aif_new_path, 'r', encoding='utf8') as written_file:
            written_content = written_file.read()

        assert_aif_matches_current_reference(written_content, aif_path)
