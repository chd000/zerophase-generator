# CLAUDE.md — project context for zerophase_generator

> File for agents: quick project onboarding. Update it after significant changes.

## What this project is

A generator of **Informatica PowerCenter** artifacts from Excel source descriptions (OVYUL project, "phase 0" ODS loading). Input: a `.xlsx` describing source tables and attributes. Output: import-ready XML mappings of three stages (SRC/DLT/TGT), DDL scripts for staging tables, table workflows with worklets, per-schema control (master) workflows, and a `dwh_process.sql` script (INSERTs into DWH_PROCESS).

Pure Python 3.9+, **standard library only** (tkinter for GUI, zipfile+ElementTree for xlsx reading) — no third-party dependencies, and none should be added. End users mostly run Windows; development also happens on macOS.

## Running and verifying

```bash
python main.py                # GUI
python main.py --headless --excel <file.xlsx> --out <dir>      # CLI
python -m py_compile generator/*.py main.py    # minimum check after edits
```

- There is **no test framework** in this project. Verification is done by headless runs against sample Excel files (owned by the project owner) and by diffing generated files (`CREATION_DATE` and UUID in XML are regenerated on every run — exclude them from diffs).
- CLI exit code: `0` — files created, `1` — nothing created.
- Code style: almost no comments, `str.format` formatting (not f-strings), user-facing log messages in Russian.

## Structure

```
main.py                          GUI (tkinter) + CLI + generate_tables() — generation orchestration,
                                 build_process_ids() — running PROCESS_ID numbering from one start ID
generator/
  __init__.py                    public exports
  excel_reader.py                xlsx reading without openpyxl: sheets, rows, cells,
                                 fills from styles.xml (RGB / indexed / theme+tint), "red row" detection
  loader.py                      parsing sheets into the model: _load_standard ("Source tables" +
                                 all "Атрибуты источ…" sheets) and _load_description ("Описание таблиц"); 
                                 format chosen by presence of the sheet
  models.py                      SourceTable / SourceAttribute (incl. stg_attributes) and naming rules
                                 (_ods_base from inc_table, else tgt_table) for src/dlt/tgt/base/workflow_stem
  xml_generator.py               SRC/DLT/TGT mapping XML, data type parser, ODS$*/DWH$* technical fields
  ddl_generator.py               CREATE TABLE for SRC/DLT/TGT (via _build_fields from xml_generator);
                                 STG_* columns (stg_attributes) go into the TGT CREATE TABLE only
  process_sql_generator.py       dwh_process.sql: one INSERT per row, 3 rows (SRC/DLT/TGT) per table
  workflow_generator.py          table workflow (token @@...@@ substitution into template), _process_id
  workflow_template.py           large XML template of the table workflow
  master_workflow_generator.py   schema control workflow (wf_load_prm_ODS_<schema>)
  master_workflow_template.py    XML template of the control workflow
  settings.py                    GeneratorSettings — all environment parameters, edited manually
РУКОВОДСТВО_ПОЛЬЗОВАТЕЛЯ.md      detailed user manual (in Russian) — read it first
README.md                        version history
```

## Two Excel formats (critical context!)

The project supports **two formats** of the description file; `load_source_tables` chooses by sheet presence ("Таблицы источника" → `_load_standard`, otherwise "Описание таблиц" → `_load_description`). The old/new difference inside `_load_standard` is detected per table from its data.

**Old format** ("Source tables" sheet, headers in row 1):
- columns "Инкрементальная таблица" / Incremental table (name like `ODS_KKT_ABC_TABLE_INC`), "Таргетная таблица" / Target table, "Workflow IPC", "Комментарий" / Comment.

**New format** (group header row `Source`/`Target`, real headers in row 2):
- instead of the incremental column — an SRC column headed like `Таблица ODS_EXAMPLE_..._SM2_SRC` (a **team name** precedes the suffix, e.g. `SM2`; it is ignored during parsing: the parser looks for the `_SRC`/`_DLT`/`_TGT` suffix at the end of the header);
- similarly `_TGT` instead of the target column; the `_DLT` column is ignored — the name is derived;
- "Source attributes" sheets (several allowed; recognized by the name prefix «Атрибуты источ», e.g. «Атрибуты источника 1» and «Атрибуты источинка 2» with a typo): instead of "Атрибут источника" — "Наименование атрибута" / Attribute name (two columns share this title — the first one, on the source side, is used); if "Тип данных" / Data type is empty, the type is taken from "Тип AVRO" / AVRO type (the parser supports AVRO/JSON: `"string"`, `{"type":"long","logicalType":"timestamp-micros"}`, etc.).

