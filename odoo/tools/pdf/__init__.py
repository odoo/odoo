# Part of Odoo. See LICENSE file for full copyright and licensing details.
import base64
import importlib
import io
import re
import unicodedata
import sys
from datetime import datetime
from hashlib import md5
from logging import getLogger
from zlib import compress, decompress, decompressobj

from PIL import Image, PdfImagePlugin

from odoo import modules
from odoo.tools.arabic_reshaper import reshape
from odoo.tools.parse_version import parse_version
from odoo.tools.misc import file_open, SENTINEL

# ----------------------------------------------------------
# PyPDF2 hack
# ensure that zlib does not throw error -5 when decompressing
# because some pdf won't fit into allocated memory
# https://docs.python.org/3/library/zlib.html#zlib.decompressobj
# ----------------------------------------------------------
try:
    import zlib

    def _decompress(data):
        zobj = zlib.decompressobj()
        return zobj.decompress(data)

    import PyPDF2.filters  # needed after PyPDF2 2.0.0 and before 2.11.0
    PyPDF2.filters.decompress = _decompress
except ImportError:
    pass  # no fix required


# might be a good case for exception groups
error = None
# keep pypdf2 2.x first so noble uses that rather than pypdf 4.0
for SUBMOD in ['._pypdf2_2', '._pypdf', '._pypdf2_1']:
    try:
        pypdf = importlib.import_module(SUBMOD, __spec__.name)
        break
    except ImportError as e:
        if error is None:
            error = e
else:
    raise ImportError("pypdf implementation not found") from error
del error

PageObject, PdfReaderBase, PdfWriter, filters, generic, errors, create_string_object =\
    pypdf.PageObject, pypdf.PdfReader, pypdf.PdfWriter, pypdf.filters, pypdf.generic, pypdf.errors, pypdf.create_string_object
# because they got re-exported
ArrayObject, BooleanObject, ByteStringObject, DecodedStreamObject, DictionaryObject, IndirectObject, NameObject, NumberObject =\
    generic.ArrayObject, generic.BooleanObject, generic.ByteStringObject, generic.DecodedStreamObject, generic.DictionaryObject, generic.IndirectObject, generic.NameObject, generic.NumberObject

# compatibility aliases
PdfReadError = errors.PdfReadError  # moved in 2.0
PdfStreamError = errors.PdfStreamError  # moved in 2.0
createStringObject = create_string_object  # deprecated in 2.0, removed in 5.0
try:
    DependencyError = errors.DependencyError
except AttributeError:
    DependencyError = NotImplementedError

# ----------------------------------------------------------
# PyPDF2 hack
# ensure that zlib does not throw error -5 when decompressing
# because some pdf won't fit into allocated memory
# https://docs.python.org/3/library/zlib.html#zlib.decompressobj
# ----------------------------------------------------------
pypdf.filters.decompress = lambda data: decompressobj().decompress(data)


# monkey patch to discard unused arguments as the old arguments were not discarded in the transitional class
# This keep the old default value of the `strict` argument
# https://github.com/py-pdf/pypdf/blob/1.26.0/PyPDF2/pdf.py#L1061
# https://pypdf2.readthedocs.io/en/2.0.0/_modules/PyPDF2/_reader.html#PdfReader
class PdfReader(PdfReaderBase):
    def __init__(self, stream, strict=True, *args, **kwargs):
        super().__init__(stream, strict)


# Ensure that PdfFileReader and PdfFileWriter are available in case it's still used somewhere
PdfFileReader = pypdf.PdfFileReader = PdfReader
pypdf.PdfFileWriter = PdfWriter

_logger = getLogger(__name__)
DEFAULT_PDF_DATETIME_FORMAT = "D:%Y%m%d%H%M%S+00'00'"
REGEX_SUBTYPE_UNFORMATED = re.compile(r'^\w+/[\w-]+$')
REGEX_SUBTYPE_FORMATED = re.compile(r'^/\w+#2F[\w-]+$')


# Disable linter warning: this import is needed to make sure a PDF stream can be saved in Image.
PdfImagePlugin.__name__


# make sure values are unwrapped by calling the specialized __getitem__
def _unwrapping_get(self, key, default=None):
    try:
        return self[key]
    except KeyError:
        return default


