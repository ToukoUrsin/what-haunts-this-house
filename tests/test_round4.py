"""Round-4 trust fixes (US-29, AC 73 to 76)."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "scripts"))

from geocode import same_street  # noqa: E402
from server import state_given  # noqa: E402
import build_db  # noqa: E402


class TestSameStreet(unittest.TestCase):
    def test_other_street_is_not_a_match(self):
        self.assertFalse(same_street("742 Evergreen Terrace, Springfield", "742 TER, SPRINGFIELD, MO, 65802"))

    def test_same_street_with_abbreviations(self):
        for typed, matched in [
            ("221 Hudson St, Hoboken, NJ", "221 HUDSON ST, HOBOKEN, NJ, 07030"),
            ("100 Fifth Ave, New York, NY", "100 5TH AVE, NEW YORK, NY"),
            ("45 Mass Ave, Boston", "45 MASSACHUSETTS AVE, BOSTON"),
            ("742 Evergren Terrace", "742 EVERGREEN TER"),
            ("1600 Pennsylvania Ave NW, Washington, DC", "1600 PENNSYLVANIA AVE NW, WASHINGTON, DC, 20500"),
        ]:
            self.assertTrue(same_street(typed, matched), (typed, matched))


class TestStateGiven(unittest.TestCase):
    def test_no_state(self):
        self.assertFalse(state_given("12 Elm Street, Springfield"))

    def test_state_code_name_or_zip(self):
        for a in ["12 Elm St, Springfield, MA", "221 Hudson St, Hoboken, New Jersey", "1 Main St 59923", "5 Main St, Raleigh, North Carolina"]:
            self.assertTrue(state_given(a), a)


class TestPlaceDoubts(unittest.TestCase):
    def test_lone_town_among_others_is_marked(self):
        pts = [(43.0 + i * 0.001, -83.7, "Flint") for i in range(6)] + [(43.0025, -83.7005, "Grand Blanc")]
        out = build_db.place_doubts(pts)
        self.assertEqual(out[-1], "Grand Blanc")
        self.assertTrue(all(o is None for o in out[:-1]))

    def test_typo_and_few_neighbours_are_not_marked(self):
        pts = [(43.0 + i * 0.001, -83.7, "Cincinnati") for i in range(6)] + [(43.0025, -83.7005, "Cincinnnati")]
        self.assertIsNone(build_db.place_doubts(pts)[-1])
        self.assertIsNone(build_db.place_doubts([(43.0, -83.7, "Flint"), (43.001, -83.7, "Burton")])[1])


class TestPageText(unittest.TestCase):
    def setUp(self):
        self.app = (ROOT / "static" / "app.js").read_text()

    def test_feet_under_half_a_mile(self):
        self.assertIn("ft < 2640", self.app)

    def test_substance_and_doubt_wording(self):
        self.assertIn("function cleanSubstance", self.app)
        self.assertIn("map point may be off", self.app)
        self.assertIn("No state given", self.app)


if __name__ == "__main__":
    unittest.main()
