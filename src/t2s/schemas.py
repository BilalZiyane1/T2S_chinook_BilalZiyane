"""Structured inputs and outputs used by the generation chain and API."""

from pydantic import BaseModel, Field, field_validator


class SQLOutput(BaseModel):
    """A generated SQLite query and a short description of its intent."""

    sql: str = Field(description="A single read-only SQLite SELECT query.")
    explanation: str = Field(description="One or two sentences explaining the query.")

    @field_validator("sql", "explanation")
    @classmethod
    def reject_blank_values(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("The field must not be blank.")
        return value.strip()


class AskRequest(BaseModel):
    question: str = Field(min_length=1)

    @field_validator("question")
    @classmethod
    def normalize_question(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Question must not be blank.")
        return normalized


class AskResponse(BaseModel):
    answer: str
    sql: str | None
    rows: list[dict[str, object]]
    attempts: int
    latency_ms: float
