import datetime
import math
import uuid

from odoo.tools.pdf import (
    PdfFileReader,
    IndirectObject,
    ArrayObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    RectangleObject,
    TextStringObject,
    DecodedStreamObject as StreamObject,
)

from .constants import PageAttributes as PG
from .incremental_writer import IncrementalWriter


def get_page_media_box(page) -> RectangleObject:
    """ Returns the page's ``/MediaBox``, falling back to US Letter when absent.

    ISO 32000-1:2008 (Section 7.7.3.3) requires a ``/MediaBox`` on every page (own or
    inherited), but some PDFs omit it entirely. Assume US Letter instead of crashing.

    :param page: The page object to read the media box from.
    """
    try:
        return page.mediabox
    except (TypeError, AssertionError):
        return RectangleObject((0, 0, 612, 792))


def outer_bounds(rect) -> tuple[int, int, int, int]:
    """ Returns the smallest integer bounding box ``(xmin, ymin, xmax, ymax)`` that completely encloses ``rect``.

    Coordinates are automatically sorted to handle any corner order. The minimum edges
    are rounded down (floor) and maximum edges are rounded up (ceil) to ensure no
    fractional parts of the original rectangle are cropped out.

    :param rect: A sequence of 4 coordinates ``(x_0, y_0, x_1, y_1)`` representing any two opposite corners.
    :return: A normalized tuple of 4 outward-rounded integer coordinates.
    """
    x0, x1 = sorted((float(rect[0]), float(rect[2])))
    y0, y1 = sorted((float(rect[1]), float(rect[3])))
    return (math.floor(x0), math.floor(y0), math.ceil(x1), math.ceil(y1))


def clip_to_bounds(rect, bounds: tuple[int, int, int, int]) -> tuple[int, int, int, int] | None:
    """ Returns the mathematical intersection of ``rect`` and ``bounds``.

    Effectively crops ``rect`` so it does not extend outside of ``bounds``.
    If the two areas do not overlap, returns None.

    :param rect: The rectangle to restrict (any 4 coordinates).
    :param bounds: The strict boundary rectangle ``(xmin, ymin, xmax, ymax)`` to stay within.
    :return: A new tuple of clipped integer coordinates, or None.
    """
    x0, y0, x1, y1 = outer_bounds(rect)
    clipped = (max(x0, bounds[0]), max(y0, bounds[1]), min(x1, bounds[2]), min(y1, bounds[3]))

    return clipped if clipped[0] < clipped[2] and clipped[1] < clipped[3] else None


