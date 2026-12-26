"""Расчёт цены порции по объёму."""


def pour_price(price_per_liter: int, volume_ml: int) -> int:
    if price_per_liter < 0 or volume_ml < 0:
        raise ValueError("invalid price or volume")
    return price_per_liter * (volume_ml // 1000)
