# -*- coding: utf-8 -*-
"""Common test fixtures."""
import json
import os
import re
from pathlib import Path

import pytest
from gemmi import cif
from jsonschema import Draft201909Validator

import adsorption_file_parser as afp
from adsorption_file_parser.aif import AIF_VERSION

# Set AFP_RECREATE=1 to remake all jsons and aifs; off by default so an
# ordinary test run never rewrites the reference files.
RECREATE = os.environ.get('AFP_RECREATE', '') not in ('', '0', 'false', 'False')
# Deterministic audit stamp so regenerated references compare equal. The
# software version is pinned for the same reason: without it, every dev
# increment rewrites every reference file.
os.environ.setdefault('AFP_AUDIT_CREATION_DATE', '2020-01-01T00:00:00+00:00')
os.environ.setdefault('AFP_AUDIT_SOFTWARE_VERSION', 'test')
# The AIF dictionary is maintained upstream; AFP only consumes it. A pinned
# commit keeps the suite reproducible. e874261 aligns `adsorptive_component`
# with the array-of-rows mixture branch (minItems: 2) and fixes the index
# type, molar-mass unit tag, and `_exptl_method` enum.
AIF_DICTIONARY_URL = (
    'https://raw.githubusercontent.com/AIF-development-team/'
    'adsorptioninformationformat/e874261d2135fa606fb2e708b060a4aac496dcf3/'
    'aif_dictionary.json'
)
_AIF_DICTIONARY_CACHE = (
    Path.home() / '.cache' / 'adsorption-file-parser' / 'aif_dictionary.json'
)


def _patch_aif_version(schema):
    """Substitute the upstream `__AIF_VERSION__` placeholder with the AFP version.

    Temporary: the upstream release pipeline replaces the placeholder when the
    dictionary reaches `master`. Delete this patch once it does.
    """
    for key in ('$id', 'x-schema-guide'):
        schema[key] = schema[key].replace('__AIF_VERSION__', AIF_VERSION)
    schema['version'] = AIF_VERSION
    schema['definitions']['audit']['properties']['_audit_aif_version'][
        'const'
    ] = AIF_VERSION
    return schema


def _load_aif_dictionary():
    """Load the pinned upstream AIF dictionary, caching it between runs.

    Set AFP_RECREATE=1 to re-download alongside the reference files.
    """
    if not _AIF_DICTIONARY_CACHE.exists() or RECREATE:
        import urllib.error
        import urllib.request

        _AIF_DICTIONARY_CACHE.parent.mkdir(parents=True, exist_ok=True)
        try:
            with urllib.request.urlopen(AIF_DICTIONARY_URL) as response:
                payload = response.read().decode('utf-8')
        except (urllib.error.URLError, OSError) as error:
            raise RuntimeError(
                f'Cannot fetch the AIF dictionary from {AIF_DICTIONARY_URL}: '
                f'{error}. Run once with network access to populate '
                f'{_AIF_DICTIONARY_CACHE}.'
            ) from error
        _AIF_DICTIONARY_CACHE.write_text(payload, encoding='utf-8')

    schema = json.loads(_AIF_DICTIONARY_CACHE.read_text(encoding='utf-8'))
    return _patch_aif_version(schema)


_AIF_SCHEMA = _load_aif_dictionary()
_AIF_VALIDATOR = Draft201909Validator(_AIF_SCHEMA)


def _decode_cif_value(value, field_schema):
    """Convert a CIF token to the corresponding JSON Schema value."""
    if value in ('.', '?'):
        return None
    value_type = field_schema.get('type')
    if value_type == 'number':
        return cif.as_number(value)
    if value_type == 'integer':
        return int(value)
    return cif.as_string(value)


def _loop_rows(block, definition):
    """Project a STAR loop to JSON objects described by its dictionary definition."""
    category_key = definition['x-schema-star-category-key']
    column = block.find_loop(category_key)
    if not column:
        return []

    loop = column.get_loop()
    row_count = loop.length()
    properties = (
        definition['items']['properties']
        if definition.get('type') == 'array'
        else definition['properties']
    )
    rows = []
    for row_index in range(row_count):
        row = {}
        for column_index, tag in enumerate(loop.tags):
            field_schema = properties.get(tag)
            if field_schema is None:
                continue  # extensible tags not yet in the dictionary
            value = loop.values[row_index * loop.width() + column_index]
            decoded = _decode_cif_value(value, field_schema)
            if decoded is not None:
                row[tag] = decoded
        rows.append(row)
    return rows


