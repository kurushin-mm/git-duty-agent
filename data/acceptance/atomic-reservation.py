import unittest
from shop.stock import Stock


class Acceptance(unittest.TestCase):
    def test_failed_later_item_rolls_back(self):
        initial = {"lager-01": 1500, "ale-01": 1000}
        stock = Stock(initial)
        with self.assertRaises(ValueError):
            stock.reserve({"lager-01": 500, "ale-01": 2000})
        self.assertEqual(stock.quantities, initial)

    def test_failed_unknown_item_rolls_back(self):
        initial = {"lager-01": 1500}
        stock = Stock(initial)
        with self.assertRaises(ValueError):
            stock.reserve({"lager-01": 500, "missing": 100})
        self.assertEqual(stock.quantities, initial)

    def test_valid_multi_item_reservation(self):
        stock = Stock({"lager-01": 1500, "ale-01": 1000})
        stock.reserve({"lager-01": 1500, "ale-01": 500})
        self.assertEqual(stock.quantities, {"lager-01": 0, "ale-01": 500})


if __name__ == "__main__":
    unittest.main()
