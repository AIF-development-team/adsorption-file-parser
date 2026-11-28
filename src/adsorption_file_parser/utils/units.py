# -*- coding: utf-8 -*-
"""Units and interconversion."""
from __future__ import annotations

_MOLAR_UNITS = {
    'mmol': 0.001,
    'mol': 1,
    'kmol': 1000,
    'cm3(STP)': 4.461e-5,
    'mL(STP)': 4.461e-5,
    'cc(STP)': 4.461e-5,
    'L(STP)': 4.461e-2,
}
_MASS_UNITS = {
    'amu': 1.66054e-27,
    'mg': 0.001,
    'cg': 0.01,
    'dg': 0.1,
    'g': 1,
    'kg': 1000,
}
_VOLUME_UNITS = {
    'cm3': 1,
    'mL': 1,
    'cc': 1,
    'dm3': 1e3,
    'L': 1e3,
    'm3': 1e6,
}
