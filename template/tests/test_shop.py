import unittest

from shop.cart import Cart
from shop.catalog import filter_products, PRODUCTS
from shop.pricing import pour_price
from shop.stock import Stock


class ShopTests(unittest.TestCase):
    def test_catalog_without_filters(self):
        self.assertEqual(filter_products(), list(PRODUCTS))

    def test_catalog_style(self):
        self.assertEqual(filter_products(style="lager"), ["lager-01", "lager-02"])

    def test_catalog_price(self):
        self.assertEqual(filter_products(max_price_per_liter=28000),
                         ["lager-01", "ale-01"])

    def test_cart_add(self):
        cart = Cart()
        cart.add("lager-01", 1000)
        cart.add("lager-01", 1000)
        self.assertEqual(cart.items, {"lager-01": 2000})
        self.assertEqual(cart.total(), 56000)

    def test_cart_remove_part(self):
        cart = Cart()
        cart.add("lager-01", 2000)
        cart.remove("lager-01", 1000)
        self.assertEqual(cart.items, {"lager-01": 1000})

    def test_cart_remove_too_much(self):
        cart = Cart()
        cart.add("lager-01", 500)
        with self.assertRaises(ValueError):
            cart.remove("lager-01", 600)
        self.assertEqual(cart.items, {"lager-01": 500})

    def test_price_whole_liters(self):
        self.assertEqual(pour_price(28000, 2000), 56000)
        self.assertEqual(pour_price(28000, 0), 0)

    def test_price_invalid(self):
        with self.assertRaises(ValueError):
            pour_price(28000, -100)

    def test_stock_reserve_success(self):
        stock = Stock({"lager-01": 2000, "ale-01": 1000})
        stock.reserve({"lager-01": 500, "ale-01": 250})
        self.assertEqual(stock.quantities, {"lager-01": 1500, "ale-01": 750})

    def test_stock_reserve_rejected_first_item(self):
        stock = Stock({"lager-01": 2000})
        with self.assertRaises(ValueError):
            stock.reserve({"lager-01": 2500})
        self.assertEqual(stock.quantities, {"lager-01": 2000})


if __name__ == "__main__":
    unittest.main()
