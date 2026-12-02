import re
from typing import List, Tuple

from .excel_reader import read_sheets, sheet_names
from .models import SourceAttribute, SourceTable

SHEET_TABLES = "Таблицы источника"
SHEET_ATTRIBUTES = "Атрибуты источника"
SHEET_ATTRIBUTES_PREFIX = "Атрибуты источ"
SHEET_DESCRIPTION = "Описание таблиц"

_WS_RE = re.compile(r"\s+")
_STAGE_SUFFIX_RE = re.compile(r"(?:^|[^A-ZА-ЯЁ])(SRC|DLT|TGT)$", re.IGNORECASE)
_HEADER_SCAN = 5

_TABLE_TITLES = (
    "СИ",
    "БД",
    "Схема",
    "Таблица источника",
    "Описание таблиц источников",
    "Описание таблиц источника",
    "Описание таблицы",
    "Инкрементальная таблица",
    "Таргетная таблица",
    "Workflow IPC",
    "Комментарий",
    "Комментарии",
)

_DESCRIPTION_TITLES = (
    "Таблица",
    "Таблица SCT",
    "Таблица таргет",
    "Атрибуты источника",
    "Тип данных",
    "PK",
)

_ATTRIBUTE_TITLES = (
    "Схема",
    "Таблица источника",
    "Атрибут источника",
    "Наименование атрибута",
    "Тип данных",
    "Описание атрибута",
    "PK",
)


def _stage_suffix(title: str) -> str:
    match = _STAGE_SUFFIX_RE.search(str(title).strip())
    return match.group(1).upper() if match else ""


def _row_titles(row: dict) -> set:
    return {str(value).strip() for value in row.values()}


def _header_columns(rows, header_indices) -> dict:
    headers = {}
    for index in header_indices:
        for column, value in rows[index].items():
            title = str(value).strip()
            if title and title not in headers:
                headers[title] = column
    return headers


def _split_header(rows, titles, allow_stage: bool = False) -> Tuple[dict, int]:
    titles = set(titles)
    first = None
    known = set()
    for index in range(min(_HEADER_SCAN, len(rows))):
        row_titles = _row_titles(rows[index])
        found = row_titles & titles
        if found or (allow_stage and any(_stage_suffix(title) for title in row_titles)):
            first = index
            known = found
            break
    if first is None:
        return {}, 0
    last = first
    if first + 1 < len(rows):
        extra = _row_titles(rows[first + 1]) & (titles - known)
        if extra:
            last = first + 1
    return _header_columns(rows, range(last + 1)), last + 1


def _column_for(headers: dict, titles, suffix: str = "") -> str:
    for title, column in headers.items():
        if title in titles or (suffix and _stage_suffix(title) == suffix):
            return column
    return ""


def _cell(cells: dict, column: str) -> str:
    if not column:
        return ""
    return str(cells.get(column, "") or "").strip()


def _identifier(cells: dict, column: str) -> str:
    return _WS_RE.sub("", _cell(cells, column))


def _unquoted(text: str) -> str:
    text = text.strip()
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        text = text[1:-1].strip()
    return text


def _text(cells: dict, column: str) -> str:
    return _WS_RE.sub(" ", _cell(cells, column)).strip()


def _table_columns(headers: dict) -> dict:
    return {
        "system": _column_for(headers, ("СИ",)),
        "db": _column_for(headers, ("БД",)),
        "schema": _column_for(headers, ("Схема",)),
        "table": _column_for(headers, ("Таблица источника",)),
        "description": _column_for(
            headers,
            ("Описание таблиц источников", "Описание таблиц источника", "Описание таблицы"),
        ),
        "inc_table": _column_for(headers, ("Инкрементальная таблица",), suffix="SRC"),
        "tgt_table": _column_for(headers, ("Таргетная таблица",), suffix="TGT"),
        "workflow": _column_for(headers, ("Workflow IPC",)),
        "comment": _column_for(headers, ("Комментарий", "Комментарии")),
    }


def _attribute_columns(headers: dict) -> dict:
    return {
        "schema": _column_for(headers, ("Схема",)),
        "table": _column_for(headers, ("Таблица источника",)),
        "name": _column_for(headers, ("Атрибут источника", "Наименование атрибута")),
        "data_type": _column_for(headers, ("Тип данных",)),
        "avro_type": _column_for(headers, ("Тип AVRO",)),
        "description": _column_for(headers, ("Описание атрибута",)),
        "pk": _column_for(headers, ("PK",)),
    }


def _description_columns(headers: dict) -> dict:
    return {
        "table": _column_for(headers, ("Таблица",)),
        "schema_table": _column_for(headers, ("Таблица SCT",)),
        "tgt_table": _column_for(headers, ("Таблица таргет",)),
        "name": _column_for(headers, ("Атрибуты источника",)),
        "data_type": _column_for(headers, ("Тип данных",)),
        "pk": _column_for(headers, ("PK",)),
    }


def _attribute_sheets(xlsx_path: str) -> List[str]:
    found = sheet_names(xlsx_path)
    return [name for name in found if name.strip().startswith(SHEET_ATTRIBUTES_PREFIX)]


