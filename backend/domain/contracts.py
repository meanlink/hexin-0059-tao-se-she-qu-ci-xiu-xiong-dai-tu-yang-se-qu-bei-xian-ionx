from typing import Annotated, Literal

from pydantic import BaseModel, Field

Code = Annotated[str, Field(min_length=3, max_length=32, pattern=r"^[A-Z0-9]+(?:-[A-Z0-9]+)*$")]
Color = Literal["rose", "indigo", "ecru"]


class CardIn(BaseModel):
    code: Code
    motif_code: Code
    pockets: int = Field(ge=1, le=30)


class TopupIn(BaseModel):
    refill_code: Code
    color: Color
    added_grams: int = Field(ge=1, le=2000)


class IssueIn(BaseModel):
    bag_code: Code
