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
`_adsnt_molar_mass`, `_instrument_temperature_manifold`).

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
| `sample_molecular_weight` (BEL) | `adsnt_molar_mass` | Numeric. |
| `adsorptive_surface_area` (BEL) | `adsorptive_cross_sectional_area` | String, unit suffix retained. |

Note: `aif_dictionary.json` has no `analysis` or `instrument` sections; the
canonical tags that are in the v1p0 schema table pass validation only because
the dictionary root allows additional properties. Adding these sections
upstream remains an open item.

### Key standardisation decisions

Agreed conversions from the parser-key audit. Status: **agreed** (implement),
**dig deeper** (evidence collected, decision pending), **no change**.

| Current key(s) | Source | Agreed canonical key | Status | Notes |
|---|---|---|---|---|
| `adsnt_molecular_weight` | BEL (`sample molecular weight`) | `adsnt_molar_mass` | **done** | Schema key exists; the BEL value is the adsorbent molar mass. `units_molecular_weight` is set when the source states a unit (BEL CSV/Excel); the DAT format states none. |
| `material_mass_initial` | SMS DVS (`initial mass [mg]`) | `adsnt_sample_mass_before_degas` | **done** | New parser key, not in the AIF dictionary; written as `_smsdvs_adsnt_sample_mass_before_degas`. Distinct from `adsnt_sample_mass` (the DVS "ref. mass"). |
| `error` | mic (`primary data` column) | `instrument_errors` | **done** | Unifies with the existing BEL key; both hold instrument warning strings. |
| `report_operator`, `report_date` | qnt | `analysis_report_operator`, `analysis_report_date` | **done** | Report provenance (when the report was made), not experiment metadata. |
| `exptl_date_report` | mic (`report time`) | `analysis_report_date` | **done** | Same meaning as qnt `report_date`. |
| `material_description` | qnt (`Sample Desc:`) | `adsnt_info` | **done** | Describes the material. |
| `adsorbate_molecular_weight` | qnt (`molec. wt:`) | `adsorptive_molecular_weight` | **done** | Schema key; the value's unit is split into `units_molecular_weight`. |
| `adsorptive_surface_area` | BEL | `adsorptive_cross_sectional_area` | **done** | Same quantity as the BEL `adsorptive cross section area` row; schema key. |
| `exptl_date_report` | mic (`report time`) | `analysis_report_date` | **done** | Duplicate mic entry removed; the report time now maps only to `analysis_report_date`. |
| `c:` / `bet surface area:` (trailing punctuation) | 3P Excel | `analysis_bet_c_constant` / `analysis_bet_area` | **done** | Labels are matched punctuation-insensitively via `search_key_clean_in_def_dict`; unrecognized keys are stripped of trailing `:`/`;`/`,`/`=` before namespacing. |
| `sample` (currently uncaptured) | 3P Excel | `adsnt_material_name` | **done** | 3P reports carry both a material name and a sample id (`adsnt_sample_name`); the XML parser already maps `SampleName`→material, `SampleNum`→sample. |
| `measurement` | 3P Excel | `index` | **done** | Sequential per-branch counter in 3P reports; written as the `_adsorp_index`/`_desorp_index` loop key. |
| `time_total` | mic | `time_elapsed` | **done** | Cumulative elapsed minutes from measurement start. Written as the `_adsorp_time_elapsed`/`_desorp_time_elapsed` loop column. |
| `measurement_time` | qnt | `time_elapsed` | **done** | Cumulative elapsed minutes from measurement start. Same loop column as mic. |
| `time_point` | 3P Excel | `date_step` | **done** | Wall-clock timestamp per point. Written as the `_adsorp_date_step`/`_desorp_date_step` loop column (text values). |
| `experiment_time` + `experiment_date` (`Time` + `Day`) | 3P XML | `date_step` | **done** | The two raw columns are combined into one ISO `date_step` column (`Day` + `T` + `Time`). |
| `dose` | BEL | — | dig deeper | Dose number is dosing-manifold bookkeeping, not necessarily an equilibrium index. Keep manufacturer-specific until confirmed. |
| `comment` | mic, qnt (`Comment:`) | — | dig deeper | Content varies: mic comments sometimes hold degas conditions (`adsnt_degas_summary` candidate), qnt `Comment:` sometimes repeats the sample id. Cannot map blindly. |
| `equilibration_time`, `equilibration_timeout`, `pressure_tolerance` (data columns) | qnt | — | no change | Fixed instrument settings repeated per row, not measurements. The scalar `exptl_equilibration_time`/`exptl_pressure_tolerance` metadata keys are correct and stay. |
| `adsnt_volume` | qnt (`sample volume`) | `adsnt_volume` | agreed | Transmitted as-is; written as `_qnt_adsnt_volume`. |
| `exptl_volume_void`, `exptl_pressure_tolerance`, `exptl_equilibration_time`, `exptl_instrument` | all | — | no change | Confirmed correct. |
| `category` | NIST | `_nist_category` | **done** | Source provenance kept alongside `exptl_method`; namespaced with the other non-canonical NIST keys. |
| `citation_institution` | generic CSV | — | no change | |
| `analysis_bet_area_point` | 3P | — | no change | Single-point BET is a distinct quantity from multipoint `analysis_bet_area`. |

**Sample name vs material name.** Only 3P (both formats) and the generic
formats provide the two identities separately; there `adsnt_material_name`
and `adsnt_sample_name` are genuinely distinct. BEL, mic, qnt and DVS sources
have a single label, so both keys are identical by construction in those
parsers and remain identical; the writer's fallback behaviour is unchanged.

