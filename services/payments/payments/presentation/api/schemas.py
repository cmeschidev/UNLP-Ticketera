"""DTOs de la API (Pydantic)."""

from pydantic import BaseModel


class HealthOut(BaseModel):
    status: str


class ReadyOut(BaseModel):
    status: str
    database: bool
    redis: bool


class SesionOut(BaseModel):
    user_id: str
    roles: list[str]


class ErrorOut(BaseModel):
    detail: str
