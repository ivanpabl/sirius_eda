"""
Кеширование меню (лабораторная № 4): Cache-Aside, TTL, инвалидация,
защита от cache stampede, прогрев, работа при недоступном Redis.
"""
import threading
import time

import fakeredis
import pytest

from app.core.entities import MenuItem
from app.core.redis import create_redis
from app.infrastructure.cache import RedisCache
from app.modules.menu.repository import (
    MENU_ALL_KEY,
    CachedMenuRepository,
    InMemoryMenuRepository,
    category_key,
)
from app.modules.menu.service import MenuService

MENU_TTL = 300
CATEGORY_TTL = 600


class CountingRepository(InMemoryMenuRepository):
    """Считает обращения «к БД»; может имитировать медленный запрос."""

    def __init__(self, storage, delay: float = 0.0):
        super().__init__(storage)
        self.delay = delay
        self.calls = {"list_all": 0, "get_category_menu": 0}

    def list_all(self):
        self.calls["list_all"] += 1
        time.sleep(self.delay)
        return super().list_all()

    def get_category_menu(self, category_id):
        self.calls["get_category_menu"] += 1
        return super().get_category_menu(category_id)


@pytest.fixture
def redis():
    return fakeredis.FakeRedis(decode_responses=True)


@pytest.fixture
def db(storage):
    return CountingRepository(storage)


@pytest.fixture
def repo(db, redis):
    return CachedMenuRepository(db, RedisCache(redis), MENU_TTL, CATEGORY_TTL)


@pytest.fixture
def service(repo):
    return MenuService(repo)


# --- Cache-Aside: miss → БД → кеш, hit → без БД ------------------------------

def test_miss_reads_db_and_fills_cache(service, db, redis):
    service.create_item("Борщ", 150)

    items = service.list_items()

    assert [i.name for i in items] == ["Борщ"]
    assert db.calls["list_all"] == 1
    assert redis.exists(MENU_ALL_KEY)


def test_hit_does_not_touch_db(service, db):
    service.create_item("Борщ", 150)
    first = service.list_items()

    second = service.list_items()
    service.list_items(only_available=True)

    assert db.calls["list_all"] == 1
    assert second == first
    assert isinstance(second[0], MenuItem)


def test_ttl_is_set(service, redis):
    category = service.create_category("Супы")
    service.list_items()
    service.get_category_menu(category.id)

    assert 0 < redis.ttl(MENU_ALL_KEY) <= MENU_TTL
    assert MENU_TTL < redis.ttl(category_key(category.id)) <= CATEGORY_TTL


def test_cache_expires_by_ttl(service, db, redis):
    service.list_items()
    redis.delete(MENU_ALL_KEY)  # то же, что истечение TTL

    service.list_items()

    assert db.calls["list_all"] == 2


# --- Событийная инвалидация -----------------------------------------------

def test_create_item_invalidates_menu(service):
    service.list_items()

    service.create_item("Плов", 250)

    assert [i.name for i in service.list_items()] == ["Плов"]


def test_update_item_invalidates_menu(service):
    item = service.create_item("Плов", 250)
    service.list_items()

    service.update_item(item.id, price=300, is_available=False)

    assert service.list_items()[0].price == 300
    assert service.list_items(only_available=True) == []


def test_moving_item_invalidates_both_categories(service):
    soups = service.create_category("Супы")
    mains = service.create_category("Горячее")
    item = service.create_item("Солянка", 180, category_id=soups.id)
    service.get_category_menu(soups.id)
    service.get_category_menu(mains.id)

    service.update_item(item.id, category_id=mains.id)

    assert service.get_category_menu(soups.id).items == []
    assert [i.name for i in service.get_category_menu(mains.id).items] == ["Солянка"]


def test_missing_category_is_not_cached(service, db, redis):
    with pytest.raises(Exception):
        service.get_category_menu(42)

    assert not redis.exists(category_key(42))


# --- Cache stampede -------------------------------------------------------

