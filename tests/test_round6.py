"""Round-6 fixes (US-31, AC 81 to 84): page text checks."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class TestRound6(unittest.TestCase):
    def setUp(self):
        self.app = (ROOT / "static" / "app.js").read_text()
        self.css = (ROOT / "static" / "style.css").read_text()

    def test_pending_flood_is_not_quiet(self):
        self.assertIn("Quiet so far. Still asking FEMA's flood map.", self.app)

    def test_miles_and_wording(self):
        self.assertIn("mi.toFixed(mi < 2 ? 2 : 1)", self.app)
        self.assertNotIn("outside FEMA's flood area", self.app)
        self.assertIn("p.length > 2", self.app)

    def test_idle_clears_sample_and_sign(self):
        idle = self.app[self.app.index("function showIdle"):]
        idle = idle[: idle.index("\n}")]
        self.assertIn("button.active", idle)
        self.assertIn('$("#rider-text").textContent = ""', idle)

    def test_focus_and_moon(self):
        self.assertIn(":focus-visible { outline: 3px solid var(--ink)", self.css)
        self.assertIn(".house.n4 .moon circle { fill: #e0745c; }", self.css)


if __name__ == "__main__":
    unittest.main()
