# -*- coding: utf-8 -*-
"""Tests SMS DVS excel file parsing."""

import json

import pytest

import adsorption_file_parser as afp

from .conftest import DATA_SMS_DVS_XL
from .conftest import RECREATE
from .conftest import assert_aif_matches_current_reference


class TestSMS_DVS():
    """Test parsing of SMS DVS files"""

    @pytest.mark.parametrize('path', DATA_SMS_DVS_XL)
    def test_read_excel_smsdvs_has_no_missing_values(self, path):
        """A gap in either column removes the point instead of leaving a null."""
        _, data = afp.read(path=path, manufacturer='smsdvs', fmt='xlsx')

        assert all(value is not None for value in data['pressure'])
        assert all(value is not None for value in data['amount'])
        assert len(data['pressure']) == len(data['amount'])

    @pytest.mark.parametrize('path', DATA_SMS_DVS_XL)
    def test_read_excel_smsdvs(self, path, tmp_path):
        """Test reading of SMS DVS excel processed files."""
        meta, data = afp.read(path=path, manufacturer='smsdvs', fmt='xlsx')
        result_dict = {'meta': meta, 'data': data}
        json_path = path.with_suffix('.json')

        if RECREATE:
            with open(json_path, 'w', encoding='utf8') as file:
                json.dump(result_dict, file, indent=4)

        with open(json_path, 'r', encoding='utf8') as file:
            result_dict_json = json.load(file)

        assert result_dict == result_dict_json

        if (
            meta.get('pressure_mode') in ('relative', 'relative%')
            and not data.get('pressure_saturation')
            and meta.get('adsorptive_pressure_saturation') is None
        ):
            with pytest.raises(afp.ParsingError, match='requires saturation pressure'):
                afp.write_aif(tmp_path / path.with_suffix('.aif').name, meta, data)
            return

        # A relative isotherm with no declared pressure unit cannot be written
        # as an absolute-pressure AIF.
        if meta.get('pressure_mode') in ('relative', 'relative%') and not meta.get(
            'units_pressure'
        ):
            with pytest.raises(afp.ParsingError, match='pressure unit is unknown'):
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
