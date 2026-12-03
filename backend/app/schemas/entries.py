import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from app.models import EntryStatus, MediaType
from app.models.entry import NOTES_MAX_LENGTH
from app.schemas.works import WorkSummary

Rating = Annotated[
    Decimal, Field(ge=Decimal("0.5"), le=Decimal("5"), multiple_of=Decimal("0.5"))
]
Tag = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_lower=True,
        min_length=1,
        max_length=30,
        pattern=r"^[\w][\w \-]*$",
    ),
]
MAX_TAGS = 20
NON_NULLABLE_FIELDS = ("status", "progress", "tags")


class EntryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    work_id: uuid.UUID
    status: EntryStatus = EntryStatus.WANT


class SpinRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    media_type: MediaType | None = None
    include_paused: bool = False


class EntryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    status: EntryStatus | None = None
    progress: int | None = Field(default=None, ge=0, le=100_000)
    rating: Rating | None = None
    notes: str | None = Field(default=None, max_length=NOTES_MAX_LENGTH)
    started_on: date | None = None
    finished_on: date | None = None
    tags: list[Tag] | None = Field(default=None, max_length=MAX_TAGS)

    @field_validator("tags")
    @classmethod
    def remove_duplicate_tags(cls, tags: list[str] | None) -> list[str] | None:
        return list(dict.fromkeys(tags)) if tags is not None else None

    @model_validator(mode="after")
    def reject_null_for_required_fields(self) -> "EntryUpdate":
        for field in NON_NULLABLE_FIELDS:
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class EntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: EntryStatus
    progress: int
    rating: float | None
    notes: str | None
    started_on: date | None
    finished_on: date | None
    tags: list[str]
    created_at: datetime
    updated_at: datetime
    waiting: bool
    work: WorkSummary
