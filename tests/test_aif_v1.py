"""Tests for AIF 1.0.0 output."""

import pytest
from gemmi import cif

from adsorption_file_parser import ParsingError
from adsorption_file_parser.aif import AIF_VERSION
from adsorption_file_parser.aif import make_aif


@pytest.mark.parametrize(
    'filetype, method',
    [
        ('bel', 'volumetric'),
        ('mic', 'volumetric'),
        ('3p', 'volumetric'),
        ('qnt', 'volumetric'),
        ('smsdvs', 'gravimetric'),
        ('generic', 'unspecified'),
    ]
)
def test_make_aif_writes_dictionary_fields_and_typed_values(tmp_path, filetype, method):
    """Write canonical 1.0.0 names, preserving numeric values and branch indices."""
    meta = {
        'filetype': filetype,
        'material': 'sample "A"',
        'adsorbate': 'carbon dioxide',
        'temperature': 0.0,
        'temperature_unit': 'K',
        'operator': 'Jane "Lead" Scientist',
        'date': '2024-01-02T03:04:05',
        'material_mass': 0.0,
        'material_unit': 'g',
        'pressure_unit': 'kPa',
        'loading_unit': 'mmol/g',
    }
    data = {
        'pressure': [0.0, 1.0, 0.5],
        'pressure_saturation': [100.0, 100.0, 100.0],
        'loading': [0.0, 2.0, 1.0],
        'branch': [0, 0, 1],
    }
    original_meta = dict(meta)
    original_data = {key: list(values) for key, values in data.items()}

    output_path = tmp_path / 'sample.aif'
    make_aif(output_path, meta, data)
    block = cif.read(str(output_path)).sole_block()

    assert cif.as_string(block.find_value('_audit_aif_version')) == AIF_VERSION
    for required_tag in (
        '_audit_aif_version',
        '_adsnt_material_name',
        '_exptl_method',
        '_adsorptive_name',
        '_exptl_temperature',
    ):
        assert block.find_value(required_tag) is not None

    assert cif.as_string(block.find_value('_exptl_method')) == method
    assert cif.as_string(block.find_value('_adsnt_material_name')) == 'sample "A"'
    assert cif.as_string(block.find_value('_adsnt_sample_name')) == 'sample "A"'
    assert cif.as_string(block.find_value('_adsorptive_name')) == 'carbon dioxide'
    assert cif.as_string(block.find_value('_units_sorbed_amount')) == 'mmol/g'
    assert cif.as_number(block.find_value('_exptl_temperature')) == 0.0
    assert cif.as_number(block.find_value('_adsnt_sample_mass')) == 0.0
    assert cif.as_string(block.find_value('_exptl_operator')) == 'Jane "Lead" Scientist'
    assert cif.as_string(block.find_value('_exptl_date')) == '2024-01-02T03:04:05'
    assert list(block.find_values('_adsorp_index')) == ['1.0', '2.0']
    assert list(block.find_values('_adsorp_pressure')) == ['0.0', '1.0']
    assert list(block.find_values('_adsorp_amount')) == ['0.0', '2.0']
    assert list(block.find_values('_desorp_index')) == ['1.0']
    assert list(block.find_values('_desorp_pressure')) == ['0.5']
    assert list(block.find_values('_desorp_amount')) == ['1.0']
    assert meta == original_meta
    assert data == original_data


def test_make_aif_uses_explicit_method_and_material_name(tmp_path):
    """Prefer distinct supplied material and method metadata over inferred values."""
    output_path = tmp_path / 'explicit.aif'
    make_aif(
        output_path,
        {
            'filetype': 'smsdvs',
            'material': 'sample-1',
            'material_name': 'zeolite',
            'adsorbate': 'water',
            'temperature': 298.0,
            'temperature_unit': 'K',
            'pressure_unit': 'kPa',
            'loading_unit': 'wt%',
            'method': 'gravimetric',
        },
        {'pressure': [1.0], 'loading': [2.0]},
    )
    block = cif.read(str(output_path)).sole_block()

    assert cif.as_string(block.find_value('_adsnt_material_name')) == 'zeolite'
    assert cif.as_string(block.find_value('_adsnt_sample_name')) == 'sample-1'
    assert cif.as_string(block.find_value('_exptl_method')) == 'gravimetric'


