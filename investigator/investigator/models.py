"""The subset of an axe-core result used by the investigator."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Selector = Annotated[Text, StringConstraints(max_length=500)]
ShadowTarget = Annotated[list[Selector], Field(min_length=1, max_length=32)]
Impact = Literal["minor", "moderate", "serious", "critical"]


class AxeNode(BaseModel):
    target: list[Selector | ShadowTarget] = Field(min_length=1, max_length=32)
    html: Annotated[Text, StringConstraints(max_length=32_000)]
    impact: Impact | None = None
    failureSummary: Annotated[str, StringConstraints(max_length=32_000)] | None = None


class AxeViolation(BaseModel):
    id: Annotated[Text, StringConstraints(max_length=128)]
    impact: Impact | None = None
    nodes: list[AxeNode] = Field(min_length=1, max_length=10_000)


class AxeResult(BaseModel):
    violations: list[AxeViolation] = Field(max_length=1_000)


class Analysis(BaseModel):
    root_cause: Annotated[Text, StringConstraints(max_length=2_000)]
    suggested_fix: Annotated[Text, StringConstraints(max_length=2_000)]