**Description format** (the single sheet "Описание таблиц", one row = one attribute):
- columns "Таблица SCT" (`TROK_SCT.CSSCEFI` → schema before the dot, source table after), "Таблица" (fallback when "Таблица SCT" has no dot), "Таблица таргет" (`ODS_..._TGT` — rows are grouped into tables by it), "Атрибуты источника", "Тип данных", "PK";
- **red rows = STG_* service attributes** (STG_HASH etc., not present on the source): they go to `stg_attributes` → columns in the TGT CREATE TABLE only, never into mapping XML (NULL on load). Non-STG red rows are skipped as usual.

Headers of sheets are searched in the **first 5 rows** (the header block may span 1–2 rows). Data follows immediately after the header.

### Naming rules (change only on explicit request from the owner!)

- Base name (`_ods_base` in `models.py`) — the incremental name: `ODS_..._INC`/`ODS_..._SRC` → cut the suffix. If the incremental column is empty, the target table `ODS_..._TGT` is used (description format relies on this); if both empty — `ODS_<Schema>_<Table>_INC`.
- **SCT-first swap** (`_swap_sct` in `models.py`, applied via `_ods_base_sct_first`): produced names only (src/dlt/tgt names, `base_name`, mappings, worklets, DDL tables/file names, DWH_PROCESS, reject files `ods_@@STEM@@_*.bad`) get `ODS_<SYS>_SCT_<REST>` → `ODS_SCT_<SYS>_<REST>` (e.g. 2730: `ODS_CPRA_SCT_CPRCIOTT` → `ODS_SCT_CPRA_CPRCIOTT`; for 3714 `ODS_SCT_TROK_*` it is identity). NOT swapped: `workflow_stem`/wf names (`wf_ODS_CPRA_SCT_*`, master list `$$wf_TAB_NAME` = `workflow_stem[4:]`), Sql Query source reference `table.schema.table` (`CPRA_SCT.CPRCIOTT`, xml_generator.py `_sql_query`), control workflow name `wf_load_prm_ODS_<schema>` (from `table.schema`).
- Mappings: `MAP_<src/dlt/tgt name>`; worklets: `wk_<src name without _SRC>_SRC/_DLT/_TGT`; DDL file: `<src name without _SRC>.sql`.
- **Table workflow**: `wf_ + workflow_stem` (`models.py`; `workflow_stem` uses `table.workflow` when set, else `_ods_base`):
  - new format (the incremental column value ends with `_SRC`) → team suffix is included: `wf_ODS_EXAMPLE_TABLE1_SM2`;
  - old format → as before: `wf_ODS_<Schema>_<Table>` (base_name);
  - description format → from "Таблица SCT" (`<schema>.<source table>`, e.g. `TROK_SCT.CSSCEFI`): `_load_description` sets `table.workflow = "ODS_" + schema + "_" + table` → `wf_ODS_TROK_SCT_CSSCEFI` (mappings/DDL stay from the target name with SCT-first swap: `ODS_CPRA_SCT_CPRCIOTT_TGT` → `ODS_SCT_CPRA_CPRCIOTT_*`, `ODS_SCT_TROK_CSSCEFI_TGT` stays as is).
- **Control workflow** starts table workflows by name: command `pmcmd startworkflow ... wf_ODS_$$wf_TAB_NAME`, and `$$wf_TAB_NAME` comes from the table list (`master_workflow_generator.py`) — this list is **always kept in sync** with workflow_stem. If you change the workflow naming rule, change it there too.
- `wf_load_prm_ODS_<SCHEMA>` — control workflow name; independent of the format.

## Key behavioral rules (already implemented)

