# -*- coding: utf-8 -*-
"""Tests generic CSV excel parsing."""

import json

import pytest

import adsorption_file_parser as afp

from .conftest import DATA_GENERIC_CSV
from .conftest import RECREATE
from .conftest import assert_aif_matches_current_reference


class TestGeneric():
    """Test parsing of generic files."""

    @pytest.mark.parametrize('path', DATA_GENERIC_CSV)
    def test_read_generic_csv(self, path, tmp_path):
        """Test reading of generic CSV files."""
        meta, data = afp.read(path=path, manufacturer='generic', fmt='csv')
        result_dict = {'meta': meta, 'data': data}
        json_path = path.with_suffix('.json')

        if RECREATE:
            with open(json_path, 'w', encoding='utf8') as file:
                json.dump(result_dict, file, indent=4)

        with open(json_path, 'r', encoding='utf8') as file:
            result_dict_json = json.load(file)

        # Compare the JSON representation so values such as NaN (which are
        # unequal to themselves) don't cause a false failure after round-trip.
        assert json.dumps(result_dict, sort_keys=True) == json.dumps(
            result_dict_json, sort_keys=True
        )

        aif_path = path.with_suffix('.aif')
        if RECREATE:
            afp.write_aif(aif_path, meta, data)

        # test against aif
        aif_new_path = tmp_path / path.with_suffix('.aif').name
        afp.write_aif(aif_new_path, meta, data)
        with open(aif_new_path, 'r', encoding='utf8') as written_file:
            written_content = written_file.read()

        assert_aif_matches_current_reference(written_content, aif_path)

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
