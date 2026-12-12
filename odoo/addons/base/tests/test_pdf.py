# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests.common import TransactionCase
from odoo.tools import pdf
from odoo.tools.misc import file_open, mute_logger
from odoo.tools.pdf import reshape_text
import io


class TestPdf(TransactionCase):
    """ Tests on pdf. """

    def setUp(self):
        super().setUp()
        self.file = file_open('base/tests/minimal.pdf', 'rb').read()
        self.minimal_reader_buffer = io.BytesIO(self.file)
        self.minimal_pdf_reader = pdf.OdooPdfFileReader(self.minimal_reader_buffer)

    def test_odoo_pdf_file_reader(self):
        attachments = list(self.minimal_pdf_reader.getAttachments())
        self.assertEqual(len(attachments), 0)

        pdf_writer = pdf.PdfFileWriter()
        pdf_writer.cloneReaderDocumentRoot(self.minimal_pdf_reader)
        pdf_writer.addAttachment('test_attachment.txt', b'My awesome attachment')
        out = io.BytesIO()
        pdf_writer.write(out)

        r = pdf.OdooPdfFileReader(io.BytesIO(out.getvalue()))
        self.assertEqual(len(list(r.getAttachments())), 1)

    def test_odoo_pdf_file_writer(self):
        attachments = list(self.minimal_pdf_reader.getAttachments())
        self.assertEqual(len(attachments), 0)
        r = self.minimal_pdf_reader

        for count, (name, data) in enumerate([
            ('test_attachment.txt', b'My awesome attachment'),
            ('another_attachment.txt', b'My awesome OTHER attachment'),
        ], start=1):
            pdf_writer = pdf.OdooPdfFileWriter()
            pdf_writer.cloneReaderDocumentRoot(r)
            pdf_writer.addAttachment(name, data)
            out = io.BytesIO()
            pdf_writer.write(out)

            r = pdf.OdooPdfFileReader(io.BytesIO(out.getvalue()))
            self.assertEqual(len(list(r.getAttachments())), count)

    def test_odoo_pdf_file_reader_with_owner_encryption(self):
        pdf_writer = pdf.OdooPdfFileWriter()
        pdf_writer.cloneReaderDocumentRoot(self.minimal_pdf_reader)

        pdf_writer.addAttachment('test_attachment.txt', b'My awesome attachment')
        pdf_writer.addAttachment('another_attachment.txt', b'My awesome OTHER attachment')

        pdf_writer.encrypt("", "foo")

        with io.BytesIO() as writer_buffer:
            pdf_writer.write(writer_buffer)
            encrypted_content = writer_buffer.getvalue()

        with io.BytesIO(encrypted_content) as reader_buffer:
            pdf_reader = pdf.OdooPdfFileReader(reader_buffer)
            attachments = list(pdf_reader.getAttachments())

        self.assertEqual(len(attachments), 2)

    def test_odoo_pdf_file_reader_with_nested_attachments(self):
        with file_open('base/tests/multi_kids_embedded.pdf', 'rb') as file:
            pdf_reader = pdf.OdooPdfFileReader(file, strict=False)
            attachments = list(pdf_reader.getAttachments())
        self.assertEqual(len(attachments), 2)

    def test_odoo_pdf_file_reader_attachment_name_not_pdf_text(self):
        # The attachment name is written as UTF-8 bytes: 'ß' (C3 9F) is not valid PDFDocEncoding
        with file_open('base/tests/attachment_name_not_pdf_text.pdf', 'rb') as file:
            pdf_reader = pdf.OdooPdfFileReader(file, strict=False)
            attachments = list(pdf_reader.getAttachments())
        self.assertEqual(attachments, [('Rechnung_Gießen.xml', b'<?xml version="1.0"?><Invoice/>')])

    def test_odoo_pdf_file_reader_object_is_indirect_reference(self):
        # macOS Preview can write `/Info 5 0 R` in the catalog, with `5 0 obj 4 0 R endobj`
        objects = {
            1: b"<< /Type /Catalog /Pages 2 0 R /Info 5 0 R >>",
            2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>",
            4: b"<< /Producer (macOS Quartz PDFContext, AppendMode 1.1) >>",
            5: b"4 0 R",
        }
        data = bytearray(b"%PDF-1.4\n")
        offsets = {}
        for number, body in objects.items():
            offsets[number] = len(data)
            data += b"%d 0 obj\n%s\nendobj\n" % (number, body)
        xref = len(data)
        data += b"xref\n0 6\n0000000000 65535 f \n"
        data += b"".join(b"%010d 00000 n \n" % offsets[n] for n in range(1, 6))
        data += b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % xref

        reader = pdf.OdooPdfFileReader(io.BytesIO(bytes(data)), strict=False)
        pdf_writer = pdf.PdfFileWriter()
        pdf_writer.cloneReaderDocumentRoot(reader)
        self.assertEqual(pdf_writer._root_object['/Info']['/Producer'], 'macOS Quartz PDFContext, AppendMode 1.1')
        out = io.BytesIO()
        pdf_writer.write(out)
        self.assertEqual(pdf.OdooPdfFileReader(out, strict=False).getNumPages(), 1)

    def test_merge_pdf(self):
        self.assertEqual(self.minimal_pdf_reader.getNumPages(), 1)
        page = self.minimal_pdf_reader.getPage(0)

        merged_pdf = pdf.merge_pdf([self.file, self.file])
        merged_reader_buffer = io.BytesIO(merged_pdf)
        merged_pdf_reader = pdf.OdooPdfFileReader(merged_reader_buffer)
        self.assertEqual(merged_pdf_reader.getNumPages(), 2)
        merged_reader_buffer.close()

    def test_branded_file_writer(self):
        # It's not easy to create a PDF with PyPDF2, so instead we copy minimal.pdf with our custom pdf writer
        pdf_writer = pdf.PdfFileWriter()  # BrandedFileWriter
        pdf_writer.cloneReaderDocumentRoot(self.minimal_pdf_reader)
        writer_buffer = io.BytesIO()
        pdf_writer.write(writer_buffer)
        branded_content = writer_buffer.getvalue()
        writer_buffer.close()

        # Read the metadata of the newly created pdf.
        reader_buffer = io.BytesIO(branded_content)
        pdf_reader = pdf.PdfFileReader(reader_buffer)
        pdf_info = pdf_reader.getDocumentInfo()
        self.assertEqual(pdf_info['/Producer'], 'Odoo')
        self.assertEqual(pdf_info['/Creator'], 'Odoo')
        reader_buffer.close()

    def test_fill_form_fields_page_without_fields(self):
        pdf_writer = pdf.PdfFileWriter()
        pdf_writer.appendPagesFromReader(self.minimal_pdf_reader)
        self.assertFalse(pdf_writer.getPage(0).get('/Annots'))

        with self.assertNoLogs(level='WARNING'):
            pdf.fill_form_fields_pdf(pdf_writer, {'field': 'value'})

    def tearDown(self):
        super().tearDown()
        self.minimal_reader_buffer.close()

    def test_reshaping_non_arabic_text(self):
        """
        Test that reshaper doesn't alter non-Arabic text.
        """
        english_text = "Hello, I'm just an English text"
        processed_text = reshape_text(english_text)
        self.assertEqual(english_text, processed_text, "English text shouldn't be altered.")

        brazilian_text = "Ayrton Senna foi o melhor piloto de Formula 1 que já existiu"
        processed_brazilian_text = reshape_text(brazilian_text)
        self.assertEqual(brazilian_text, processed_brazilian_text, "Brazilian text shouldn't be altered.")

    def test_reshaping_arabic_text(self):
        """
        Test reshaping is applied properly on Arabic text.
        """
        text = "بث مباشر"
        processed_text = reshape_text(text)
        expected_shapes = ['ﺮ', 'ﺷ', 'ﺎ', 'ﺒ', 'ﻣ', ' ', 'ﺚ', 'ﺑ']

        for i, expected_shape in enumerate(expected_shapes):
            self.assertEqual(processed_text[i], expected_shape)

    def test_reshaping_arabic_text_with_numbers(self):
        """
        Test that numbers inside Arabic text keep their left-to-right digit order.
        """
        # ASCII numbers
        processed_text = reshape_text("الأتعاب 1000 درهم و 1,250.50 درهم")
        self.assertEqual(processed_text, "ﻢﻫﺭﺩ 1,250.50 ﻭ ﻢﻫﺭﺩ 1000 ﺏﺎﻌﺗﻵﺍ")

        # Arabic numbers and separators
        processed_text = reshape_text("المبلغ ١٬٢٥٠٫٥٠ ريال و ١٢،٥ ريال")
        self.assertEqual(processed_text, "ﻝﺎﻳﺭ ١٢،٥ ﻭ ﻝﺎﻳﺭ ١٬٢٥٠٫٥٠ ﻎﻠﺒﻤﻟﺍ")

        # No-break space
        processed_text = reshape_text("المبلغ 1\u00A0000 درهم")
        self.assertEqual(processed_text, "ﻢﻫﺭﺩ 1\u00A0000 ﻎﻠﺒﻤﻟﺍ")

    def test_reshaping_arabic_text_with_brackets(self):
        """
        Test that brackets inside Arabic text are in the right order.
        """
        processed_text = reshape_text("الأتعاب (1000) درهم (نقدا)")
        self.assertEqual(processed_text, "(ﺍﺪﻘﻧ) ﻢﻫﺭﺩ (1000) ﺏﺎﻌﺗﻵﺍ")

    @mute_logger('odoo.tools.pdf')
    def test_convert_to_pdfa_without_outlines(self):
        """
        Test converting a PDF without outlines dictionary to PDF/A.
        """
        pdf_writer = pdf.OdooPdfFileWriter()
        pdf_writer.cloneReaderDocumentRoot(self.minimal_pdf_reader)
        self.assertNotIn('/Outlines', pdf_writer._root_object)

        pdf_writer.convert_to_pdfa()
        self.assertTrue(pdf_writer.is_pdfa)

    def test_unhashable_link_destination(self):
        """ Test writing a PDF containing link annotations with unhashable
        dictionary destinations. """
        page = self.minimal_pdf_reader.pages[0]
        page[pdf.NameObject('/Annots')] = pdf.ArrayObject([
            pdf.DictionaryObject({
                pdf.NameObject('/Subtype'): pdf.NameObject('/Link'),
                pdf.NameObject('/Dest'): pdf.ArrayObject([
                    pdf.DictionaryObject({pdf.NameObject('/Type'): pdf.NameObject('/Page')}),
                    pdf.NameObject('/Fit'),
                ]),
            })
        ])
        pdf_writer = pdf.PdfFileWriter()
        pdf_writer.addPage(page)

        with io.BytesIO() as out:
            pdf_writer.write(out)
            result_reader = pdf.PdfFileReader(io.BytesIO(out.getvalue()))
            self.assertEqual(len(result_reader.pages), 1)

    @mute_logger('odoo.tools.pdf')
    def test_is_pdfa_detection(self):
        """
        A PDF written by pypdf (e.g. one record split from a multi-record report) starts with
        "%PDF-1.x" followed by a 4 bytes binary comment line: it must not be mistaken for a PDF/A,
        otherwise the PDF/A conversion (Factur-X, ZATCA) is skipped.
        """
        def roundtrip(writer):
            out = io.BytesIO()
            writer.write(out)
            reader = pdf.OdooPdfFileReader(io.BytesIO(out.getvalue()), strict=False)
            cloned_writer = pdf.OdooPdfFileWriter()
            cloned_writer.cloneReaderDocumentRoot(reader)
            return cloned_writer

        split_writer = pdf.PdfFileWriter()
        split_writer.addPage(self.minimal_pdf_reader.getPage(0))
        cloned_writer = roundtrip(split_writer)
        self.assertFalse(cloned_writer.is_pdfa)

        cloned_writer.convert_to_pdfa()
        cloned_writer.add_file_metadata(b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
                                        b'<rdf:Description xmlns:pdfaid="http://www.aiim.org/pdfa/ns/id/"><pdfaid:part>3</pdfaid:part>'
                                        b'<pdfaid:conformance>B</pdfaid:conformance></rdf:Description></rdf:RDF></x:xmpmeta>')
        pdfa_writer = roundtrip(cloned_writer)
        self.assertTrue(pdfa_writer.is_pdfa)
