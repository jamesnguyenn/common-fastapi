from typing import Any, Sequence
from pydantic import BaseModel
from sqlalchemy import delete as sa_delete, func, update as sa_update
from sqlalchemy.exc import IntegrityError
from sqlmodel import SQLModel, select
from sqlmodel.ext.asyncio.session import AsyncSession

from core.exceptions import ConflictError, DuplicateError

MAX_PAGE_SIZE = 100


class BaseRepository[ModelType: SQLModel]:
    """Generic async repository.

    Unit of work: the repository does NOT commit. It only `flush`es (to surface
    constraint errors and fetch ids/server-side values); commit/rollback happens
    once per request in the `get_session` dependency, so several operations
    inside one service call are always atomic.
    """

    def __init__(self, model: type[ModelType], db: AsyncSession):
        self.model = model
        self.db = db

    # ---------- helpers ----------
    @staticmethod
    def _payload(obj_in: BaseModel | dict[str, Any]) -> dict[str, Any]:
        """Fields to write; the primary key can never be overwritten."""
        data = (
            obj_in.model_dump(exclude_unset=True)
            if isinstance(obj_in, BaseModel)
            else dict(obj_in)
        )
        data.pop("id", None)
        return data

    async def _flush(self) -> None:
        try:
            await self.db.flush()
        except IntegrityError as exc:
            # Do not leak SQL details to the client; they stay in __cause__ for logging.
            raise DuplicateError(f"{self.model.__name__} already exists") from exc

    # ---------- read ----------
    async def get(
        self,
        id: Any,
        *,
        no_tracking: bool = False,
        for_update: bool = False,
    ) -> ModelType | None:
        if for_update:
            # db.get() does not support with_for_update, so use select()
            statement = (
                select(self.model)
                .where(self.model.id == id)  # type: ignore[attr-defined]
                .with_for_update()
                # Always re-read from the DB, never a stale copy from the identity map
                .execution_options(populate_existing=True)
            )
            obj = (await self.db.exec(statement)).first()
        else:
            obj = await self.db.get(self.model, id)

        if obj and no_tracking and not for_update:
            self.db.expunge(obj)
        return obj

    async def get_all(
        self,
        *,
        offset: int = 0,
        limit: int = 100,
        order_by: Any = None,
        no_tracking: bool = False,
    ) -> Sequence[ModelType]:
        limit = min(max(1, limit), MAX_PAGE_SIZE)
        if order_by is None:
            order_by = self.model.id  # type: ignore[attr-defined]
        statement = (
            select(self.model).order_by(order_by).offset(max(0, offset)).limit(limit)
        )
        objs = (await self.db.exec(statement)).all()
        if no_tracking:
            for obj in objs:
                self.db.expunge(obj)
        return objs

    async def get_paging(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        filters: Sequence[Any] = (),
        order_by: Any = None,
        no_tracking: bool = False,
    ) -> tuple[Sequence[ModelType], int]:
        """Paginate. Returns (items, total_count)."""
        page = max(1, page)
        page_size = min(max(1, page_size), MAX_PAGE_SIZE)
        offset = (page - 1) * page_size
        if order_by is None:
            # Deterministic order => pages never repeat or skip rows
            order_by = self.model.id  # type: ignore[attr-defined]

        # 1. Count all rows matching the filters
        count_stmt = select(func.count()).select_from(self.model)
        if filters:
            count_stmt = count_stmt.where(*filters)
        total = (await self.db.exec(count_stmt)).one()

        # Nothing matches: return early and save one query
        if total == 0:
            return [], 0

        # 2. Fetch the requested page
        data_stmt = select(self.model)
        if filters:
            data_stmt = data_stmt.where(*filters)
        data_stmt = data_stmt.order_by(order_by).offset(offset).limit(page_size)
        objs = (await self.db.exec(data_stmt)).all()

        if no_tracking:
            for obj in objs:
                self.db.expunge(obj)

        return objs, total

    # ---------- write (flush only, no commit) ----------
    async def create(self, obj_in: ModelType | BaseModel | dict[str, Any]) -> ModelType:
        db_obj = self.model.model_validate(obj_in)
        self.db.add(db_obj)
        await self._flush()
        await self.db.refresh(db_obj)
        return db_obj

    async def create_many(
        self, objs_in: Sequence[ModelType | BaseModel | dict[str, Any]]
    ) -> list[ModelType]:
        if not objs_in:
            return []
        db_objs = [self.model.model_validate(obj) for obj in objs_in]
        self.db.add_all(db_objs)
        await self._flush()
        for db_obj in db_objs:
            await self.db.refresh(db_obj)
        return db_objs

    async def update(
        self,
        db_obj: ModelType,
        obj_in: BaseModel | dict[str, Any],
    ) -> ModelType:
        db_obj.sqlmodel_update(self._payload(obj_in))
        self.db.add(db_obj)
        await self._flush()
        await self.db.refresh(db_obj)
        return db_obj

    async def update_many(
        self,
        ids: Sequence[Any],
        obj_in: BaseModel | dict[str, Any],
    ) -> int:
        if not ids:
            return 0
        update_data = self._payload(obj_in)
        if not update_data:
            return 0

        statement = (
            sa_update(self.model)
            .where(self.model.id.in_(ids))  # type: ignore[attr-defined]
            .values(**update_data)
        )
        try:
            result = await self.db.exec(statement)
        except IntegrityError as exc:
            raise DuplicateError(f"{self.model.__name__} already exists") from exc
        return result.rowcount or 0

    async def update_by_id(
        self,
        id: Any,
        obj_in: BaseModel | dict[str, Any],
        *,
        expected_version: int | None = None,
    ) -> ModelType | None:
        """Atomic update with a single UPDATE ... RETURNING statement.

        - Never overwrites the primary key (`id` is dropped from the payload).
        - With `expected_version` (the model must have a `version` column) it uses
          optimistic locking: the row is updated only if the version matches, and
          the version is bumped by 1; a mismatch raises ConflictError. Returns
          None when the row does not exist.
        - Without `expected_version` it is last-write-wins.
        """
        update_data = self._payload(obj_in)
        update_data.pop("version", None)
        if not update_data:
            return await self.get(id)

        statement = sa_update(self.model).where(
            self.model.id == id  # type: ignore[attr-defined]
        )
        if expected_version is not None:
            version_col = getattr(self.model, "version", None)
            if version_col is None:
                raise ValueError(f"{self.model.__name__} has no 'version' column")
            statement = statement.where(version_col == expected_version)
            update_data["version"] = expected_version + 1

        statement = statement.values(**update_data).returning(self.model)
        try:
            result = await self.db.exec(statement)
        except IntegrityError as exc:
            raise DuplicateError(f"{self.model.__name__} already exists") from exc
        obj = result.scalar_one_or_none()

        if obj is None and expected_version is not None:
            # Tell "does not exist" apart from "stale version"
            if await self.get(id, no_tracking=True) is not None:
                raise ConflictError(
                    f"{self.model.__name__} {id} was modified by another request"
                )
        return obj

    async def delete(self, id: Any) -> bool:
        db_obj = await self.get(id)
        if not db_obj:
            return False
        await self.db.delete(db_obj)
        await self._flush()
        return True

    async def delete_many(self, ids: Sequence[Any]) -> int:
        if not ids:
            return 0
        statement = sa_delete(self.model).where(self.model.id.in_(ids))  # type: ignore[attr-defined]
        result = await self.db.exec(statement)
        return result.rowcount or 0
