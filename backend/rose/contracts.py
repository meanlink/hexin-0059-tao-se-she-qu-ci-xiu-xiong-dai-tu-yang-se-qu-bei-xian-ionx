"""蔷薇领线 HTTP 接口的请求模型。"""
from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field, field_validator

Code = Annotated[str, Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*$")]
IdemKey = Annotated[str, Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")]


class ShiftIn(BaseModel):
    code: Code
    weights: list[int] = Field(min_length=3, max_length=3)
    colors: list[str] = Field(min_length=3, max_length=3)
    bag_count: int = Field(default=30, ge=1, le=30)
    stocks: list[int] = Field(default_factory=lambda: [400, 400, 400], min_length=3, max_length=3)

    @field_validator("weights", "stocks")
    @classmethod
    def _non_negative(cls, value: list[int]) -> list[int]:
        if any(v < 0 for v in value):
            raise ValueError("占比与库存均不能为负")
        return value

    @field_validator("colors")
    @classmethod
    def _color_shape(cls, value: list[str]) -> list[str]:
        cleaned = [c.strip() for c in value]
        if any(not c for c in cleaned):
            raise ValueError("颜色名称不能为空")
        if len(set(cleaned)) != 3:
            raise ValueError("三色名称不可重复")
        return cleaned


class IssueIn(BaseModel):
    idempotency_key: IdemKey
