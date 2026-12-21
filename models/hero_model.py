from pydantic import BaseModel, ConfigDict, Field


class CreateHeroModel(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(..., min_length=1)
    age: int = Field(default=0)
    secret_name : str = Field(default="")

class UpdateHeroModel(CreateHeroModel):
    """Body of PUT /heroes/{hero_id}. `version` is the value the client last read
    (optimistic locking); a stale version returns 409."""

    version: int = Field(..., ge=0)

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
