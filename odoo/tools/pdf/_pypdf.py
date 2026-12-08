from typing import Dict, Any

import pypdf
from pypdf import errors, filters, generic, PdfReader as _Reader, PdfWriter as _Writer
from pypdf.generic import create_string_object
from pypdf import __version__  # noqa: F401

__all__ = [
    "PdfReader",
    "PdfWriter",
    "create_string_object",
    "errors",
    "filters",
    "generic",
]


pypdf.PageObject.mergePage = lambda self, page2: self.merge_page(page2)
pypdf.PageObject.compressContentStreams = lambda self: self.compress_content_streams()
pypdf.PageObject.rotateClockwise = lambda self, angle: self.rotate(angle)
pypdf.PageObject.mediaBox = property(lambda self: self.mediabox)
# use lambdas (rather than copying) to allow overrides of the base method
generic.PdfObject.getObject = lambda self: self.get_object()
generic.StreamObject.getData = lambda self: self.get_data()
generic.StreamObject.setData = lambda self, data: self.set_data(data)
generic.RectangleObject.getWidth = lambda self: self.width
generic.RectangleObject.getHeight = lambda self: self.height


class PdfReader(_Reader):
    def cache_indirect_object(self, generation, idnum, obj):
        if isinstance(obj, generic.IndirectObject):
            if self.strict:
                raise errors.PdfReadError(f"Object {idnum} {generation} is an indirect reference.")
            self.resolved_objects[generation, idnum] = obj
            return obj
        return super().cache_indirect_object(generation, idnum, obj)

    def get_object(self, indirect_reference):
        obj = super().get_object(indirect_reference)
        seen = set()
        while isinstance(obj, generic.IndirectObject) and obj.pdf is self:
            if (obj.idnum, obj.generation) in seen or len(seen) >= 10:
                return generic.NullObject()  # reference loop
            seen.add((obj.idnum, obj.generation))
            obj = super().get_object(obj)
        return obj

    @property
    def isEncrypted(self):
        return self.is_encrypted

    def getPage(self, pageNumber):
        return self.pages[pageNumber]

    def getNumPages(self):
        return len(self.pages)

    @property
    def numPages(self):
        return len(self.pages)

    def getDocumentInfo(self):
        return self.metadata

    def getFormTextFields(self):
        return self.get_form_text_fields()


class PdfWriter(_Writer):
    def add_metadata(self, infos: Dict[str, Any]) -> None:
        if hasattr(self, '_info') and self._info is None:
            self._info = generic.DictionaryObject()
        super().add_metadata(infos)

    def _resolve_links(self):
        if hasattr(self, '_unresolved_links'):
            self._unresolved_links = [
                (new_link, old_link)
                for new_link, old_link in self._unresolved_links
                if isinstance(old_link.find_referenced_page(), generic.IndirectObject)
            ]
        super()._resolve_links()

    def getPage(self, pageNumber):
        return self.pages[pageNumber]

    def getNumPages(self):
        return len(self.pages)

    def addPage(self, page):
        return self.add_page(page)

    def appendPagesFromReader(self, reader):
        return self.append_pages_from_reader(reader)

    def addBlankPage(self, width=None, height=None):
        return self.add_blank_page(width=width, height=height)

    def addAttachment(self, fname, data):
        return self.add_attachment(fname, data)

    def addMetadata(self, infos):
        return self.add_metadata(infos)

    def cloneReaderDocumentRoot(self, reader):
        return self.clone_reader_document_root(reader)

    def getFields(self, *args, **kwargs):
        return self.get_fields(*args, **kwargs)

    def _addObject(self, obj):
        # PyPDF2 remaps the references of another PDF's object on write, pypdf needs it cloned
        try:
            ref = obj.indirect_reference
        except AttributeError:
            ref = None
        if ref is not None and ref.pdf is not self:
            return obj.clone(self).indirect_reference
        return self._add_object(obj)
