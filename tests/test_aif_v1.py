"""Tests for AIF 1.0.0 output."""

import json
from pathlib import Path

import pytest
from gemmi import cif

from adsorption_file_parser import ParsingError
from adsorption_file_parser.aif import AIF_VERSION
from adsorption_file_parser.aif import make_aif

from .conftest import validate_aif_content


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
    validate_aif_content(output_path.read_text(encoding='utf-8'))

    assert cif.as_string(block.find_value('_adsnt_material_name')) == 'zeolite'
    assert cif.as_string(block.find_value('_adsnt_sample_name')) == 'sample-1'
    assert cif.as_string(block.find_value('_exptl_method')) == 'gravimetric'


def test_make_aif_writes_mixture_components_as_indexed_loop(tmp_path):
    """Write mixtures with two or more adsorptives as schema-defined loop rows."""
    output_path = tmp_path / 'mixture.aif'
    make_aif(
        output_path,
        {
            'filetype': 'generic',
            'material': 'sample-1',
            'adsorptive_components': [
                {'name': 'nitrogen', 'formula': 'N2'},
                {'name': 'carbon dioxide', 'formula': 'CO2', 'cas': '124-38-9'},
            ],
            'temperature': 77.0,
            'temperature_unit': 'K',
            'pressure_unit': 'kPa',
            'loading_unit': 'mmol/g',
        },
        {'pressure': [1.0], 'loading': [2.0]},
    )
    block = cif.read(str(output_path)).sole_block()
    validate_aif_content(output_path.read_text(encoding='utf-8'))

    assert list(block.find_values('_adsorptive_component_index')) == ['1', '2']
    assert [
        cif.as_string(value) for value in block.find_values('_adsorptive_component_name')
    ] == ['nitrogen', 'carbon dioxide']
    assert [
        cif.as_string(value) for value in block.find_values('_adsorptive_component_formula')
    ] == ['N2', 'CO2']
    assert list(block.find_values('_adsorptive_component_cas')) == ['.', '124-38-9']
    assert block.find_value('_adsorptive_name') is None


def test_make_aif_keeps_single_component_as_scalar_adsorptive(tmp_path):
    """Represent one listed component using the existing scalar adsorptive tags."""
    output_path = tmp_path / 'single-component.aif'
    make_aif(
        output_path,
        {
            'filetype': 'generic',
            'material': 'sample-1',
            'adsorptive_components': [{'name': 'nitrogen', 'formula': 'N2'}],
            'temperature': 77.0,
            'temperature_unit': 'K',
            'pressure_unit': 'kPa',
            'loading_unit': 'mmol/g',
        },
        {'pressure': [1.0], 'loading': [2.0]},
    )
    block = cif.read(str(output_path)).sole_block()
    validate_aif_content(output_path.read_text(encoding='utf-8'))

    assert cif.as_string(block.find_value('_adsorptive_name')) == 'nitrogen'
    assert cif.as_string(block.find_value('_adsorptive_formula')) == 'N2'
    assert block.find_value('_adsorptive_component_index') is None


def test_make_aif_quotes_punctuation_and_encodes_non_ascii_metadata_tags(tmp_path):
    """Keep arbitrary parser metadata valid under CIF's ASCII data-name grammar."""
    output_path = tmp_path / 'legacy-metadata.aif'
    make_aif(
        output_path,
        {
            'filetype': 'bel',
            'material': 'sample-1',
            'adsorbate': 'nitrogen',
            'temperature': 77.0,
            'temperature_unit': 'K',
            'pressure_unit': 'kPa',
            'loading_unit': 'mmol/g',
            'measurement_duration': '32:21:22',
            '\u30d5\u3041\u3044\u308b\u540d': '\u8a66\u6599.dat',
        },
        {'pressure': [1.0], 'loading': [2.0]},
    )
    block = cif.read(str(output_path)).sole_block()

    assert cif.as_string(block.find_value('_bel_measurement_duration')) == '32:21:22'
    assert cif.as_string(
        block.find_value('_bel__u30D5__u3041__u3044__u308B__u540D_')
    ) == '\u8a66\u6599.dat'
    assert all(
        tag.isascii() for item in block for tag in (
            item.pair[0:1] if item.pair else item.loop.tags
        )
    )


def test_dictionary_declares_mixture_components_as_array_of_rows():
    """Keep the schema's component cardinality and row requirements aligned."""
    schema_path = Path(__file__).parents[1] / 'aif_dictionary.json'
    schema = json.loads(schema_path.read_text(encoding='utf-8'))
    components = schema['definitions']['adsorptive_component']

    assert components['type'] == 'array'
    assert components['minItems'] == 2
    assert components['items']['required'] == [
        '_adsorptive_component_index',
        '_adsorptive_component_name',
    ]
    assert schema['properties']['adsorptive_component']['$ref'] == (
        '#/definitions/adsorptive_component'
    )
    mixture_condition = next(
        condition for condition in schema['allOf']
        if 'anyOf' in condition and any(
            'properties' in option and 'adsorptive_component' in option['properties']
            for option in condition['anyOf']
        )
    )
    mixture_option = next(
        option for option in mixture_condition['anyOf']
        if 'properties' in option and 'adsorptive_component' in option['properties']
    )
    assert mixture_option['properties']['adsorptive_component'] == {
        'type': 'array',
        'minItems': 2,
    }


@pytest.mark.parametrize(
    'components, meta, error',
    [
        ([], {}, "'adsorptive_components' cannot be empty"),
        ([{}], {}, 'requires a name'),
        (
            [{'name': 'nitrogen'}, {'name': 'carbon dioxide'}],
            {'adsorbate': 'nitrogen'},
            "not both",
        ),
    ],
)
def test_make_aif_rejects_invalid_mixture_metadata(tmp_path, components, meta, error):
    """Reject empty, unnamed, or conflicting mixture representations."""
    metadata = {
        'filetype': 'generic',
        'material': 'sample-1',
        'adsorptive_components': components,
        'temperature': 77.0,
        'temperature_unit': 'K',
        'pressure_unit': 'kPa',
        'loading_unit': 'mmol/g',
        **meta,
    }

    with pytest.raises(ParsingError, match=error):
        make_aif(
            tmp_path / 'invalid-mixture.aif',
            metadata,
            {'pressure': [1.0], 'loading': [2.0]},
        )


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
