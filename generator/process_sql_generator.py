from typing import Iterable, List, Optional

from .models import SourceTable
from .settings import GeneratorSettings
from .workflow_generator import _process_id


def _schema_prefix(schema: str, override: str) -> str:
    if override:
        return override
    parts = [part for part in str(schema or "").split("_") if part]
    for part in parts:
        if part.upper() != "SCT":
            return part.upper()
    return str(schema or "").upper()


def generate_process_sql(
    tables: Iterable[SourceTable],
    settings: Optional[GeneratorSettings] = None,
) -> str:
    settings = settings or GeneratorSettings()
    rows = []
    for table in tables:
        prefix = _schema_prefix(table.schema, settings.dwh_process_schema_prefix)
        for stage in ("SRC", "DLT", "TGT"):
            process_id = _process_id(settings, table, stage)
            mapping = table.mapping_name_for(stage)
            rows.append(
                "{}, NULL, '{}', {}, {}, '{}', '{}', '{}', '{}', {}, '{}'".format(
                    process_id,
                    mapping,
                    settings.dwh_process_tail[0],
                    settings.dwh_process_tail[1],
                    mapping,
                    settings.dwh_process_tail[2],
                    settings.dwh_process_tail[3],
                    prefix,
                    settings.dwh_process_tail[4],
                    settings.dwh_process_tail[5],
                )
            )
    if not rows:
        return ""
    return "\r\n".join(
        "INSERT INTO {} VALUES ({});".format(settings.dwh_process_table, row)
        for row in rows
    ) + "\r\n"