**BET analysis keys.** `analysis_bet_c_constant`,
`analysis_bet_pressure_range_min` and `analysis_bet_pressure_range_max` are
added to the parser mappings: 3P `c:` maps to `analysis_bet_c_constant`;
the pressure-range keys are mapped when a report states them.

**Analysis units.** 3P analysis results are currently unit-less. Parsers set
`units_surface_area` (`m2/g`), `units_pore_volume` (`cm3/g`) and
`units_pore_size` (`nm`) at parse time.

**Time columns.** Cumulative time-from-start columns map to `time_elapsed`
and per-point wall-clock timestamps map to `date_step`. Both are transmitted
in the parser data dictionaries and written into the AIF branch loops as
`_adsorp_time_elapsed`/`_desorp_time_elapsed` (numeric) and
`_adsorp_date_step`/`_desorp_date_step` (text). The reader keeps text
`date_step` values as strings on round-trip. 3P XML combines its separate
`Day` and `Time` attributes into one `date_step` column.

**Audit stamping.** The writer stamps `audit_creation_date` (UTC) for every
filetype, and additionally `audit_creation_method` (`parsed from source
file`) and `audit_creation_software` (package and version) for manufacturer
formats. `generic`, `nist` and `aif` output carries only the date; callers
who supply their own audit values are respected.

**Manufacturer-specific keys.** All manufacturer extra fields are kept — they
carry real provenance. Each parser namespaces its own unrecognized keys at
parse time via `namespace_unknown_keys` (keys defined in the parser's
`_META_DICT` plus parser-derived keys pass through unprefixed; everything
else gets `_<filetype>_`, e.g. `_3p_bet_surface_area_u003A_`,
`_bel_instrument_comment3`, `_qnt_audit_filename`,
`_smsdvs_instrument_method_name`). The writer is agnostic: it performs no
prefixing and writes whatever keys it receives. NIST namespaces its own
non-canonical keys with `_nist_` at parse time (e.g. `_nist_category`,
`_nist_custom`).

**`sorbed_amount_basis` vs `adsnt_basis` (detailed).** The two keys look
redundant but describe the two halves of a loading unit:

- `sorbed_amount_basis` classifies the *numerator* — what the sorbed amount
  is counted in: `molar` (mmol, cm3(STP)), `mass` (mg), `volume_gas` (cm3 at
  measurement temperature), or a fraction/percent.
- `adsnt_basis` classifies the *denominator* — what the amount is normalised
  per: `mass`, `volume` or `molar` quantity of adsorbent.

Normally both are derived together by `parse_loading_string` from one string
(`cm3(STP)/g` → molar/mass). Three divergences were found:

1. `qnt_txt` derives `adsnt_basis` with
   `find_sorbed_amount_basis(mass_unit)` — the *loading*-unit classifier. For
   a gram sample it happens to return `mass`, but for a volume-based sample
   unit it would return `volume_gas` and emit the spurious "ambiguous loading
   unit" warning, where `find_adsorbent_basis` would correctly return
   `volume`.
2. `sms_dvs` hardcodes `sorbed_amount_basis='percent'`,
   `adsnt_basis='mass'` with `units_sorbed_amount=None`; the writer
   reconstructs `wt%` from the percent basis. Here `adsnt_basis` is the only
   record that the percentage is a *mass* percent rather than a mole percent.
3. The writer consumes `sorbed_amount_basis` (percent → `wt%`) but pops and
   discards `adsnt_basis`; it is never written to the AIF. When the loading
   string carries a denominator, the final `units_sorbed_amount` already
   encodes it, so `adsnt_basis` is redundant — it only carries information in
   the percent case.

Decision needed: (a) keep both keys, fix the qnt derivation to use
`find_adsorbent_basis`, and document `adsnt_basis` as parser-internal; or
(b) drop `adsnt_basis` and encode the denominator in `units_sorbed_amount`
for the percent case as well. **Option (a) was implemented**: the qnt bug is
fixed (`find_adsorbent_basis` on the mass unit) and `adsnt_basis` remains a
parser-internal key, consumed by the writer but not written to the AIF.

### Other possible renamings (deferred)

Rows decided in the standardisation table above have been removed from this
list; the remaining rows still need a decision.

| Existing name | Possible AIF-style name | Issue / decision needed |
|---|---|---|
| `isotherm_type`, `isotherm_data` | `exptl_isotherm_type` | AIF means absolute/excess/net; generic formats may mean point/model. Different concepts. |
| `adsorptive_components` | `adsorptive_component` | Collection name can align with schema, but nested `name`/`formula` keys and compatibility require a separate migration. |
| `pressure`, `loading`, `pressure_saturation` | `adsorp_pressure`/`desorp_pressure`, `adsorp_amount`/`desorp_amount`, `adsorp_p0`/`desorp_p0` | Combined reader data would need branch-specific structures. Conversion to absolute pressure stays in the writer. |
| `branch` | None | Required for combined measurements; AIF represents branches as separate loops. |
| `pressure_relative`, `pressure_mode`, `pressure_saturation_unit` | No direct field | Needed internally for ratio/percent interpretation and conversion; do not label ratios as absolute pressure. |
| `adsorbate_saturation_pressure` | `adsorp_p0`, `desorp_p0` | Scalar source property versus per-point loop values; require confirmed units and applicability before expanding. |
