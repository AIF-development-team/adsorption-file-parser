# -*- coding: utf-8 -*-
"""AIF (adsorption information file) reading and writing.

The reader supports both legacy (d546195) and the v1.0.0+ schemas.
The writer only emits latest version.

"""
from __future__ import annotations

from adsorption_file_parser.aif._read import read_aif
from adsorption_file_parser.aif._schema import AIF_VERSION
from adsorption_file_parser.aif._write import make_aif

__all__ = [
    'AIF_VERSION',
    'make_aif',
    'read_aif',
]