DictionaryObject.get = _unwrapping_get


if hasattr(NameObject, 'renumber_table'):
    # Make sure all the correct delimiters are included
    # We will make this change only if pypdf has the renumber_table attribute
    # https://github.com/py-pdf/pypdf/commit/8c542f331828c5839fda48442d89b8ac5d3984ac
    NameObject.renumber_table.update({
        **{chr(i): f"#{i:02X}".encode() for i in b"#()<>[]{}/%"},
        **{chr(i): f"#{i:02X}".encode() for i in range(33)},
    })


if hasattr(PdfWriter, 'write_stream'):
    # >= 2.x has a utility `write` which can open a path, so `write_stream` could be called directly
    class BrandedFileWriter(PdfWriter):
        def write_stream(self, *args, **kwargs):
            self.add_metadata({
                '/Creator': "Odoo",
                '/Producer': "Odoo",
            })
            super().write_stream(*args, **kwargs)
else:
    # 1.x has a monolithic write method
    class BrandedFileWriter(PdfWriter):
        def write(self, *args, **kwargs):
            self.addMetadata({
                '/Creator': "Odoo",
                '/Producer': "Odoo",
            })
            super().write(*args, **kwargs)


PdfFileWriter = BrandedFileWriter


def merge_pdf(pdf_data):
    ''' Merge a collection of PDF documents in one.
    Note that the attachments are not merged.
    :param list pdf_data: a list of PDF datastrings
    :return: a unique merged PDF datastring
    '''
    writer = PdfFileWriter()
    for document in pdf_data:
        reader = PdfFileReader(io.BytesIO(document), strict=False)
        for page in range(0, reader.getNumPages()):
            writer.addPage(reader.getPage(page))

    with io.BytesIO() as _buffer:
        writer.write(_buffer)
        return _buffer.getvalue()


def fill_form_fields_pdf(writer, form_fields):
    ''' Fill in the form fields of a PDF
    :param writer: a PdfFileWriter object
    :param dict form_fields: a dictionary of form fields to update in the PDF
    :return: a filled PDF datastring
    '''

    pypdf_version = parse_version(pypdf.__version__)

    # This solves a known problem with PyPDF2, where with some pdf software, forms fields aren't
    # correctly filled until the user click on it, see: https://github.com/py-pdf/pypdf/issues/355
    if hasattr(writer, 'set_need_appearances_writer'):
        writer.set_need_appearances_writer()
    else:  # This method was renamed in PyPDF2 2.0
        catalog = writer._root_object
        # get the AcroForm tree
        if "/AcroForm" not in catalog:
            writer._root_object.update({
                NameObject("/AcroForm"): IndirectObject(len(writer._objects), 0, writer)
            })
        writer._root_object["/AcroForm"][NameObject("/NeedAppearances")] = BooleanObject(True)

    if pypdf_version >= parse_version('3.13.0'):
        catalog = writer._root_object
        acroform = catalog.get("/AcroForm").get_object()
        if "/Fields" not in acroform:
            acroform[NameObject("/Fields")] = ArrayObject()
        if "/DR" not in acroform:
            acroform[NameObject("/DR")] = DictionaryObject()

    nbr_pages = len(writer.pages) if pypdf_version >= parse_version('1.28.0') else writer.getNumPages()

    for page_id in range(0, nbr_pages):
        page = writer.getPage(page_id)

        # Crashes on PyPDF2 < 2.11 and logs a useless warning on later versions
        if not page.get('/Annots'):
            _logger.info("No fields to update in this page")
        elif pypdf_version >= parse_version('2.11.0'):
            writer.update_page_form_field_values(page, form_fields)
        else:
            try:
                writer.updatePageFormFieldValues(page, form_fields)
            except ValueError:
                # Known bug on previous versions of PyPDF2 for some PDFs, fixed in 2.4.2
                _logger.info("Fields couldn't be filled in this page.")
                continue


def rotate_pdf(pdf):
    ''' Rotate clockwise PDF (90°) into a new PDF.
    Note that the attachments are not copied.
    :param pdf: a PDF to rotate
    :return: a PDF rotated
    '''
    writer = PdfFileWriter()
    reader = PdfFileReader(io.BytesIO(pdf), strict=False)
    for page in range(0, reader.getNumPages()):
        page = reader.getPage(page)
        page.rotateClockwise(90)
        writer.addPage(page)
    with io.BytesIO() as _buffer:
        writer.write(_buffer)
        return _buffer.getvalue()


