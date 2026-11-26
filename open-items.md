## Current verdict: not ready for AIF dictionary 1.0.0

The AIF 1.0.0 writer and several release blockers have been corrected, but confirmed parser data-integrity defects remain. Statuses below reflect the current worktree, not just the original review.

The NIST converter was replaced by a reader-based `nist_json` module; the note above no longer applies. `[FIXED]` means the current implementation was checked and/or has focused test coverage; `[PARTIALLY FIXED]` means a related output path is improved but the underlying issue remains.

## High-priority findings

1. **[FIXED] The AIF writer uses the wrong version and obsolete fields.** The writer now emits `1.0.0` and canonical names, including `_adsorptive_name`, `_adsnt_material_name`, `_exptl_method`, and `_units_sorbed_amount`. Tests cover typed output and dictionary validation.

2. **[FIXED] Scalar serialization corrupts values and can produce unreadable CIF.** Zero-valued numeric metadata is preserved, numeric values are written as numeric CIF tokens, and text values are quoted safely. Tests cover zero, embedded quotes, and punctuation-bearing metadata.

3. **[FIXED] Relative pressure is exported as absolute pressure.** The AIF writer converts relative pressure to absolute pressure using point-aligned saturation pressure, including inputs whose reader records relative values in the `pressure` column with `pressure_mode` metadata. If saturation pressure is unavailable, the writer raises `ParsingError` instead of writing a ratio under `_adsorp_pressure`. Tests cover both relative-pressure input shapes and rejection without saturation pressure. Reader behavior remains unchanged.

4. **[FIXED] 3P temperatures are fabricated.** The Excel reader now requires an explicit `Temperature` metadata row and raises `ParsingError` if absent. Explicit unitless values are interpreted as Kelvin; `Temperature unit` can supply another unit. Zero and decimal-comma values are preserved, and invalid/non-finite temperatures are rejected. A TODO records the need to investigate other 3P temperature storage locations. Ten targeted tests passed.

5. **[FIXED] Micromeritics zero values can remove an entire measurement column.** The reader now distinguishes zero from blank cells and includes readings at the end of the sheet, while retaining support for single-row report gaps. Nonempty columns with unequal lengths raise `ParsingError` naming the column and counts instead of being silently deleted. Empty optional columns are omitted with a warning. Regression tests cover zero readings and explicit rejection of five existing reports with mismatched elapsed-time columns.

6. **[OPEN] Generic CSV silently loses columns on a short row.** The parser still transposes rows with `zip`, which truncates to the shortest row instead of reporting missing values.

7. **[FIXED] The NIST converter fails in both directions.** The standalone AIF↔JSON converter was removed. `nist_json` now reads NIST ISODB JSON into the standard `(meta, data)` parser dictionaries, and AIF output is produced by the shared `write_aif` path. Focused tests cover single- and multicomponent files, relative pressure with saturation pressure, unknown units, and error cases.

8. **[FIXED] NIST conversion silently loses isotherm data.** The old AIF-to-JSON path (adsorption-only reads, pressure-matched saturation lookup) is gone with the converter. The new reader preserves desorption points via the `branch` column and records saturation pressure as explicit metadata rather than by matching pressure values.

9. **[FIXED] The writer crashes when optional metadata is absent.** Metadata is no longer directly indexed for optional fields, and the current full test suite passes without the reported `KeyError`s.

10. **[FIXED] Writing destroys its input dictionaries.** The writer now works from copied metadata and aligned columns; focused tests verify the caller’s metadata and data remain unchanged.

11. **[FIXED] A clean installation is missing writer dependencies.** The AIF writer no longer imports NumPy or pandas. Clean-install testing was added to CI, and the runtime dependencies include the writer’s required Gemmi package.

12. **[FIXED] Truncated BEL DAT files can hang indefinitely.** Both adsorption and desorption loops now stop at EOF and raise `ParsingError` if the required `0` terminator is missing. Regression tests cover truncation in either section.

