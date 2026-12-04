"""Tests for AIF reading (legacy d546195 and v1.0)."""

import json
from pathlib import Path

import pytest
from gemmi import cif

from adsorption_file_parser import ParsingError
from adsorption_file_parser import read
from adsorption_file_parser import read_aif
from adsorption_file_parser import write_aif

from .conftest import RECREATE
from .conftest import validate_aif_content

AIF_PATH = Path('./tests/data')
DATA_AIF = tuple(AIF_PATH.glob('**/*.aif'))
AIF_FIXTURES_PATH = Path('./tests/data/aif')
DATA_AIF_FIXTURES = tuple(AIF_FIXTURES_PATH.glob('*.aif'))
METADATA_ONLY_AIF = AIF_FIXTURES_PATH / '11_metadata_only.aif'
DATA_AIF_LEGACY_FIXTURES = (
    AIF_FIXTURES_PATH / 'legacy_example.aif',
    AIF_FIXTURES_PATH / 'NK_DUT-6_LP_N2_114PKT.aif',
)

# Files written with the legacy tag names but a v1.0.0 version tag.
LEGACY_TAGGED_FILES = (
    'mic/Sample_C.aif',
    'mic/Sample_D.aif',
    'mic/Sample_E.aif',
    'mic/Sample_F.aif',
    'mic/Sample_J.aif',
    'mic/Sample_K.aif',
)

SIMPLE_AIF = """
data_test
_audit_aif_version 1.0.0
_exptl_temperature 298.0
_units_temperature K
_units_pressure kPa
_units_sorbed_amount 'mmol/g'
_adsnt_material_name 'Test material'
_adsorptive_name 'N2'
_exptl_method volumetric

loop_
_adsorp_index
_adsorp_pressure
_adsorp_p0
_adsorp_amount
1.0 10.0 100.0 1.0
2.0 20.0 100.0 2.0

loop_
_desorp_index
_desorp_pressure
_desorp_p0
_desorp_amount
1.0 15.0 100.0 1.5

loop_
_analysis_psd_pore_width
_analysis_psd_volume
1.0 0.5
2.0 0.7
"""


def test_read_aif_parses_all_repository_fixtures():
    """Every AIF fixture in the repository parses with aligned core columns."""
    assert len(DATA_AIF) >= 70
    for path in DATA_AIF:
        meta, data = read_aif(str(path))
        assert meta['filetype'] == 'aif', path
        if path == METADATA_ONLY_AIF:
            assert data == {}, path
            continue
        assert 'pressure' in data, path
        assert 'branch' in data, path
        assert len(data['pressure']) == len(data['branch']), path
        assert set(data['branch']) <= {0, 1}, path


def test_read_aif_reads_legacy_tag_names():
    """Files tagged v1.0.0 but written with legacy tags map onto canonical names."""
    for name in LEGACY_TAGGED_FILES:
        meta, data = read_aif(str(AIF_PATH / name))
        # The legacy writers emit the adsorptive and a unit per file; assert
        # the shape rather than a shared literal value.
        assert meta['adsorptive_name'], name
        assert meta['units_sorbed_amount'], name
        assert meta['adsnt_sample_name'], name
        assert isinstance(meta['exptl_temperature'], float), name
        assert len(data['pressure']) == len(data['amount']) == len(data['branch']), name
        assert data['pressure'], name


def test_read_aif_maps_legacy_d546195_tags():
    """A legacy d546195 file maps its tags onto canonical parser names."""
    legacy = """
data_test
_audit_aif_version d546195
_exptl_adsorptive 'carbon dioxide'
_exptl_temperature 298.0
_adsnt_material_id 'MOF-5'
_adsnt_sample_id 'batch-1'
_units_loading 'mmol/g'
_units_pressure kPa

loop_
_adsorp_pressure
_adsorp_amount
1.0 2.0
"""
    meta, data = read_aif(legacy)
    assert meta['adsorptive_name'] == 'carbon dioxide'
    assert meta['adsnt_material_name'] == 'MOF-5'
    assert meta['adsnt_sample_name'] == 'batch-1'
    assert meta['units_sorbed_amount'] == 'mmol/g'
    assert data['pressure'] == [1.0]
    assert data['amount'] == [2.0]
    assert data['branch'] == [0]


def test_read_aif_merges_branches_with_branch_column():
    """Adsorption and desorption loops merge into one column dict."""
    meta, data = read_aif(SIMPLE_AIF)
    assert data['branch'] == [0, 0, 1]
    assert data['pressure'] == [10.0, 20.0, 15.0]
    assert data['amount'] == [1.0, 2.0, 1.5]
    assert data['pressure_saturation'] == [100.0, 100.0, 100.0]


