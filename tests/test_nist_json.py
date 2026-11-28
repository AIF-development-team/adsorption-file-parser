# -*- coding: utf-8 -*-
"""Tests NIST ISODB JSON parsing."""

import json

import pytest
from gemmi import cif

import adsorption_file_parser as afp
from adsorption_file_parser import nist_json

from .conftest import DATA_NIST_JSON
from .conftest import validate_aif_content


class TestNist():
    """Test parsing of NIST ISODB JSON files."""

    @pytest.mark.parametrize('path', DATA_NIST_JSON)
    def test_read_nist_json(self, path, tmp_path):
        """Test reading of NIST JSON files and writing to AIF."""
        meta, data = afp.read(path=path, manufacturer='nist', fmt='json')

        aif_path = tmp_path / path.with_suffix('.aif').name
        afp.write_aif(aif_path, meta, data)
        with open(aif_path, 'r', encoding='utf8') as written_file:
            written_content = written_file.read()

        validate_aif_content(written_content)
        block = cif.read_string(written_content).sole_block()
        assert cif.as_string(block.find_value('_audit_aif_version')) == '1.0.0'

    def test_read_single_component(self):
        """Map the NIST example isotherm onto parser metadata and data."""
        meta, data = afp.read(
            path='tests/data/nist/10.1021jacs.9b01891.isotherm1.json',
            manufacturer='nist',
            fmt='json',
        )

        assert meta['adsorptive_name'] == 'Methane'
        assert meta['adsnt_material_name'] == 'Zeolite 5A'
        assert meta['adsnt_hashkey'] == 'NIST-MATDB-035dc75dddd00241bd76627f78cbef2d'
        assert meta['citation_doi'] == '10.1021/jacs.9b01891'
        assert meta['citation_figure'] == 'Figure 1a'
        assert meta['exptl_temperature'] == 303.0
        assert meta['units_temperature'] == 'K'
        assert meta['units_pressure'] == 'bar'
        assert meta['pressure_mode'] == 'absolute'
        assert meta['units_sorbed_amount'] == 'mmol'
        assert meta['units_mass'] == 'g'
        assert meta['sorbed_amount_basis'] == 'molar'
        assert meta['adsnt_basis'] == 'mass'
        assert meta['digitization_author'] == 'Test Digitizer'
        assert meta['digitization_date'] == '2020-11-04T00:00:00'
        assert meta['_nist_custom'] == 'Example isotherm for testing the digitizer.'
        assert meta['adsorptive_inchikey'] == 'VNWKTOKETHGBQD-UHFFFAOYSA-N'

        assert data['pressure'] == [
            0.310676, 5.13617, 7.9371100000000006, 12.4495, 30.0339,
            44.8187, 58.3573, 66.2941, 72.9855, 66.2941, 44.8187,
        ]
        assert data['amount'] == [
            0.019531, 0.000625751, 0.0204602, 0.06066, 0.159605,
            0.200392, 0.270268, 0.300474, 0.340276, 0.320276, 0.310392,
        ]
        assert data['branch'] == [0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1]

    def test_read_multicomponent(self):
        """Split multicomponent species data into per-component columns."""
        meta, data = afp.read(
            path='tests/data/nist/10.1016j.cej.2019.04.153.isotherm1.json',
            manufacturer='nist',
            fmt='json',
        )

        assert meta['adsorptive_components'] == [
            {'name': 'Methane', 'inchikey': 'VNWKTOKETHGBQD-UHFFFAOYSA-N'},
            {'name': 'Carbon dioxide', 'inchikey': 'RQQRAHKODFPBAC-UHFFFAOYSA-N'},
        ]
        assert meta['units_composition_type'] == 'mole_fraction'
        assert meta['isotherm_type'] == 'excess'
        assert meta['units_pressure'] == 'MPa'
        assert meta['_nist_category'] == 'exp'

        assert data['pressure'] == [1.0, 2.0, 3.0]
        assert data['amount'] == [1.0, 1.6, 2.0]
        assert data['composition_component_1'] == [0.5, 0.5, 0.5]
        assert data['amount_component_1'] == [0.4, 0.7, 0.9]
        assert data['composition_component_2'] == [0.5, 0.5, 0.5]
        assert data['amount_component_2'] == [0.6, 0.9, 1.1]

    def test_read_from_string_and_dict(self):
        """Accept JSON strings and pre-parsed dictionaries."""
        with open('tests/data/nist/10.1021jacs.9b01891.isotherm1.json', encoding='utf8') as f:
            json_string = f.read()
        json_dict = json.loads(json_string)

        from_path = nist_json.parse('tests/data/nist/10.1021jacs.9b01891.isotherm1.json')
        from_string = nist_json.parse(json_string)
        from_dict = nist_json.parse_dict(json_dict)

        assert from_string == from_path
        assert from_dict == from_path

    def test_relative_pressure_with_saturation(self):
        """Map relative pressure units and a scalar saturation pressure."""
        meta, data = nist_json.parse_dict({
            'adsorbates': [{'name': 'Nitrogen'}],
            'adsorbent': {'name': 'Test'},
            'temperature': 77,
            'pressureUnits': 'RELATIVE (specify units)',
            'saturationPressure': 101.325,
            'adsorptionUnits': 'cm3/g',
            'isotherm_data': [
                {'pressure': 0.1, 'species_data': [{'adsorption': 1.0}]},
                {'pressure': 0.2, 'species_data': [{'adsorption': 2.0}]},
            ],
        })

        assert meta['pressure_mode'] == 'relative'
        assert meta['adsorptive_pressure_saturation'] == 101.325
        assert data['pressure'] == [0.1, 0.2]
        assert data['amount'] == [1.0, 2.0]

    def test_relative_pressure_writes_absolute_aif(self, tmp_path):
        """Convert relative pressure to absolute pressure in the AIF writer."""
        meta, data = nist_json.parse_dict({
            'adsorbates': [{'name': 'Nitrogen'}],
            'adsorbent': {'name': 'Test'},
            'temperature': 77,
            'pressureUnits': 'relative kPa',
            'saturationPressure': 100.0,
            'adsorptionUnits': 'mmol/g',
            'isotherm_data': [
                {'pressure': 0.25, 'species_data': [{'adsorption': 1.0}]},
                {'pressure': 0.5, 'species_data': [{'adsorption': 2.0}]},
            ],
        })

        aif_path = tmp_path / 'relative.aif'
        afp.write_aif(aif_path, meta, data)
        block = cif.read(str(aif_path)).sole_block()

        assert list(block.find_values('_adsorp_pressure')) == ['25.0', '50.0']
        assert list(block.find_values('_adsorp_p0')) == ['100.0', '100.0']

    def test_relative_pressure_without_unit_raises(self, tmp_path):
        """Refuse to write AIF when the source gives no pressure unit."""
        meta, data = nist_json.parse_dict({
            'adsorbates': [{'name': 'Nitrogen'}],
            'adsorbent': {'name': 'Test'},
            'temperature': 77,
            'pressureUnits': 'RELATIVE (specify units)',
            'saturationPressure': 100.0,
            'adsorptionUnits': 'mmol/g',
            'isotherm_data': [
                {'pressure': 0.25, 'species_data': [{'adsorption': 1.0}]},
            ],
        })

        with pytest.raises(afp.ParsingError, match='pressure unit is unknown'):
            afp.write_aif(tmp_path / 'relative.aif', meta, data)

    def test_unknown_units_are_preserved(self, caplog):
        """Keep unknown unit strings as-is instead of failing."""
        meta, _ = nist_json.parse_dict({
            'adsorbates': [{'name': 'Nitrogen'}],
            'adsorbent': {'name': 'Test'},
            'temperature': 77,
            'pressureUnits': 'furlongs',
            'adsorptionUnits': 'bananas',
            'isotherm_data': [{'pressure': 1.0, 'species_data': [{'adsorption': 1.0}]}],
        })

        assert meta['units_pressure'] == 'furlongs'
        assert meta['units_sorbed_amount'] == 'bananas'
        assert 'bananas' in caplog.text

    def test_tabular_data_maps_to_source_type(self):
        """Map the NIST tabular_data flag onto a digitization source type."""
        base = {
            'adsorbates': [{'name': 'Nitrogen'}],
            'adsorbent': {'name': 'Test'},
            'pressureUnits': 'bar',
            'adsorptionUnits': 'mmol/g',
            'isotherm_data': [{'pressure': 1.0, 'species_data': [{'adsorption': 1.0}]}],
        }

        tabular_meta, _ = nist_json.parse_dict({**base, 'tabular_data': 1})
        graphical_meta, _ = nist_json.parse_dict({**base, 'tabular_data': 0})

        assert tabular_meta['digitization_notes'] == 'tabular data'
        assert graphical_meta['digitization_notes'] == 'graphical extraction'

    def test_missing_adsorption_raises(self):
        """Reject isotherm points without any adsorption value."""
        with pytest.raises(afp.ParsingError, match='no adsorption'):
            nist_json.parse_dict({
                'adsorbates': [{'name': 'Nitrogen'}],
                'adsorbent': {'name': 'Test'},
                'pressureUnits': 'bar',
                'adsorptionUnits': 'mmol/g',
                'isotherm_data': [{'pressure': 1.0, 'species_data': [{}]}],
            })

    def test_missing_isotherm_data_raises(self):
        """Reject JSON documents without isotherm data."""
        with pytest.raises(afp.ParsingError, match='isotherm_data'):
            nist_json.parse_dict({'adsorbates': [{'name': 'Nitrogen'}]})

    def test_invalid_input_raises(self):
        """Reject invalid paths, strings and JSON structures."""
        with pytest.raises(afp.ParsingError, match='Could not parse NIST JSON'):
            nist_json.parse('not_a_file.json')
        with pytest.raises(afp.ParsingError, match='Could not parse NIST JSON'):
            nist_json.parse('{invalid json')
        with pytest.raises(afp.ParsingError, match='must be a JSON object'):
            nist_json.parse_dict([1, 2, 3])

    def test_multicomponent_species_mismatch_raises(self):
        """Reject multicomponent points with inconsistent species counts."""
        with pytest.raises(afp.ParsingError, match='species'):
            nist_json.parse_dict({
                'adsorbates': [{'name': 'A'}, {'name': 'B'}],
                'adsorbent': {'name': 'Test'},
                'pressureUnits': 'bar',
                'adsorptionUnits': 'mmol/g',
                'isotherm_data': [
                    {
                        'pressure': 1.0,
                        'species_data': [
                            {'adsorption': 1.0}, {'adsorption': 2.0}
                        ],
                    },
                    {
                        'pressure': 2.0,
                        'species_data': [{'adsorption': 3.0}],
                    },
                ],
            })

    def test_unknown_branch_raises(self):
        """Reject unknown branch labels."""
        with pytest.raises(afp.ParsingError, match='branch'):
            nist_json.parse_dict({
                'adsorbates': [{'name': 'Nitrogen'}],
                'adsorbent': {'name': 'Test'},
                'pressureUnits': 'bar',
                'adsorptionUnits': 'mmol/g',
                'isotherm_data': [
                    {'pressure': 1.0, 'branch': 'sideways', 'species_data': [{'adsorption': 1.0}]},
                ],
            })

    def test_non_finite_values_raise(self):
        """Reject non-finite numeric values."""
        with pytest.raises(afp.ParsingError, match='Non-finite'):
            nist_json.parse_dict({
                'adsorbates': [{'name': 'Nitrogen'}],
                'adsorbent': {'name': 'Test'},
                'pressureUnits': 'bar',
                'adsorptionUnits': 'mmol/g',
                'isotherm_data': [
                    {'pressure': 1.0, 'species_data': [{'adsorption': float('nan')}]},
                ],
            })

    def test_structural_rejections(self):
        """Reject malformed adsorbent, adsorbates, and isotherm data."""
        base_units = {'pressureUnits': 'bar', 'adsorptionUnits': 'mmol/g'}
        adsorbates = [{'name': 'Nitrogen'}]

        with pytest.raises(afp.ParsingError, match="'adsorbent' must be an object"):
            nist_json.parse_dict({
                'adsorbates': adsorbates, 'adsorbent': ['x'],
                **base_units,
                'isotherm_data': [{'pressure': 1.0, 'species_data': [{'adsorption': 1.0}]}],
            })
        with pytest.raises(afp.ParsingError, match="'adsorbates' list"):
            nist_json.parse_dict({
                'adsorbates': [], 'adsorbent': {'name': 'Test'},
                **base_units,
                'isotherm_data': [{'pressure': 1.0, 'species_data': [{'adsorption': 1.0}]}],
            })
        with pytest.raises(afp.ParsingError, match='adsorbate 1 must be an object'):
            nist_json.parse_dict({
                'adsorbates': ['Nitrogen'], 'adsorbent': {'name': 'Test'},
                **base_units,
                'isotherm_data': [{'pressure': 1.0, 'species_data': [{'adsorption': 1.0}]}],
            })
        with pytest.raises(afp.ParsingError, match='has no name or InChIKey'):
            nist_json.parse_dict({
                'adsorbates': [{}], 'adsorbent': {'name': 'Test'},
                **base_units,
                'isotherm_data': [{'pressure': 1.0, 'species_data': [{'adsorption': 1.0}]}],
            })
        with pytest.raises(afp.ParsingError, match="'pressureUnits'"):
            nist_json.parse_dict({
                'adsorbates': adsorbates, 'adsorbent': {'name': 'Test'},
                'adsorptionUnits': 'mmol/g',
                'isotherm_data': [{'pressure': 1.0, 'species_data': [{'adsorption': 1.0}]}],
            })
        with pytest.raises(afp.ParsingError, match="'adsorptionUnits'"):
            nist_json.parse_dict({
                'adsorbates': adsorbates, 'adsorbent': {'name': 'Test'},
                'pressureUnits': 'bar',
                'isotherm_data': [{'pressure': 1.0, 'species_data': [{'adsorption': 1.0}]}],
            })
        with pytest.raises(afp.ParsingError, match="'isotherm_data'"):
            nist_json.parse_dict({
                'adsorbates': adsorbates, 'adsorbent': {'name': 'Test'},
                **base_units, 'isotherm_data': [],
            })
        with pytest.raises(afp.ParsingError, match='point 1 is not a JSON object'):
            nist_json.parse_dict({
                'adsorbates': adsorbates, 'adsorbent': {'name': 'Test'},
                **base_units, 'isotherm_data': [42],
            })
        with pytest.raises(afp.ParsingError, match='point 1 has no pressure'):
            nist_json.parse_dict({
                'adsorbates': adsorbates, 'adsorbent': {'name': 'Test'},
                **base_units,
                'isotherm_data': [{'species_data': [{'adsorption': 1.0}]}],
            })
        with pytest.raises(afp.ParsingError, match='has no species data'):
            nist_json.parse_dict({
                'adsorbates': adsorbates + [{'name': 'CO2'}],
                'adsorbent': {'name': 'Test'}, **base_units,
                'isotherm_data': [{'pressure': 1.0}],
            })

    def test_simulation_category_and_concentration_units(self):
        """Map simulation categories and multicomponent concentration units."""
        meta, _ = nist_json.parse_dict({
            'adsorbates': [{'name': 'A'}, {'name': 'B'}],
            'adsorbent': {'name': 'Test'},
            'category': 'simulation',
            'compositionType': 'mass_fraction',
            'concentrationUnits': 'mol/kg',
            'pressureUnits': 'bar',
            'adsorptionUnits': 'mmol/g',
            'isotherm_data': [
                {
                    'pressure': 1.0,
                    'species_data': [
                        {'adsorption': 1.0, 'composition': 0.5},
                        {'adsorption': 2.0, 'composition': 0.5},
                    ],
                },
            ],
        })

        assert meta['exptl_method'] == 'simulation'
        assert meta['units_concentration'] == 'mol/kg'

    def test_unknown_isotherm_type_is_namespaced(self, caplog):
        """An unrecognised isotherm type is warned about and namespaced."""
        meta, _ = nist_json.parse_dict({
            'adsorbates': [{'name': 'Nitrogen'}],
            'adsorbent': {'name': 'Test'},
            'isotherm_type': 'weird',
            'pressureUnits': 'bar',
            'adsorptionUnits': 'mmol/g',
            'isotherm_data': [{'pressure': 1.0, 'species_data': [{'adsorption': 1.0}]}],
        })

        assert meta['_nist_isotherm_type'] == 'weird'
        assert 'Unknown NIST isotherm type' in caplog.text

    def test_missing_total_uses_component_sum(self, caplog):
        """A multicomponent point without totals sums the component amounts."""
        _, data = nist_json.parse_dict({
            'adsorbates': [{'name': 'A'}, {'name': 'B'}],
            'adsorbent': {'name': 'Test'},
            'pressureUnits': 'bar',
            'adsorptionUnits': 'mmol/g',
            'isotherm_data': [
                {
                    'pressure': 1.0,
                    'species_data': [{'adsorption': 1.0}, {'adsorption': 2.5}],
                },
            ],
        })

        assert data['amount'] == [3.5]
        assert 'using the component sum' in caplog.text

    def test_multicomponent_adsorbate_count_mismatch_warns(self, caplog):
        """A species-count/adsorbate-count mismatch warns instead of failing."""
        nist_json.parse_dict({
            'adsorbates': [{'name': 'A'}, {'name': 'B'}, {'name': 'C'}],
            'adsorbent': {'name': 'Test'},
            'pressureUnits': 'bar',
            'adsorptionUnits': 'mmol/g',
            'isotherm_data': [
                {
                    'pressure': 1.0,
                    'species_data': [{'adsorption': 1.0}, {'adsorption': 2.0}],
                },
            ],
        })

        assert 'lists 3 adsorbates' in caplog.text

    def test_mixed_branch_labels_fill_adsorption(self, caplog):
        """Unlabelled points join the adsorption branch with a warning."""
        _, data = nist_json.parse_dict({
            'adsorbates': [{'name': 'Nitrogen'}],
            'adsorbent': {'name': 'Test'},
            'pressureUnits': 'bar',
            'adsorptionUnits': 'mmol/g',
            'isotherm_data': [
                {'pressure': 1.0, 'species_data': [{'adsorption': 1.0}]},
                {'pressure': 0.5, 'branch': 'desorption', 'species_data': [{'adsorption': 0.9}]},
            ],
        })

        assert data['branch'] == [0, 1]
        assert 'Assuming unlabelled' in caplog.text

    def test_explicit_p0_becomes_saturation_column(self):
        """Per-point p0 values populate the saturation-pressure column."""
        _, data = nist_json.parse_dict({
            'adsorbates': [{'name': 'Nitrogen'}],
            'adsorbent': {'name': 'Test'},
            'pressureUnits': 'bar',
            'adsorptionUnits': 'mmol/g',
            'isotherm_data': [
                {'pressure': 1.0, 'p0': 10.0, 'species_data': [{'adsorption': 1.0}]},
                {'pressure': 2.0, 'p0': 11.0, 'species_data': [{'adsorption': 2.0}]},
            ],
        })

        assert data['pressure_saturation'] == [10.0, 11.0]
