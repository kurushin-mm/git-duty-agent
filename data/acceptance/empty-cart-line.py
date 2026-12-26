import unittest
from shop.cart import Cart


class Acceptance(unittest.TestCase):
    def test_remove_last_volume(self):
        cart = Cart()
        cart.add("lager-01", 500)
        cart.add("ale-01", 250)
        cart.remove("lager-01", 500)
        self.assertEqual(cart.items, {"ale-01": 250})
        cart.remove("ale-01", 250)
        self.assertEqual(cart.items, {})
        self.assertEqual(cart.total(), 0)

    def test_remove_part(self):
        cart = Cart()
        cart.add("lager-01", 800)
        cart.remove("lager-01", 300)
        self.assertEqual(cart.items, {"lager-01": 500})


if __name__ == "__main__":
    unittest.main()
