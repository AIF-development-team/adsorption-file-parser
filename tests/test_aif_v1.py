"""Tests for AIF 1.0.0 output."""

import logging

import pytest
from gemmi import cif

from adsorption_file_parser import ParsingError
from adsorption_file_parser import read_aif
from adsorption_file_parser.aif import AIF_VERSION
from adsorption_file_parser.aif import make_aif

from .conftest import _AIF_SCHEMA
from .conftest import validate_aif_content


@pytest.mark.parametrize(
    'data',
    [{}, {'pressure': [], 'amount': []}, {'pressure_relative': [], 'loading': []}],
)
def test_metadata_only_round_trip_without_measurement_units(tmp_path, data):
    """Write and read metadata-only files without isotherm unit requirements."""
    meta = {
        'material': 'sample-1',
        'adsorptive_name': 'nitrogen',
        'exptl_temperature': 77.0,
        'units_temperature': 'K',
    }
    output_path = tmp_path / 'metadata.aif'
    make_aif(output_path, meta, data)
    block = cif.read(str(output_path)).sole_block()
    assert block.find_value('_units_pressure') is None
    assert block.find_value('_units_sorbed_amount') is None
    assert not list(block.find_values('_adsorp_pressure'))
    assert not list(block.find_values('_desorp_pressure'))
    result_meta, result_data = read_aif(output_path)
    assert result_meta['adsnt_material_name'] == 'sample-1'
    assert result_meta['adsorptive_name'] == 'nitrogen'
    assert result_meta['exptl_temperature'] == 77.0
    assert result_data == {}


@pytest.mark.parametrize(
    'data_id, expected_block_name',
    [(None, 'afp_aif'), ('custom_data_block', 'custom_data_block')],
)
def test_make_aif_uses_data_id_as_block_name(tmp_path, data_id, expected_block_name):
    """Use the requested CIF block name, retaining the default when omitted."""
    output_path = tmp_path / 'block_name.aif'
    make_aif(
        output_path,
        {
            'adsorptive_name': 'nitrogen',
            'exptl_temperature': 77.0,
            'units_temperature': 'K',
        },
        {},
        data_id=data_id,
    )

    block = cif.read(str(output_path)).sole_block()
    assert block.name == expected_block_name


@pytest.mark.parametrize(
    'data',
    [
        {'pressure': [], 'amount': [1.0]},
        {'pressure': [], 'pressure_relative': [0.1], 'amount': []},
    ],
)
def test_empty_pressure_does_not_discard_misaligned_data(tmp_path, data):
    """Empty pressure does not silently discard a nonempty measurement column."""
    with pytest.raises(ParsingError, match='equal lengths'):
        make_aif(tmp_path / 'invalid.aif', {}, data)


@pytest.mark.parametrize(
    'units, message',
    [
        ({'units_sorbed_amount': 'mmol/g'}, 'pressure unit'),
        ({'units_pressure': 'bar'}, 'sorbed-amount unit'),
    ],
)
def test_measurement_units_still_required_for_points(tmp_path, units, message):
    """The metadata-only exception does not apply to measured points."""
    meta = {
        'adsorptive_name': 'nitrogen',
        'exptl_temperature': 77.0,
        'units_temperature': 'K',
        **units,
    }
    with pytest.raises(ParsingError, match=message):
        make_aif(tmp_path / 'invalid.aif', meta, {'pressure': [1.0], 'amount': [2.0]})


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
        'adsorptive_name': 'carbon dioxide',
        'exptl_temperature': 0.0,
        'units_temperature': 'K',
        'exptl_operator': 'Jane "Lead" Scientist',
        'exptl_date': '2024-01-02T03:04:05',
        'adsnt_sample_mass': 0.0,
        'units_mass': 'g',
        'units_pressure': 'kPa',
        'units_sorbed_amount': 'mmol/g',
        'exptl_method': method,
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
    if filetype in ('generic', 'nist', 'aif'):
        assert block.find_value('_audit_creation_method') is None
        assert block.find_value('_audit_creation_software') is None
    else:
        assert cif.as_string(block.find_value('_audit_creation_method')) == (
            'parsed from source file'
        )
        assert cif.as_string(block.find_value('_audit_creation_software')).startswith(
            'adsorption-file-parser '
        )
    assert cif.as_string(block.find_value('_audit_creation_date'))
    assert cif.as_string(block.find_value('_adsorptive_name')) == 'carbon dioxide'
    assert cif.as_string(block.find_value('_units_sorbed_amount')) == 'mmol/g'
    assert cif.as_number(block.find_value('_exptl_temperature')) == 0.0
    assert cif.as_number(block.find_value('_adsnt_sample_mass')) == 0.0
    assert cif.as_string(block.find_value('_exptl_operator')) == 'Jane "Lead" Scientist'
    assert cif.as_string(block.find_value('_exptl_date')) == '2024-01-02T03:04:05'
    assert list(block.find_values('_adsorp_index')) == ['1', '2']
    assert list(block.find_values('_adsorp_pressure')) == ['0.0', '1.0']
    assert list(block.find_values('_adsorp_amount')) == ['0.0', '2.0']
    assert list(block.find_values('_desorp_index')) == ['1']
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
            'adsnt_material_name': 'zeolite',
            'adsorptive_name': 'water',
            'exptl_temperature': 298.0,
            'units_temperature': 'K',
            'units_pressure': 'kPa',
            'units_sorbed_amount': 'wt%',
            'exptl_method': 'gravimetric',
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
            'exptl_temperature': 77.0,
            'units_temperature': 'K',
            'units_pressure': 'kPa',
            'units_sorbed_amount': 'mmol/g',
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


