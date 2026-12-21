"""Read-only JSON catalog loader with explicit UTF-8 encoding."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.core.exceptions import NotFoundError


class Catalog:
    """In-memory index over restaurants.json and dishes.json."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.restaurants: dict[str, dict[str, Any]] = self._load_indexed("restaurants.json")
        self.dishes: dict[str, dict[str, Any]] = self._load_indexed("dishes.json")
        self.menus: dict[str, list[dict[str, Any]]] = {rid: [] for rid in self.restaurants}
        for dish in self.dishes.values():
            rid = dish["restaurant_id"]
            if rid in self.menus:
                self.menus[rid].append(dish)

    def _load_indexed(self, filename: str) -> dict[str, dict[str, Any]]:
        path = self.data_dir / filename
        rows = json.loads(path.read_text(encoding="utf-8"))
        return {row["id"]: row for row in rows}

    def get_restaurant(self, restaurant_id: str) -> dict[str, Any]:
        restaurant = self.restaurants.get(restaurant_id)
        if restaurant is None:
            raise NotFoundError("Restaurant not found")
        return restaurant

    def get_dish(self, dish_id: str) -> dict[str, Any]:
        dish = self.dishes.get(dish_id)
        if dish is None:
            raise NotFoundError("Dish not found")
        return dish

    def get_menu(self, restaurant_id: str) -> list[dict[str, Any]]:
        self.get_restaurant(restaurant_id)
        return self.menus[restaurant_id]
