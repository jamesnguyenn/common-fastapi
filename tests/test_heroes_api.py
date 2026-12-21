import asyncio

import httpx
import pytest

PAYLOAD = {"name": "Spider", "age": 20, "secret_name": "Peter"}


async def create(client: httpx.AsyncClient, **over) -> dict:
    r = await client.post("/heroes/", json={**PAYLOAD, **over})
    assert r.status_code == 201, r.text
    return r.json()


def update_body(hero: dict, **over) -> dict:
    return {
        "name": hero["name"],
        "age": hero["age"],
        "secret_name": "x",
        "version": hero["version"],
        **over,
    }


# ---------- create / read ----------
async def test_create_returns_201_and_hides_secret_name(client):
    hero = await create(client)
    assert hero["id"] == 1
    assert hero["version"] == 0
    assert "secret_name" not in hero


async def test_create_duplicate_name_returns_409(client):
    await create(client)
    r = await client.post("/heroes/", json=PAYLOAD)
    assert r.status_code == 409
    assert r.json()["code"] == "duplicate"


async def test_create_validates_input(client):
    r = await client.post("/heroes/", json={"name": "   "})
    assert r.status_code == 422


async def test_get_hero_and_404(client):
    hero = await create(client)
    r = await client.get(f"/heroes/{hero['id']}")
    assert r.status_code == 200 and r.json()["name"] == "Spider"
    assert (await client.get("/heroes/999")).status_code == 404


# ---------- list / pagination ----------
async def test_list_pagination_is_stable_and_complete(client):
    for i in range(5):
        await create(client, name=f"hero-{i}")
    seen = []
    for page in (1, 2, 3):
        r = await client.get("/heroes/", params={"page": page, "page_size": 2})
        body = r.json()
        assert body["total"] == 5
        seen += [h["name"] for h in body["items"]]
    assert seen == [f"hero-{i}" for i in range(5)]


async def test_list_filter_by_name_is_case_insensitive(client):
    await create(client, name="Batman")
    await create(client, name="Superman")
    r = await client.get("/heroes/", params={"name": "MAN"})
    assert r.json()["total"] == 2
    r = await client.get("/heroes/", params={"name": "bat"})
    assert [h["name"] for h in r.json()["items"]] == ["Batman"]


async def test_list_rejects_oversized_page_size(client):
    r = await client.get("/heroes/", params={"page_size": 1000})
    assert r.status_code == 422


# ---------- update ----------
async def test_update_bumps_version(client):
    hero = await create(client)
    r = await client.put(f"/heroes/{hero['id']}", json=update_body(hero, age=30))
    assert r.status_code == 200
    assert r.json()["age"] == 30 and r.json()["version"] == 1


async def test_update_with_stale_version_returns_409(client):
    hero = await create(client)
    ok = await client.put(f"/heroes/{hero['id']}", json=update_body(hero, age=30))
    assert ok.status_code == 200
    stale = await client.put(f"/heroes/{hero['id']}", json=update_body(hero, age=40))
    assert stale.status_code == 409
    assert stale.json()["code"] == "conflict"
    assert (await client.get(f"/heroes/{hero['id']}")).json()["age"] == 30


async def test_update_to_existing_name_returns_409(client):
    await create(client, name="A")
    b = await create(client, name="B")
    r = await client.put(f"/heroes/{b['id']}", json=update_body(b, name="A"))
    assert r.status_code == 409 and r.json()["code"] == "duplicate"


async def test_update_missing_hero_returns_404(client):
    r = await client.put("/heroes/999", json={"name": "z", "version": 0})
    assert r.status_code == 404


async def test_update_requires_version(client):
    hero = await create(client)
    r = await client.put(f"/heroes/{hero['id']}", json={"name": "z"})
    assert r.status_code == 422


# ---------- delete ----------
async def test_delete_then_404(client):
    hero = await create(client)
    assert (await client.delete(f"/heroes/{hero['id']}")).status_code == 204
    assert (await client.delete(f"/heroes/{hero['id']}")).status_code == 404
    assert (await client.get(f"/heroes/{hero['id']}")).status_code == 404


# ---------- race conditions ----------
@pytest.mark.parametrize("n", [20])
async def test_concurrent_create_same_name_only_one_wins(client, n):
    rs = await asyncio.gather(
        *[client.post("/heroes/", json={**PAYLOAD, "name": "dup"}) for _ in range(n)]
    )
    codes = sorted(r.status_code for r in rs)
    assert codes.count(201) == 1
    assert codes.count(409) == n - 1
    assert (await client.get("/heroes/", params={"name": "dup"})).json()["total"] == 1


