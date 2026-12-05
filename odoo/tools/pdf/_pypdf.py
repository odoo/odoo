import typing

from pypdf import errors, filters, generic, PageObject, PdfReader as _Reader, PdfWriter as _Writer
from pypdf.annotations import Link
from pypdf.generic import create_string_object, Fit
from pypdf import __version__  # noqa: F401

from odoo.tools.func import deprecated

__all__ = [
    "PageObject",
    "PdfReader",
    "PdfWriter",
    "create_string_object",
    "errors",
    "filters",
    "generic",
]


deprecate = deprecated("PyPDF2 1.x compatibility shims are deprecated, switch to modern API")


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
    @deprecate
    def isEncrypted(self):
        return self.is_encrypted

    @deprecate
    def getPage(self, pageNumber):
        return self.pages[pageNumber]

    @deprecate
    def getNumPages(self):
        return len(self.pages)

    @property
    @deprecate
    def numPages(self):
        return len(self.pages)

    @deprecate
    def getDocumentInfo(self):
        return self.metadata

    @property
    def outlines(self):
        return self.outline

    @deprecate
    def getFormTextFields(self):
        return self.get_form_text_fields()


class PdfWriter(_Writer):
    # NOTE: can drop this when pypdf2 shims are removed: issue was fixed in
    # pypdf 5.2 and debian and ubuntu jumped directly to 5.4
    def add_metadata(self, infos: dict[str, typing.Any]) -> None:
        if hasattr(self, '_info') and self._info is None:
            self._info = generic.DictionaryObject()
        super().add_metadata(infos)

<<<<<<< 5121613b20bcc64f222b673d9bfaeda48c7528a3
    @deprecate
||||||| f798f0a682ee39c231010e5fd7e6d2b230b4eb85
=======
    def _resolve_links(self):
        if hasattr(self, '_unresolved_links'):
            self._unresolved_links = [
                (new_link, old_link)
                for new_link, old_link in self._unresolved_links
                if isinstance(old_link.find_referenced_page(), generic.IndirectObject)
            ]
        super()._resolve_links()

>>>>>>> 94f4082c314ccab1f41d57613c46f0cc9f65eb16
    def getPage(self, pageNumber):
        return self.pages[pageNumber]

    @deprecate
    def getNumPages(self):
        return len(self.pages)

    @deprecate
    def addPage(self, page):
        return self.add_page(page)

    @deprecate
    def appendPagesFromReader(self, reader):
        return self.append_pages_from_reader(reader)

    @deprecate
    def addBlankPage(self, width=None, height=None):
        return self.add_blank_page(width=width, height=height)

    @deprecate
    def addAttachment(self, fname, data):
        return self.add_attachment(fname, data)

    @deprecate
    def addMetadata(self, infos):
        return self.add_metadata(infos)

    @deprecate
    def cloneReaderDocumentRoot(self, reader):
        return self.clone_reader_document_root(reader)

    @deprecate
    def getFields(self, *args, **kwargs):
        return self.get_fields(*args, **kwargs)

    @deprecate
    def _addObject(self, *args, **kwargs):
        return self._add_object(*args, **kwargs)

    def addLink(self, pagenum, pagedest, rect, border=None, fit='/Fit', *args):
        return self.add_annotation(
            page_number=pagenum,
            annotation=Link(
                rect=rect,
                border=border,
                target_page_index=pagedest,
                fit=Fit(fit, args),
            ),
        )

    def add_bookmark(
        self, title, pagenum, parent=None, color=None, bold=False, italic=False, fit='/Fit', *args,
    ):
        return self.add_outline_item(
            title,
            pagenum,
            parent=parent,
            color=color,
            bold=bold,
            italic=italic,
            fit=Fit(fit, args),
        )
