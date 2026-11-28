# -*- coding: utf-8 -*-
"""Tests various BEL file read."""

import json
from pathlib import Path

import pytest

import adsorption_file_parser as afp
from adsorption_file_parser.bel_common import _normalise_bel_meta

from .conftest import DATA_BEL
from .conftest import DATA_BEL_CSV
from .conftest import DATA_BEL_XL
from .conftest import RECREATE
from .conftest import assert_aif_matches_current_reference


def test_normalise_bel_meta_keeps_full_unit_string():
    """Unit-bearing BEL metadata keeps its unit and is always namespaced."""
    meta = {
        'instrument_temperature_manifold': '25.0000 C',
        'adsorptive_cross_sectional_area': '0.1620 nm^2',
        'analysis_bet_area': 'not-a-number',
        'unknown_bel_key': 'value',
    }

    _normalise_bel_meta(meta)

    assert meta['instrument_temperature_manifold'] == '25.0000 C'
    assert meta['adsorptive_cross_sectional_area'] == '0.1620 nm^2'
    # A non-numeric value must not abort namespacing of the remaining keys.
    assert meta['_bel_unknown_bel_key'] == 'value'


def test_read_bel_jpn_file_without_lang_option():
    """A Shift-JIS file is detected even when `lang` is left at its default."""
    path = Path('./tests/data/bel/Asch065B_C2H6_298K_Exp190327a_jis.csv')

    meta, data = afp.read(path=path, manufacturer='bel', fmt='csv')

    assert meta['instrument_serialnumber'] == '00508'
    assert data['pressure']


def test_read_bel_jpn_dat_without_lang_option():
    """A Shift-JIS .DAT file decodes without an explicit `lang`."""
    path = Path('./tests/data/bel/200819-2_jis.DAT')

    meta, data = afp.read(path=path, manufacturer='bel', fmt='dat')

    assert data['pressure']


def test_read_bel_csv_with_custom_separator(tmp_path):
    """A non-comma separator is honoured in both the header and data rows."""
    source = Path('./tests/data/bel/DUT-13-CH4-190K.csv')
    converted = source.read_bytes().decode('iso-8859-1').replace(',', ';')
    path = tmp_path / 'semicolon.csv'
    path.write_bytes(converted.encode('iso-8859-1'))

    meta, data = afp.read(path=path, manufacturer='bel', fmt='csv', separator=';')

    assert len(data['pressure']) == 89
    assert meta['instrument_serialnumber']


class TestBEL():
    """Test parsing of BEL files"""

    @pytest.mark.parametrize(
        'section, expected_error',
        [
            ('adsorption', 'adsorption'),
            ('desorption', 'desorption'),
        ],
    )
    def test_truncated_bel_dat_requires_section_terminator(
        self, tmp_path, section, expected_error
    ):
        """Raise a parsing error if a data section reaches EOF before its terminator."""
        header = '"No."\t"Pe/kPa"\t"P0/kPa"\t"V/ml(STP) g-1"\n'
        row = '1\t1.0\t100.0\t0.5\n'
        content = 'Instrument S/N:\t123\n'
        if section == 'desorption':
            content += f'Adsorption data\n====\n{header}{row}0\n'
        content += f'{section.title()} data\n====\n{header}{row}'

        path = tmp_path / 'truncated.DAT'
        path.write_text(content, encoding='cp1252')

        with pytest.raises(
            afp.ParsingError,
            match=f'Unexpected end of file while reading {expected_error} data',
        ):
            afp.read(path=path, manufacturer='bel', fmt='dat')

    @pytest.mark.parametrize('path', DATA_BEL)
    def test_read_bel_dat(self, path, tmp_path):
        """Test reading of a BEL data file."""
        lang = 'ENG'
        if path.stem.endswith('_jis'):
            lang = 'JPN'
        meta, data = afp.read(path=path, manufacturer='bel', fmt='dat', lang=lang)
        result_dict = {'meta': meta, 'data': data}
        json_path = path.with_suffix('.json')

        if RECREATE:
            with open(json_path, 'w', encoding='utf8') as file:
                json.dump(result_dict, file, indent=4)

        with open(json_path, 'r', encoding='utf8') as file:
            result_dict_json = json.load(file)

        assert result_dict == result_dict_json

        aif_path = path.with_suffix('.aif')
        if RECREATE:
            afp.write_aif(aif_path, meta, data)

        # test against aif
        aif_new_path = tmp_path / path.with_suffix('.aif').name
        afp.write_aif(aif_new_path, meta, data)
        with open(aif_new_path, 'r', encoding='utf8') as written_file:
            written_content = written_file.read()

        assert_aif_matches_current_reference(written_content, aif_path)

    @pytest.mark.parametrize('path', DATA_BEL_CSV)
    def test_read_bel_csv(self, path, tmp_path):
        """Test reading of BEL CSV files."""
        lang = 'ENG'
        if path.stem.endswith('_jis'):
            lang = 'JPN'
        meta, data = afp.read(path=path, manufacturer='bel', fmt='csv', lang=lang)
        result_dict = {'meta': meta, 'data': data}
        json_path = path.with_suffix('.json')

        if RECREATE:
            with open(json_path, 'w', encoding='utf8') as file:
                json.dump(result_dict, file, indent=4)

        with open(json_path, 'r', encoding='utf8') as file:
            result_dict_json = json.load(file)

        assert result_dict == result_dict_json

        aif_path = path.with_suffix('.aif')
        if RECREATE:
            afp.write_aif(aif_path, meta, data)

        # test against aif
        aif_new_path = tmp_path / path.with_suffix('.aif').name
        afp.write_aif(aif_new_path, meta, data)
        with open(aif_new_path, 'r', encoding='utf8') as written_file:
            written_content = written_file.read()

        assert_aif_matches_current_reference(written_content, aif_path)

    @pytest.mark.parametrize('path', DATA_BEL_XL)
    def test_read_bel_excel(self, path, tmp_path):
        """Test reading of BEL report files."""
        meta, data = afp.read(path=path, manufacturer='bel', fmt='xl')
        result_dict = {'meta': meta, 'data': data}
        json_path = path.with_suffix('.json')

        if RECREATE:
            with open(json_path, 'w', encoding='utf8') as file:
                json.dump(result_dict, file, indent=4)

        with open(json_path, 'r', encoding='utf8') as file:
            result_dict_json = json.load(file)

        assert result_dict == result_dict_json

        aif_path = path.with_suffix('.aif')
        if RECREATE:
            afp.write_aif(aif_path, meta, data)

        # test against aif
        aif_new_path = tmp_path / path.with_suffix('.aif').name
        afp.write_aif(aif_new_path, meta, data)
        with open(aif_new_path, 'r', encoding='utf8') as written_file:
            written_content = written_file.read()

        assert_aif_matches_current_reference(written_content, aif_path)