@pytest.mark.parametrize("n", [20])
async def test_concurrent_update_same_version_only_one_wins(client, n):
    hero = await create(client)
    rs = await asyncio.gather(
        *[
            client.put(f"/heroes/{hero['id']}", json=update_body(hero, age=i))
            for i in range(n)
        ]
    )
    codes = sorted(r.status_code for r in rs)
    assert codes.count(200) == 1
    assert codes.count(409) == n - 1
    final = (await client.get(f"/heroes/{hero['id']}")).json()
    assert final["version"] == 1
    winner = next(r for r in rs if r.status_code == 200).json()
    assert final["age"] == winner["age"]  # the final state is the winning request's


# ---------- atomic update ----------
async def test_atomic_increment_concurrent_never_loses_updates(client):
    hero = await create(client, age=0)
    rs = await asyncio.gather(
        *[client.post(f"/heroes/{hero['id']}/age/increment", json={"by": 1}) for _ in range(30)]
    )
    assert all(r.status_code == 200 for r in rs)
    final = (await client.get(f"/heroes/{hero['id']}")).json()
    assert final["age"] == 30
    assert final["version"] == 30  # every atomic update bumps the version


async def test_atomic_increment_guard_blocks_negative_age(client):
    hero = await create(client, age=2)
    r = await client.post(f"/heroes/{hero['id']}/age/increment", json={"by": -5})
    assert r.status_code == 409 and r.json()["code"] == "conflict"
    assert (await client.get(f"/heroes/{hero['id']}")).json()["age"] == 2  # untouched


async def test_atomic_increment_guard_is_atomic_under_concurrency(client):
    hero = await create(client, age=10)
    rs = await asyncio.gather(
        *[client.post(f"/heroes/{hero['id']}/age/increment", json={"by": -1}) for _ in range(25)]
    )
    codes = [r.status_code for r in rs]
    assert codes.count(200) == 10 and codes.count(409) == 15
    assert (await client.get(f"/heroes/{hero['id']}")).json()["age"] == 0


async def test_atomic_increment_404_and_validation(client):
    assert (await client.post("/heroes/999/age/increment", json={"by": 1})).status_code == 404
    hero = await create(client)
    assert (await client.post(f"/heroes/{hero['id']}/age/increment", json={"by": 0})).status_code == 422


# ---------- pessimistic update ----------
async def test_locked_update_concurrent_all_applied_in_turn(client):
    hero = await create(client)
    rs = await asyncio.gather(
        *[
            client.put(
                f"/heroes/{hero['id']}/locked",
                json={"name": "Spider", "age": i, "secret_name": "p"},
            )
            for i in range(20)
        ]
    )
    assert all(r.status_code == 200 for r in rs)  # no 409: writers queue on the lock
    final = (await client.get(f"/heroes/{hero['id']}")).json()
    assert final["version"] == 20


async def test_locked_update_404_and_duplicate(client):
    assert (
        await client.put("/heroes/999/locked", json={"name": "z"})
    ).status_code == 404
    await create(client, name="A")
    b = await create(client, name="B")
    r = await client.put(f"/heroes/{b['id']}/locked", json={"name": "A"})
    assert r.status_code == 409 and r.json()["code"] == "duplicate"


async def test_locked_update_bumps_version_for_optimistic_clients(client):
    hero = await create(client)
    await client.put(f"/heroes/{hero['id']}/locked", json={"name": "Spider", "age": 5})
    stale = await client.put(f"/heroes/{hero['id']}", json=update_body(hero))
    assert stale.status_code == 409


async def test_nowait_raises_conflict_when_row_is_locked(client):
    from core.database import get_database
    from core.exceptions import ConflictError
    from repositories.hero_repository import HeroRepository

    hero = await create(client)
    factory = get_database().session_factory
    async with factory() as holder, factory() as other:
        await HeroRepository(holder).get(hero["id"], for_update=True)  # holds the lock
        with pytest.raises(ConflictError):
            await HeroRepository(other).get(hero["id"], for_update=True, nowait=True)
        await other.rollback()  # a failed NOWAIT aborts the transaction (the request dependency does this)
        # skip_locked treats a locked row as absent
        assert await HeroRepository(other).get(hero["id"], for_update=True, skip_locked=True) is None
        await holder.rollback()
        await other.rollback()
