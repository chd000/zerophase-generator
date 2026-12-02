import re
from dataclasses import dataclass, field
from typing import List

_SCT_SWAP_RE = re.compile(r"^(ODS)_(.+)_SCT_(.+)$", re.IGNORECASE)


def _swap_sct(name: str) -> str:
    match = _SCT_SWAP_RE.match(name.strip())
    if not match:
        return name.strip()
    return "{}_SCT_{}_{}".format(match.group(1), match.group(2), match.group(3))


@dataclass
class SourceAttribute:
    name: str = ""
    data_type: str = ""
    description: str = ""
    pk: bool = False


@dataclass
class SourceTable:
    system: str = ""
    db: str = ""
    schema: str = ""
    table: str = ""
    description: str = ""
    inc_table: str = ""
    tgt_table: str = ""
    workflow: str = ""
    comment: str = ""
    attributes: List[SourceAttribute] = field(default_factory=list)
    stg_attributes: List[SourceAttribute] = field(default_factory=list)

    @property
    def _ods_base(self) -> str:
        inc = self.inc_table.strip()
        if inc:
            upper = inc.upper()
            if upper.endswith("_INC") or upper.endswith("_SRC"):
                return inc[:-4]
            return inc
        tgt = self.tgt_table.strip()
        if tgt.upper().endswith("_TGT"):
            return tgt[:-4]
        return "ODS_{}_{}".format(self.schema.strip(), self.table.strip())

    @property
    def _ods_base_sct_first(self) -> str:
        return _swap_sct(self._ods_base)

    @property
    def src_name(self) -> str:
        return self._ods_base_sct_first + "_SRC"

    @property
    def mapping_name(self) -> str:
        return "MAP_" + self.src_name

    @property
    def base_name(self) -> str:
        return self._ods_base_sct_first.upper()

    @property
    def workflow_stem(self) -> str:
        workflow = self.workflow.strip()
        if workflow:
            if workflow.upper().startswith("WF_"):
                workflow = workflow[3:]
            return workflow
        return self._ods_base

    @property
    def dlt_name(self) -> str:
        return self._ods_base_sct_first + "_DLT"

    @property
    def tgt_name(self) -> str:
        base = self.tgt_table.strip()
        if base:
            return _swap_sct(base)
        return self._ods_base_sct_first + "_TGT"

    def stage_table_name(self, stage: str) -> str:
        if stage == "SRC":
            return self.src_name
        if stage == "DLT":
            return self.dlt_name
        return self.tgt_name

    def mapping_name_for(self, stage: str) -> str:
        return "MAP_" + self.stage_table_name(stage)
