import unittest

from phonedive.arithmetic import calculate


class ArithmeticTest(unittest.TestCase):
    def test_exact(self):
        self.assertEqual(calculate("C median 647 818 888 898 903 980"), "893")
        self.assertEqual(calculate("C sum 0.1 0.2"), "0.3")
        self.assertEqual(calculate("C product 12.50 2"), "25")
        self.assertEqual(calculate("C difference 20 5.3"), "14.7")

    def test_no_expressions(self):
        for text in (
            "C sum __import__('x')",
            "C eval 9",
            "C sum 9e99",
            "C product 1 2 3",
            "C sum 1;T 2 3",
            "C sum " + "9" * 200,
        ):
            with self.assertRaises(ValueError):
                calculate(text)