def test_make_aif_writes_unknown_component_fields_as_loop_columns(tmp_path):
    """Unknown component fields are preserved as extra loop columns."""
    output_path = tmp_path / 'mixture-extra.aif'
    make_aif(
        output_path,
        {
            'filetype': 'generic',
            'material': 'sample-1',
            'adsorptive_components': [
                {
                    'name': 'nitrogen',
                    'molar_mass': '28.0134',
                    'boiling_point_k': 77.35,
                },
                {'name': 'carbon dioxide', 'molar_mass': '44.0095'},
            ],
            'exptl_temperature': 77.0,
            'units_temperature': 'K',
            'units_pressure': 'kPa',
            'units_sorbed_amount': 'mmol/g',
        },
        {'pressure': [1.0], 'loading': [2.0]},
    )
    block = cif.read(str(output_path)).sole_block()
    validate_aif_content(output_path.read_text(encoding='utf-8'))

    assert [
        cif.as_string(value)
        for value in block.find_values('_adsorptive_component_molar_mass')
    ] == ['28.0134', '44.0095']
    assert [
        value for value in block.find_values('_adsorptive_component_boiling_point_k')
    ] == ['77.35', '.']


def test_make_aif_keeps_unknown_single_component_fields_as_scalars(tmp_path):
    """Unknown fields of a single component are written as scalar tags."""
    output_path = tmp_path / 'single-extra.aif'
    make_aif(
        output_path,
        {
            'filetype': 'generic',
            'material': 'sample-1',
            'adsorptive_components': [
                {'name': 'nitrogen', 'molar_mass': '28.0134'},
            ],
            'exptl_temperature': 77.0,
            'units_temperature': 'K',
            'units_pressure': 'kPa',
            'units_sorbed_amount': 'mmol/g',
        },
        {'pressure': [1.0], 'loading': [2.0]},
    )
    block = cif.read(str(output_path)).sole_block()
    validate_aif_content(output_path.read_text(encoding='utf-8'))

    assert cif.as_string(block.find_value('_adsorptive_molar_mass')) == '28.0134'


def test_make_aif_keeps_single_component_as_scalar_adsorptive(tmp_path):
    """Represent one listed component using the existing scalar adsorptive tags."""
    output_path = tmp_path / 'single-component.aif'
    make_aif(
        output_path,
        {
            'filetype': 'generic',
            'material': 'sample-1',
            'adsorptive_components': [{'name': 'nitrogen', 'formula': 'N2'}],
            'exptl_temperature': 77.0,
            'units_temperature': 'K',
            'units_pressure': 'kPa',
            'units_sorbed_amount': 'mmol/g',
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
            'adsorptive_name': 'nitrogen',
            'exptl_temperature': 77.0,
            'units_temperature': 'K',
            'units_pressure': 'kPa',
            'units_sorbed_amount': 'mmol/g',
            'measurement_duration': '32:21:22',
            '\u30d5\u3041\u3044\u308b\u540d': '\u8a66\u6599.dat',
        },
        {'pressure': [1.0], 'loading': [2.0]},
    )
    block = cif.read(str(output_path)).sole_block()

    assert cif.as_string(block.find_value('_measurement_duration')) == '32:21:22'
    assert cif.as_string(
        block.find_value('__u30D5__u3041__u3044__u308B__u540D_')
    ) == '\u8a66\u6599.dat'
    assert all(
        tag.isascii() for item in block for tag in (
            item.pair[0:1] if item.pair else item.loop.tags
        )
    )


