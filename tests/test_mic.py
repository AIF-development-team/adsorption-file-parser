# -*- coding: utf-8 -*-
"""Tests Micromeritics excel parsing."""

import json

import pytest

import adsorption_file_parser as afp

from .conftest import DATA_MIC_XL
from .conftest import RECREATE
from .conftest import assert_aif_matches_current_reference


class TestMicromeritics():
    """Test parsing of Micromeritics files."""

    @pytest.mark.parametrize('path', DATA_MIC_XL)
    def test_read_excel_mic(self, path, tmp_path):
        """Test reading of micromeritics report files."""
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
