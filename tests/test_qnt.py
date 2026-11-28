# -*- coding: utf-8 -*-
"""Tests Quantachrome txt file parsing."""

import pytest

from .conftest import DATA_QNT
from .conftest import read_parse_compare


class TestQuantachrome():
    """Test parsing of Quantachrome files"""

    @pytest.mark.parametrize('path', DATA_QNT)
    def test_read_qnt_txt(self, path, tmp_path):
        """Test reading of Quantachrome txt files."""
        read_parse_compare(tmp_path, path, 'qnt', 'txt-raw')