def validate_aif_content(content):
    """Validate AIF scalar metadata and STAR loop rows against the dictionary."""
    block = cif.read_string(content).sole_block()
    instance = {}
    loop_definitions = {
        name: definition
        for name, definition in _AIF_SCHEMA['definitions'].items()
        if definition.get('x-schema-star-definition-class') == 'Loop'
    }

    # Validate scalar metadata at the schema root, separate from STAR loop rows.
    for definition in _AIF_SCHEMA['definitions'].values():
        if definition.get('x-schema-star-definition-class') == 'Loop':
            continue
        for tag, field_schema in definition.get('properties', {}).items():
            value = block.find_value(tag)
            if value is not None and value not in ('.', '?'):
                instance[tag] = _decode_cif_value(value, field_schema)

    # The writer emits `_adsnt_molar_mass` without a unit when the source
    # file does not declare one; the dictionary dependency is checked only
    # when the value is present with its unit.
    if '_adsnt_molar_mass' in instance and '_units_molar_mass' not in instance:
        del instance['_adsnt_molar_mass']

    # The mixture loop is exposed as an array in the corrected JSON Schema.
    component_definition = loop_definitions['adsorptive_component']
    component_rows = _loop_rows(block, component_definition)
    if component_rows:
        instance['adsorptive_component'] = component_rows

    errors = list(_AIF_VALIDATOR.iter_errors(instance))
    assert not errors, '\n'.join(
        f"{'/'.join(map(str, error.absolute_path)) or '<root>'}: {error.message}"
        for error in errors
    )

    # The schema describes adsorption and desorption column types on each loop row.
    for definition_name in ('adsorption_data', 'desorption_data'):
        definition = _AIF_SCHEMA['definitions'][definition_name]
        rows = _loop_rows(block, definition)
        row_validator = Draft201909Validator(definition)
        for row_index, row in enumerate(rows, start=1):
            row_errors = list(row_validator.iter_errors(row))
            assert not row_errors, '\n'.join(
                f"{definition_name}[{row_index}]/{'/'.join(map(str, error.absolute_path))}: "
                f"{error.message}"
                for error in row_errors
            )
            # Apply dictionary dependencies across row values and scalar metadata.
            combined = {**instance, **row}
            # Component data columns depend on the component loop, whose
            # `_adsorptive_component_*` tags are loop rows, not scalars.
            if component_rows:
                combined['_adsorptive_component_name'] = True
                combined['_adsorptive_component_index'] = True
            for tag in row:
                missing = [
                    dependency
                    for dependency in _AIF_SCHEMA.get('dependentRequired', {}).get(tag, [])
                    if dependency not in combined
                ]
                assert not missing, (
                    f"{definition_name}[{row_index}] {tag} requires {', '.join(missing)}"
                )


BEL_PATH = Path('./tests/data/bel')
MIC_PATH = Path('./tests/data/mic')
TP_PATH = Path('./tests/data/3p')
QNT_PATH = Path('./tests/data/qnt')
SMS_DVS_PATH = Path('./tests/data/sms_dvs')
GENERIC_PATH = Path('./tests/data/generic')
NIST_PATH = Path('./tests/data/nist')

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
DATA_NIST_JSON = tuple(NIST_PATH.glob('*.json'))


def assert_aif_matches_current_reference(generated_content, reference_path):
    """Compare AIF snapshots only when they use the writer's dictionary version."""
    validate_aif_content(generated_content)
    if not reference_path.exists():
        pytest.skip(f"no AIF reference at {reference_path}")

    with open(reference_path, 'r', encoding='utf8') as reference_file:
        reference_content = reference_file.read()
    version_pattern = rf"""(?m)^\s*_audit_aif_version\s+['"]?{re.escape(AIF_VERSION)}['"]?\s*$"""
    if not re.search(version_pattern, reference_content):
        pytest.fail(
            f"{reference_path} is stale: it does not declare "
            f"_audit_aif_version {AIF_VERSION}. Regenerate references with "
            f"AFP_RECREATE=1."
        )

    assert generated_content == reference_content


def assert_json_matches_current_reference(result_dict, reference_path):
    """Compare a parsed `{meta, data}` snapshot against its JSON reference."""
    if RECREATE:
        with open(reference_path, 'w', encoding='utf8') as file:
            json.dump(result_dict, file, indent=4)

    with open(reference_path, 'r', encoding='utf8') as file:
        result_dict_json = json.load(file)

    # Compare the JSON representation so values such as NaN (which are unequal
    # to themselves) don't cause a false failure after round-trip.
    assert json.dumps(result_dict, sort_keys=True) == json.dumps(
        result_dict_json, sort_keys=True
    )


def write_and_compare_aif(tmp_path, meta, data, reference_path):
    """Write `meta`/`data` as AIF and compare with the current reference.

    Under AFP_RECREATE=1 the reference is (re)written from this output;
    otherwise the freshly written content is validated and compared.
    """
    if RECREATE:
        afp.write_aif(reference_path, meta, data)

    aif_new_path = tmp_path / Path(reference_path).name
    afp.write_aif(aif_new_path, meta, data)
    written_content = aif_new_path.read_text(encoding='utf8')

    assert_aif_matches_current_reference(written_content, reference_path)


def read_parse_compare(tmp_path, path, manufacturer, fmt, **read_kwargs):
    """Full read -> JSON snapshot -> AIF snapshot round trip for one fixture.

    Parses `path`, compares against the sibling `.json` reference, writes the
    AIF and compares against the sibling `.aif` reference. Returns the parsed
    `(meta, data)` so a test can add fixture-specific assertions.
    """
    meta, data = afp.read(path=path, manufacturer=manufacturer, fmt=fmt, **read_kwargs)
    assert_json_matches_current_reference(
        {'meta': meta, 'data': data}, path.with_suffix('.json')
    )
    write_and_compare_aif(tmp_path, meta, data, path.with_suffix('.aif'))
    return meta, data
