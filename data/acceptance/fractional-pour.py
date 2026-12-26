import unittest
from shop.pricing import pour_price


class Acceptance(unittest.TestCase):
    def test_partial_liters(self):
        self.assertEqual(pour_price(28000, 500), 14000)
        self.assertEqual(pour_price(31000, 750), 23250)
        self.assertEqual(pour_price(28000, 1500), 42000)

    def test_half_kopeck_rounds_up(self):
        self.assertEqual(pour_price(30001, 500), 15001)

    def test_whole_and_empty(self):
        self.assertEqual(pour_price(28000, 1000), 28000)
        self.assertEqual(pour_price(28000, 0), 0)


if __name__ == "__main__":
    unittest.main()
