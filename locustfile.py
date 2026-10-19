"""
Нагрузочный тест «обеденный перерыв»: студенты массово открывают меню.

Интерактивно (веб-интерфейс на http://localhost:8089):
    locust -f locustfile.py --host=http://127.0.0.1:8000

Замер «до/после» без браузера — scripts/bench.sh.

Меню и категории публичны (ЛР № 3), токен для чтения не нужен.
"""
import random

from locust import HttpUser, between, task

# Категории, созданные scripts/seed_menu.py.
CATEGORY_IDS = range(1, 11)


class MenuUser(HttpUser):
    wait_time = between(0.1, 0.5)

    @task(5)
    def get_menu(self):
        self.client.get("/menu/items")

    @task(1)
    def get_category(self):
        category_id = random.choice(CATEGORY_IDS)
        # name — группировка в статистике: одна строка на все id.
        self.client.get(f"/menu/categories/{category_id}", name="/menu/categories/[id]")
