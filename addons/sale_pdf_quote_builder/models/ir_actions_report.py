# Part of Odoo. See LICENSE file for full copyright and licensing details.

import io
import json
import logging

from odoo import api, models
from odoo.exceptions import UserError
from odoo.tools import format_amount, format_date, format_datetime, pdf
from odoo.tools.image import image_process
from odoo.tools.pdf import (
    DictionaryObject,
    NameObject,
    NumberObject,
    PdfFileReader,
    PdfFileWriter,
    create_string_object,
)

_logger = logging.getLogger(__name__)

IMAGE_DPI = 200


class IrActionsReport(models.Model):
    _inherit = "ir.actions.report"

    def _render_qweb_pdf_prepare_streams(self, report_ref, data, res_ids=None):
        """Override to add and fill headers, footers and product documents to the sale quotation."""
        result = super()._render_qweb_pdf_prepare_streams(report_ref, data, res_ids=res_ids)
        if self._get_report(report_ref).report_name != "sale.report_saleorder":
            return result

        ICP = self.env["ir.config_parameter"].sudo()
        always_include = ICP.get_bool("sale.always_include_selected_documents")
        orders = self.env["sale.order"].browse(res_ids)

        for order in orders:
            if (order.state != "sale" or always_include) and (
                initial_stream := result.get(order.id, {}).get("stream")
            ):
                quotation_documents = order.quotation_document_ids
                headers = quotation_documents.filtered(lambda doc: doc.document_type == "header")
                footers = quotation_documents - headers
                product_documents_before_quote = []
                product_documents_after_quote = []

                for line in order.order_line:
                    documents_before_quote, documents_after_quote = (
                        self._get_product_documents_before_and_after_quote(
                            line.product_document_ids
                        )
                    )
                    if documents_before_quote:
                        product_documents_before_quote.append((line, documents_before_quote))
                    if documents_after_quote:
                        product_documents_after_quote.append((line, documents_after_quote))

                if (
                    not headers
                    and not product_documents_before_quote
                    and not product_documents_after_quote
                    and not footers
                ):
                    continue

                form_fields_values_mapping = {}
                writer = PdfFileWriter()

                self_with_order_context = self.with_context(
                    use_babel=True, lang=order._get_lang() or self.env.user.lang
                )

                self_with_order_context._add_documents_to_writer(
                    writer, [(None, headers)], form_fields_values_mapping, order
                )
                self_with_order_context._add_documents_to_writer(
                    writer, product_documents_before_quote, form_fields_values_mapping, order
                )
                self._add_pages_to_writer(writer, initial_stream.getvalue())
                self_with_order_context._add_documents_to_writer(
                    writer, product_documents_after_quote, form_fields_values_mapping, order
                )
                self_with_order_context._add_documents_to_writer(
                    writer, [(None, footers)], form_fields_values_mapping, order
                )
                pdf.fill_form_fields_pdf(writer, form_fields=form_fields_values_mapping)
                with io.BytesIO() as _buffer:
                    writer.write(_buffer)
                    stream = io.BytesIO(_buffer.getvalue())
                result[order.id].update({"stream": stream})

        return result

    @api.model
    def _get_product_documents_before_and_after_quote(self, documents):
        documents_before_quote = documents.filtered(
            lambda doc: doc.attached_on_sale in {"hidden", "shown_on_product_page"}
        )
        return documents_before_quote, documents - documents_before_quote

    @api.model
    def _add_documents_to_writer(
        self, writer, line_documents_pairs, form_fields_values_mapping, order
    ):
        """Add multiple documents to the writer, updating the form fields mapping.

        :param PdfFileWriter writer: the writer to which pages needs to be added
        :param list line_documents_pairs: list of (order_line_or_None, documents) tuples. When
                                          order_line is None, the documents are quotation documents
                                          (headers/footers); otherwise they are product documents
                                          linked to the given sale order line.
        :param dict form_fields_values_mapping: the existing prefixed form field names - values
                                                mapping to update
        :param recordset order: the sale order
        :return: None
        """
        for line, documents in line_documents_pairs:
            for doc in documents:
                if line:
                    prefix = f"sol_id_{line.id}_product_document_id_{doc.id}__"
                else:
                    prefix = f"quotation_document_id_{doc.id}__"
                self._update_mapping_and_add_pages_to_writer(
                    writer, doc, form_fields_values_mapping, prefix, order, line
                )

    @api.model
    def _update_mapping_and_add_pages_to_writer(
        self, writer, document, form_fields_values_mapping, prefix, order, order_line=None
    ):
        """Update the mapping with the field-value of the document, and add the doc to the writer.

        Note: document.ensure_one(), order.ensure_one(), order_line and order_line.ensure_one()

        :param PdfFileWriter writer: the writer to which pages needs to be added
        :param recordset document: the document that needs to be added to the writer and get its
                                   form fields mapped. Either a quotation.document or a
                                   product.document.
        :param dict form_fields_values_mapping: the existing prefixed form field names - values that
                                                will be updated to add those of the current document
        :param str prefix: the prefix needed to update existing form field name, to be able to add
                           the correct values in fields with the same name but on different
                           documents, either customizable fields or dynamic fields of different sale
                           order lines.
        :param recordset order: the sale order from where to take the values
        :param recordset order_line: the sale order line from where to take the values (optional)
        :return: None
        """
        document.ensure_one()
        order.ensure_one()
        order_line and order_line.ensure_one()

        images = {}
        for form_field in document.form_field_ids:
            if form_field.path:  # Dynamic field
                image = self._get_image_from_path(form_field, order, order_line)
                if image is None:
                    field_value = self._get_value_from_path(form_field, order, order_line)
                else:  # Image field: drawn on the page, the text field is only emptied
                    field_value = self._get_value_from_path(form_field, order, order_line)
                    if image:
                        images[prefix + form_field.name] = image
            else:  # Customizable field
                field_value = self._get_custom_value_from_order(
                    document, form_field.name, order, order_line
                )
            form_fields_values_mapping[prefix + form_field.name] = field_value

        first_page_index = len(writer.pages)
        # Avoid useless update of the pdf when no form field and just add the pdf
        prefix = prefix if document.form_field_ids else None
        self._add_pages_to_writer(writer, document.raw, prefix)
        if images:
            pages = [writer.pages[i] for i in range(first_page_index, len(writer.pages))]
            self._draw_images_on_pages(pages, images)

    @api.model
    def _get_value_from_path(self, form_field, order, order_line=None):
        """Get the string value by following the path indicated in the record form_field.

        :param recordset form_field: sale.pdf.form.field that has a valid path.
        :param recordset order: sale.order from where the values and timezone need to be taken
        :param recordset order_line: sale.order.line from where the values need to be taken
                                     (optional, only for product.document)
        :return: value that need to be shown in the final pdf. Multiple values are joined by ', '
        :rtype: str
        """
        tz = order.partner_id.tz or order.env.user.tz or "UTC"
        base_record = order_line or order
        path = form_field.path

        # If path = 'order_id.order_line.product_id.name'
        path = path.split(".")  # ['order_id', 'order_line', 'product_id', 'name']
        # Sudo to be able to follow the path set by the admin
        records = base_record.sudo().mapped(".".join(path[:-1]))  # product.product(id1, id2, ...)
        field_name = path[-1]  # 'name'

        def _get_formatted_value(self):
            # self must be named so to be considered in the translation logic
            field_ = records._fields[field_name]
            field_type_ = field_.type
            for record_ in records:
                value_ = record_[field_name]
                if field_type_ == "boolean":
                    formatted_value_ = self.env._("Yes") if value_ else self.env._("No")
                elif field_type_ == "monetary":
                    currency_id_ = record_[field_.get_currency_field(record_)]
                    formatted_value_ = format_amount(
                        self.env, value_, currency_id_ or order.currency_id
                    )
                elif not value_ and field_type_ not in {"integer", "float"}:
                    formatted_value_ = ""
                elif field_type_ == "date":
                    formatted_value_ = format_date(self.env, value_)
                elif field_type_ == "datetime":
                    formatted_value_ = format_datetime(self.env, value_, tz=tz, dt_format=False)
                elif field_type_ == "selection" and value_:
                    formatted_value_ = dict(field_._description_selection(self.env))[value_]
                elif field_type_ in {"one2many", "many2one", "many2many"}:
                    formatted_value_ = ", ".join([v.display_name for v in value_])
                else:
                    formatted_value_ = str(value_)

                yield formatted_value_

        return ", ".join(_get_formatted_value(self))

    @api.model
    def _get_image_from_path(self, form_field, order, order_line=None):
        """Get the image by following the path indicated in the record form_field.

        :param recordset form_field: sale.pdf.form.field that has a valid path.
        :param recordset order: sale.order from where the value needs to be taken
        :param recordset order_line: sale.order.line from where the value needs to be taken
                                     (optional, only for product.document)
        :return: None if the path does not end on a binary field. Otherwise the content of the
                 first record reached, or empty bytes when it has no value or is not an image.
        :rtype: bytes | None
        """
        *relations, field_name = form_field.path.split(".")
        # Sudo to be able to follow the path set by the admin
        records = (order_line or order).sudo().mapped(".".join(relations))
        if records._fields[field_name].type != "binary":
            return None
        value = records[:1][field_name] if records else None
        if not value or not value.mimetype.startswith("image/"):
            return b""
        return bytes(value)

    @api.model
    def _draw_images_on_pages(self, pages, images):
        """Draw the images in the rectangle of the form fields of the same name, and hide them.

        Widget appearances are rendered above the page content: the form fields are hidden so
        that they do not cover the images.

        :param list pages: the pages of the writer holding the form fields
        :param dict images: the prefixed form field names - image content mapping
        :return: None
        """
        from reportlab.lib.utils import ImageReader
        from reportlab.pdfgen import canvas

        for page in pages:
            if not page.get("/Annots"):
                continue
            widgets = [
                widget
                for widget in (annot.get_object() for annot in page["/Annots"])
                if widget.get("/T") in images
            ]
            if not widgets:
                continue
            overlay_buffer = io.BytesIO()
            overlay = canvas.Canvas(
                overlay_buffer, pagesize=(float(page.mediabox.width), float(page.mediabox.height))
            )
            has_image = False
            for widget in widgets:
                x1, y1, x2, y2 = (float(coordinate) for coordinate in widget["/Rect"])
                width, height = abs(x2 - x1), abs(y2 - y1)
                if not width or not height:
                    continue
                try:
                    # Downsize to the printed size: reportlab then embeds a JPEG as is.
                    image = image_process(
                        images[widget["/T"]],
                        size=(0, 0),
                        verify_resolution=True,
                    )
                    overlay.drawImage(
                        ImageReader(io.BytesIO(image)),
                        min(x1, x2),
                        min(y1, y2),
                        width,
                        height,
                        preserveAspectRatio=True,
                        anchor="c",
                        mask="auto",
                    )
                except (UserError, OSError, ValueError):
                    _logger.warning("Could not draw the image of the form field %s.", widget["/T"])
                    continue
                widget[NameObject("/F")] = NumberObject(widget.get("/F", 0) | 2)  # Hidden flag
                has_image = True
            if has_image:
                overlay.save()
                page.merge_page(PdfFileReader(overlay_buffer, strict=False).pages[0])

    @api.model
    def _get_custom_value_from_order(self, document, form_field_name, order, order_line):
        """Get the custom value of a form field directly from the order.

        :param recordset document: the document that needs to be added to the writer and get its
                                   form fields mapped. Either a quotation.document or a
                                   product.document.
        :param str form_field_name: the name of the form field as present in the PDF.
        :param recordset order: the sale order from where to take the existing mapping.
        :param recordset order_line: the sale order line linked to the document (optional)
        :return: value that need to be shown in the final pdf.
        :rtype: str
        """
        existing_mapping = json.loads(order.customizable_pdf_form_fields or "{}")
        if order_line:
            base_values = existing_mapping.get("line", {}).get(str(order_line.id), {})
        elif document.document_type == "header":
            base_values = existing_mapping.get("header", {})
        else:
            base_values = existing_mapping.get("footer", {})
        custom_form_fields = base_values.get(str(document.id), {}).get("custom_form_fields", {})
        return custom_form_fields.get(form_field_name, "")

    @api.model
    def _add_pages_to_writer(self, writer, document, prefix=None):
        """Add a PDF doc to the writer and fill the form text fields present in the pages if needed.

        :param PdfFileWriter writer: the writer to which pages needs to be added
        :param bytes document: the document to add in the final pdf
        :param str prefix: the prefix needed to update existing form field name, if any, to be able
                           to add the correct values in fields with the same name but on different
                           documents, either customizable fields or dynamic fields of different sale
                           order lines. (optional)
        :return: None
        """
        reader = PdfFileReader(io.BytesIO(document), strict=False)
        INHERITABLE_TEXT_FIELD_KEYS = {"/FT", "/DA", "/Q"}

        field_names = set()
        if prefix:
            field_names = reader.get_form_text_fields()

        for page in reader.pages:
            if prefix and page.get("/Annots"):
                # Modifying the annots that hold every information about the form fields
                for j in range(len(page["/Annots"])):
                    field = page["/Annots"][j].get_object()
                    parent_field = field.get("/Parent", DictionaryObject()).get_object()
                    # Check parent object for '/T' if missing.
                    field_name = field.get("/T") or parent_field.get("/T")
                    if field_name in field_names:
                        # Prefix all form fields in the document with the document identifier.
                        # This is necessary to know which value needs to be taken when filling the
                        # forms.
                        new_name = prefix + field_name

                        # Modifying the form flags to force some characteristics
                        # 1. make all text fields read-only
                        # 2. make all text fields support multiline
                        form_flags = parent_field.get("/Ff", 0)
                        readonly_flag = 1  # 1st bit sets readonly
                        multiline_flag = 1 << 12  # 13th bit sets multiline text
                        new_flags = form_flags | readonly_flag | multiline_flag

                        field.update({
                            NameObject("/T"): create_string_object(new_name),
                            NameObject("/Ff"): NumberObject(new_flags),
                            # pypdf's writer keeps a deep clone of the page and excludes `/Parent`
                            # keys which drops inherited information -> flatten inheritance first.
                            **{
                                NameObject(key): parent_field[key]
                                for key in INHERITABLE_TEXT_FIELD_KEYS
                                & parent_field.keys() - field.keys()
                            },
                        })
                        field.pop("/Parent", None)
            writer.add_page(page)
