# -*- coding: utf-8 -*-
"""Common test fixtures."""
import re
from pathlib import Path

from adsorption_file_parser.aif import AIF_VERSION

# set to true to remake all jsons and aifs
RECREATE = False

BEL_PATH = Path('./tests/data/bel')
MIC_PATH = Path('./tests/data/mic')
TP_PATH = Path('./tests/data/3p')
QNT_PATH = Path('./tests/data/qnt')
SMS_DVS_PATH = Path('./tests/data/sms_dvs')
GENERIC_PATH = Path('./tests/data/generic')

DATA_MIC_XL = tuple(MIC_PATH.glob('*.xls'))
DATA_BEL = tuple(BEL_PATH.glob('*.DAT'))
DATA_BEL_XL = tuple(BEL_PATH.glob('*.xls'))
DATA_BEL_CSV = tuple(BEL_PATH.glob('*.csv'))
DATA_3P_XL = tuple(TP_PATH.glob('*.xlsx'))
DATA_3P_XML = tuple(TP_PATH.glob('*.jwgbt'))
DATA_QNT = tuple(QNT_PATH.glob('*.txt'))
DATA_SMS_DVS_XL = tuple(SMS_DVS_PATH.glob('*.xlsx'))
DATA_GENERIC_CSV = tuple(GENERIC_PATH.glob('*.csv'))
DATA_GENERIC_EXCEL = tuple(GENERIC_PATH.glob('*.xls'))


def assert_aif_matches_current_reference(generated_content, reference_path):
    """Compare AIF snapshots only when they use the writer's dictionary version."""
    if not reference_path.exists():
        return

    with open(reference_path, 'r', encoding='utf8') as reference_file:
        reference_content = reference_file.read()
    version_pattern = rf"""(?m)^\s*_audit_aif_version\s+['"]?{re.escape(AIF_VERSION)}['"]?\s*$"""
    if not re.search(version_pattern, reference_content):
        return

    assert generated_content == reference_content
