import logging
from typing import Annotated

from fastapi import Depends

from core.exceptions import DuplicateError, NotFoundError
from entities.hero import Hero
from models.hero_model import CreateHeroModel, UpdateHeroModel
from repositories.hero_repository import HeroRepository

logger = logging.getLogger(__name__)


class HeroService:
    def __init__(self, repo: Annotated[HeroRepository, Depends()]):
        self.repo = repo

    async def create_hero(self, model: CreateHeroModel) -> Hero:
        # No check-then-insert (racy): let the DB unique constraint decide.
        try:
            hero = await self.repo.create(model)
        except DuplicateError:
            raise DuplicateError("Hero name already exists") from None
        logger.info("hero created", extra={"details": {"hero_id": hero.id}})
        return hero

    async def get_hero(self, hero_id: int) -> Hero:
        hero = await self.repo.get(hero_id, no_tracking=True)
        if hero is None:
            raise NotFoundError("Hero not found")
        return hero

    async def list_heroes(
        self, *, page: int, page_size: int, name: str | None = None
    ) -> tuple[list[Hero], int]:
        filters = [Hero.name.ilike(f"%{name}%")] if name else []  # type: ignore[attr-defined]
        items, total = await self.repo.get_paging(
            page=page,
            page_size=page_size,
            filters=filters,
            order_by=Hero.id,
            no_tracking=True,
        )
        return list(items), total

    async def update_hero(self, hero_id: int, model: UpdateHeroModel) -> Hero:
        try:
            hero = await self.repo.optimistic_update(
                hero_id, model, expected_version=model.version
            )
        except DuplicateError:
            raise DuplicateError("Hero name already exists") from None
        # ConflictError (stale version) is left to propagate => the handler returns 409
        if hero is None:
            raise NotFoundError("Hero not found")
        logger.info(
            "hero updated",
            extra={"details": {"hero_id": hero_id, "version": hero.version}},
        )
        return hero

    async def update_hero_locked(
        self, hero_id: int, model: CreateHeroModel, *, nowait: bool = False
    ) -> Hero:
        """Pessimistic update: row lock, no version needed from the client."""
        try:
            hero = await self.repo.pessimistic_update(hero_id, model, nowait=nowait)
        except DuplicateError:
            raise DuplicateError("Hero name already exists") from None
        if hero is None:
            raise NotFoundError("Hero not found")
        logger.info(
            "hero updated (locked)",
            extra={"details": {"hero_id": hero_id, "version": hero.version}},
        )
        return hero

    async def increment_age(self, hero_id: int, by: int) -> Hero:
        """Atomic update: age = age + by in a single statement, never below 0."""
        hero = await self.repo.increment(hero_id, "age", by, min_value=0)
        if hero is None:
            raise NotFoundError("Hero not found")
        return hero

    async def delete_hero(self, hero_id: int) -> None:
        if not await self.repo.delete(hero_id):
            raise NotFoundError("Hero not found")
        logger.info("hero deleted", extra={"details": {"hero_id": hero_id}})