def test_read_aif_sorts_points_by_index():
    """v1.0 index columns order the points and are removed from the output."""
    indexed = """
data_test
_audit_aif_version 1.0.0
_adsnt_material_name 'Test material'
_adsorptive_name 'N2'
_exptl_method volumetric
_exptl_temperature 298.0
_units_temperature K
_units_pressure kPa
_units_sorbed_amount 'mmol/g'

loop_
_adsorp_index
_adsorp_pressure
_adsorp_amount
2.0 20.0 2.0
1.0 10.0 1.0
"""
    meta, data = read_aif(indexed)
    assert data['pressure'] == [10.0, 20.0]
    assert data['amount'] == [1.0, 2.0]
    assert 'index' not in data


def test_read_aif_records_relative_pressure_mode():
    """Relative-pressure files keep values in the pressure column with a mode."""
    relative = """
data_test
_audit_aif_version 1.0.0
_adsnt_material_name 'Test material'
_adsorptive_name 'N2'
_exptl_method volumetric
_exptl_temperature 298.0
_units_temperature K
_units_pressure relative
_units_sorbed_amount 'mmol/g'

loop_
_adsorp_pressure
_adsorp_amount
0.1 1.0
0.2 2.0
"""
    meta, data = read_aif(relative)
    assert meta['pressure_mode'] == 'relative'
    assert meta['units_pressure'] == 'relative'
    assert data['pressure'] == [0.1, 0.2]


def test_read_aif_preserves_unknown_metadata_and_loops():
    """Unknown tags and non-isotherm loops are preserved verbatim."""
    meta, data = read_aif(SIMPLE_AIF)
    assert meta['analysis_psd'] == [
        {
            'pore_width': 1.0,
            'volume': 0.5
        },
        {
            'pore_width': 2.0,
            'volume': 0.7
        },
    ]


def test_read_aif_keeps_extra_loop_columns():
    """Columns beyond pressure/amount/p0 are kept with parser-style names."""
    extra = """
data_test
_audit_aif_version 1.0.0
_adsnt_material_name 'Test material'
_adsorptive_name 'N2'
_exptl_method volumetric
_exptl_temperature 298.0
_units_temperature K
_units_pressure kPa
_units_sorbed_amount 'mmol/g'

loop_
_adsorp_pressure
_adsorp_amount
_adsorp_amount_excess
_adsorp_pressure_uncertainty
_adsorp_label
1.0 2.0 1.5 0.1 'initial uptake'
2.0 3.0 2.5 0.2 'plateau'
"""
    meta, data = read_aif(extra)
    assert data['amount_excess'] == [1.5, 2.5]
    assert data['pressure_uncertainty'] == [0.1, 0.2]
    assert data['label'] == ['initial uptake', 'plateau']


def test_read_aif_rejects_text_in_known_numeric_loop_columns():
    """Known numeric columns remain strict even when extra columns allow text."""
    extra = SIMPLE_AIF.replace(
        '1.0 10.0 100.0 1.0',
        "1.0 'not numeric' 100.0 1.0",
    )
    with pytest.raises(ParsingError, match='Could not interpret'):
        read_aif(extra)


def test_read_aif_round_trips_scalar_uncertainty(tmp_path):
    """A scalar uncertainty stays attached to its base key across a cycle."""
    document = SIMPLE_AIF.replace(
        '_exptl_temperature 298.0',
        '_exptl_temperature 298.0\n_exptl_temperature_su 0.15',
    )
    meta, data = read_aif(document)
    assert meta['exptl_temperature'] == 298.0
    assert meta['exptl_temperature_su'] == 0.15

    output_path = tmp_path / 'scalar-uncertainty.aif'
    write_aif(output_path, meta, data)
    block = cif.read(str(output_path)).sole_block()
    # The uncertainty is a number, not a quoted string.
    assert list(block.find_values('_exptl_temperature_su')) == ['0.15']

    meta2, _ = read_aif(str(output_path))
    assert meta2['exptl_temperature_su'] == 0.15


def test_read_aif_accepts_uncertainty_spelling(tmp_path):
    """Both `_su` and `_uncertainty` suffixes attach to the base key."""
    document = SIMPLE_AIF.replace(
        '_exptl_temperature 298.0',
        '_exptl_temperature 298.0\n_exptl_temperature_uncertainty 0.2',
    )
    meta, _ = read_aif(document)
    assert meta['exptl_temperature_su'] == 0.2


