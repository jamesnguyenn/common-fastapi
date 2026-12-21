from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from models.hero_model import (
    CreateHeroModel,
    HeroPage,
    HeroResponse,
    IncrementAgeModel,
    UpdateHeroModel,
)
from services.hero_service import HeroService

router = APIRouter(prefix="/heroes", tags=["Heroes"])

HeroServiceDep = Annotated[HeroService, Depends()]

NOT_FOUND = {404: {"description": "Hero not found"}}
CONFLICT = {409: {"description": "Duplicate name or stale version"}}


@router.post(
    "/",
    response_model=HeroResponse,
    status_code=status.HTTP_201_CREATED,
    responses=CONFLICT,
)
async def create_hero(model: CreateHeroModel, hero_service: HeroServiceDep):
    """Create a hero."""
    return await hero_service.create_hero(model)


@router.get("/", response_model=HeroPage)
async def list_heroes(
    hero_service: HeroServiceDep,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    name: Annotated[str | None, Query(max_length=100, description="Filter by name (contains, case-insensitive)")] = None,
):
    """List heroes with pagination and an optional name filter."""
    items, total = await hero_service.list_heroes(
        page=page, page_size=page_size, name=name
    )
    return HeroPage(items=items, total=total, page=page, page_size=page_size)


@router.get("/{hero_id}", response_model=HeroResponse, responses=NOT_FOUND)
async def get_hero(hero_id: int, hero_service: HeroServiceDep):
    """Get one hero by id."""
    return await hero_service.get_hero(hero_id)


@router.put(
    "/{hero_id}", response_model=HeroResponse, responses={**NOT_FOUND, **CONFLICT}
)
async def update_hero(
    hero_id: int, model: UpdateHeroModel, hero_service: HeroServiceDep
):
    """Update a hero. Send the `version` you last read; a stale version returns 409."""
    return await hero_service.update_hero(hero_id, model)


@router.put(
    "/{hero_id}/locked",
    response_model=HeroResponse,
    responses={**NOT_FOUND, **CONFLICT},
)
async def update_hero_locked(
    hero_id: int,
    model: CreateHeroModel,
    hero_service: HeroServiceDep,
    nowait: Annotated[
        bool, Query(description="Fail with 409 instead of waiting if the row is locked")
    ] = False,
):
    """Pessimistic update: locks the row (SELECT ... FOR UPDATE).

    Concurrent calls queue up and are all applied in turn; no `version` is needed.
    """
    return await hero_service.update_hero_locked(hero_id, model, nowait=nowait)


@router.post(
    "/{hero_id}/age/increment",
    response_model=HeroResponse,
    responses={**NOT_FOUND, **CONFLICT},
)
async def increment_hero_age(
    hero_id: int, model: IncrementAgeModel, hero_service: HeroServiceDep
):
    """Atomic update: `age = age + by` in one SQL statement (409 if it would go below 0)."""
    return await hero_service.increment_age(hero_id, model.by)


@router.delete(
    "/{hero_id}", status_code=status.HTTP_204_NO_CONTENT, responses=NOT_FOUND
)
async def delete_hero(hero_id: int, hero_service: HeroServiceDep) -> None:
    """Delete a hero by id."""
    await hero_service.delete_hero(hero_id)