13. **[FIXED] The test suite overwrites its reference files and is currently red.** Ordinary AIF test output now goes to `tmp_path`, the DVS fixture uses `tmp_path`, and reference regeneration remains behind the explicit `RECREATE` flag. Current local verification: 111 tests passed.

14. **[FIXED] The supplied schema cannot validate mixture-only records.** The dictionary now defines mixture components as an array of at least two required component rows, and tests validate mixture output against that definition.

## Other confirmed defects

- **[OPEN] Branch splitting** still treats every point after the first desorption point as desorption, so `ads/des/ads` is mislabeled.
- **[PARTIALLY FIXED] DVS missing-value handling** can still retain a missing loading in parser output when pressure is present. The AIF writer now omits incomplete aligned points instead of emitting `nan`, but the parser-level result remains incomplete.
- **[OPEN] Generic Excel** still replaces its data dictionary with a list when an extra typed column exists, leading to invalid subsequent processing.
- **[OPEN] BEL CSV** still hard-codes `No,` when identifying the data section, even when another separator is requested.
- **[FIXED] Number/unit parsing** parses the entire numeric token rather than a truncated regex match. Single digits, zero, signs, decimals (including decimal commas), and scientific notation are supported; malformed and non-finite values raise `ParsingError`. Unit and Micromeritics tests: 81 passed.
- **[FIXED] 3P format dispatch** now declares `('xl', 'jwgbt')` as a proper tuple (the old `('xl')` string also made the membership check accept prefixes like `fmt='x'`) and registers the `jwgbt` XML dispatch entry that the metadata rename had commented out.
- **[OPEN] BEL date-time validation** remains unresolved. Source dates can be timezone-naive, and the writer/test validation does not enforce the dictionary’s strict `date-time` format. Do not invent a timezone offset.

## Verification and release work

- **Current local pytest after metadata migration:** 274 passed on Python 3.14.3. All JSON and AIF snapshots were regenerated with the canonical metadata names, manufacturer mappings, and underscore-free parser keys. Prior clean-install checks also passed on Python 3.8 and 3.14.
- **Coverage after adding the missing tests:** 87.3% total. `trp_xml.py` is now 100% covered (was 0%) via the restored `test_read_xml_3p` and a new `CBV712_N2_77K_xml.json` snapshot; `common_utils.py` rose to 96.7% (was 79.5%) with tests for `cast_string` type branches, `handle_string_date` (including the Chinese AM/PM fallback and unparseable-text warning), and the `handle_xlrd_*` cell helpers. Remaining `common_utils` gaps (lines 111, 130, 171, 180) are defensive raises inside helpers that earlier branches shadow.
- **BEL parser regression tests after fixing item 12:** 30 passed, including truncated adsorption and desorption sections.
- The CI workflow tests Python 3.8–3.14 and installs the built package rather than relying on an editable checkout.
- AIF tests now validate scalar metadata and STAR loop rows against the dictionary, including `_adsorp_index` and `_desorp_index`. This is not a complete STAR-DDL validation.
- Strict date-time format validation remains unimplemented; see item above.

Before release, fix the remaining parser data-integrity issues. Then add focused regression tests for each and rerun the supported Python-version matrix.

## Metadata naming migration

The parser return dictionaries now use AIF names without the leading underscore for unambiguous metadata. Parse output is AIF-native; the legacy parser-facing key layer (`normalize_metadata`, `revert_metadata` and their alias tables) has been removed — callers must use the canonical keys directly. Temperature and degassing-time conversion happens in the writer, preserving declared output units and reader source values.

