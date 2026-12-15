# Part of Odoo. See LICENSE file for full copyright and licensing details.

import io
import json
from functools import partial
from unittest.mock import patch

from PIL import Image
from reportlab.pdfgen import canvas
from werkzeug.datastructures import FileStorage

from odoo.fields import Command
from odoo.http import Response
from odoo.tests import Form, HttpCase, tagged
from odoo.tools.binary import BinaryBytes
from odoo.tools.misc import file_open
from odoo.tools.pdf import PdfFileReader

from .files import forms_pdf, plain_pdf
from odoo.addons.sale_management.tests.common import SaleManagementCommon
from odoo.addons.sale_pdf_quote_builder.controllers.quotation_document import (
    QuotationDocumentController,
)


@tagged("-at_install", "post_install")
class TestPDFQuoteBuilder(SaleManagementCommon, HttpCase):
    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.QuotationDocumentController = QuotationDocumentController()

        cls.sale_order.validity_date = "2020-11-04"
        cls.sale_order.partner_id.tz = "Europe/Brussels"
        cls.sale_order.prepayment_percent = 1.0
        cls.env["product.document"].search([]).action_archive()
        cls.env["quotation.document"].search([]).action_archive()

        with file_open(forms_pdf, "rb") as file:
            forms_pdf_data = file.read()

        with file_open(plain_pdf, "rb") as file:
            plain_pdf_data = file.read()

        att_header, att_footer, att_prod_doc = cls.env["ir.attachment"].create([
            {"name": "Header", "raw": plain_pdf_data},
            {"name": "Footer", "raw": forms_pdf_data},
            {"name": "Product Document", "raw": forms_pdf_data},
        ])
        cls.header, cls.footer = cls.env["quotation.document"].create([
            {"name": "Header", "ir_attachment_id": att_header.id, "document_type": "header"},
            {"name": "Footer", "ir_attachment_id": att_footer.id, "document_type": "footer"},
        ])
        cls.product_document = cls.env["product.document"].create({
            "name": "Product Document",
            "ir_attachment_id": att_prod_doc.id,
            "attached_on_sale": "sale_order",
            "res_model": "product.product",
            "res_id": cls.product.id,
        })
        cls.internal_user = cls._create_new_internal_user(
            login="internal.user@test.odoo.com", groups="sales_team.group_sale_salesman"
        )
        cls.alt_company = cls.env["res.company"].create({"name": "Backup Company"})

    def _create_so_form(self, **values):
        SaleOrder = self.env["sale.order"].with_context(default_partner_id=self.partner.id)
        so_form = Form(SaleOrder)
        for field_name, value in values.items():
            so_form[field_name] = value
        so_form.save()
        return so_form

    def test_compute_customizable_pdf_form_fields_when_no_file(self):
        self.env["quotation.document"].search([]).action_archive()
        self.env["product.document"].search([]).action_archive()
        self.assertEqual(self.sale_order.customizable_pdf_form_fields, False)

    def test_dynamic_fields_mapping_for_quotation_document(self):
        FormField = self.env["sale.pdf.form.field"]
        new_form_field = partial(dict, document_type="quotation_document")
        new_form_fields = FormField.create([
            new_form_field(name="boolean_test", path="locked"),
            new_form_field(name="char_test", path="name"),
            new_form_field(name="date_test", path="validity_date"),
            new_form_field(name="datetime_test", path="commitment_date"),
            new_form_field(name="float_test", path="prepayment_percent"),
            new_form_field(name="integer_test", path="company_id.color"),
            new_form_field(name="selection_test", path="state"),
            new_form_field(name="monetary_test", path="amount_total"),
            new_form_field(name="one2many_test", path="order_line"),
            new_form_field(name="many2one_test", path="company_id"),
            new_form_field(name="many2many_test", path="company_id.parent_ids"),
        ])
        sol_1, sol_2 = self.sale_order.order_line
        form_field_expected_value_map = {
            new_form_fields[0]: "No",  # boolean
            new_form_fields[1]: self.sale_order.name,  # char
            new_form_fields[2]: "11/04/2020",  # date
            new_form_fields[3]: "",  # datetime missing
            new_form_fields[4]: "1.0",  # float
            new_form_fields[5]: str(self.env.company.color),  # integer
            new_form_fields[6]: dict(self.sale_order._fields["state"].selection)[
                "draft"
            ],  # selection
            new_form_fields[7]: "$\xa0725.00",  # monetary
            new_form_fields[8]: f"{sol_1.display_name}, {sol_2.display_name}",  # one2many
            new_form_fields[9]: f"{self.sale_order.company_id.display_name}",  # many2one
            new_form_fields[10]: f"{self.sale_order.company_id.display_name}",  # many2many
        }
        for form_field, expected_value in form_field_expected_value_map.items():
            result = self.env["ir.actions.report"]._get_value_from_path(form_field, self.sale_order)
            self.assertEqual(result, expected_value)

    def test_dynamic_fields_mapping_for_product_document(self):
        self.sale_order.commitment_date = "2121-12-21 12:21:12"
        sol_1, sol_2 = self.sale_order.order_line
        sol_1.update({
            "sequence": 0,
            "discount": 4.99,
            "tax_ids": [
                Command.create({"name": "test tax1"}),
                Command.create({"name": "test tax2"}),
            ],
        })
        new_form_field = partial(dict, document_type="product_document")
        new_form_fields = self.env["sale.pdf.form.field"].create([
            new_form_field(name="boolean_test", path="order_id.locked"),
            new_form_field(name="char_test", path="order_id.name"),
            new_form_field(name="date_test", path="order_id.validity_date"),
            new_form_field(name="datetime_test", path="order_id.commitment_date"),
            new_form_field(name="float_test", path="discount"),
            new_form_field(name="integer_test", path="sequence"),
            new_form_field(name="selection_test", path="order_id.state"),
            new_form_field(name="monetary_test", path="order_id.amount_total"),
            new_form_field(name="one2many_test", path="order_id.order_line"),
            new_form_field(name="many2one_test", path="order_id.company_id"),
            new_form_field(name="many2many_test", path="tax_ids"),
        ])
        expected = {
            "boolean_test": "No",
            "char_test": self.sale_order.name,
            "date_test": "11/04/2020",
            "datetime_test": "12/21/2121 01:21:12 PM",
            "float_test": "4.99",
            "integer_test": "0",
            "selection_test": dict(self.sale_order._fields["state"].selection)["draft"],
            "monetary_test": self.sale_order.currency_id.format(720.01),
            "one2many_test": f"{sol_1.display_name}, {sol_2.display_name}",
            "many2one_test": self.sale_order.company_id.display_name,
            "many2many_test": "test tax1, test tax2",
        }
        for form_field in new_form_fields:
            result = self.env["ir.actions.report"]._get_value_from_path(
                form_field, self.sale_order, sol_1
            )
            self.assertEqual(" ".join(result.split()), " ".join(expected[form_field.name].split()))

    def _create_image(self, color, size=(4, 4), image_format="PNG"):
        image_buffer = io.BytesIO()
        Image.new("RGB", size, color=color).save(image_buffer, format=image_format)
        return BinaryBytes(image_buffer.getvalue())

    def _create_pdf_with_text_fields(self, field_names, default_value=""):
        pdf_buffer = io.BytesIO()
        pdf_canvas = canvas.Canvas(pdf_buffer)
        for i, field_name in enumerate(field_names):
            pdf_canvas.acroForm.textfield(
                name=field_name, value=default_value, x=50, y=550 - i * 250, width=200, height=200
            )
        pdf_canvas.showPage()
        pdf_canvas.save()
        return pdf_buffer.getvalue()

    def _create_product_document_with_image_field(self, path):
        attachment = self.env["ir.attachment"].create({
            "name": "Product Document with image",
            "raw": self._create_pdf_with_text_fields(["product_image", "name"]),
        })
        document = self.env["product.document"].create({
            "name": "Product Document with image",
            "ir_attachment_id": attachment.id,
            "attached_on_sale": "sale_order",
            "res_model": "product.product",
            "res_id": self.product.id,
        })
        document.form_field_ids.filtered(lambda ff: ff.name == "product_image").path = path
        return document

    def _render_quotation_pdf(self):
        body_buffer = io.BytesIO()
        canvas.Canvas(body_buffer).save()
        Report = self.registry["ir.actions.report"]
        # Skip wkhtmltopdf: only the documents added around the quotation body are checked.
        with patch.object(
            Report, "_run_pdf_engine", return_value=(body_buffer.getvalue(), self.sale_order.ids)
        ):
            content, _content_type = self.env["ir.actions.report"].with_context(
                force_report_rendering=True
            )._render_qweb_pdf("sale.action_report_saleorder", self.sale_order.ids)
        return PdfFileReader(io.BytesIO(content), strict=False)

    def _get_widgets_by_name(self, reader):
        """Return the {field name: (page, widget)} of the form fields of the rendered PDF."""
        return {
            widget["/T"]: (page, widget)
            for page in reader.pages
            for widget in (annot.get_object() for annot in page.get("/Annots") or [])
        }

    def _get_page_images(self, page):
        xobjects = page["/Resources"].get("/XObject") or {}
        return [
            xobject.get_object()
            for xobject in xobjects.values()
            if xobject.get_object()["/Subtype"] == "/Image"
        ]

    def test_get_image_from_path(self):
        Report = self.env["ir.actions.report"]
        sol_1 = self.sale_order.order_line[0]
        sol_1.product_document_ids = self.product_document
        new_form_field = partial(dict, document_type="product_document")
        image_field, empty_image_field, pdf_field, char_field = self.env[
            "sale.pdf.form.field"
        ].create([
            new_form_field(name="image_test", path="product_id.image_1024"),
            new_form_field(name="empty_image_test", path="order_partner_id.image_1024"),
            new_form_field(name="pdf_test", path="product_document_ids.raw"),
            new_form_field(name="char_test", path="product_id.name"),
        ])
        sol_1.product_id.image_1920 = self._create_image("red")
        self.sale_order.partner_id.image_1920 = False

        image = Report._get_image_from_path(image_field, self.sale_order, sol_1)
        with Image.open(io.BytesIO(image)) as pil_image:
            self.assertEqual(pil_image.getpixel((0, 0)), (255, 0, 0))
        self.assertEqual(Report._get_image_from_path(empty_image_field, self.sale_order, sol_1), b"")
        self.assertEqual(
            Report._get_image_from_path(pdf_field, self.sale_order, sol_1),
            b"",
            msg="A binary field which is not an image should not be drawn",
        )
        self.assertIsNone(Report._get_image_from_path(char_field, self.sale_order, sol_1))
        self.assertIsInstance(
            Report._get_value_from_path(image_field, self.sale_order, sol_1),
            str,
            msg="The text value of a form field should stay a string",
        )

    def test_image_field_drawn_in_product_document(self):
        document = self._create_product_document_with_image_field("product_id.image_1920")
        sol_1 = self.sale_order.order_line[0]
        sol_1.product_document_ids = document
        sol_1.product_id.image_1920 = self._create_image("red")

        widgets = self._get_widgets_by_name(self._render_quotation_pdf())

        prefix = f"sol_id_{sol_1.id}_product_document_id_{document.id}__"
        page, image_widget = widgets[prefix + "product_image"]
        images = self._get_page_images(page)
        self.assertEqual(len(images), 1)
        self.assertEqual(images[0].get_data()[:3], b"\xff\x00\x00", msg="The image should be red")
        self.assertEqual(image_widget["/F"] & 2, 2, msg="The image form field should be hidden")
        self.assertEqual(
            widgets[prefix + "name"][1]["/V"],
            self.sale_order.name,
            msg="The text form fields of the same document should still be filled",
        )

    def test_image_fields_of_several_lines(self):
        document = self._create_product_document_with_image_field("product_id.image_1920")
        sol_1, sol_2 = self.sale_order.order_line
        (sol_1 + sol_2).product_document_ids = document
        sol_1.product_id.image_1920 = self._create_image("red")
        sol_2.product_id.image_1920 = self._create_image("blue")

        widgets = self._get_widgets_by_name(self._render_quotation_pdf())

        for line, expected_pixel in ((sol_1, b"\xff\x00\x00"), (sol_2, b"\x00\x00\xff")):
            page, _widget = widgets[
                f"sol_id_{line.id}_product_document_id_{document.id}__product_image"
            ]
            images = self._get_page_images(page)
            self.assertEqual(len(images), 1)
            self.assertEqual(images[0].get_data()[:3], expected_pixel)

    def test_large_image_is_downsized_in_pdf(self):
        document = self._create_product_document_with_image_field("product_id.image_1920")
        sol_1 = self.sale_order.order_line[0]
        sol_1.product_document_ids = document
        sol_1.product_id.image_1920 = self._create_image(
            "red", size=(1920, 1920), image_format="JPEG"
        )

        widgets = self._get_widgets_by_name(self._render_quotation_pdf())

        page, _widget = widgets[
            f"sol_id_{sol_1.id}_product_document_id_{document.id}__product_image"
        ]
        image = self._get_page_images(page)[0]
        max_size = round(200 * 200 / 72)  # Size of the form field at 200 DPI
        self.assertLessEqual(image["/Width"], max_size)
        self.assertLessEqual(image["/Height"], max_size)
        self.assertIn("/DCTDecode", image["/Filter"], msg="A JPEG should be embedded as is")

    def test_empty_image_field_clears_pdf_default_value(self):
        attachment = self.env["ir.attachment"].create({
            "name": "Header with logo",
            "raw": self._create_pdf_with_text_fields(["partner_logo"], default_value="Logo here"),
        })
        header = self.env["quotation.document"].create({
            "name": "Header with logo",
            "ir_attachment_id": attachment.id,
            "document_type": "header",
        })
        header.form_field_ids.filtered(lambda ff: ff.name == "partner_logo").path = (
            "partner_id.image_1024"
        )
        self.sale_order.quotation_document_ids = header
        self.sale_order.partner_id.image_1920 = False

        widgets = self._get_widgets_by_name(self._render_quotation_pdf())

        _page, widget = widgets[f"quotation_document_id_{header.id}__partner_logo"]
        self.assertEqual(widget["/V"], "")
        self.assertFalse(widget.get("/F", 0) & 2, msg="An empty image field should not be hidden")

    def test_invalid_image_field_is_emptied(self):
        document = self._create_product_document_with_image_field("product_id.image_1920")
        sol_1 = self.sale_order.order_line[0]
        sol_1.product_document_ids = document
        sol_1.product_id.image_1920 = BinaryBytes(
            b'<svg xmlns="http://www.w3.org/2000/svg" width="4" height="4"/>'
        )

        logger = "odoo.addons.sale_pdf_quote_builder.models.ir_actions_report"
        with self.assertLogs(logger, "WARNING"):
            widgets = self._get_widgets_by_name(self._render_quotation_pdf())

        page, widget = widgets[
            f"sol_id_{sol_1.id}_product_document_id_{document.id}__product_image"
        ]
        self.assertFalse(self._get_page_images(page))
        self.assertEqual(widget["/V"], "")
        self.assertFalse(widget.get("/F", 0) & 2)

    def test_product_document_dialog_params_access(self):
        sale_order_internal_user = self.sale_order.copy({"user_id": self.internal_user.id})
        dialog_param = sale_order_internal_user.with_user(
            self.internal_user.id
        ).get_update_included_pdf_params()
        # should return all document data regardless of access
        self.assertEqual("Header", dialog_param["headers"]["files"][0]["name"])
        self.assertEqual("Test Product", dialog_param["lines"][0]["name"])

    def test_quotation_document_is_removed_on_template_change(self):
        so_tmpl = self.env["sale.order.template"].create({
            "name": "test1",
            "quotation_document_ids": [Command.link(self.header.id)],
        })
        so_tmpl_2 = self.env["sale.order.template"].create({"name": "test2"})

        self.sale_order.write({
            "sale_order_template_id": so_tmpl.id,
            "quotation_document_ids": [Command.link(self.header.id)],
        })

        self.assertEqual(self.sale_order.quotation_document_ids, self.header)

        so_form = Form(self.sale_order)
        so_form.sale_order_template_id = so_tmpl_2
        so_form.save()

        self.assertNotIn(self.header, self.sale_order.available_quotation_document_ids)
        self.assertEqual(len(self.sale_order.quotation_document_ids), 0)

    def test_non_pdf_attachment_not_available_in_quote_builder(self):
        non_pdf_att = self.env["ir.attachment"].create({
            "name": "Not a PDF",
            "raw": b"hello",
            "mimetype": "text/plain",
        })

        product_document = self.product_document
        product_document.write({"ir_attachment_id": non_pdf_att.id})

        self.assertNotIn(
            product_document,
            self.sale_order.order_line[0].available_product_document_ids,
            "Non-PDF product documents should not be available in quote builder.",
        )

    def test_onchange_product_removes_previously_selected_documents(self):
        """Check that changing a line that has a selected document unselect said document."""
        available_doc = self.sale_order.order_line[0].available_product_document_ids
        self.sale_order.order_line[0].product_document_ids = available_doc  # select the document

        self.assertTrue(available_doc, msg="Default order line should have an available document.")
        msg = "The available document should have been selected."
        self.assertEqual(self.sale_order.order_line[0].product_document_ids, available_doc, msg=msg)

        so_form = Form(self.sale_order)
        with so_form.order_line.edit(0) as line:
            line.product_id = self._create_product()
        so_form.save()

        msg = "There shouldn't be any available product documents."
        self.assertFalse(self.sale_order.order_line[0].available_product_document_ids, msg=msg)
        msg = "There shouldn't be any selected product documents left."
        self.assertFalse(self.sale_order.order_line[0].product_document_ids, msg=msg)

    def test_available_documents_order(self):
        product_document = self.product_document.copy()
        product_document.sequence = self.product_document.sequence - 1
        docs = self.sale_order.order_line[0].available_product_document_ids
        self.assertEqual(len(docs), 2, "There should be 2 available documents.")
        self.assertEqual(
            docs[0],
            product_document,
            "The first available document should be the one with the lowest sequence.",
        )
        self.assertEqual(
            docs[1],
            self.product_document,
            "The second available document should be the one with the highest sequence.",
        )

    def test_available_documents_multiple_products(self):
        product_doc_copy = self.product_document.copy()
        product2 = self._create_product(name="Test Product 2")
        product_template_document2 = self.product_document.copy({
            "res_model": "product.template",
            "res_id": product2.product_tmpl_id.id,
            "sequence": 1,
        })
        product_document2 = self.product_document.copy({
            "res_model": "product.product",
            "res_id": product2.id,
            "sequence": 99,
        })
        self.sale_order.write({
            "order_line": [
                Command.create({"product_id": self.product.id}),
                Command.create({"product_id": product2.id}),
            ]
        })
        self.assertEqual(
            self.sale_order.order_line[0].available_product_document_ids,
            self.product_document | product_doc_copy,
        )
        self.assertFalse(
            self.sale_order.order_line[1].available_product_document_ids,
            "The second order line should not have any available product documents.",
        )
        self.assertEqual(
            self.sale_order.order_line[0].available_product_document_ids,
            self.sale_order.order_line[2].available_product_document_ids,
            "The first and third order lines should have the same available product documents.",
        )
        self.assertEqual(
            self.sale_order.order_line[3].available_product_document_ids[0].res_model,
            "product.product",
            "Alphabetical order of res_model should be respected.",
        )
        self.assertEqual(
            self.sale_order.order_line[3].available_product_document_ids[0], product_document2
        )
        self.assertEqual(
            self.sale_order.order_line[3].available_product_document_ids[1],
            product_template_document2,
        )

    def test_quotation_document_upload_no_template(self):
        """Check that uploading quotation documents get assigned the active company."""
        if "website" not in self.env:
            self.skipTest("Module `website` not found")
        else:
            from odoo.addons.http_routing.tests.common import MockRequest  # noqa: PLC0415

        # Upload document without Sale Order Template
        with (
            MockRequest(self.env) as request,
            file_open(plain_pdf, "rb") as file,
            patch.object(request.httprequest.files, "getlist", lambda _key: [FileStorage(file)]),
            patch.object(
                request,
                "make_json_response",
                lambda data, status=200, headers=None: Response(
                    json.dumps(data), status=status, headers=headers, mimetype="application/json"
                ),
            ),
        ):
            res = self.QuotationDocumentController.upload_document(
                ufile=FileStorage(file),
                allowed_company_ids=json.dumps([self.alt_company.id, self.env.company.id]),
            )
            self.assertEqual(res.status_code, 200, "Upload should be successful")

        quotation_document = self.env["quotation.document"].search(
            [("name", "=", plain_pdf)], limit=1
        )
        self.assertTrue(quotation_document, "A new quotation document should be created")
        self.assertEqual(
            quotation_document.company_id,
            self.alt_company,
            "Quotation document company should be the currently active company",
        )

    def test_quotation_document_upload_for_template(self):
        """Check that uploading quotation documents get assigned the the quotation company."""
        if "website" not in self.env:
            self.skipTest("Module `website` not found")
        else:
            from odoo.addons.http_routing.tests.common import MockRequest  # noqa: PLC0415

        # Upload a document for a Sale Order Template without company id
        self.empty_order_template.company_id = False
        with (
            MockRequest(self.env) as request,
            file_open(forms_pdf, "rb") as file,
            patch.object(request.httprequest.files, "getlist", lambda _key: [FileStorage(file)]),
            patch.object(
                request,
                "make_json_response",
                lambda data, status=200, headers=None: Response(
                    json.dumps(data), status=status, headers=headers, mimetype="application/json"
                ),
            ),
        ):
            res = self.QuotationDocumentController.upload_document(
                ufile=FileStorage(file),
                sale_order_template_id=str(self.empty_order_template.id),
                allowed_company_ids=json.dumps([self.alt_company.id, self.env.company.id]),
            )
            self.assertEqual(res.status_code, 200, "Upload should be successful")

        quotation_document = self.env["quotation.document"].search(
            [("name", "=", forms_pdf)], limit=1
        )
        self.assertTrue(quotation_document, "A new quotation document should be created")
        self.assertFalse(
            quotation_document.company_id, "Quotation document shouldn't have a company id"
        )

    def test_custom_content_kanban_like(self):
        self.start_tour(
            f"/odoo/sales/{self.sale_order.id}", "custom_content_kanban_like_tour", login="admin"
        )
        sol = self.sale_order.order_line.filtered(lambda sol: sol.product_id == self.product)
        self.assertEqual(sol.product_document_ids, self.product_document)
        form_fields = json.loads(self.sale_order.customizable_pdf_form_fields)
        doc_fields = form_fields["line"][str(sol.id)][str(self.product_document.id)]
        self.assertEqual(doc_fields["custom_form_fields"]["custom_1"], "Test")

    def test_quotation_document_is_added_iff_default(self):
        self.assertFalse(self._create_so().quotation_document_ids)

        self.header.add_by_default = True

        self.assertEqual(self._create_so().quotation_document_ids, self.header)

    def test_default_quotation_document_is_added_iff_available(self):
        # header is default but only for quote_tmpl
        so_tmpl = self.env["sale.order.template"].create({"name": "Awesome Template"})
        self.header.write({
            "add_by_default": True,
            "quotation_template_ids": [Command.link(so_tmpl.id)],
        })

        sof_without_tmpl = self._create_so_form()
        sof_with_tmpl = self._create_so_form(sale_order_template_id=so_tmpl)

        self.assertFalse(sof_without_tmpl.record.quotation_document_ids)
        self.assertEqual(sof_with_tmpl.record.quotation_document_ids, self.header)

    def test_quotation_document_is_removed_if_unavailable(self):
        so_tmpl = self.env["sale.order.template"].create({"name": "Awesome Template"})
        self.header.write({
            "add_by_default": True,
            "quotation_template_ids": [Command.link(so_tmpl.id)],
        })
        sof = self._create_so_form(sale_order_template_id=so_tmpl)
        self.assertEqual(sof.record.quotation_document_ids, self.header)

        sof.sale_order_template_id = self.env["sale.order.template"]
        sof.save()

        self.assertFalse(sof.record.quotation_document_ids)