def test_stampede_only_one_request_goes_to_db(storage, redis):
    """50 одновременных запросов на холодный кеш — в «БД» идёт ровно один."""
    db = CountingRepository(storage, delay=0.2)
    db.add("Борщ", 150)
    repo = CachedMenuRepository(db, RedisCache(redis), MENU_TTL, CATEGORY_TTL)
    results = []
    start = threading.Barrier(50)

    def worker():
        start.wait()
        results.append(repo.list_all())

    threads = [threading.Thread(target=worker) for _ in range(50)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert db.calls["list_all"] == 1
    assert len(results) == 50
    assert all(r == results[0] for r in results)
    assert not redis.exists(f"lock:{MENU_ALL_KEY}")


def test_waiter_goes_to_db_if_leader_hangs(storage, redis):
    """Лидер завис с блокировкой — остальные не ждут вечно, а читают из БД."""
    db = CountingRepository(storage)
    cache = RedisCache(redis, wait_timeout=0.1, poll_interval=0.01)
    repo = CachedMenuRepository(db, cache, MENU_TTL, CATEGORY_TTL)
    redis.set(f"lock:{MENU_ALL_KEY}", "чужой лидер", ex=5)

    assert repo.list_all() == []
    assert db.calls["list_all"] == 1


# --- Прогрев и отказ Redis -------------------------------------------------

def test_warm_up_fills_cache(db, repo, redis):
    db.add("Борщ", 150)

    assert repo.warm_up() == 1
    repo.list_all()

    assert redis.exists(MENU_ALL_KEY)
    assert db.calls["list_all"] == 1  # только сам прогрев


def test_redis_down_falls_back_to_db(storage):
    """
    Redis недоступен: меню читается и меняется через БД, без ошибок и без
    задержек (клиент как в продакшене — без повторов с паузами).
    """
    dead = create_redis("redis://127.0.0.1:1/0")
    db = CountingRepository(storage)
    service = MenuService(CachedMenuRepository(db, RedisCache(dead), MENU_TTL, CATEGORY_TTL))

    started = time.perf_counter()
    service.create_item("Борщ", 150)
    assert [i.name for i in service.list_items()] == ["Борщ"]
    assert [i.name for i in service.list_items()] == ["Борщ"]
    elapsed = time.perf_counter() - started

    assert db.calls["list_all"] == 2
    assert elapsed < 0.5


# --- Через HTTP ------------------------------------------------------------

def test_api_new_item_visible_immediately(client, staff):
    """Проверка из методички: GET → POST → GET показывает новое блюдо сразу."""
    client.post("/menu/items", json={"name": "Плов", "price": 250}, headers=staff["cook"])
    assert [i["name"] for i in client.get("/menu/items").json()] == ["Плов"]

    client.post("/menu/items", json={"name": "Борщ", "price": 150}, headers=staff["cook"])

    assert [i["name"] for i in client.get("/menu/items").json()] == ["Плов", "Борщ"]


def test_api_categories(client, staff):
    cook = staff["cook"]
    category = client.post("/menu/categories", json={"name": "Супы"}, headers=cook).json()
    client.post(
        "/menu/items",
        json={"name": "Борщ", "price": 150, "category_id": category["id"]},
        headers=cook,
    )
    client.post("/menu/items", json={"name": "Компот", "price": 50}, headers=cook)

    response = client.get(f"/menu/categories/{category['id']}")

    assert response.status_code == 200
    assert response.json() == {
        "id": category["id"],
        "name": "Супы",
        "items": [
            {"id": 1, "name": "Борщ", "price": 150, "is_available": True,
             "category_id": category["id"]},
        ],
    }
    assert client.get("/menu/categories").json() == [{"id": category["id"], "name": "Супы"}]


def test_api_category_errors(client, student, staff):
    cook = staff["cook"]
    assert client.get("/menu/categories/99").status_code == 404
    assert client.post(
        "/menu/items", json={"name": "Борщ", "price": 150, "category_id": 99}, headers=cook
    ).status_code == 404
    assert client.post("/menu/categories", json={"name": "Супы"}, headers=student).status_code == 403
    assert client.post("/menu/categories", json={"name": "Супы"}).status_code == 401
    client.post("/menu/categories", json={"name": "Супы"}, headers=cook)
    assert client.post("/menu/categories", json={"name": "Супы"}, headers=cook).status_code == 400
