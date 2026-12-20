from typing import Literal
from pydantic import Field
from .models import TrialStart, Id, VersionRef
from .api import TrialPackageRequest


class CourtStart(TrialStart):
    engine: Literal["local", "agentscope"] = "local"
    selected_material_ids: list[Id] | None = Field(default=None, min_length=1)
    analysis_revision: VersionRef | None = None
    fact_ids: list[Id] = Field(default_factory=list)
    reviewed_script: bool = False


class PrepareCourtPack(TrialPackageRequest):
    template: VersionRef
    fact_ids: list[Id] = Field(default_factory=list)
    reviewed_script: bool = False