def test_dictionary_declares_mixture_components_as_array_of_rows():
    """Keep the schema's component cardinality and row requirements aligned."""
    schema = _AIF_SCHEMA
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
            {'adsorptive_name': 'nitrogen'},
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
        'exptl_temperature': 77.0,
        'units_temperature': 'K',
        'units_pressure': 'kPa',
        'units_sorbed_amount': 'mmol/g',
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
        'adsorptive_name': 'nitrogen',
        'exptl_temperature': 77.0,
        'units_temperature': 'K',
        'adsnt_sample_mass': mass,
        'units_mass': 'g',
        'units_pressure': 'kPa',
        'units_sorbed_amount': 'mmol/g',
    }

    output_path = tmp_path / 'legacy-mass.aif'
    make_aif(output_path, meta, {'pressure': [1.0], 'loading': [2.0]})
    block = cif.read(str(output_path)).sole_block()

    assert cif.as_number(block.find_value('_adsnt_sample_mass')) == expected_mass
    assert cif.as_string(block.find_value('_units_mass')) == 'g'
    assert meta['adsnt_sample_mass'] == mass


def test_make_aif_parses_quantachrome_degas_metadata(tmp_path):
    """Convert unit-bearing Quantachrome degas values to dictionary field types."""
    output_path = tmp_path / 'qnt-degas.aif'
    make_aif(
        output_path,
        {
            'filetype': 'qnt',
            'material': 'sample-1',
            'adsorptive_name': 'nitrogen',
            'exptl_temperature': 77.0,
            'units_temperature': 'K',
            'units_pressure': 'mmHg',
            'units_sorbed_amount': 'cc',
            'adsnt_degas_time': '12.0 hrs       Final',
            'adsnt_degas_temperature': '100.0 \ufffdC',
        },
        {'pressure': [1.0], 'loading': [2.0]},
    )
    block = cif.read(str(output_path)).sole_block()

    assert cif.as_number(block.find_value('_adsnt_degas_time')) == 12.0
    assert cif.as_string(block.find_value('_units_time')) == 'hrs'
    assert cif.as_number(block.find_value('_adsnt_degas_temperature')) == 373.15
    assert cif.as_string(block.find_value('_outgas_time_note')) == 'Final'


_BRANCH_META = {
    'filetype': 'generic',
    'material': 'sample-1',
    'adsorptive_name': 'nitrogen',
    'exptl_temperature': 77.0,
    'units_temperature': 'K',
    'units_pressure': 'kPa',
    'units_sorbed_amount': 'mmol/g',
}


def _branch_labels(path):
    """Read an AIF file back and return its branch column."""
    return read_aif(path)[1]['branch']


def test_make_aif_writes_null_for_missing_auxiliary_value(tmp_path):
    """A null auxiliary value is written as a CIF null, keeping the point."""
    output_path = tmp_path / 'null-auxiliary.aif'
    make_aif(
        output_path,
        _BRANCH_META,
        {
            'pressure': [1.0, 2.0],
            'amount': [1.0, 2.0],
            'amount_excess': [0.9, None],
        },
    )

    block = cif.read(str(output_path)).sole_block()
    assert list(block.find_values('_adsorp_amount_excess')) == ['0.9', '.']


def test_make_aif_keeps_point_missing_only_auxiliary_column(tmp_path):
    """A point with no excess amount is not discarded."""
    output_path = tmp_path / 'keep-point.aif'
    make_aif(
        output_path,
        _BRANCH_META,
        {'pressure': [1.0, 2.0], 'amount': [1.0, 2.0], 'amount_excess': [None, None]},
    )

    block = cif.read(str(output_path)).sole_block()
    assert len(list(block.find_values('_adsorp_pressure'))) == 2


def test_make_aif_warns_on_naive_date(tmp_path, caplog):
    """A date without an offset is written unchanged, with a warning."""
    with caplog.at_level(logging.WARNING):
        make_aif(
            tmp_path / 'naive-date.aif',
            {**_BRANCH_META, 'exptl_date': '2024-01-02T03:04:05'},
            {'pressure': [1.0], 'amount': [1.0]},
        )

    assert any('no timezone offset' in message for message in caplog.messages)
    block = cif.read(str(tmp_path / 'naive-date.aif')).sole_block()
    assert cif.as_string(block.find_value('_exptl_date')) == '2024-01-02T03:04:05'


