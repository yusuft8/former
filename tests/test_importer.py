import io
import unittest
import zipfile

from importer import FileImportError, decode_text, docx_to_text, file_to_text
from parser import parse_test

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

NUMBERING = f"""<?xml version="1.0" encoding="UTF-8"?>
<w:numbering xmlns:w="{W}">
  <w:abstractNum w:abstractNumId="0">
    <w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/></w:lvl>
    <w:lvl w:ilvl="1"><w:start w:val="1"/><w:numFmt w:val="upperLetter"/><w:lvlText w:val="%2)"/></w:lvl>
  </w:abstractNum>
  <w:num w:numId="5"><w:abstractNumId w:val="0"/></w:num>
</w:numbering>"""


def para(text, level=None, extra=""):
    num = ""
    if level is not None:
        num = f'<w:pPr><w:numPr><w:ilvl w:val="{level}"/><w:numId w:val="5"/></w:numPr></w:pPr>'
    return f"<w:p>{num}<w:r><w:t xml:space=\"preserve\">{text}</w:t></w:r>{extra}</w:p>"


def build_docx(body, numbering=True):
    document = (
        f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{W}" '
        'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        f"<w:body>{body}</w:body></w:document>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", document)
        if numbering:
            archive.writestr("word/numbering.xml", NUMBERING)
    return buffer.getvalue()


class DocxImportTest(unittest.TestCase):
    def test_automatic_numbering_is_rebuilt_and_parses(self):
        body = "".join(
            [
                para("Başlık: Fen Testi"),
                para("Suyun formülü nedir?", 0),
                para("CO2", 1),
                para("H2O", 1, extra='<w:del><w:r><w:delText>silinmiş</w:delText></w:r></w:del>'),
                para("Cevap: B"),
                para(""),
                para("Hangisi gezegendir?", 0),
                para("Mars", 1),
                para("Ay", 1, extra="<w:r><w:drawing><pic:pic/></w:drawing></w:r>"),
                para("Cevap: A"),
            ]
        )
        text, warnings = docx_to_text(build_docx(body))

        self.assertIn("1. Suyun formülü nedir?", text)
        self.assertIn("A) CO2", text)
        self.assertIn("B) H2O", text)
        self.assertNotIn("silinmiş", text)
        # Alt seviye (şıklar) her yeni soruda A'dan başlamalı.
        self.assertIn("2. Hangisi gezegendir?", text)
        self.assertIn("A) Mars", text)
        self.assertTrue(any("1 görsel" in warning for warning in warnings))

        parsed = parse_test(text)
        self.assertEqual(parsed.title, "Fen Testi")
        self.assertEqual([q.correct for q in parsed.questions], [["B"], ["A"]])

    def test_line_breaks_inside_a_paragraph(self):
        body = '<w:p><w:r><w:t>1. Soru?</w:t><w:br/><w:t>A) Bir</w:t><w:br/><w:t>B) İki</w:t></w:r></w:p>'
        text, _ = docx_to_text(build_docx(body, numbering=False))
        self.assertEqual(text.splitlines()[:3], ["1. Soru?", "A) Bir", "B) İki"])

    def test_invalid_files(self):
        with self.assertRaises(FileImportError):
            docx_to_text(b"zip degil")
        with self.assertRaises(FileImportError):
            file_to_text("eski.doc", b"...")
        with self.assertRaises(FileImportError):
            file_to_text("resim.png", b"...")


class TextImportTest(unittest.TestCase):
    def test_encodings(self):
        self.assertEqual(decode_text("Şık ğüı".encode("utf-8-sig")), "Şık ğüı")
        self.assertEqual(decode_text("Şık ğüı".encode("cp1254")), "Şık ğüı")
        self.assertEqual(decode_text("Şık".encode("utf-16")), "Şık")
        self.assertEqual(file_to_text("test.txt", b"1. Soru")[0], "1. Soru")


if __name__ == "__main__":
    unittest.main()
