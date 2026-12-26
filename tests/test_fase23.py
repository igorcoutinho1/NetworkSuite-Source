import unittest

from scripts import conferir_pacotes, nativos, release


class NoticeTests(unittest.TestCase):
    def setUp(self):
        folder = release.ROOT / "assets" / "licenses"
        self.lgpl = (folder / "LGPL-3.0.txt").read_text(encoding="utf-8")
        self.gpl = (folder / "GPL-3.0.txt").read_text(encoding="utf-8")
        self.text = "Qt e PySide6\n" + self.lgpl + "\n" + self.gpl

    def test_qt_license_texts_allow_platform_line_endings(self):
        for full in (self.text, self.text.replace("\n", "\r\n")):
            conferir_pacotes.verify_notices({"Qt · licenças": full}, 1)

    def test_nonempty_notice_can_still_be_incomplete(self):
        for text in ("Consulte o fornecedor", self.lgpl, self.gpl, self.text[:-200]):
            with self.subTest(size=len(text)), self.assertRaisesRegex(ValueError, "licença"):
                conferir_pacotes.verify_notices({"Qt · licenças": text}, 1)

    def test_placeholder_is_not_a_confirmed_origin(self):
        data = {"Qt · licenças": self.text, nativos.REVIEW: "A revisar"}
        with self.assertRaisesRegex(ValueError, "origem"):
            conferir_pacotes.verify_notices(data, 2)

    def test_counts_and_nonempty_values_are_required(self):
        data = {"Qt · licenças": self.text}
        for notices in (data, {**data, "Python": " "}, [self.text, self.text]):
            with self.assertRaisesRegex(ValueError, "incompletos"):
                conferir_pacotes.verify_notices(notices, 2)