@pytest.mark.parametrize(
    'value', ['2024-01-02T03:04:05+00:00', '2024-01-02T03:04:05Z']
)
def test_make_aif_accepts_aware_date(tmp_path, caplog, value):
    """A date with an offset is written without a warning."""
    with caplog.at_level(logging.WARNING):
        make_aif(
            tmp_path / 'aware-date.aif',
            {**_BRANCH_META, 'exptl_date': value},
            {'pressure': [1.0], 'amount': [1.0]},
        )

    assert not any('no timezone offset' in message for message in caplog.messages)


def test_make_aif_rejects_interleaved_branches(tmp_path):
    """Refuse to reorder points when the AIF branch layout cannot hold them."""
    with pytest.raises(ParsingError, match='separate branch 0 runs'):
        make_aif(
            tmp_path / 'interleaved.aif',
            _BRANCH_META,
            {
                'pressure': [1.0, 2.0, 3.0],
                'amount': [1.0, 2.0, 3.0],
                'branch': [0, 1, 0],
            },
        )


def test_make_aif_rejects_ads_des_ads_sequence(tmp_path):
    """A second adsorption run cannot be appended to the desorption branch."""
    with pytest.raises(ParsingError, match='separate branch 0 runs'):
        make_aif(
            tmp_path / 'ads-des-ads.aif',
            _BRANCH_META,
            {
                'pressure': [1.0, 2.0, 3.0, 2.5, 1.5],
                'amount': [1.0, 2.0, 3.0, 2.5, 1.5],
                'branch': [0, 0, 1, 1, 0],
            },
        )


def test_make_aif_does_not_invent_desorption_branch(tmp_path):
    """An isotherm that never descends is written as adsorption only."""
    output_path = tmp_path / 'ascending-only.aif'
    make_aif(
        output_path,
        _BRANCH_META,
        {'pressure': [1.0, 2.0, 3.0], 'amount': [1.0, 2.0, 3.0]},
    )

    assert _branch_labels(output_path) == [0, 0, 0]


def test_make_aif_infers_desorption_from_descending_pressure(tmp_path):
    """Without a branch column, a descending tail becomes desorption."""
    output_path = tmp_path / 'inferred-desorption.aif'
    make_aif(
        output_path,
        _BRANCH_META,
        {'pressure': [1.0, 2.0, 3.0, 2.0], 'amount': [1.0, 2.0, 3.0, 2.0]},
    )

    assert _branch_labels(output_path) == [0, 0, 0, 1]