class IncrementalPdfMerge:
    """ A utility class that appends new content to an existing PDF via an Incremental Update (ISO 32000-1:2008, Section 7.5.6),
    without altering the original PDF bytes.

    (Ref: ISO 32000-1:2008 / https://opensource.adobe.com/dc-acrobat-sdk-docs/pdfstandards/PDF32000_2008.pdf)

    :param pdf_raw: The binary content of the original PDF file.
    """

    def __init__(self, pdf_raw: bytes) -> None:
        """ Loads the PDF and seeks to EOF to prepare for appending modifications. """
        self.writer = IncrementalWriter(pdf_raw)

    def get_output_stream_value(self) -> bytes:
        """ Returns the full binary content of the stream. """
        return self.writer.get_output_stream_value()

    def merge_pdf_regions_as_annotations(
            self,
            overlay_pdf: PdfFileReader,
            overlay_regions: dict[int, list[tuple[float, float, float, float]]],
            annotations_title: str = "overlay"
    ) -> None:
        """ Merges the content of an overlay PDF onto the current PDF output stream as stamp annotations
        (ISO 32000-1:2008, Section 7.5.6).

        :param overlay_pdf: The content to be overlaid.
        :param overlay_regions: Page index mapped to the rectangles of the overlay to expose, in page
            coordinates. Pages without a rectangle keep their annotations untouched.
        :param annotations_title: Name assigned to the created annotations.
        """
        self._annotate_pdf_regions(overlay_pdf, annotations_title, overlay_regions)

        self.writer.write_incremental_update()

    def _annotate_pdf_regions(
            self,
            overlay_pdf: PdfFileReader,
            annotations_title: str,
            overlay_regions: dict[int, list[tuple[float, float, float, float]]],
    ) -> None:
        """ Embeds overlay_pdf content as locked Stamp Annotations (ISO 32000-1:2008, Section 12.5)
        on each page, without touching the base page's ``/Contents`` stream.

        The page's drawing is embedded once and every region gets its own annotation exposing it,
        so a region is never covered by an annotation belonging to another one.

        :param overlay_pdf: The visual content to be stamped.
        :param annotations_title: The title (``/T``) assigned to the stamp annotations.
        :param overlay_regions: Page index mapped to the rectangles of the overlay to expose, in page coordinates.
        """
        for page_index, page in enumerate(self.writer.pdf_reader.pages):
            media_box = outer_bounds(get_page_media_box(page))
            regions = [clipped for region in overlay_regions.get(page_index, [])
                       if (clipped := clip_to_bounds(region, media_box))]
            if not regions:
                continue

            overlay_page = overlay_pdf.pages[page_index]

            content_stream = overlay_page.get_contents()
            if content_stream is None:
                continue

            overlay_resources = overlay_page.get(PG.RESOURCES, DictionaryObject())

            # Create the Appearance Stream XObject (Section 8.10): Extracts the raw content stream and
            # resources from the overlay page and wraps them in a Form XObject. It holds the drawing of
            # the whole page and is shared by every region below.
            page_overlay_ref = self.writer.add_object(
                self._build_form_xobject(content_stream.get_data(), media_box, overlay_resources))

            annot_refs = []
            for region_index, region in enumerate(regions):
                # Each region is exposed through its own Form XObject whose ``/BBox`` equals the
                # annotation ``/Rect``. Without a ``/Matrix``, the appearance then maps one to one
                # (Section 12.5.5): the shared drawing paints at its original page coordinates and
                # is clipped to the region.
                region_overlay = self._build_form_xobject(b"q /X0 Do Q", region, DictionaryObject({
                    NameObject("/XObject"): DictionaryObject({NameObject("/X0"): page_overlay_ref}),
                }))

                # Create the Stamp Annotation (Section 12.5.6.12): Create a ``/Stamp`` annotation
                # dictionary locked via ``/F 708`` (Print, ReadOnly, Locked, LockedContents). Without
                # LockedContents, users can delete the stamp.
                annot_dict = DictionaryObject()
                annot_dict.update({
                    NameObject("/Type"): NameObject("/Annot"),
                    NameObject("/Subtype"): NameObject("/Stamp"),
                    NameObject("/T"): TextStringObject(f"{annotations_title}_page_{page_index}_{region_index}"),
                    NameObject("/Rect"): ArrayObject([NumberObject(coordinate) for coordinate in region]),
                    NameObject("/F"): NumberObject(708),
                    # Appearance Stream (Section 12.5.5): Assigns the Form XObject to the
                    # normal appearance state (``/AP << /N ... >>``) of the annotation.
                    NameObject("/AP"): DictionaryObject({
                        NameObject("/N"): self.writer.add_object(region_overlay)
                    }),
                    NameObject("/P"): page.indirect_reference,
                    NameObject("/NM"): TextStringObject(str(uuid.uuid4())),
                    NameObject("/M"): TextStringObject(datetime.datetime.now(datetime.timezone.utc).strftime("D:%Y%m%d%H%M%SZ"))
                })
                annot_refs.append(self.writer.add_object(annot_dict))

            # Attach the Annotations to the Original Page
            # some PDFs list the same page twice, so use the copy that already has its stamps
            page = self.writer.incremented_objects.get((page.indirect_reference.idnum, page.indirect_reference.generation), page)
            try:
                raw_annots = page.raw_get(PG.ANNOTS)
            except KeyError:
                raw_annots = None
            if isinstance(raw_annots, IndirectObject):
                annots_array = raw_annots.get_object()
                annots_array.extend(annot_refs)
                self.writer.update_object(raw_annots, annots_array)
            else:
                if raw_annots is None:
                    raw_annots = ArrayObject()

                raw_annots.extend(annot_refs)
                page[NameObject(PG.ANNOTS)] = raw_annots
                self.writer.update_object(page.indirect_reference, page)

    @staticmethod
    def _build_form_xobject(data: bytes, bbox: tuple[int, int, int, int], resources: DictionaryObject) -> StreamObject:
        """ Wraps drawing operators in a Form XObject (ISO 32000-1:2008, Section 8.10) clipped to ``bbox``.

        :param data: The raw drawing operators.
        :param bbox: The ``/BBox`` the operators are clipped to, in the form coordinate space.
        :param resources: The ``/Resources`` the operators refer to.
        """
        form_xobject = StreamObject()
        form_xobject._data = data
        form_xobject.update({
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Form"),
            NameObject("/FormType"): NumberObject(1),
            NameObject("/BBox"): ArrayObject([NumberObject(coordinate) for coordinate in bbox]),
            NameObject("/Resources"): resources,
        })

        return form_xobject
