"""Run: python3 -I extract_book.test.py"""
import importlib.util
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("extract_book", Path(__file__).with_name("extract_book.py"))
book = importlib.util.module_from_spec(spec)
spec.loader.exec_module(book)
pymupdf = book.import_optional("pymupdf") or book.import_optional("fitz")

UTF16_PREFIX = "<FEFF00430031007E>"  # "C1~"


class PageLabelsTest(unittest.TestCase):
    def test_hex_prefix_discards_every_label(self):
        self.assertEqual(book.page_labels(["i", "ii", UTF16_PREFIX + "1"]), (["1", "2", "3"], False))
        self.assertEqual(book.page_labels(["1", "<E92D>2"]), (["1", "2"], False))

    def test_readable_labels_stay(self):
        self.assertEqual(book.page_labels(["i", "ii", "1", "A-1"]), (["i", "ii", "1", "A-1"], True))
        self.assertEqual(book.page_labels(["i", "", "1"]), (["i", "2", "1"], True))

    def test_no_labels(self):
        self.assertEqual(book.page_labels(["", ""]), (["1", "2"], False))


@unittest.skipUnless(pymupdf, "needs PyMuPDF")
class PdfWithLabelsTest(unittest.TestCase):
    def read(self, prefix):
        """A 12-page PDF with the folio in the header, labelled 1, 2, then <prefix>3 to <prefix>12."""
        doc = pymupdf.open()
        for n in range(1, 13):
            page = doc.new_page()
            page.insert_text((72, 30), f"{n} running header")
            for line in range(8):
                page.insert_text((72, 200 + 20 * line), "A line of body text, apart from the running header.")
        doc.xref_set_key(doc.pdf_catalog(), "PageLabels", f"<</Nums[0<</S/D>>2<</S/D/St 3/P{prefix}>>]>>")
        with TemporaryDirectory() as temp:
            path = str(Path(temp) / "book.pdf")
            doc.save(path)
            doc.close()
            meta, sections, _ = book.read_pdf(path, "pymupdf", chunk=5)
        return meta, [s["title"] for s in sections], "".join(s["text"] for s in sections)

    def test_hex_labels_fall_back_to_the_running_headers(self):
        meta, titles, text = self.read(UTF16_PREFIX)
        self.assertEqual(titles, ["Pages 1-5", "Pages 6-10", "Pages 11-12"])
        self.assertIn("[p. 12]", text)
        self.assertNotIn("FEFF", text)
        self.assertEqual((meta["page_markers"], meta["page_offset"], meta["page_offset_support"]), ("pdf", 0, "12/12"))

    def test_readable_labels_are_the_markers(self):
        meta, titles, text = self.read("(A-)")
        self.assertEqual(titles, ["Pages 1-A-5", "Pages A-6-A-10", "Pages A-11-A-12"])
        self.assertIn("[p. A-12]", text)
        self.assertEqual((meta["page_markers"], meta["page_offset"]), ("printed", None))


if __name__ == "__main__":
    unittest.main()