def test_read_aif_accepts_version_aliases():
    """Version strings 1.0, 1.0.0 and v1.0.0 all select the v1.0 schema."""
    for version in ('1.0', '1.0.0', 'v1.0.0'):
        document = SIMPLE_AIF.replace('1.0.0', version)
        meta, data = read_aif(document)
        assert data['branch'] == [0, 0, 1]


def test_read_aif_warns_on_unknown_version(caplog):
    """An unrecognized version falls back to the latest schema with a warning."""
    document = SIMPLE_AIF.replace('1.0.0', 'v9.9')
    meta, data = read_aif(document)
    assert data['branch'] == [0, 0, 1]
    assert any('v9.9' in message for message in caplog.messages)


def test_read_aif_assumes_legacy_when_unversioned(caplog):
    """A file without a version tag is read with the legacy schema."""
    document = SIMPLE_AIF.replace('_audit_aif_version 1.0.0\n', '')
    meta, data = read_aif(document)
    assert data['branch'] == [0, 0, 1]
    assert any('legacy schema' in message for message in caplog.messages)


def test_read_aif_warns_on_missing_required_tags(caplog):
    """Missing required tags produce a best-effort warning, not an error."""
    document = SIMPLE_AIF.replace("_adsnt_material_name 'Test material'\n", '')
    meta, data = read_aif(document)
    assert data['branch'] == [0, 0, 1]
    assert any(
        '_adsnt_material_name' in message for message in caplog.messages
    )


def test_read_aif_rejects_multiple_blocks():
    """A document with more than one data block is rejected."""
    document = SIMPLE_AIF + '\ndata_second\n_audit_aif_version 1.0.0\n'
    with pytest.raises(ParsingError, match='single block'):
        read_aif(document)


def test_read_aif_rejects_loop_without_required_columns():
    """A data loop lacking pressure or amount raises a parsing error."""
    incomplete = """
data_test
_audit_aif_version 1.0.0
_adsnt_material_name 'Test material'
_adsorptive_name 'N2'
_exptl_method volumetric
_exptl_temperature 298.0
_units_temperature K
_units_pressure kPa
_units_sorbed_amount 'mmol/g'

loop_
_adsorp_pressure
_adsorp_fugacity
1.0 0.9
"""
    with pytest.raises(ParsingError, match='_adsorp_amount'):
        read_aif(incomplete)


def test_read_aif_rejects_invalid_document():
    """Unparseable input raises a parsing error."""
    with pytest.raises(ParsingError, match='invalid'):
        read_aif('this is not a cif document')


def test_read_aif_without_isotherm_data():
    """A document without isotherm loops retains metadata and other loops."""
    document = """
data_test
_audit_aif_version 1.0.0
_adsnt_material_name 'Test material'
_adsorptive_name 'N2'
_exptl_method volumetric
_exptl_temperature 298.0
loop_
_analysis_psd_pore_width
_analysis_psd_volume
1.0 0.5
"""
    meta, data = read_aif(document)
    assert meta['adsnt_material_name'] == 'Test material'
    assert meta['analysis_psd'] == [{'pore_width': 1.0, 'volume': 0.5}]
    assert data == {}


def test_read_dispatch_reads_aif_files():
    """The generic read() entry point dispatches AIF files."""
    meta, data = read(str(AIF_PATH / 'mic/Sample_A.aif'), 'aif', 'aif')
    assert meta['filetype'] == 'aif'
    assert meta['adsorptive_name'] == 'N2'
    assert 'pressure' in data


def test_read_aif_round_trips_through_writer(tmp_path):
    """Reading a written AIF file reproduces the core metadata and data."""
    original_meta = {
        'filetype': 'generic',
        'material': 'sample-1',
        'adsorptive_name': 'nitrogen',
        'exptl_temperature': 298.0,
        'units_temperature': 'K',
        'units_pressure': 'kPa',
        'units_sorbed_amount': 'mmol/g',
        'exptl_method': 'volumetric',
    }
    original_data = {
        'pressure': [1.0, 50.0, 25.0],
        'pressure_saturation': [100.0, 100.0, 100.0],
        'loading': [0.5, 2.0, 1.5],
        'branch': [0, 0, 1],
    }

    output_path = tmp_path / 'round-trip.aif'
    write_aif(output_path, original_meta, original_data)
    meta, data = read_aif(str(output_path))

    assert meta['adsnt_material_name'] == 'sample-1'
    assert meta['adsorptive_name'] == 'nitrogen'
    assert meta['exptl_temperature'] == 298.0
    assert meta['exptl_method'] == 'volumetric'
    assert meta['units_pressure'] == 'kPa'
    assert meta['units_sorbed_amount'] == 'mmol/g'
    assert data['pressure'] == original_data['pressure']
    assert data['amount'] == original_data['loading']
    assert data['pressure_saturation'] == original_data['pressure_saturation']
    assert data['branch'] == original_data['branch']