All remaining underscore-prefixed parser keys have been renamed to their
underscore-free forms (`_exptl_volume_*` → `exptl_volume_*`,
`_instrument_serialnumber` → `instrument_serialnumber`,
`_adsorptive_pressure_saturation` → `adsorptive_pressure_saturation`,
`_adsnt_hashkey` → `adsnt_hashkey`, `_citation_*` → `citation_*`,
`_digitization_*` → `digitization_*`, `_adsorptive_inchikey` →
`adsorptive_inchikey`, `_units_composition_type`/`_units_concentration` →
`units_composition_type`/`units_concentration`, and BEL/NIST-specific keys
likewise). Keys present in the AIF schema table write the same tags as
before; keys outside the schema table are written by the writer under the
bare `_key` tag (e.g. `_exptl_date_finished`, `_project`), with invalid tag
characters encoded reversibly as `_uXXXX_` sequences.
The NIST unknown-isotherm-type key was renamed from `_nist_isotherm_type` to
`isotherm_type_unrecognized` to avoid a doubled prefix.

The AIF writer no longer infers `exptl_method` from the source `filetype`.
Manufacturer parsers set `exptl_method` at parse time (volumetric for
3P/BEL/mic/QNT, gravimetric for DVS, simulation for NIST simulation
categories); generic formats and NIST records without a technique category
default to `unspecified`. Known parser spellings such as `calorimetrie` map
onto the AIF method vocabulary (`other`); other free-text values are
rejected with `ParsingError` rather than silently rewritten.

`adsorptive_components` is extensible: component fields outside the
dictionary set (`name`, `info`, `inchi`, `inchikey`, `cas`, `smiles`,
`formula`) are accepted in both bare and `_adsorptive_component_`-prefixed
forms and written as extra `_adsorptive_component_<field>` loop columns
(mixtures) or scalar `_adsorptive_component_<field>` tags (single
component). Non-string values are JSON-encoded so the reader's
`_from_text` restores them on the next read.

| Previous name | Canonical returned name |
|---|---|
| `operator`, `date`, `instrument`, `temperature` | `exptl_operator`, `exptl_date`, `exptl_instrument`, `exptl_temperature` |
| `adsorbate` | `adsorptive_name` |
| `material_name`, `sample_name`, `material_mass` | `adsnt_material_name`, `adsnt_sample_name`, `adsnt_sample_mass` |
| `outgas_time`, `outgas_temperature` | `adsnt_degas_time`, `adsnt_degas_temperature` |
| `temperature_unit`, `pressure_unit`, `loading_unit` | `units_temperature`, `units_pressure`, `units_sorbed_amount` |
| `material_unit`, `material_mass_unit`, `outgas_time_unit` | `units_mass`, `units_mass`, `units_time` |
| `method` (experimental technique) | `exptl_method` |
| `loading_basis` | `sorbed_amount_basis` |
| `adsnt_basis` | `adsnt_basis` |

The legacy names above are no longer accepted anywhere: the alias layer that
mapped them onto canonical keys (`normalize_metadata`/`revert_metadata` in
`common_utils`) was removed. All parser-facing code and tests use the
canonical names directly.

### Manufacturer-specific metadata mappings

Manufacturer-specific keys are mapped to canonical AIF keys at parse time,
directly in each manufacturer reader's `_META_DICT` (3P Excel, BEL
DAT/CSV/Excel, mic Excel). The AIF schema layer contains no
manufacturer-specific entries. Keys that exist in the v1p0 schema table
(e.g. `analysis_bet_area`, `analysis_total_pore_volume`,
`adsorptive_cross_sectional_area`) are written under their canonical tags;
keys outside the schema table are written under the bare `_key` tag
(e.g. `_exptl_date_finished`, `_instrument_software_version`,
`_analysis_bet_area_point`, `_analysis_average_pore_size`,
`_adsnt_molecular_weight`, `_instrument_temperature_manifold`).

