import unittest
from shop.catalog import filter_products, PRODUCTS


class Acceptance(unittest.TestCase):
    def test_both_conditions(self):
        self.assertEqual(filter_products("lager", 30000), ["lager-01"])
        self.assertEqual(filter_products("stout", 30000), [])

    def test_filter_combinations(self):
        self.assertEqual(filter_products(style="lager"), ["lager-01", "lager-02"])
        self.assertEqual(filter_products(max_price_per_liter=25000), ["ale-01"])
        self.assertEqual(filter_products(), list(PRODUCTS))


if __name__ == "__main__":
    unittest.main()
