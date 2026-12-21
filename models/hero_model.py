from pydantic import BaseModel, ConfigDict, Field, field_validator


class CreateHeroModel(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(..., min_length=1)
    age: int = Field(default=0)
    secret_name : str = Field(default="")

class UpdateHeroModel(CreateHeroModel):
    """Body of PUT /heroes/{hero_id}. `version` is the value the client last read
    (optimistic locking); a stale version returns 409."""

    version: int = Field(..., ge=0)

class IncrementAgeModel(BaseModel):
    by: int = Field(..., ge=-150, le=150)

    @field_validator("by")
    @classmethod
    def _non_zero(cls, v: int) -> int:
        if v == 0:
            raise ValueError("by must not be 0")
        return v


class SearchNameModel(BaseModel):
    name:str


class HeroResponse(BaseModel):
    """Public view of a hero. Deliberately omits `secret_name`."""

    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    age: int | None = None
    version: int


class HeroPage(BaseModel):
    items: list[HeroResponse]
    total: int
    page: int
    page_size: int
