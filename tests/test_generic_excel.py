# -*- coding: utf-8 -*-
"""Tests generic CSV excel parsing."""

import pytest

import adsorption_file_parser as afp

from .conftest import DATA_GENERIC_EXCEL
from .conftest import read_parse_compare


class TestGeneric():
    """Test parsing of generic excel files."""

    @pytest.mark.parametrize('path', DATA_GENERIC_EXCEL)
    def test_read_generic_excel(self, path, tmp_path):
        """Test reading of generic excel files."""
        read_parse_compare(tmp_path, path, 'generic', 'xls')

    @pytest.mark.parametrize('path', DATA_GENERIC_EXCEL)
    def test_read_generic_excel_emits_amount(self, path):
        """The sorbed amount is exposed as `amount`, never `loading`."""
        _, data = afp.read(path=path, manufacturer='generic', fmt='xls')

        assert 'amount' in data
        assert 'loading' not in data

    def test_read_generic_excel_keeps_text_column(self, tmp_path):
        """An extra text column keeps its text instead of failing float()."""
        import xlwt

        workbook = xlwt.Workbook()
        sheet = workbook.add_sheet('data')
        sheet.write(0, 0, 'Isotherm type')
        sheet.write(0, 1, 'data')
        sheet.write(1, 0, 'pressure')
        sheet.write(1, 1, 'loading')
        sheet.write(1, 2, 'note')
        sheet.write(2, 0, 1.0)
        sheet.write(2, 1, 2.0)
        sheet.write(2, 2, 'a')
        sheet.write(3, 0, 2.0)
        sheet.write(3, 1, 3.0)
        sheet.write(3, 2, 'b')
        path = tmp_path / 'text-column.xls'
        workbook.save(str(path))

        _, data = afp.read(path=path, manufacturer='generic', fmt='xls')

        assert data['note'] == ['a', 'b']
        assert data['amount'] == [2.0, 3.0]