def to_pdf_stream(attachment) -> io.BytesIO | None:
    """Get the byte stream of the attachment as a PDF."""
    if not attachment.raw:
        _logger.warning("%s has no raw data.", attachment)
        return None

    if attachment_raw := attachment._get_pdf_raw():
        return io.BytesIO(attachment_raw)
    stream = io.BytesIO(attachment.raw)
    if attachment.mimetype.startswith('image'):
        output_stream = io.BytesIO()
        Image.open(stream).convert("RGB").save(output_stream, format="pdf")
        return output_stream
    _logger.warning("mimetype (%s) not recognized for %s", attachment.mimetype, attachment)
    return None


def extract_page(attachment, num_page=0) -> io.BytesIO | None:
    """Exctract a specific page form an attachement pdf"""
    pdf_stream = to_pdf_stream(attachment)
    if not pdf_stream:
        return
    pdf = PdfFileReader(pdf_stream)
    page = pdf.getPage(num_page)
    pdf_writer = PdfFileWriter()
    pdf_writer.addPage(page)
    stream = io.BytesIO()
    pdf_writer.write(stream)
    return stream


def add_banner(pdf_stream, text=None, logo=False, thickness=SENTINEL):
    """ Add a banner on a PDF in the upper right corner, with Odoo's logo (optionally).

    :param pdf_stream (BytesIO):    The PDF stream where the banner will be applied.
    :param text (str):              The text to be displayed.
    :param logo (bool):             Whether to display Odoo's logo in the banner.
    :param thickness (float):       The thickness of the banner in pixels (default: 2cm).
    :return (BytesIO):              The modified PDF stream.
    """
    from reportlab.lib import colors  # noqa: PLC0415
    from reportlab.lib.utils import ImageReader  # noqa: PLC0415
    from reportlab.pdfgen import canvas  # noqa: PLC0415

    if thickness is SENTINEL:
        from reportlab.lib.units import cm  # noqa: PLC0415
        thickness = 2 * cm

    old_pdf = PdfFileReader(pdf_stream, strict=False, overwriteWarnings=False)
    packet = io.BytesIO()
    can = canvas.Canvas(packet)
    with file_open('base/static/img/main_partner-image.png', mode='rb') as f:
        odoo_logo_file = io.BytesIO(f.read())
    odoo_logo = Image.open(odoo_logo_file)
    odoo_color = colors.Color(113 / 255, 75 / 255, 103 / 255, 0.8)

    for p in range(old_pdf.getNumPages()):
        page = old_pdf.getPage(p)
        width = float(abs(page.mediaBox.getWidth()))
        height = float(abs(page.mediaBox.getHeight()))

        can.setPageSize((width, height))
        can.translate(width, height)
        can.rotate(-45)

        # Draw banner
        path = can.beginPath()
        path.moveTo(-width, -thickness)
        path.lineTo(-width, -2 * thickness)
        path.lineTo(width, -2 * thickness)
        path.lineTo(width, -thickness)
        can.setFillColor(odoo_color)
        can.drawPath(path, fill=1, stroke=False)

        # Insert text (and logo) inside the banner
        can.setFontSize(10)
        can.setFillColor(colors.white)
        can.drawRightString(0.75 * thickness, -1.45 * thickness, text)
        logo and can.drawImage(
            ImageReader(odoo_logo), 0.25 * thickness, -2.05 * thickness, 40, 40, mask='auto', preserveAspectRatio=True)

        can.showPage()

    can.save()

    # Merge the old pages with the watermark
    watermark_pdf = PdfFileReader(packet, overwriteWarnings=False)
    new_pdf = PdfFileWriter()
    for p in range(old_pdf.getNumPages()):
        new_pdf.addPage(old_pdf.getPage(p))
        new_page = new_pdf.getPage(-1)
        # Remove annotations (if any), to prevent errors in PyPDF2
        if '/Annots' in new_page:
            del new_page['/Annots']
        new_page.mergePage(watermark_pdf.getPage(p))
        new_page.compressContentStreams()

    # Write the new pdf into a new output stream
    output = io.BytesIO()
    new_pdf.write(output)

    return output


