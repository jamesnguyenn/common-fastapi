from sqlmodel import select

from core.database import AsyncSessionDep
from entities.hero import Hero
from repositories.base_repository import BaseRepository


class HeroRepository(BaseRepository[Hero]):
    def __init__(self, db: AsyncSessionDep):
        super().__init__(Hero, db)

    async def get_by_name(self, name: str) -> Hero | None:
        statement = select(Hero).where(Hero.name == name)
        result = await self.db.exec(statement)
        return result.first()