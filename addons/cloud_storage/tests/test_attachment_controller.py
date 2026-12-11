# Part of Odoo. See LICENSE file for full copyright and licensing details.

import io
import threading
import zipfile
from unittest.mock import patch
from urllib.parse import urlsplit

import requests

from odoo.addons.base.tests.common import HttpCaseWithUserDemo
from odoo.tests import tagged


@tagged("-at_install", "post_install", "mail_controller")
class TestCloudStorageAttachmentController(HttpCaseWithUserDemo):

    def test_cloud_storage_attachment_zip(self):
        """Downloading a mixed ZIP includes every cloud and local file with its original contents."""

        self.env['ir.config_parameter'].sudo().set_str('cloud_storage_provider', 'dummy')
        self.patch(self.env.registry['res.config.settings'], '_get_cloud_storage_configuration',
                   lambda self: {'provider': 'dummy'})
        self.patch(self.env.registry['ir.attachment'], '_generate_cloud_storage_url',
                   lambda self: f'https://cloud.storage/{self.name}')
        self.patch(self.env.registry['ir.attachment'], '_generate_cloud_storage_download_info',
                   lambda self: {'url': self.url})

        self.authenticate(self.user_demo.login, self.user_demo.login)

        attachments = self.env['ir.attachment'].with_user(self.user_demo).create([
            {'name': 'first.txt', 'raw': b'first cloud file', 'mimetype': 'text/plain'},
            {'name': 'second.txt', 'raw': b'second cloud file', 'mimetype': 'text/plain'},
            {'name': 'local.txt', 'raw': b'local file', 'mimetype': 'text/plain'},
        ])
        cloud_attachments = attachments[:2]
        contents = {attachment.name: attachment.raw.content for attachment in attachments}
        cloud_attachments.sudo()._post_add_create(cloud_storage=True)

        def download_cloud_file(url, **kwargs):
            parsed = urlsplit(url)
            response = requests.Response()
            response.status_code = 200
            response._content = contents[parsed.path.rsplit('/', 1)[-1]]
            return response

        with patch('odoo.addons.cloud_storage.models.ir_attachment.requests.get', side_effect=download_cloud_file):
            response = self.url_open('/mail/attachment/zip', data={
                'file_ids': ','.join(map(str, attachments.ids)),
                'zip_name': 'attachments.zip',
                'csrf_token': self.csrf_token(),
            })

        self.assertEqual(response.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            self.assertCountEqual(archive.namelist(), contents)
            for name, content in contents.items():
                self.assertEqual(archive.read(name), content)

    def test_cloud_storage_cors_attachment_text(self):
        """Other websites get the text of a cloud attachment with its access token."""
        self.env['ir.config_parameter'].sudo().set_str('cloud_storage_provider', 'dummy')
        self.patch(self.env.registry['res.config.settings'], '_get_cloud_storage_configuration',
                   lambda self: {'provider': 'dummy'})
        self.patch(self.env.registry['ir.attachment'], '_generate_cloud_storage_url',
                   lambda self: f'https://cloud.storage/{self.name}')
        self.patch(self.env.registry['ir.attachment'], '_generate_cloud_storage_download_info',
                   lambda self: {'url': self.url})
        content = b'a' * 4096 + b'end of file'
        attachment = self.env['ir.attachment'].create({
            'name': 'notes.txt', 'raw': content, 'mimetype': 'text/plain',
        })
        attachment._post_add_create(cloud_storage=True)
        access_token = attachment._get_raw_access_token()
        route = f'/cloud_storage/cors/attachment/text/{attachment.id}'

        cloud_closed = threading.Event()

        def download_cloud_file(url, **kwargs):
            # the cloud storage can send the whole file even when only the first bytes are asked
            response = requests.Response()
            response.status_code = 200
            response.raw = io.BytesIO(content)
            response.close = cloud_closed.set
            return response

        with patch('odoo.addons.cloud_storage.models.ir_attachment.requests.get', side_effect=download_cloud_file):
            response = self.url_open(f'{route}?access_token={access_token}', headers={'Origin': 'https://example.com'})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers['Access-Control-Allow-Origin'], '*')
            self.assertEqual(response.content, content)
            # the server closes the body after sending it
            self.assertTrue(cloud_closed.wait(5), "the cloud storage connection should be closed")
            cloud_closed.clear()

            response = self.url_open(f'{route}?access_token={access_token}&head=1')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.content, b'a' * 4096)
            self.assertTrue(cloud_closed.is_set(), "the cloud storage connection should be closed")

            response = self.url_open(f'{route}?access_token=wrong')
            self.assertEqual(response.status_code, 404)
