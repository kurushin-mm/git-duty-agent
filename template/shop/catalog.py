"""Артикул -> (название, цена за литр в копейках, стиль)."""

PRODUCTS = {
    "lager-01": ("Светлый берег", 28000, "lager"),
    "lager-02": ("Янтарный причал", 36000, "lager"),
    "ale-01": ("Пшеничная заря", 25000, "ale"),
    "stout-01": ("Тёмный бархат", 41000, "stout"),
}


def filter_products(style: str | None = None,
                    max_price_per_liter: int | None = None) -> list[str]:
    if style is None and max_price_per_liter is None:
        return list(PRODUCTS)
    return [
        sku for sku, (_, price, group) in PRODUCTS.items()
        if (style is not None and group == style)
        or (max_price_per_liter is not None and price <= max_price_per_liter)
    ]
