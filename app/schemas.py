"""Контракти даних між агентами: кожен агент повертає JSON за схемою."""

from typing import Literal

from pydantic import BaseModel, Field

SEVERITIES = ("S1", "S2", "S3", "S4", "S5")
PRIORITIES = ("P1", "P2", "P3")


class BugCard(BaseModel):
    title: str = Field(description="Short defect title: component and what is wrong")
    steps: list[str] = Field(
        description="Steps to reproduce, one user action per item, without numbering. "
        "Empty list if the report does not say what the user did"
    )
    expected: str = Field(description="What should happen after the last step")
    actual: str = Field(description="What really happens, only facts from the report")
    missing_info: list[str] = Field(
        description="Questions to the reporter whose answers are needed to reproduce the bug"
    )


class Classification(BaseModel):
    component: Literal["booking", "payment", "services", "access", "server", "interface", "other"]
    bug_type: Literal["logic", "security", "data", "reliability", "usability", "text"]
    severity: str = Field(description="One of S1, S2, S3, S4, S5 by the scale")
    reason: str = Field(description="One sentence: which rule of the scale applies")


class Impact(BaseModel):
    affected: str = Field(description="Who is affected and how often, only from the report")
    money_or_data_risk: bool = Field(
        description="True if money or stored data can be wrong or lost"
    )
    workaround: str = Field(description="Workaround from the report or 'немає'")
    priority: str = Field(description="One of P1, P2, P3 by the scale")


# Рядок замість Literal: недопустиме значення не обриває запуск винятком,
# його помічає вузол gate і повертає керівникові тріажу.
class TriageDecision(BaseModel):
    decision: Literal["APPROVE", "REVISE", "ASK_REPORTER"]
    severity: str = Field(description="Final severity: S1, S2, S3, S4 or S5")
    priority: str = Field(description="Final priority: P1, P2 or P3")
    reason: str = Field(description="One or two sentences that justify severity and priority")
    comments: list[str] = Field(
        description="For REVISE: changes to the card. For ASK_REPORTER: questions to the reporter. "
        "Empty for APPROVE"
    )
    knowledge: list[str] = Field(
        default_factory=list, description="Sources of the used fragments, e.g. [[Note#Heading]]"
    )
    duplicate_of: str = Field(
        default="", description="Number of the known defect with the same symptom or empty string"
    )