def test_make_aif_omits_incomplete_points_from_aligned_branches(tmp_path, caplog):
    """Omit missing measurement rows from all columns and report the omission."""
    output_path = tmp_path / 'incomplete-points.aif'
    make_aif(
        output_path,
        {
            'filetype': 'generic',
            'material': 'sample-1',
            'adsorptive_name': 'nitrogen',
            'exptl_temperature': 77.0,
            'units_temperature': 'K',
            'units_pressure': 'kPa',
            'units_sorbed_amount': 'mmol/g',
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


@pytest.mark.parametrize(
    'data',
    [
        {
            'pressure_relative': [0.25, 0.5],
            'pressure_saturation': [100.0, 100.0],
            'loading': [1.0, 2.0],
        },
        {
            'pressure': [0.25, 0.5],
            'pressure_saturation': [100.0, 100.0],
            'loading': [1.0, 2.0],
        },
    ],
)
def test_make_aif_converts_relative_pressure_to_absolute(tmp_path, data):
    """Convert relative pressures in the writer using saturation pressure."""
    relative_pressure_in_pressure_column = 'pressure_relative' not in data
    meta = {
        'filetype': 'generic',
        'material': 'sample-1',
        'adsorptive_name': 'nitrogen',
        'exptl_temperature': 77.0,
        'units_temperature': 'K',
        'units_pressure': 'kPa',
        'pressure_saturation_unit': 'kPa',
        'units_sorbed_amount': 'mmol/g',
    }
    if relative_pressure_in_pressure_column:
        meta['pressure_mode'] = 'relative'

    output_path = tmp_path / 'relative-pressure.aif'
    make_aif(output_path, meta, data)
    block = cif.read(str(output_path)).sole_block()

    assert list(block.find_values('_adsorp_pressure')) == ['25.0', '50.0']
    assert cif.as_string(block.find_value('_units_pressure')) == 'kPa'


def test_make_aif_rejects_relative_pressure_without_saturation_pressure(tmp_path):
    """Do not write relative pressure values as if they were absolute."""
    with pytest.raises(ParsingError, match='requires saturation pressure'):
        make_aif(
            tmp_path / 'relative-pressure-without-p0.aif',
            {
                'filetype': 'generic',
                'material': 'sample-1',
                'adsorptive_name': 'nitrogen',
                'exptl_temperature': 77.0,
                'units_temperature': 'K',
                'pressure_mode': 'relative',
                'units_sorbed_amount': 'mmol/g',
            },
            {'pressure': [0.25, 0.5], 'loading': [1.0, 2.0]},
        )


def test_make_aif_rejects_unknown_pressure_unit(tmp_path):
    """Refuse to emit a placeholder pressure unit instead of 'unknown'."""
    with pytest.raises(ParsingError, match='pressure unit is unknown'):
        make_aif(
            tmp_path / 'no-pressure-unit.aif',
            {
                'filetype': 'generic',
                'material': 'sample-1',
                'adsorptive_name': 'nitrogen',
                'exptl_temperature': 77.0,
                'units_temperature': 'K',
                'units_sorbed_amount': 'mmol/g',
            },
            {'pressure': [1.0, 2.0], 'loading': [1.0, 2.0]},
        )


def test_make_aif_rejects_relative_pressure_without_unit(tmp_path):
    """A relative isotherm with no unit cannot become absolute pressure."""
    with pytest.raises(ParsingError, match='pressure unit is unknown'):
        make_aif(
            tmp_path / 'relative-no-unit.aif',
            {
                'filetype': 'generic',
                'material': 'sample-1',
                'adsorptive_name': 'nitrogen',
                'exptl_temperature': 77.0,
                'units_temperature': 'K',
                'pressure_mode': 'relative',
                'adsorptive_pressure_saturation': 100.0,
                'units_sorbed_amount': 'mmol/g',
            },
            {'pressure': [0.25, 0.5], 'loading': [1.0, 2.0]},
        )


@pytest.mark.parametrize(
    'data',
    [
        {
            'pressure': [0.25, 0.5],
            'pressure_saturation': [100.0, 100.0],
            'loading': [1.0, 2.0],
        },
        {
            'pressure': [0.25, 0.5],
            'loading': [1.0, 2.0],
        },
    ],
    ids=['column-scalar-mixed', 'scalar-only'],
)
def test_make_aif_expands_scalar_saturation_pressure(tmp_path, data):
    """A single source saturation pressure repeats for every loop point."""
    meta = {
        'filetype': 'generic',
        'material': 'sample-1',
        'adsorptive_name': 'nitrogen',
        'exptl_temperature': 77.0,
        'units_temperature': 'K',
        'pressure_mode': 'relative',
        'units_pressure': 'kPa',
        'pressure_saturation_unit': 'kPa',
        'adsorptive_pressure_saturation': 100.0,
        'units_sorbed_amount': 'mmol/g',
    }

    output_path = tmp_path / 'scalar-saturation.aif'
    make_aif(output_path, meta, data)
    block = cif.read(str(output_path)).sole_block()

    assert list(block.find_values('_adsorp_p0')) == ['100.0', '100.0']
    assert list(block.find_values('_adsorp_pressure')) == ['25.0', '50.0']


def test_make_aif_rejects_mismatched_saturation_pressure_unit(tmp_path):
    """Saturation pressure must share the isotherm pressure unit."""
    with pytest.raises(ParsingError, match="does not match the saturation"):
        make_aif(
            tmp_path / 'mismatched-saturation-unit.aif',
            {
                'filetype': 'generic',
                'material': 'sample-1',
                'adsorptive_name': 'nitrogen',
                'exptl_temperature': 77.0,
                'units_temperature': 'K',
                'units_pressure': 'kPa',
                'pressure_saturation_unit': 'torr',
                'adsorptive_pressure_saturation': 100.0,
                'units_sorbed_amount': 'mmol/g',
            },
            {'pressure': [25.0, 50.0], 'loading': [1.0, 2.0]},
        )


def test_make_aif_reports_missing_adsorptive(tmp_path):
    """Reject output that cannot meet the dictionary's adsorptive requirement."""
    with pytest.raises(ParsingError, match='requires an adsorptive name'):
        make_aif(
            tmp_path / 'missing-adsorptive.aif',
            {
                'filetype': 'generic',
                'material': 'sample-1',
                'exptl_temperature': 298.0,
                'units_temperature': 'K',
                'units_pressure': 'kPa',
                'units_sorbed_amount': 'mmol/g',
            },
            {'pressure': [1.0], 'loading': [2.0]},
        )


@pytest.mark.parametrize(
    'temperature, temperature_unit, degas_temperature, degas_time, time_unit, expected',
    [
        (298.15, 'K', '100 C', '2 h', 'min', (298.15, 373.15, 120.0)),
        (25.0, 'C', '373.15 K', '120 min', 'h', (25.0, 100.0, 2.0)),
        ('77 F', 'C', '100 C', '120 sec', 'min', (25.0, 100.0, 2.0)),
        ('25 C', 'K', '100 C', '2 h', 's', (298.15, 373.15, 7200.0)),
    ],
)
def test_canonical_metadata_converts_embedded_units(
    tmp_path, temperature, temperature_unit, degas_temperature, degas_time, time_unit, expected
):
    """Use declared shared units without changing caller metadata."""
    meta = {
        'adsnt_material_name': 'sample',
        'adsorptive_name': 'nitrogen',
        'exptl_temperature': temperature,
        'units_temperature': temperature_unit,
        'adsnt_degas_temperature': degas_temperature,
        'adsnt_degas_time': degas_time,
        'units_time': time_unit,
        'units_pressure': 'kPa',
        'units_sorbed_amount': 'mmol/g',
    }
    original = dict(meta)
    output = tmp_path / 'canonical.aif'
    make_aif(output, meta, {'pressure': [1.0], 'loading': [2.0]})
    block = cif.read(str(output)).sole_block()
    for tag, value in zip(
        ('_exptl_temperature', '_adsnt_degas_temperature', '_adsnt_degas_time'), expected
    ):
        assert cif.as_number(block.find_value(tag)) == pytest.approx(value)
    assert cif.as_string(block.find_value('_units_temperature')) == temperature_unit
    assert cif.as_string(block.find_value('_units_time')) == time_unit
    validate_aif_content(output.read_text(encoding='utf-8'))
    assert meta == original


@pytest.mark.parametrize(
    'extra, message',
    [
        ({'units_temperature': 'unknown'}, 'Unsupported temperature unit'),
        ({'adsnt_degas_time': '2 fortnight', 'units_time': 'h'}, 'Unsupported time unit'),
    ],
)
def test_metadata_rejects_conflicts_and_unknown_units(tmp_path, extra, message):
    """Do not silently prefer conflicting aliases or guess conversion factors."""
    meta = {
        'material': 'sample',
        'adsorptive_name': 'nitrogen',
        'exptl_temperature': 77.0,
        'units_temperature': 'K',
        'units_pressure': 'kPa',
        'units_sorbed_amount': 'mmol/g',
        **extra,
    }
    with pytest.raises(ParsingError, match=message):
        make_aif(tmp_path / 'invalid.aif', meta, {'pressure': [1.0], 'loading': [2.0]})


def test_make_aif_writes_scalars_in_group_order(tmp_path):
    """Scalars are emitted grouped by tag namespace, with the mixture loop in place."""
    meta = {
        'filetype': 'generic',
        'digitization_software': 'afp',
        'citation_doi': '10.1234/foo',
        'exptl_temperature': 77.0,
        'units_temperature': 'K',
        'units_pressure': 'kPa',
        'units_sorbed_amount': 'mmol/g',
        'material': 'sample-1',
        'exptl_method': 'volumetric',
        'analysis_bet_area': 1200.5,
        'instrument_serialnumber': 'SN-1',
        'adsorptive_components': [
            {'name': 'nitrogen', 'inchi': 'inchi-1'},
            {'name': 'oxygen', 'molar_fraction': 0.21},
        ],
    }
    data = {'pressure': [1.0, 2.0, 1.5], 'loading': [2.0, 3.0, 1.5], 'branch': [0, 0, 1]}
    output = tmp_path / 'ordered.aif'
    make_aif(output, meta, data)

    tags = [
        item.pair[0].lower()
        for item in cif.read(str(output)).sole_block()
        if item.pair is not None
    ]
    groups = []
    for tag in tags:
        group = tag.split('_')[1]
        if group not in groups:
            groups.append(group)
    assert groups == [
        'audit', 'exptl', 'adsnt', 'units', 'citation', 'digitization',
        'analysis', 'instrument',
    ]
    # The mixture loop belongs to the adsorptive group, between adsnt and units.
    text = output.read_text(encoding='utf-8')
    assert text.index('_adsnt_material_name') < text.index('loop_') < (
        text.index('_units_temperature')
    )
