"""Run with: python -m unittest discover -s scripts"""
import os
import re
import tempfile
import unittest
from unittest import mock

import make_font
from fontTools.ttLib import TTFont
from specimen import SAMPLES


class SpecimenTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = tmp.name
        patcher = mock.patch.object(make_font, "OUT_DIR", self.out)
        patcher.start()
        self.addCleanup(patcher.stop)

    def page(self):
        with open(os.path.join(self.out, "specimen.html"), encoding="utf-8") as f:
            return f.read()

    def test_declares_every_generated_font(self):
        self.assertEqual(make_font.main(["adventor", "--specimen"]), 0)
        page = self.page()
        fonts = sorted(f for f in os.listdir(self.out) if f.endswith(".ttf"))
        self.assertEqual(len(fonts), 4)
        self.assertEqual(sorted(re.findall(r'url\("([^"]+)"\)', page)), fonts)
        radios = re.findall(r'name="style" value="([^"]+)"', page)
        self.assertEqual(sorted(r + ".ttf" for r in radios), fonts)
        self.assertNotIn("{{", page)
        for name in fonts:
            with TTFont(os.path.join(self.out, name)) as font:
                self.assertLessEqual({ord(c) for c in "".join(SAMPLES)}, set(font.getBestCmap()))

    def test_no_specimen_without_flag(self):
        self.assertEqual(make_font.main(["adventor"]), 0)
        self.assertNotIn("specimen.html", os.listdir(self.out))

    def test_leaves_out_styles_that_failed(self):
        real_build = make_font.build

        def build(src, style, *args, **kwargs):
            if style == "Bold":
                raise ValueError("broken source")
            return real_build(src, style, *args, **kwargs)

        with mock.patch.object(make_font, "build", build):
            self.assertEqual(make_font.main(["adventor", "--specimen"]), 1)
        page = self.page()
        self.assertNotIn("AdventorSlashV-Bold.ttf", page)
        self.assertIn("AdventorSlashV-Regular.ttf", page)

    def test_no_specimen_when_nothing_built(self):
        with mock.patch.object(make_font, "build", side_effect=ValueError("broken source")):
            self.assertEqual(make_font.main(["adventor", "--specimen"]), 1)
        self.assertEqual(os.listdir(self.out), [])


if __name__ == "__main__":
    unittest.main()