def reshape_text(text):
    """
    Display the text based on his first character unicode name to choose Right-to-left or Left-to-right
    This is just a hotfix to make things work
    In the future the clean way be to use arabic-reshaper and python3-bidi libraries


    Here we want to check the text is in a right-to-left language and if then, flip before returning it.
    Depending on the language, the type should be Left-to-Right, Right-to-Left, or Right-to-Left Arabic
    (Refer to this https://www.unicode.org/reports/tr9/#Bidirectional_Character_Types)
    The base module ```unicodedata``` with his function ```bidirectional(str)``` helps us by taking a character in
    argument and returns his type:
    - 'L' for Left-to-Right character
    - 'R' or 'AL' for Right-to-Left character

    So we have to check if the first character of the text is of type 'R' or 'AL', and check that there is no
    character in the rest of the text that is of type 'L'. Based on that we can confirm we have a fully Right-to-Left language,
    then we can flip the text before returning it.
    """
    if not text:
        return ''
    maybe_rtl_letter = text.lstrip()[:1] or ' '
    maybe_ltr_text = text[1:]
    first_letter_is_rtl = unicodedata.bidirectional(maybe_rtl_letter) in ('AL', 'R')
    no_letter_is_ltr = not any(unicodedata.bidirectional(letter) == 'L' for letter in maybe_ltr_text)
    if first_letter_is_rtl and no_letter_is_ltr:
        text = reshape(text)
        text = text[::-1]
        # Numbers are written left-to-right even inside right-to-left text,
        # so restore the original order of their digits after the flip.
        text = re.sub(r'\d+(?:[.,:/\u00A0\u060C\u066B\u066C\u202F]\d+)*', lambda match: match[0][::-1], text)
        # Brackets are mirrored in right-to-left text.
        text = text.translate(str.maketrans('()[]{}<>«»', ')(][}{><»«'))

    return text


class OdooPdfFileReader(PdfFileReader):
    # OVERRIDE of PdfFileReader to add the management of multiple embedded files.

    ''' Returns the files inside the PDF.
    :raises NotImplementedError: if document is encrypted and uses an unsupported encryption method.
    '''
    def getAttachments(self):
        if self.isEncrypted:
            # If the PDF is owner-encrypted, try to unwrap it by giving it an empty user password.
            self.decrypt('')

        def _traverse_nodes(obj):
            file_path = obj.get("/Names", [])
            for p in file_path[1::2]:
                attachment = p.getObject()
                try:
                    name = attachment["/F"]
                    # A name that is not valid PDF text, e.g. UTF-8 or UTF-16BE without BOM, is read as bytes
                    if isinstance(name, bytes):
                        name = name.decode(errors='replace')
                    yield (name, attachment["/EF"]["/F"].getObject().getData())
                except (KeyError, AttributeError):
                    continue
            for kid in obj.get("/Kids", []):
                if id(kid) not in visited_nodes:
                    visited_nodes.add(id(kid))
                    yield from _traverse_nodes(kid.getObject())

        try:
            file_path = self.trailer["/Root"].get("/Names", {}).get("/EmbeddedFiles", {})
            if not file_path:
                return []
            visited_nodes = set()
            yield from _traverse_nodes(file_path)
        except Exception:  # noqa: BLE001
            # malformed pdf (i.e. invalid xref page)
            return []


