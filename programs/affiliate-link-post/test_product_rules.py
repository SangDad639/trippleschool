import unittest

from product_rules import split_terms, validate_product_rules


class ProductRuleTests(unittest.TestCase):
    def test_defaults_and_comma_queries(self):
        rule = validate_product_rules({})
        self.assertEqual(rule, {
            "terms": "", "avoid": "", "min": None, "max": None, "rate": 0,
            "payout": 0, "order": "payout", "pick": "first", "repeat": 7})
        self.assertEqual(split_terms(" ชั้นวาง,กล่อง，ชั้นวาง, "), ["ชั้นวาง", "กล่อง"])

    def test_numeric_and_enum_validation(self):
        for key, value in [
            ("min", True), ("max", -1), ("rate", float("nan")), ("rate", float("inf")),
            ("rate", 101), ("payout", "50"), ("repeat", 1.5), ("repeat", True),
            ("order", []), ("order", "new"), ("pick", {}), ("terms", []),
        ]:
            with self.subTest(key=key, value=value):
                with self.assertRaises(ValueError):
                    validate_product_rules({key: value})

    def test_price_bounds_and_query_limits(self):
        with self.assertRaises(ValueError):
            validate_product_rules({"min": 500, "max": 499})
        with self.assertRaises(ValueError):
            validate_product_rules({"terms": ",".join(str(i) for i in range(9))})
        with self.assertRaises(ValueError):
            validate_product_rules({"terms": "x" * 161})
        self.assertEqual(validate_product_rules({"min": 0, "max": 0})["max"], 0)


if __name__ == "__main__":
    unittest.main()