def test_read_aif_round_trips_relative_pressure(tmp_path):
    """A relative-pressure file round-trips through write and read."""
    original_meta = {
        'filetype': 'generic',
        'material': 'sample-1',
        'adsorptive_name': 'nitrogen',
        'exptl_temperature': 77.0,
        'units_temperature': 'K',
        'pressure_mode': 'relative',
        'pressure_saturation_unit': 'kPa',
        'units_sorbed_amount': 'mmol/g',
    }
    original_data = {
        'pressure': [0.1, 0.5],
        'pressure_saturation': [101.0, 101.0],
        'loading': [1.0, 2.0],
        'branch': [0, 0],
    }

    output_path = tmp_path / 'relative.aif'
    write_aif(output_path, original_meta, original_data)
    meta, data = read_aif(str(output_path))

    # The writer converts relative to absolute pressure using p0.
    assert meta['units_pressure'] == 'kPa'
    assert data['pressure'] == pytest.approx([0.1 * 101.0, 0.5 * 101.0])
    assert data['pressure_saturation'] == [101.0, 101.0]
    assert data['branch'] == [0, 0]


def test_read_aif_round_trips_mixture_components(tmp_path):
    """A multicomponent adsorptive round-trips through the component loop."""
    original_meta = {
        'filetype':
        'generic',
        'material':
        'sample-1',
        'adsorptive_components': [
            {
                'name': 'nitrogen',
                'formula': 'N2'
            },
            {
                'name': 'carbon dioxide',
                'formula': 'CO2'
            },
        ],
        'exptl_temperature':
        298.0,
        'units_temperature':
        'K',
        'units_pressure':
        'kPa',
        'units_sorbed_amount':
        'mmol/g',
    }
    original_data = {
        'pressure': [1.0],
        'loading': [2.0],
    }

    output_path = tmp_path / 'mixture.aif'
    write_aif(output_path, original_meta, original_data)
    meta, data = read_aif(str(output_path))

    assert meta['adsorptive_component'] == [
        {
            'index': 1.0,
            'name': 'nitrogen',
            'formula': 'N2'
        },
        {
            'index': 2.0,
            'name': 'carbon dioxide',
            'formula': 'CO2'
        },
    ]
    assert 'adsorptive_name' not in meta
    assert data['pressure'] == [1.0]
    assert data['amount'] == [2.0]


def test_read_aif_round_trips_unknown_component_fields(tmp_path):
    """Unknown component fields survive a write-read-write cycle."""
    original_meta = {
        'filetype': 'generic',
        'material': 'sample-1',
        'exptl_method': 'volumetric',
        'adsorptive_components': [
            {'name': 'nitrogen', 'molar_mass': '28.0134', 'tags': ['a', 'b']},
            {'name': 'carbon dioxide', 'molar_mass': '44.0095'},
        ],
        'exptl_temperature': 298.0,
        'units_temperature': 'K',
        'units_pressure': 'kPa',
        'units_sorbed_amount': 'mmol/g',
    }
    original_data = {
        'pressure': [1.0],
        'loading': [2.0],
    }

    output_path = tmp_path / 'mixture-extra.aif'
    write_aif(output_path, original_meta, original_data)
    meta, data = read_aif(str(output_path))

    assert meta['adsorptive_component'] == [
        {
            'index': 1,
            'name': 'nitrogen',
            'molar_mass': 28.0134,
            'tags': ['a', 'b'],
        },
        {
            'index': 2,
            'name': 'carbon dioxide',
            'molar_mass': 44.0095,
            'tags': None,
        },
    ]

    # Writing the parsed output back preserves the extra columns.
    meta.pop('filetype', None)
    output_path2 = tmp_path / 'mixture-extra-2.aif'
    write_aif(output_path2, meta, {'pressure': data['pressure'], 'loading': data['amount']})
    meta2, _ = read_aif(str(output_path2))
    assert meta2['adsorptive_component'] == meta['adsorptive_component']