1. **Technical fields**: `DWH$CHANGE_DATE/TYPE`, `ODS$OP_SEQ/OP_CSN/OP_TYPE/COMMIT_TS/PROCESSED_DT` are added by the generator itself (`TECH_FIELD_SPECS` in `xml_generator.py`, filter `_business_attributes`). If they are listed on the attributes sheet (happens in the new format), no duplicates are created. Do not remove this filter — without it mappings get two ports with the same name and cannot be imported into PowerCenter.
2. **Red rows**: rows highlighted with red fill are excluded from generation (unneeded tables/attributes). The definition of a "red" row is in `excel_reader.py` (`_is_red`; style on the row itself or ≥ half of the filled cells; a single red cell or an all-red column does not mark a row). If all attributes of a table are marked red, the table is skipped too (`loader.py`).
3. **PK**: DLT/TGT require at least one attribute with `Y` in the PK column (Latin `Y` only); without it `[ERROR] ... PK attributes required`, SRC is generated with a warning. A frequent source of user questions.
4. **Oracle reserved names** `DATE/TYPE/NUMBER/INDEX` are renamed in ports (`DTE/TPE/NMBR/INDX`) and quoted in the SRC Sql Query.
5. **Process ID**: one **starting** ID for the whole run (GUI dialog field / `--process-id` CLI flag). `build_process_ids` in `main.py` numbers stages in sheet order across all tables: SRC=n, DLT=n+1, TGT=n+2, next table SRC=n+3 … Empty/non-numeric — fallback stubs from settings (`wk_process_id_src/_dlt/_tgt`). The same numbering lands in the workflows and in `dwh_process.sql`.
6. **dwh_process.sql** (`process_sql_generator.py`): one standalone `INSERT INTO DWH_PROCESS VALUES (...);` per row (Oracle rejects the multi-row `VALUES (...), (...)` syntax before 23ai), 3 rows (SRC/DLT/TGT) per table; format `(ID, NULL, 'MAP_...', 100, -1, 'MAP_...', 'N', 'F', 'PREFIX', 1, 'A')`. PREFIX = first schema segment != "SCT" (`CPRA_SCT`→`CPRA`, `TROK_SCT`→`TROK`; override `dwh_process_schema_prefix`); tail constants in `dwh_process_tail`. Written to `<out>/<SCHEMAS>/sql/dwh_process.sql` (schemas joined with `+`).
7. **GUI log** cannot be edited but can be selected and copied (Ctrl+C/Cmd+C/context menu) — input blocking is done via `bind("<Key>")` returning `"break"`, not via `state=DISABLED`.

## Environment configuration

`generator/settings.py` — placeholders (`MY_FOLDER_NAME`, `REPOSITORY`, `STAGE_CONNECT`, `INTEGRATION_SERVICE`, etc.) that the user replaces with their environment values. In the CLI they are overridden by `--folder`/`--repository` flags. Full parameter table — РУКОВОДСТВО_ПОЛЬЗОВАТЕЛЯ.md §4.

## Change history (summary)

- v0.1–1: XML/DDL/workflow generation, OVYUL naming rules, number(p,s) handling, reserved names.
- v1.1 (committed in `12dec37`, `f61c7d3`): support for the new Excel format (SRC/DLT/TGT columns with team name, Source/Target header block, "Наименование атрибута", "Тип AVRO"); technical field deduplication; fix for reading the table description column; table workflow name with team suffix in the new format + control workflow sync; dynamic header search in the first 5 rows.
- v1.2 (in working tree as of 2026-12-02): description format ("Описание таблиц", files 2730/3714) with red rows → STG_* columns in the TGT CREATE TABLE; base name falls back to the target table; multiple attribute sheets by prefix «Атрибуты источ»; `process_sql_generator.py` + `dwh_process.sql`; single starting PROCESS_ID (dialog field / `--process-id`), running numbering in `build_process_ids`; GUI checkbox and CLI `--no-process-sql`. Check `git status` — these may already be committed.

## Typical tasks and pitfalls

- Editing templates (`workflow_template.py`, `master_workflow_template.py`) — these are huge XML strings with `@@NAME@@` tokens; an unfilled token crashes generation with a clear error (`fill_tokens`).
- `_split_header` in `loader.py`: extend the header lists in `_TABLE_TITLES`/`_ATTRIBUTE_TITLES`/`_DESCRIPTION_TITLES`; a header may continue to row 2 only if row 2 contains **new** known titles (protection against data rows containing text identical to a header).
- `_build_fields` from `xml_generator.py` is used by both mappings and DDL — changing fields affects both.
- Data type parsing errors do not stop generation: the stage file is skipped with an `[ERROR]` log entry.
- The user is not a programmer: keep log messages and documentation clear and in Russian; the Excel format should tolerate minor header differences (add column synonyms to the header dictionaries).
