import json
import sys
import unittest
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(FIXTURES))

import make_parser_cases  # noqa: E402


class ParserFixtureTest(unittest.TestCase):
    def test_fixture_matches_parser(self):
        """Mobil ayrıştırıcının sınandığı dosya parser.py ile güncel olmalı.

        Fark çıkarsa: python tests/fixtures/make_parser_cases.py && node --test mobil/parser.test.mjs
        """
        stored = json.loads((FIXTURES / "parser_cases.json").read_text(encoding="utf-8"))
        self.assertEqual(make_parser_cases.build_cases(), stored)


if __name__ == "__main__":
    unittest.main()