@pytest.mark.parametrize(
    'mass, expected_mass',
    [
        ('0.1747(g)', 0.1747),
        ('0,0304(g)', 0.0304),
    ],
)
def test_make_aif_parses_legacy_mass_with_unit(tmp_path, mass, expected_mass):
    """Parse 3P mass strings at the AIF boundary without altering parser metadata."""
    meta = {
        'filetype': '3p',
        'material': 'sample-1',
        'adsorbate': 'nitrogen',
        'temperature': 77.0,
        'temperature_unit': 'K',
        'material_mass': mass,
        'material_unit': 'g',
        'pressure_unit': 'kPa',
        'loading_unit': 'mmol/g',
    }

    output_path = tmp_path / 'legacy-mass.aif'
    make_aif(output_path, meta, {'pressure': [1.0], 'loading': [2.0]})
    block = cif.read(str(output_path)).sole_block()

    assert cif.as_number(block.find_value('_adsnt_sample_mass')) == expected_mass
    assert cif.as_string(block.find_value('_units_mass')) == 'g'
    assert meta['material_mass'] == mass


def test_make_aif_parses_quantachrome_degas_metadata(tmp_path):
    """Convert unit-bearing Quantachrome degas values to dictionary field types."""
    output_path = tmp_path / 'qnt-degas.aif'
    make_aif(
        output_path,
        {
            'filetype': 'qnt',
            'material': 'sample-1',
            'adsorbate': 'nitrogen',
            'temperature': 77.0,
            'temperature_unit': 'K',
            'pressure_unit': 'mmHg',
            'loading_unit': 'cc',
            'outgas_time': '12.0 hrs       Final',
            'outgas_temperature': '100.0 \ufffdC',
        },
        {'pressure': [1.0], 'loading': [2.0]},
    )
    block = cif.read(str(output_path)).sole_block()

    assert cif.as_number(block.find_value('_adsnt_degas_time')) == 12.0
    assert cif.as_string(block.find_value('_units_time')) == 'hrs'
    assert cif.as_number(block.find_value('_adsnt_degas_temperature')) == 373.15
    assert cif.as_string(block.find_value('_qnt_outgas_time_note')) == 'Final'


def test_make_aif_omits_incomplete_points_from_aligned_branches(tmp_path, caplog):
    """Omit missing measurement rows from all columns and report the omission."""
    output_path = tmp_path / 'incomplete-points.aif'
    make_aif(
        output_path,
        {
            'filetype': 'generic',
            'material': 'sample-1',
            'adsorbate': 'nitrogen',
            'temperature': 77.0,
            'temperature_unit': 'K',
            'pressure_unit': 'kPa',
            'loading_unit': 'mmol/g',
        },
        {
            'pressure': [1.0, 2.0, 3.0, 4.0],
            'pressure_saturation': [10.0, 10.0, 10.0, 10.0],
            'loading': [10.0, 20.0, None, float('nan')],
            'branch': [0, 0, 1, 1],
        },
    )
    block = cif.read(str(output_path)).sole_block()

    assert list(block.find_values('_adsorp_pressure')) == ['1.0', '2.0']
    assert list(block.find_values('_adsorp_amount')) == ['10.0', '20.0']
    assert list(block.find_values('_desorp_pressure')) == []
    assert 'Omitting 2 isotherm point(s)' in caplog.text


def test_make_aif_reports_missing_adsorptive(tmp_path):
    """Reject output that cannot meet the dictionary's adsorptive requirement."""
    with pytest.raises(ParsingError, match='requires an adsorptive name'):
        make_aif(
            tmp_path / 'missing-adsorptive.aif',
            {
                'filetype': 'generic',
                'material': 'sample-1',
                'temperature': 298.0,
                'temperature_unit': 'K',
                'pressure_unit': 'kPa',
                'loading_unit': 'mmol/g',
            },
            {'pressure': [1.0], 'loading': [2.0]},
        )
