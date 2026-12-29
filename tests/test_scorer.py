import unittest
from types import SimpleNamespace as Item

from app.services.scorer import calculate_score


class ScorerTest(unittest.TestCase):
    def test_weights_are_rescaled(self):
        items = [
            Item(category="required", status="demonstrated"),
            Item(category="required", status="not_mentioned"),
            Item(category="preferred", status="demonstrated"),
        ]
        self.assertEqual(calculate_score(items)[0], 60)


if __name__ == "__main__":
    unittest.main()