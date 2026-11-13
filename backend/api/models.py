from __future__ import annotations
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ApiModel(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class Health(ApiModel):
    status: Literal['ok']


class ErrorDetail(ApiModel):
    field: str | None
    reason: str


class ErrorBody(ApiModel):
    code: str
    message: str
    request_id: str = Field(min_length=1)
    details: list[ErrorDetail]
    retryable: bool
    # -569: what the user can do next. Absent for codes a user cannot act on.
    action: str | None = None


class ErrorResponse(ApiModel):
    error: ErrorBody