class OdooPdfFileWriter(PdfFileWriter):

    def __init__(self, *args, **kwargs):
        """
        Override of the init to initialise additional variables.
        :param pdf_content: if given, will initialise the reader with the pdf content.
        """
        super().__init__(*args, **kwargs)
        self._reader = None
        self.is_pdfa = False

    def format_subtype(self, subtype):
        """
        Apply the correct format to the subtype.
        It should take the form of "/xxx#2Fxxx". E.g. for "text/xml": "/text#2Fxml"
        :param subtype: The mime-type of the attachement.
        """
        if not subtype:
            return subtype

        adapted_subtype = subtype
        if REGEX_SUBTYPE_UNFORMATED.match(subtype):
            # _pypdf2_2 and _pypdf does the formating when creating a NameObject
            if SUBMOD in ('._pypdf2_2', '._pypdf'):
                return '/' + subtype
            adapted_subtype = '/' + subtype.replace('/', '#2F')

        if not REGEX_SUBTYPE_FORMATED.match(adapted_subtype):
            # The subtype still does not match the correct format, so we will not add it to the document
            _logger.warning("Attempt to add an attachment with the incorrect subtype '%s'. The subtype will be ignored.", subtype)
            adapted_subtype = ''
        return adapted_subtype

    def add_attachment(self, name, data, subtype=None, afrelationship='/Data'):
        """
        Add an attachment to the pdf. Supports adding multiple attachment, while respecting PDF/A rules.
        :param name: The name of the attachement
        :param data: The data of the attachement
        :param subtype: The mime-type of the attachement. This is required by PDF/A, but not essential otherwise.
        :param afrelationship: The relationship between the embedded file and the PDF content. This is required by PDF/A.
        """
        # NOTE: Currently AFRelationship can only be '/Alternative' as it is coupled to the hardcoded
        # <fx:ConformanceLevel>EXTENDED</fx:ConformanceLevel> in the XMP metadata template
        # (account_invoice_pdfa_3_facturx_metadata). If support for MINIMUM/BASIC-WL is ever added,
        # both afrelationship and ConformanceLevel must change together.

        # Valid AFRelationship values per PDF 2.0 spec (ISO 32000-2, section 7.11.3)
        valid_afrelationships = {'/Source', '/Data', '/Alternative', '/Supplement', '/Unspecified', '/EncryptedPayload', '/FormData', '/Schema'}
        if afrelationship not in valid_afrelationships:
            _logger.warning(
                "Invalid AFRelationship value '%s', falling back to '/Data'. "
                "Valid values are: %s",
                afrelationship, ', '.join(sorted(valid_afrelationships))
            )
            afrelationship = '/Data'
        adapted_subtype = self.format_subtype(subtype)

        attachment = self._create_attachment_object({
            'filename': name,
            'content': data,
            'subtype': adapted_subtype,
            'afrelationship': afrelationship,
        })
        if self._root_object.get('/Names') and self._root_object['/Names'].get('/EmbeddedFiles'):
            names_array = self._root_object["/Names"]["/EmbeddedFiles"]["/Names"]
            names_array.extend([attachment.getObject()['/F'], attachment])
        else:
            names_array = ArrayObject()
            names_array.extend([attachment.getObject()['/F'], attachment])

            embedded_files_names_dictionary = DictionaryObject()
            embedded_files_names_dictionary.update({
                NameObject("/Names"): names_array
            })
            embedded_files_dictionary = DictionaryObject()
            embedded_files_dictionary.update({
                NameObject("/EmbeddedFiles"): embedded_files_names_dictionary
            })
            self._root_object.update({
                NameObject("/Names"): embedded_files_dictionary
            })

        if self._root_object.get('/AF'):
            attachment_array = self._root_object['/AF']
            attachment_array.extend([attachment])
        else:
            # Create a new object containing an array referencing embedded file
            # And reference this array in the root catalogue
            attachment_array = self._addObject(ArrayObject([attachment]))
            self._root_object.update({
                NameObject("/AF"): attachment_array
            })
    addAttachment = add_attachment

    def embed_odoo_attachment(self, attachment, subtype=None, afrelationship='/Data'):
        assert attachment, "embed_odoo_attachment cannot be called without attachment."
        self.addAttachment(attachment.name, attachment.raw, subtype=subtype or attachment.mimetype, afrelationship=afrelationship)

    def cloneReaderDocumentRoot(self, reader):
        super().cloneReaderDocumentRoot(reader)
        self._reader = reader
        # Try to read the header coming in, and reuse it in our new PDF
        # This is done in order to allows modifying PDF/A files after creating them (as PyPDF does not read it)
        stream = reader.stream
        stream.seek(0)
        header = stream.readlines(9)
        # Should always be true, the first line of a pdf should have 9 bytes (%PDF-1.x plus a newline)
        if len(header) == 1:
            # If we found a header, set it back to the new pdf
            self._header = header[0]
            # Also check the second line. If it is PDF/A, it should be a line starting by % following by four bytes + \n
            second_line = stream.readlines(1)[0]
            # This is broken in pypdf 3+ and pypdf2 has been automatically
            # writing a binary comment since 1.27
            # py-pdf/pypdf@036789a4664e3f572292bc7dceec10f08b7dbf62 so we
            # only need this if running on 1.x
            if SUBMOD == '._pypdf2_1' and second_line.decode('latin-1')[0] == '%' and len(second_line) == 6:
                self._header += second_line
        # Any pypdf output has the binary comment line: check the PDF/A markers instead.
        self.is_pdfa = self._is_pdfa_document(reader)
        # clone_reader_document_root clones reader._ID since 3.2 (py-pdf/pypdf#1520)
        if not hasattr(self, '_ID'):
            # Look if we have an ID in the incoming stream and use it.
            self._set_id(reader.trailer.get('/ID', None))

    @staticmethod
    def _is_pdfa_document(reader):
        try:
            root = reader.trailer['/Root'].getObject()
            output_intents = root.get('/OutputIntents')
            if not output_intents or not any(
                intent.getObject().get('/S') == '/GTS_PDFA1' for intent in output_intents.getObject()
            ):
                return False
            metadata = root.get('/Metadata')
            return bool(metadata) and b'pdfaid:part' in metadata.getObject().getData()
        except Exception:  # noqa: BLE001
            return False

    def _set_id(self, pdf_id):
        if not pdf_id:
            return

        # property in pypdf
        if hasattr(type(self), '_ID'):
            self.trailers['/ID'] = pdf_id
        else:
            self._ID = pdf_id

    def convert_to_pdfa(self):
        """
        Transform the opened PDF file into a PDF/A compliant file
        """
        # Set the PDF version to 1.7 (as PDF/A-3 is based on version 1.7) and make it PDF/A compliant.
        # See https://github.com/veraPDF/veraPDF-validation-profiles/wiki/PDFA-Parts-2-and-3-rules#rule-612-1
        self._header = b"%PDF-1.7"

        # " The file header shall begin at byte zero and shall consist of "%PDF-1.n" followed by a single EOL marker,
        # where 'n' is a single digit number between 0 (30h) and 7 (37h) "
        # " The aforementioned EOL marker shall be immediately followed by a % (25h) character followed by at least four
        # bytes, each of whose encoded byte values shall have a decimal value greater than 127 ".
        # PyPDF2 2.X+ already adds these 4 characters by default (so ._pypdf2_2 and ._pypdf don't need it).
        # The injected character `\xc3\xa9` is equivalent to the character `é`.
        # Therefore, on `_pypdf2_1`, the header will look like: `%PDF-1.7\n%éééé`,
        # while on `_pypdf2_2` and `_pypdf`, it will look like: `%PDF-1.7\n%âãÏÓ`.
        if SUBMOD == '._pypdf2_1':
            self._header += b"\n%\xc3\xa9\xc3\xa9\xc3\xa9\xc3\xa9"

        # Add a document ID to the trailer. This is only needed when using encryption with regular PDF, but is required
        # when using PDF/A
        pdf_id = ByteStringObject(md5(self._reader.stream.getvalue()).digest())
        # The first string is based on the content at the time of creating the file, while the second is based on the
        # content of the file when it was last updated. When creating a PDF, both are set to the same value.
        self._set_id(ArrayObject((pdf_id, pdf_id)))

        with file_open('tools/data/files/sRGB2014.icc', mode='rb') as icc_profile:
            icc_profile_file_data = compress(icc_profile.read())

        icc_profile_stream_obj = DecodedStreamObject()
        icc_profile_stream_obj.setData(icc_profile_file_data)
        icc_profile_stream_obj.update({
            NameObject("/Filter"): NameObject("/FlateDecode"),
            NameObject("/N"): NumberObject(3),
            NameObject("/Length"): NameObject(str(len(icc_profile_file_data))),
        })

        icc_profile_obj = self._addObject(icc_profile_stream_obj)

        output_intent_dict_obj = DictionaryObject()
        output_intent_dict_obj.update({
            NameObject("/S"): NameObject("/GTS_PDFA1"),
            NameObject("/OutputConditionIdentifier"): createStringObject("sRGB"),
            NameObject("/DestOutputProfile"): icc_profile_obj,
            NameObject("/Type"): NameObject("/OutputIntent"),
        })

        output_intent_obj = self._addObject(output_intent_dict_obj)
        self._root_object.update({
            NameObject("/OutputIntents"): ArrayObject([output_intent_obj]),
        })

        pages = self._root_object['/Pages']['/Kids']

        # [PDF/A 6.3.2-1] Except for Popup annotations, all annotation dictionaries shall contain the /F key
        # [PDF/A 6.3.2-2] The /F key must have Print flag (bit 4) set and Hidden/Invisible/ToggleNoView/NoView clear
        # Value 4 = Print flag only, satisfying both requirements
        for page in pages:
            page_dict = page.getObject()
            annots_obj = page_dict.get('/Annots')
            if not annots_obj:
                continue
            for annot_ref in annots_obj.getObject():
                annot = annot_ref.getObject()
                subtype = annot.get('/Subtype')
                if not (subtype and str(subtype) == '/Popup'):
                    annot[NameObject('/F')] = NumberObject(4)

        # PDF/A needs the glyphs width array embedded in the pdf to be consistent with the ones from the font file.
        # But it seems like it is not the case when exporting from wkhtmltopdf.
        try:
            import fontTools.ttLib  # noqa: PLC0415
        except ImportError:
            _logger.warning('The fonttools package is not installed. Generated PDF may not be PDF/A compliant.')
        else:
            fonts = {}
            # First browse through all the pages of the pdf file, to get a reference to all the fonts used in the PDF.
            for page in pages:
                for font in page.getObject()['/Resources']['/Font'].values():
                    for descendant in font.getObject().get('/DescendantFonts', []):
                        fonts[descendant.idnum] = descendant.getObject()

            # Then for each font, rewrite the width array with the information taken directly from the font file.
            # The new width are calculated such as width = round(1000 * font_glyph_width / font_units_per_em)
            # See: http://martin.hoppenheit.info/blog/2018/pdfa-validation-and-inconsistent-glyph-width-information/
            for font in fonts.values():
                font_file = font['/FontDescriptor']['/FontFile2']
                stream = io.BytesIO(decompress(font_file._data))
                ttfont = fontTools.ttLib.TTFont(stream)
                font_upm = ttfont['head'].unitsPerEm
                if parse_version(fontTools.__version__) < parse_version('4.37.2'):
                    glyphs = ttfont.getGlyphSet()._hmtx.metrics
                else:
                    glyphs = ttfont.getGlyphSet().hMetrics
                glyph_widths = []
                for key, values in glyphs.items():
                    if key[:5] == 'glyph':
                        glyph_widths.append(NumberObject(round(1000.0 * values[0] / font_upm)))

                font[NameObject('/W')] = ArrayObject([NumberObject(1), ArrayObject(glyph_widths)])
                stream.close()

        # Every annotation dictionary, except those whose subtype is Popup,
        # must contain the /F key (annotation flags), as required by PDF/A (clause 6.3.2).
        # - Print flag must be 1.
        # - Hidden, Invisible, ToggleNoView and NoView flags must be 0.
        # - For text annotations, NoZoom and NoRotate are recommended to be 1.
        PDFA_ANNOT_FLAG_INVISIBLE = 1 << 0
        PDFA_ANNOT_FLAG_HIDDEN = 1 << 1
        PDFA_ANNOT_FLAG_PRINT = 1 << 2
        PDFA_ANNOT_FLAG_NOZOOM = 1 << 3
        PDFA_ANNOT_FLAG_NOROTATE = 1 << 4
        PDFA_ANNOT_FLAG_NOVIEW = 1 << 5
        PDFA_ANNOT_FLAG_TOGGLENOVIEW = 1 << 8

        for page in pages:
            page_obj = page.getObject()
            annots = page_obj.get('/Annots', [])
            if isinstance(annots, IndirectObject):
                annots = annots.getObject()
            for annot_ref in annots:
                annot = annot_ref.getObject()
                if annot.get('/Subtype') == '/Popup':
                    continue

                flags = annot.get('/F', 0)
                flags |= PDFA_ANNOT_FLAG_PRINT
                flags &= ~(
                    PDFA_ANNOT_FLAG_HIDDEN
                    | PDFA_ANNOT_FLAG_INVISIBLE
                    | PDFA_ANNOT_FLAG_TOGGLENOVIEW
                    | PDFA_ANNOT_FLAG_NOVIEW
                )
                if annot.get('/Subtype') == '/Text':
                    flags |= PDFA_ANNOT_FLAG_NOZOOM | PDFA_ANNOT_FLAG_NOROTATE

                annot[NameObject('/F')] = NumberObject(flags)

        if '/Outlines' in self._root_object:
            outlines = self._root_object['/Outlines'].getObject()
            outlines[NameObject('/Count')] = NumberObject(1)

        # [6.7.2.2-1] include a MarkInfo dictionary containing "Marked" with true value
        mark_info = DictionaryObject({NameObject("/Marked"): BooleanObject(True)})
        self._root_object[NameObject("/MarkInfo")] = mark_info

        # [6.7.3.3-1] include minimal document structure in the catalog
        struct_tree_root = DictionaryObject({NameObject("/Type"): NameObject("/StructTreeRoot")})
        self._root_object[NameObject("/StructTreeRoot")] = struct_tree_root

        # Set odoo as producer
        self.addMetadata({
            '/Creator': "Odoo",
            '/Producer': "Odoo",
        })
        self.is_pdfa = True

    def add_file_metadata(self, metadata_content):
        """
        Set the XMP metadata of the pdf, wrapping it with the necessary XMP header/footer.
        These are required for a PDF/A file to be completely compliant. Ommiting them would result in validation errors.
        :param metadata_content: bytes of the metadata to add to the pdf.
        """
        # See https://wwwimages2.adobe.com/content/dam/acom/en/devnet/xmp/pdfs/XMP%20SDK%20Release%20cc-2016-08/XMPSpecificationPart1.pdf
        # Page 10/11
        header = b'<?xpacket begin="" id="W5M0MpCehiHzreSzNTczkc9d"?>'
        footer = b'<?xpacket end="w"?>'
        metadata = b'%s%s%s' % (header, metadata_content, footer)
        file_entry = DecodedStreamObject()
        file_entry.setData(metadata)
        file_entry.update({
            NameObject("/Type"): NameObject("/Metadata"),
            NameObject("/Subtype"): NameObject("/XML"),
            NameObject("/Length"): NameObject(str(len(metadata))),
        })

        # Add the new metadata to the pdf, then redirect the reference to refer to this new object.
        metadata_object = self._addObject(file_entry)
        self._root_object.update({NameObject("/Metadata"): metadata_object})

    def _create_attachment_object(self, attachment):
        ''' Create a PyPdf2.generic object representing an embedded file.

        :param attachment: A dictionary containing:
            * filename: The name of the file to embed (required)
            * content:  The bytes of the file to embed (required)
            * subtype: The mime-type of the file to embed (optional)
        :return:
        '''
        file_entry = DecodedStreamObject()
        file_entry.setData(attachment['content'])
        file_entry.update({
            NameObject("/Type"): NameObject("/EmbeddedFile"),
            NameObject("/Params"):
                DictionaryObject({
                    NameObject('/CheckSum'): createStringObject(md5(attachment['content']).hexdigest()),
                    NameObject('/ModDate'): createStringObject(datetime.now().strftime(DEFAULT_PDF_DATETIME_FORMAT)),
                    NameObject('/Size'): NumberObject(len(attachment['content'])),
                }),
        })
        if attachment.get('subtype'):
            file_entry.update({
                NameObject("/Subtype"): NameObject(attachment['subtype']),
            })
        file_entry_object = self._addObject(file_entry)
        filename_object = createStringObject(attachment['filename'])
        filespec_object = DictionaryObject({
            NameObject("/AFRelationship"): NameObject(attachment.get('afrelationship', '/Data')),
            NameObject("/Type"): NameObject("/Filespec"),
            NameObject("/F"): filename_object,
            NameObject("/EF"):
                DictionaryObject({
                    NameObject("/F"): file_entry_object,
                    NameObject('/UF'): file_entry_object,
                }),
            NameObject("/UF"): filename_object,
        })
        if attachment.get('description'):
            filespec_object.update({NameObject("/Desc"): createStringObject(attachment['description'])})
        return self._addObject(filespec_object)
