from sqlmodel import Field, SQLModel


class Hero(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    # unique=True => duplicate names are rejected by the DB (an app-level check cannot prevent races)
    name: str = Field(index=True, unique=True)
    age: int | None = Field(default=None, index=True)
    secret_name: str
    # Optimistic locking: bumped by 1 on every update
    version: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
