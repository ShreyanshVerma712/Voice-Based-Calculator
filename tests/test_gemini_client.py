"""Tests for Gemini JSON parsing, error classification, and verification correction."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from ai.gemini_client import GeminiCalculatorClient, parse_gemini_json


class GeminiClientTests(unittest.TestCase):
    def test_parse_clean_json(self):
        raw = (
            '{"is_math": true, "expression": "250 * 35", "answer": "8750", '
            '"display_answer": "8,750", "spoken_response": "250 multiplied by 35 is 8,750!", '
            '"explanation": "250 × 35 = 8,750", "language": "en"}'
        )
        res = parse_gemini_json(raw, "What is 250 multiplied by 35?")
        self.assertTrue(res.ok)
        self.assertTrue(res.is_math)
        self.assertEqual(res.display_answer, "8,750")

    def test_parse_fenced_json(self):
        raw = '```json\n{"is_math": true, "expression": "2**10", "answer": "1024", "display_answer": "1,024", "spoken_response": "1,024!"}\n```'
        res = parse_gemini_json(raw, "2 to the power 10")
        self.assertTrue(res.ok)
        self.assertEqual(res.answer, "1024")

    def test_parse_plain_text_fallback(self):
        res = parse_gemini_json("It equals 42!", "meaning")
        self.assertTrue(res.ok)
        self.assertIn("42", res.spoken_response)

    def test_offline_fallback_without_key(self):
        client = GeminiCalculatorClient(api_key="", model="gemini-2.5-flash")
        res = client.calculate("250 guna 35 kitna hota hai?")
        self.assertTrue(res.ok)
        self.assertEqual(res.source, "local")
        self.assertEqual(res.display_answer, "8,750")
        self.assertTrue(res.verified)

    def test_verification_corrects_bad_gemini_math(self):
        client = GeminiCalculatorClient(api_key="AIzaFakeKey1234567890", model="gemini-2.5-flash")
        fake_resp = MagicMock()
        fake_resp.text = (
            '{"is_math": true, "expression": "250 * 35", "answer": "9999", '
            '"display_answer": "9,999", "spoken_response": "It is 9,999!"}'
        )
        fake_sdk_client = MagicMock()
        fake_sdk_client.models.generate_content.return_value = fake_resp
        with patch.object(client, "_get_client", return_value=fake_sdk_client):
            res = client.calculate("250 * 35")
        self.assertTrue(res.ok)
        self.assertTrue(res.verified)
        self.assertEqual(res.display_answer, "8,750")
        self.assertIn("8,750", res.spoken_response)


if __name__ == "__main__":
    unittest.main()