def _load_standard(xlsx_path: str) -> List[SourceTable]:
    wanted = [SHEET_TABLES] + _attribute_sheets(xlsx_path)
    sheets = read_sheets(xlsx_path, wanted)
    table_rows, table_red = sheets[SHEET_TABLES]
    table_headers, table_start = _split_header(table_rows, _TABLE_TITLES, allow_stage=True)
    table_cols = _table_columns(table_headers)
    tables = []
    for index, cells in enumerate(table_rows[table_start:], start=table_start):
        if table_red[index]:
            continue
        table = SourceTable(
            system=_text(cells, table_cols["system"]),
            db=_identifier(cells, table_cols["db"]),
            schema=_identifier(cells, table_cols["schema"]),
            table=_identifier(cells, table_cols["table"]),
            description=_text(cells, table_cols["description"]),
            inc_table=_identifier(cells, table_cols["inc_table"]),
            tgt_table=_identifier(cells, table_cols["tgt_table"]),
            workflow=_text(cells, table_cols["workflow"]),
            comment=_text(cells, table_cols["comment"]),
        )
        if table.table or table.inc_table or table.tgt_table:
            tables.append(table)
    attribute_titles = set(_ATTRIBUTE_TITLES)
    by_key = {(t.schema.upper(), t.table.upper()): t for t in tables}
    red_attribute_keys = set()
    loaded = False
    for sheet in wanted[1:]:
        attribute_rows, attribute_red = read_sheets(xlsx_path, [sheet])[sheet]
        attribute_headers, attribute_start = _split_header(attribute_rows, attribute_titles)
        attribute_cols = _attribute_columns(attribute_headers)
        for index, cells in enumerate(attribute_rows[attribute_start:], start=attribute_start):
            key = (
                _identifier(cells, attribute_cols["schema"]).upper(),
                _identifier(cells, attribute_cols["table"]).upper(),
            )
            if attribute_red[index]:
                if any(key):
                    red_attribute_keys.add(key)
                continue
            name = _unquoted(_identifier(cells, attribute_cols["name"]))
            if not name:
                continue
            table = by_key.get(key)
            if table is None:
                continue
            table.attributes.append(
                SourceAttribute(
                    name=name,
                    data_type=_text(cells, attribute_cols["data_type"])
                    or _text(cells, attribute_cols["avro_type"]),
                    description=_text(cells, attribute_cols["description"]),
                    pk=_cell(cells, attribute_cols["pk"]).upper() == "Y",
                )
            )
        loaded = loaded or bool(attribute_cols["name"])
    if not loaded:
        raise KeyError("Листы с атрибутами ({}) не распознаны.".format(SHEET_ATTRIBUTES))
    return [
        table for table in tables
        if table.attributes
        or (table.schema.upper(), table.table.upper()) not in red_attribute_keys
    ]


def _split_schema_table(value: str) -> Tuple[str, str]:
    text = str(value or "").strip()
    if "." in text:
        schema, _, table = text.rpartition(".")
        return schema.strip(), table.strip()
    return "", text


def _load_description(xlsx_path: str) -> List[SourceTable]:
    rows, red = read_sheets(xlsx_path, [SHEET_DESCRIPTION])[SHEET_DESCRIPTION]
    headers, start = _split_header(rows, _DESCRIPTION_TITLES)
    cols = _description_columns(headers)
    if not cols["name"] or not cols["data_type"] or not cols["tgt_table"]:
        raise KeyError(
            "На листе {!r} не найдены колонки атрибутов "
            "(Таблица таргет / Атрибуты источника / Тип данных).".format(SHEET_DESCRIPTION)
        )
    tables: List[SourceTable] = []
    by_tgt = {}
    for index, cells in enumerate(rows[start:], start=start):
        name = _unquoted(_identifier(cells, cols["name"]))
        tgt = _identifier(cells, cols["tgt_table"])
        if not name or not tgt.upper().endswith("_TGT"):
            continue
        table = by_tgt.get(tgt)
        if table is None:
            schema, source_table = _split_schema_table(_cell(cells, cols["schema_table"]))
            if not source_table:
                source_table = _identifier(cells, cols["table"])
            table = SourceTable(schema=schema, table=source_table, tgt_table=tgt)
            tables.append(table)
            by_tgt[tgt] = table
        attribute = SourceAttribute(
            name=name,
            data_type=_text(cells, cols["data_type"]),
            pk=_cell(cells, cols["pk"]).upper() == "Y",
        )
        if red[index]:
            table.stg_attributes.append(attribute)
        else:
            table.attributes.append(attribute)
    for table in tables:
        if not table.schema:
            base = table.tgt_table.strip()
            table.schema = base[4:] if base.upper().startswith("ODS_") else base
        table.workflow = "ODS_{}_{}".format(table.schema.strip(), table.table.strip())
    return tables


def load_source_tables(xlsx_path: str) -> List[SourceTable]:
    found = sheet_names(xlsx_path)
    if SHEET_TABLES in found:
        return _load_standard(xlsx_path)
    if SHEET_DESCRIPTION in found:
        return _load_description(xlsx_path)
    raise KeyError(
        "Не найден ни лист {!r}, ни лист {!r}. Доступные листы: {}".format(
            SHEET_TABLES, SHEET_DESCRIPTION, ", ".join(found)
        )
    )