@pytest.mark.parametrize('path', DATA_AIF_FIXTURES)
def test_read_aif_fixture_parses(path):
    """Dedicated fixtures parse with aligned columns or empty metadata-only data."""
    meta, data = read_aif(str(path))
    assert meta['filetype'] == 'aif'
    if path == METADATA_ONLY_AIF:
        assert data == {}
        return
    assert 'pressure' in data
    assert 'branch' in data
    assert len(data['pressure']) == len(data['branch'])


def _parsed_json_path(aif_path):
    """Return the JSON snapshot path for an AIF fixture."""
    return aif_path.with_suffix('.parsed.json')


def _comparable(meta, data):
    """Drop the write-time audit stamp so snapshots compare equal."""
    meta = {key: value for key, value in meta.items() if key != 'audit_creation_date'}
    return {'meta': meta, 'data': data}


def test_read_aif_metadata_only_matches_parsed_json():
    """The metadata-only fixture matches its reference before any write."""
    meta, data = read_aif(str(METADATA_ONLY_AIF))
    with open(_parsed_json_path(METADATA_ONLY_AIF), encoding='utf8') as file:
        assert _comparable(meta, data) == json.load(file)


@pytest.mark.parametrize('path', DATA_AIF_FIXTURES)
def test_read_aif_fixture_matches_parsed_json(path, tmp_path):
    """Each AIF fixture matches its JSON snapshot and round-trips through the writer."""
    meta, data = read_aif(str(path))

    # The parsed dictionaries must survive a write-read cycle unchanged. The
    # first write normalizes the metadata (e.g. a missing method becomes
    # 'unspecified'), so the snapshot is taken after that normalization.
    output_path = tmp_path / path.name
    write_aif(output_path, meta, data)
    meta, data = read_aif(str(output_path))

    result_dict = _comparable(meta, data)
    json_path = _parsed_json_path(path)

    if RECREATE:
        with open(json_path, 'w', encoding='utf8') as file:
            json.dump(result_dict, file, indent=4)

    with open(json_path, 'r', encoding='utf8') as file:
        assert result_dict == json.load(file)

    # A second cycle must be a fixed point.
    round_trip_path = tmp_path / f'round-trip-{path.name}'
    write_aif(round_trip_path, meta, data)
    meta2, data2 = read_aif(str(round_trip_path))
    assert _comparable(meta2, data2) == result_dict


def test_read_aif_fixture_legacy_example():
    """The legacy example file maps legacy tags onto canonical names."""
    meta, data = read_aif(str(AIF_FIXTURES_PATH / 'legacy_example.aif'))
    assert meta['adsorptive_name'] == 'Nitrogen'
    assert meta['adsnt_material_name'] == 'DUT-6'
    assert meta['adsnt_sample_name'] == 'nk_DUT-6_LP_N2_114pkt'
    assert meta['units_sorbed_amount'] == 'mmol/g'
    assert meta['exptl_temperature'] == 77.3
    assert meta['exptl_operator'] == 'Nicole'
    assert data['branch'][:3] == [0, 0, 0]
    assert data['pressure_saturation'][:3] == [101860.98004799998] * 3


def test_read_aif_fixture_legacy_unversioned(caplog):
    """Legacy fixtures without a version tag are read with the legacy schema."""
    for name in ('legacy_example.aif', 'NK_DUT-6_LP_N2_114PKT.aif'):
        meta, data = read_aif(str(AIF_FIXTURES_PATH / name))
        assert meta['adsorptive_name'] == 'Nitrogen', name
        assert meta['units_sorbed_amount'] == 'mmol/g', name
    assert any('legacy schema' in message for message in caplog.messages)


def test_read_aif_fixture_full_featured():
    """The full-featured v1.0 fixture exposes all metadata and extra columns."""
    meta, data = read_aif(str(AIF_FIXTURES_PATH / '02_full_featured.aif'))
    assert meta['isotherm_type'] == 'excess'
    assert meta['adsnt_structure_csd_refcode'] == 'RUBTAK'
    assert meta['adsorptive_cas'] == '124-38-9'
    assert meta['citation_doi'] == '10.1021/example.doi'
    assert meta['units_enthalpy'] == 'kJ/mol'
    assert data['amount_excess'][:2] == [0.08, 0.16]
    assert data['enthalpy'][:2] == [-35.2, -34.8]
    # index column is consumed for ordering and removed
    assert 'index' not in data
    assert data['branch'].count(0) == 9
    assert data['branch'].count(1) == 9


