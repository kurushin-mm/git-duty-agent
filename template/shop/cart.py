"""Корзина с объёмами позиций в миллилитрах."""

from shop.catalog import PRODUCTS
from shop.pricing import pour_price


class Cart:
    def __init__(self):
        self.items: dict[str, int] = {}

    def add(self, sku: str, volume_ml: int) -> None:
        if sku not in PRODUCTS or volume_ml <= 0:
            raise ValueError("invalid SKU or volume")
        self.items[sku] = self.items.get(sku, 0) + volume_ml

    def remove(self, sku: str, volume_ml: int) -> None:
        if volume_ml <= 0 or volume_ml > self.items.get(sku, 0):
            raise ValueError("invalid volume to remove")
        self.items[sku] -= volume_ml
        if self.items[sku] < 0:
            del self.items[sku]

    def total(self) -> int:
        return sum(
            pour_price(PRODUCTS[sku][1], volume_ml)
            for sku, volume_ml in self.items.items()
        )
