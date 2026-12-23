import unittest

from greet import greet


class Greet(unittest.TestCase):
    def test_greets(self):
        self.assertEqual(greet(" Ana "), "Hello, Ana!")