| Previous key | Canonical key | Notes |
|---|---|---|
| `bet_surface_area` (3P), `sample_surface_area` (BEL) | `analysis_bet_area` | Numeric; comma decimals converted; BEL unit suffix stripped. |
| `analysis_surface_area` (BEL `as/`) | `analysis_bet_area` | Numeric. |
| `total_pore_volume_at_p/p0_=_0.99000` (3P) | `analysis_total_pore_volume` | Numeric; dot and comma variants mapped. |
| `single_point_bet_surface_area_at_p/p0=0.20000` (3P) | `analysis_bet_area_point` | Numeric. |
| `average_pore_diameter_(4v/a)` (3P) | `analysis_average_pore_size` | Numeric. |
| `stoped_time` (3P) | `exptl_date_finished` | Parsed as date, ISO format. |
| `software_version` (BEL) | `instrument_software_version` | String. |
| `apparatus_temperature` (BEL) | `instrument_temperature_manifold` | String, unit suffix retained (`'25.000 C'`). |
| `sample_molecular_weight` (BEL) | `adsnt_molecular_weight` | Numeric. |
| `adsorptive_surface_area` (BEL) | `adsorptive_cross_sectional_area` | String, unit suffix retained. |

Note: `aif_dictionary.json` has no `analysis` or `instrument` sections; the
canonical tags that are in the v1p0 schema table pass validation only because
the dictionary root allows additional properties. Adding these sections
upstream remains an open item.

### Other possible renamings (deferred)

| Existing name | Possible AIF-style name | Issue / decision needed |
|---|---|---|
| `material` | `adsnt_sample_name` or `adsnt_material_name` | Readers mix sample labels and material identity; writer currently uses it as a fallback for both. Do not rename blindly. |
| `material_description`, `dvs_sample_description` | `adsnt_info` | Confirm these describe the adsorbent, not the experiment; define conflict/merge policy if both exist. |
| `comment`, `comment3`, `comment4` | `adsnt_info` or `adsnt_degas_summary` | Free text may contain experiment notes or degassing conditions; content cannot be inferred from the key. |
| `isotherm_type`, `isotherm_data` | `exptl_isotherm_type` | AIF means absolute/excess/net; generic formats may mean point/model. Different concepts. |
| `date_report`, DVS file/sequence/method dates | `audit_creation_date` or other date fields | Report creation, experiment completion, and AIF creation differ. Preserve provenance; also verify the source meaning of existing `exptl_date`. `exptl_date_finished` is now implemented for 3P `stoped_time`. |
| `dvs_method_name`, `run_mode` | `exptl_method` | Instrument program names and run modes are not volumetric/gravimetric/etc. |
| `adsorptive_components` | `adsorptive_component` | Collection name can align with schema, but nested `name`/`formula` keys and compatibility require a separate migration. |
| `pressure`, `loading`, `pressure_saturation` | `adsorp_pressure`/`desorp_pressure`, `adsorp_amount`/`desorp_amount`, `adsorp_p0`/`desorp_p0` | Combined reader data would need branch-specific structures. Conversion to absolute pressure stays in the writer. |
| `measurement` | `adsorp_index`, `desorp_index` | Source IDs may not be sequential branch indices; preserve original identifiers. |
| `branch` | None | Required for combined measurements; AIF represents branches as separate loops. |
| `pressure_relative`, `pressure_mode`, `pressure_saturation_unit` | No direct field | Needed internally for ratio/percent interpretation and conversion; do not label ratios as absolute pressure. |
| `adsorbate_saturation_pressure` | `adsorp_p0`, `desorp_p0` | Scalar source property versus per-point loop values; require confirmed units and applicability before expanding. |
| `material_mass_initial`, `material_volume`, `adsorbate_molecular_weight` | No exact existing equivalent | Initial versus reference sample mass differs; volume is not density; adsorptive molar mass is not adsorbent molar mass. |
| `measurement_duration`, `equilibration_time`, `measurement_time`, `time_total`, `time_point` | No direct duration/time-column equivalent | AIF's shared `units_time` does not establish a destination field; preserve source units and distinguish duration from timestamps. |
| `serialnumber`, `instrument_version`, `instrument_details`, cell/void/dead volumes, errors and remaining DVS metadata | Manufacturer-specific fields | No exact standard field; merging into `exptl_instrument` or `adsnt_info` would lose structure. |
