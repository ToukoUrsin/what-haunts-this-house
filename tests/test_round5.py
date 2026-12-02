"""Round-5 fixes (US-30, AC 77 to 80)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))

from geocode import same_street  # noqa: E402
from server import outside_us, validate_address  # noqa: E402


class TestStreetType(unittest.TestCase):
    def test_other_street_type_is_refused(self):
        self.assertFalse(same_street("221B Baker St, London", "221B BAKER LN, LONDON, KY, 40741"))
        self.assertFalse(same_street("10 Oak Ave, Dover", "10 OAK RD, DOVER, DE"))

    def test_same_type_in_long_or_short_form(self):
        self.assertTrue(same_street("221 Hudson Street, Hoboken", "221 HUDSON ST, HOBOKEN, NJ"))
        self.assertTrue(same_street("1600 Pennsylvania Avenue NW, Washington", "1600 PENNSYLVANIA AVE NW, WASHINGTON, DC"))
        self.assertTrue(same_street("1 Broadway, New York", "1 BROADWAY, NEW YORK, NY"))


class TestOutsideUS(unittest.TestCase):
    def test_country_at_the_end(self):
        for a in ["221B Baker St, London, UK", "10 Downing Street, London, United Kingdom", "1 Main St, Toronto, Canada", "Mannerheimintie 1, Helsinki, Finland"]:
            self.assertTrue(outside_us(a), a)

    def test_us_addresses(self):
        for a in ["221 Hudson St, Hoboken, NJ", "1 Main St, Paris, TX", "12 Wales Ave, Boston, MA", "5 Canada Rd, Hampton, NH 03842"]:
            self.assertFalse(outside_us(a), a)


class TestCityWithoutComma(unittest.TestCase):
    def test_word_after_street_type(self):
        self.assertTrue(validate_address("2900 Main St Dallas"))
        self.assertTrue(validate_address("2900 Main St Dallas TX"))

    def test_still_needs_a_city(self):
        self.assertFalse(validate_address("2900 Main St"))


class TestPageText(unittest.TestCase):
    def setUp(self):
        self.app = (ROOT / "static" / "app.js").read_text()
        self.html = (ROOT / "static" / "index.html").read_text()

    def test_wording(self):
        self.assertIn("Quiet here.", self.html)
        self.assertNotIn("Suspiciously", self.html)
        self.assertIn("Ask the seller or landlord whether the site's cleanup", self.app)
        self.assertIn("outside_us", self.app)

    def test_legend_scroll_history(self):
        self.assertIn('#windows .win.faded', self.app)
        self.assertIn('hb.bottom > innerHeight', self.app)
        # A cancelled or failed search adds no history entry: only a found house is pushed (US-33, AC 92).
        self.assertIn('if (push) history.pushState(params', self.app)


if __name__ == "__main__":
    unittest.main()
