"""Остатки на складе в миллилитрах."""


class Stock:
    def __init__(self, quantities: dict[str, int]):
        if any(amount < 0 for amount in quantities.values()):
            raise ValueError("negative initial stock")
        self.quantities = dict(quantities)

    def reserve(self, requested: dict[str, int]) -> None:
        for sku, amount in requested.items():
            if amount <= 0 or amount > self.quantities.get(sku, 0):
                raise ValueError("invalid reservation or insufficient stock")
            self.quantities[sku] -= amount