def test_read_aif_fixture_calorimetry():
    """The calorimetry fixture keeps differential and integral enthalpy."""
    meta, data = read_aif(str(AIF_FIXTURES_PATH / '06_co2_calorimetry.aif'))
    assert data['enthalpy'][:2] == [-38.2, -36.5]
    assert data['enthalpy_integral'][:2] == [-5.73, -27.63]
    assert data['branch'] == [0] * 7


def test_read_aif_fixture_multicomponent():
    """The multicomponent fixture reads per-component columns and the loop."""
    meta, data = read_aif(
        str(AIF_FIXTURES_PATH / '07_multicomponent_n2_co2.aif')
    )
    assert meta['adsorptive_component'] == [
        {
            'index': 1.0,
            'name': 'CO2',
            'cas': '124-38-9'
        },
        {
            'index': 2.0,
            'name': 'N2',
            'cas': '7727-37-9'
        },
    ]
    assert data['composition_component_1'] == [0.15] * 7
    assert data['composition_component_2'] == [0.85] * 7
    assert data['amount_component_1'][:2] == [0.82, 1.65]
    assert data['amount_component_2'][:2] == [0.05, 0.12]
    assert data['branch'] == [0] * 7


def test_read_aif_fixture_multicomponent_round_trips(tmp_path):
    """A parsed multicomponent AIF writes back and reads identically."""
    meta, data = read_aif(
        str(AIF_FIXTURES_PATH / '07_multicomponent_n2_co2.aif')
    )
    output_path = tmp_path / 'round-trip.aif'
    write_aif(output_path, meta, data)
    validate_aif_content(output_path.read_text(encoding='utf-8'))

    meta2, data2 = read_aif(str(output_path))
    meta.pop('audit_creation_date', None)
    meta2.pop('audit_creation_date', None)
    assert meta2 == meta
    assert data2 == data


def test_write_aif_multicomponent_data_columns(tmp_path):
    """Per-component data columns are written as typed loop columns."""
    meta = {
        'filetype': 'generic',
        'material': 'sample-1',
        'adsorptive_components': [
            {'name': 'CO2', 'cas': '124-38-9'},
            {'name': 'N2', 'cas': '7727-37-9'},
        ],
        'exptl_temperature': 298.0,
        'units_temperature': 'K',
        'units_pressure': 'Pa',
        'units_sorbed_amount': 'mmol/g',
        'units_composition_type': 'mole_fraction',
    }
    data = {
        'pressure': [10000.0, 25000.0],
        'composition_component_1': [0.15, 0.2],
        'composition_component_2': [0.85, 0.8],
        'amount_component_1': [0.82, 1.65],
        'amount_component_2': [0.05, 0.12],
        'branch': [0, 0],
    }

    output_path = tmp_path / 'mixture.aif'
    write_aif(output_path, meta, data)
    validate_aif_content(output_path.read_text(encoding='utf-8'))

    meta2, data2 = read_aif(str(output_path))
    assert data2['composition_component_1'] == [0.15, 0.2]
    assert data2['amount_component_2'] == [0.05, 0.12]
    assert 'amount' not in data2
    assert meta2['adsorptive_component'] == [
        {'index': 1, 'name': 'CO2', 'cas': '124-38-9'},
        {'index': 2, 'name': 'N2', 'cas': '7727-37-9'},
    ]


def test_write_aif_rejects_misaligned_component_columns(tmp_path):
    """Component columns must align with the pressure column."""
    meta = {
        'filetype': 'generic',
        'material': 'sample-1',
        'adsorptive_name': 'nitrogen',
        'exptl_temperature': 77.0,
        'units_temperature': 'K',
        'units_pressure': 'kPa',
        'units_sorbed_amount': 'mmol/g',
    }
    data = {
        'pressure': [1.0, 2.0],
        'amount': [1.0, 2.0],
        'amount_component_1': [0.5],
        'branch': [0, 0],
    }

    with pytest.raises(ParsingError, match='amount_component_1'):
        write_aif(tmp_path / 'bad.aif', meta, data)


def test_read_aif_fixture_water_vapor():
    """The water vapor fixture parses both branches with saturation pressure."""
    meta, data = read_aif(str(AIF_FIXTURES_PATH / '04_water_vapor.aif'))
    assert meta['adsorptive_name'] == 'Water'
    assert meta['adsorptive_molar_mass'] == 18.015
    assert data['branch'].count(0) == 10
    assert data['branch'].count(1) == 10
    assert data['pressure_saturation'][:2] == [3169.0, 3169.0]
