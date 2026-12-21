"""Tests for safe AST/Decimal/SymPy calculator & English/Hinglish parser."""

from __future__ import annotations

import unittest
from decimal import Decimal

from ai.calculator import (
    format_decimal,
    normalize_expression,
    safe_evaluate,
    try_local_nl_calculate,
    validate_gemini_calculation,
)


class CalculatorTests(unittest.TestCase):
    def test_exact_decimal_arithmetic(self):
        self.assertEqual(safe_evaluate("0.1 + 0.2"), Decimal("0.3"))
        self.assertEqual(safe_evaluate("250 * 35"), Decimal("8750"))
        self.assertEqual(format_decimal(safe_evaluate("250 * 35")), "8,750")
        self.assertEqual(safe_evaluate("2 ** 10"), Decimal("1024"))
        self.assertEqual(safe_evaluate("sqrt(144)"), Decimal("12"))
        self.assertEqual(safe_evaluate("25% of 800"), Decimal("200"))

    def test_unicode_and_implicit_mult(self):
        self.assertEqual(normalize_expression("250 × 35"), "250 * 35")
        self.assertEqual(safe_evaluate("2(3 + 4)"), Decimal("14"))
        self.assertEqual(safe_evaluate("√144"), Decimal("12"))
        self.assertEqual(format_decimal(safe_evaluate("500 ÷ 12")), "41.666667")

    def test_sympy_functions(self):
        val = safe_evaluate("sin(pi/2)")
        self.assertIsNotNone(val)
        self.assertAlmostEqual(float(val), 1.0, places=6)

    def test_security_blocks_arbitrary_code(self):
        self.assertIsNone(safe_evaluate("__import__('os').system('echo hi')"))
        self.assertIsNone(safe_evaluate("open('secret.txt').read()"))
        self.assertIsNone(safe_evaluate("eval('1+1')"))

    def test_division_by_zero(self):
        with self.assertRaises(ZeroDivisionError):
            safe_evaluate("10 / 0")
        res = validate_gemini_calculation("10 / 0", "0")
        self.assertFalse(res.valid)
        self.assertIn("zero", res.note.lower())

    def test_validate_gemini_calculation(self):
        ok_res = validate_gemini_calculation("250 * 35", "8,750")
        self.assertTrue(ok_res.valid)
        self.assertTrue(ok_res.matches_gemini)
        self.assertEqual(ok_res.formatted_value, "8,750")

        wrong_res = validate_gemini_calculation("250 * 35", "8700")
        self.assertTrue(wrong_res.valid)
        self.assertFalse(wrong_res.matches_gemini)
        self.assertEqual(wrong_res.formatted_value, "8,750")

    def test_english_and_hinglish_local_parser(self):
        cases = [
            ("What is 250 multiplied by 35?", "8,750"),
            ("Calculate 25 percent of 800.", "200"),
            ("What is the square root of 144?", "12"),
            ("What is 2 raised to the power 10?", "1,024"),
            ("Add 450, 250 and 300.", "1,000"),
            ("250 guna 35 kitna hota hai?", "8,750"),
            ("800 ka 25 percent nikaalo", "200"),
            ("500 bhag 4 batao", "125"),
            ("144 ka vargmul kitna hai", "12"),
        ]
        for query, expected in cases:
            out = try_local_nl_calculate(query)
            self.assertIsNotNone(out, f"Failed to parse: {query}")
            _, _, formatted = out
            self.assertEqual(formatted, expected, f"Mismatch for: {query}")


if __name__ == "__main__":
    unittest.main()
