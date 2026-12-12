from unittest.mock import patch

from odoo import http
from odoo.exceptions import UserError
from odoo.tests import HttpCase, tagged
from odoo.tools import mute_logger


@tagged("-at_install", "post_install")
class TestProductDocumentUpload(HttpCase):

    def setUp(self):
        super().setUp()
        self.product = self.env['product.template'].create({'name': 'Housing'})
        self.authenticate("admin", "admin")

    def _upload(self, *names):
        data = {
            'csrf_token': http.Request.csrf_token(self),
            'res_model': 'product.template',
            'res_id': self.product.id,
        }
        files = [('ufile', (name, b'content', 'application/octet-stream')) for name in names]
        return self.url_open("/product/document/upload", data=data, files=files)

    def _documents(self):
        return self.env['product.document'].search([
            ('res_model', '=', 'product.template'), ('res_id', '=', self.product.id),
        ])

    def _create_failing_on(self, name, error):
        ProductDocument = self.registry['product.document']
        create = ProductDocument.create

        def create_failing(model, vals_list):
            documents = create(model, vals_list)
            if name in documents.mapped('name'):
                raise error
            return documents
        return patch.object(ProductDocument, 'create', create_failing)

    def test_upload(self):
        resp = self._upload('a.pdf', 'b.pdf')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers['Content-Type'], 'application/json; charset=utf-8')
        self.assertEqual(sorted(self._documents().mapped('name')), ['a.pdf', 'b.pdf'])

    @mute_logger("odoo.addons.product.controllers.product_document", "odoo.http")
    def test_upload_user_error(self):
        with self._create_failing_on('b.pdf', UserError("This document is not allowed.")):
            resp = self._upload('a.pdf', 'b.pdf')
        self.assertEqual(self._documents().mapped('name'), [])
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.headers['Content-Type'], 'application/json; charset=utf-8')
        self.assertEqual(resp.json(), {'error': 'This document is not allowed.'})

    @mute_logger("odoo.addons.product.controllers.product_document", "odoo.http")
    def test_upload_error_without_message(self):
        with self._create_failing_on('b.pdf', MemoryError()):
            resp = self._upload('a.pdf', 'b.pdf')
        self.assertEqual(resp.json(), {'error': 'MemoryError'})
        self.assertEqual(resp.status_code, 500)
        self.assertEqual(resp.headers['Content-Type'], 'application/json; charset=utf-8')
        self.assertEqual(self._documents().mapped('name'), [])
