# -*- coding: utf-8 -*-
"""Tests generic CSV excel parsing."""

import pytest

import adsorption_file_parser as afp

from .conftest import DATA_GENERIC_CSV
from .conftest import read_parse_compare


class TestGeneric():
    """Test parsing of generic files."""

    @pytest.mark.parametrize('path', DATA_GENERIC_CSV)
    def test_read_generic_csv(self, path, tmp_path):
        """Test reading of generic CSV files."""
        read_parse_compare(tmp_path, path, 'generic', 'csv')

    @pytest.mark.parametrize('path', DATA_GENERIC_CSV)
    def test_read_generic_csv_emits_amount(self, path):
        """The sorbed amount is exposed as `amount`, never `loading`."""
        _, data = afp.read(path=path, manufacturer='generic', fmt='csv')

        assert 'amount' in data
        assert 'loading' not in data

    def test_read_generic_csv_pads_short_row(self, tmp_path, caplog):
        """A short row keeps its column and records the gap as a null."""
        path = tmp_path / 'short.csv'
        path.write_text(
            '_adsorptive_name,N2\n'
            '_exptl_temperature,77\n'
            '_units_temperature,K\n'
            '_units_pressure,kPa\n'
            '_units_sorbed_amount,mmol/g\n'
            'data\n'
            'pressure,loading\n'
            '1.0,2.0\n'
            '2.0\n',
            encoding='utf8',
        )

        _, data = afp.read(path=path, manufacturer='generic', fmt='csv')

        assert data['pressure'] == [1.0, 2.0]
        assert data['amount'] == [2.0, None]
        assert 'padding with missing values' in caplog.text

    def test_read_generic_csv_from_string(self):
        """A CSV passed as a string parses the same as a file."""
        path = DATA_GENERIC_CSV[0]
        content = path.read_text(encoding='utf8')

        from_file = afp.read(path=path, manufacturer='generic', fmt='csv')
        from_string = afp.read(path=content, manufacturer='generic', fmt='csv')

        assert from_string == from_file

    def test_read_generic_csv_malformed_metadata_raises(self, tmp_path):
        """A metadata line without a value raises a line-numbered error."""
        path = tmp_path / 'bad-meta.csv'
        path.write_text(
            '_adsorptive_name\n'
            'data\n'
            'pressure,loading\n'
            '1.0,2.0\n',
            encoding='utf8',
        )

        with pytest.raises(afp.ParsingError, match='line'):
            afp.read(path=path, manufacturer='generic', fmt='csv')

    def test_read_generic_csv_overlong_row_raises(self, tmp_path):
        """A row longer than the header is a corrupt file."""
        path = tmp_path / 'long.csv'
        path.write_text(
            '_adsorptive_name,N2\n'
            'data\n'
            'pressure,loading\n'
            '1.0,2.0,3.0\n',
            encoding='utf8',
        )

        with pytest.raises(afp.ParsingError, match='has 3 values'):
            afp.read(path=path, manufacturer='generic', fmt='csv')

    def test_read_generic_csv_bad_source_raises(self):
        """A non-path, non-string source raises ParsingError."""
        with pytest.raises(afp.ParsingError, match='Could not parse CSV'):
            afp.read(path=object(), manufacturer='generic', fmt='csv')

    def test_read_generic_csv_date_metadata(self, tmp_path):
        """A date-typed metadata field is parsed into an ISO date-time."""
        path = tmp_path / 'dated.csv'
        path.write_text(
            '_adsorptive_name,N2\n'
            '_exptl_date,2020-01-02\n'
            'data\n'
            'pressure,loading\n'
            '1.0,2.0\n',
            encoding='utf8',
        )

        meta, _ = afp.read(path=path, manufacturer='generic', fmt='csv')

        assert meta['exptl_date'] == '2020-01-02T00:00:00'

    def test_read_generic_csv_invalid_method_falls_back(self, tmp_path, caplog):
        """An unknown method resets to 'unspecified' with a warning."""
        path = tmp_path / 'method.csv'
        path.write_text(
            '_exptl_method,telepathy\n'
            'data\n'
            'pressure,loading\n'
            '1.0,2.0\n',
            encoding='utf8',
        )

        meta, _ = afp.read(path=path, manufacturer='generic', fmt='csv')

        assert meta['exptl_method'] == 'unspecified'
        assert 'Invalid method' in caplog.text
