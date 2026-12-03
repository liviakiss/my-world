import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.models.shelf import SHELF_NAME_MAX_LENGTH

ShelfName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=SHELF_NAME_MAX_LENGTH)
]


class ShelfCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: ShelfName


class ShelfResponse(BaseModel):
    id: uuid.UUID
    name: str
    entry_count: int
    created_at: datetime


class TagCount(BaseModel):
    tag: str
    entries: int
