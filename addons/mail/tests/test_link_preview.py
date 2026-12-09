# Part of Odoo. See LICENSE file for full copyright and licensing details.

from markupsafe import Markup
from unittest.mock import patch

import io
import requests

from odoo.addons.bus.tests.common import BusResult
from odoo.addons.mail.tests.common import MailCommon
from odoo.addons.mail.tests.common_controllers import MailControllerCommon
from odoo.addons.mail.tools import link_preview
from odoo.tests.common import tagged


@tagged("mail_link_preview", "mail_message")
class TestLinkPreview(MailCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.maxDiff = None
        cls.test_partner = cls.env['res.partner'].create({'name': 'a partner'})
        cls.existing_message = cls.test_partner.message_post(body='Test')
        cls.title = 'Test title'
        cls.og_title = 'Le carousel ne démarre pas.webm'
        cls.og_description = 'Test OG description'
        cls.og_image = 'https://dummy-image-url.nothing'
        cls.source_url = 'https://thisdomainedoentexist.nothing'

    def _patch_head_html(self, *args, **kwargs):
        response = requests.Response()
        response.status_code = 200
        response.headers["Content-Type"] = 'text/html'
        return response

    def _patched_get_html(self, content_type, content):
        response = requests.Response()
        response.status_code = 200
        response._content = content
        response.encoding = 'utf-8'
        # To handle chunks read on stream requests
        response.raw = io.BytesIO(response._content)
        response.headers["Content-Type"] = content_type
        return response

    def _patch_with_og_properties(self, *args, **kwargs):
        content = b"""
        <html>
        <head>
        <title>Test title</title>
        <meta property="og:title" content="Le carousel ne d\xc3\xa9marre pas.webm">
        <meta property="og:description" content="Test OG description">
        <meta property="og:image" content="https://dummy-image-url.nothing">
        </head>
        </html>
        """
        return self._patched_get_html('text/html', content)

    def _patch_without_og_properties(self, *args, **kwargs):
        content = b"""
        <html>
        <head>
        <title>Test title</title>
        </head>
        </html>
        """
        return self._patched_get_html('text/html', content)

    def _patch_with_image_mimetype(self, *args, **kwargs):
        content = b"""
        <html>
        <body>
        <img src='https://dummy-image-url.nothing'/>
        </body>
        </html>
        """
        return self._patched_get_html('image/png', content)

    def _patch_with_no_content_type(self, *args, **kwargs):
        content = b""""""
        return self._patched_get_html(None, content)

    def _patch_with_xml_declaration(self, *args, **kwargs):
        content = b"""<?xml version="1.0" encoding="UTF-8"?>
        <html>
        <head>
        <title>Test title</title>
        </head>
        </html>
        """
        return self._patched_get_html("text/html", content)

    def test_get_link_preview_from_url(self):
        test_cases = [
            (self._patch_with_og_properties, self.source_url),
            (self._patch_without_og_properties, self.source_url),
            (self._patch_with_image_mimetype, self.og_image),
            (self._patch_with_xml_declaration, self.source_url)
        ]
        expected_values = [
            {
                'og_description': self.og_description,
                'og_image': self.og_image,
                'og_mimetype': None,
                'og_title': self.og_title,
                'og_type': None,
                'og_site_name': None,
                'source_url': self.source_url,
            },
            {
                'og_description': None,
                'og_image': None,
                'og_mimetype': None,
                'og_title': self.title,
                'og_type': None,
                'og_site_name': None,
                'source_url': self.source_url,
            },
            {
                'image_mimetype': 'image/png',
                'og_image': self.og_image,
                'source_url': self.og_image,
            },
            {
                'og_description': None,
                'og_image': None,
                'og_mimetype': None,
                'og_title': self.title,
                'og_type': None,
                'og_site_name': None,
                'source_url': self.source_url,
            }
        ]
        session = requests.Session()
        for (get_patch, url), expected in zip(test_cases, expected_values):
            with self.subTest(get_patch=get_patch, url=url, expected=expected), patch.object(requests.Session, 'get', get_patch):
                preview = link_preview.get_link_preview_from_url(url, session)
                self.assertEqual(preview, expected)

    def test_link_preview(self):
        with patch.object(requests.Session, 'get', self._patch_with_og_properties), patch.object(requests.Session, 'head', self._patch_head_html):
            message = self.test_partner.message_post(
                body=Markup(f'<a href={self.source_url}>Nothing link</a>'),
            )

            def notifications():
                return [
                    BusResult(
                        self.env.user,
                        "mail.record/insert",
                        {
                            "mail.link.preview": [
                                {
                                    "id": message.message_link_preview_ids.link_preview_id.id,
                                    "image_mimetype": False,
                                    "og_description": self.og_description,
                                    "og_image": self.og_image,
                                    "og_mimetype": False,
                                    "og_site_name": False,
                                    "og_title": self.og_title,
                                    "og_type": False,
                                    "source_url": self.source_url,
                                },
                            ],
                            "mail.message": self._filter_messages_fields(
                                {
                                    "id": message.id,
                                    "message_link_preview_ids": message.message_link_preview_ids.ids,
                                },
                            ),
                            "mail.message.link.preview": [
                                {
                                    "id": message.message_link_preview_ids.id,
                                    "link_preview_id": message.message_link_preview_ids.link_preview_id.id,
                                    "message_id": message.id,
                                }
                            ],
                        },
                    )
                ]

            with self.assertBus(notifications):
                self.env["mail.link.preview"]._create_from_message_and_notify(message)

    def test_link_preview_no_content_type(self):
        with patch.object(requests.Session, 'request', self._patch_with_no_content_type):
            url = self.source_url
            session = requests.Session()
            link_preview.get_link_preview_from_url(url, session)

    def test_link_preview_ignore_internal_link(self):
        """Test internal links are properly ignored from link preview."""
        with patch.object(requests.Session, "get", self._patch_with_og_properties), patch.object(
            requests.Session, "head", self._patch_head_html
        ):
            urls = [
                ("http://localhost:8069/", "http://localhost:8069/odoo", 0),
                ("http://localhost:8069/", "http://localhost:8069/odoo/test", 0),
                ("http://localhost:8069/", "http://localhost:8069/web/test", 0),
                ("http://localhost:8069/", "http://localhost:8069/", 1),
                ("http://localhost:8069/", "http://localhost:8069/odoo-experience", 1),
                ("http://localhost:8069/", "http://localhost:8069/chat/5/bFtIfYHRco", 0),
                ("https://www.odoo.com/", "https://www.odoo.com/web", 0),
                ("https://www.odoo.com/", "https://www.odoo.com/odoo", 0),
                ("https://www.odoo.com/", "https://www.odoo.com/odoo/", 0),
                ("https://www.odoo.com/", "https://www.odoo.com/odoo?debug=assets", 0),
                ("https://www.odoo.com/", "https://www.odoo.com/odoo#anchor", 0),
                ("https://www.odoo.com/", "https://www.odoo.com/odoo-experience", 1),
                ("https://www.odoo.com/", "https://www.odoo.com/odoo/1519/tasks/4102866", 0),
                ("http://www.odoo.com/", "https://www.odoo.com/odoo/1519/tasks/4102866", 1),
                ("https://www.odoo.com/", "https://wwwaodoo.com/odoo/", 1),
                ("https://www.odoo.com/", "https://www.odoo.com/chat/", 0),
                ("https://www.odoo.com/", "https://www.odoo.com/chat/5/bFtIfYHRco", 0),
                ("http://www.odoo.com/", "https://www.odoo.com/chat/5/bFtIfYHRco", 1),
                ("https://clients.odoo.com/", "https://www.odoo.com/odoo/1519/tasks/4102866", 1),
                ("https://clients.odoo.com/", "https://www.odoo.com/chat/5/bFtIfYHRco", 1),
            ]
            for request_url, url, counter in urls:
                with self.subTest(request_url=request_url, url=url, counter=counter):
                    message = self.test_partner.message_post(
                        body=Markup(f'<a href="{url}">Nothing link</a>'),
                    )
                    self.env["mail.link.preview"]._create_from_message_and_notify(
                        message, request_url
                    )
                    link_preview_count = self.env["mail.message.link.preview"].search_count(
                        [("message_id", "=", message.id)]
                    )
                    self.assertEqual(link_preview_count, counter)

    def test_remove_unused_link_preview(self):
        with (
            patch.object(requests.Session, "get", self._patch_with_og_properties),
            patch.object(requests.Session, "head", self._patch_head_html),
        ):
            message = self.test_partner.message_post(
                body=Markup(
                    '<a href="https://www.odoo.com/odoo-experience">Nothing link</a> <a href="https://www.odoo.com/odoo-experience-2025">Other Nothing link</a>'
                ),
                message_type="comment",
            )
            self.env["mail.link.preview"]._create_from_message_and_notify(message)
            link_preview_count = self.env["mail.message.link.preview"].search_count(
                [("message_id", "=", message.id)]
            )
            self.assertEqual(link_preview_count, 2)
            self.test_partner._message_update_content(
                message,
                body=Markup('<a href="https://www.odoo.com/odoo-experience">Nothing link</a>'),
            )
            self.env["mail.link.preview"]._create_from_message_and_notify(message)
            link_preview_count = self.env["mail.message.link.preview"].search_count(
                [("message_id", "=", message.id)]
            )
            self.assertEqual(link_preview_count, 1)

    def test_link_preview_throttle(self):
        self.env["ir.config_parameter"].sudo().set_int("mail.link_preview_throttle", 1)
        with (
            patch.object(requests.Session, "get", self._patch_with_og_properties),
            patch.object(requests.Session, "head", self._patch_head_html),
        ):
            message = self.test_partner.message_post(
                body=Markup('<a href="%s">Nothing link</a>') % self.source_url,
            )
            self.env["mail.link.preview"]._create_from_message_and_notify(message)
            link_preview = (
                self.env["mail.message.link.preview"]
                .search([("message_id", "=", message.id)])
                .link_preview_id
            )
            message = self.test_partner.message_post(
                body=Markup(f'<a href="%s/test">Nothing link</a>') % self.source_url
            )
            self.env["mail.link.preview"]._create_from_message_and_notify(message)
            link_preview_count = self.env["mail.message.link.preview"].search_count(
                [("link_preview_id", "=", link_preview.id)]
            )
            self.assertEqual(link_preview_count, 1)

    def test_link_preview_delete_with_message(self):
        with patch.object(requests.Session, "get", self._patch_with_og_properties), patch.object(
            requests.Session, "head", self._patch_head_html
        ):
            message = self.test_partner.message_post(
                body=Markup('<a href="%s">Test link</a>') % self.source_url,
                message_type="comment"
            )
            self.env["mail.link.preview"]._create_from_message_and_notify(message)
            preview = message.message_link_preview_ids
            self.assertTrue(preview)
            self.assertEqual(preview.link_preview_id.source_url, self.source_url)
            self.test_partner._message_update_content(message, body="")
            self.assertFalse(message.message_link_preview_ids)


@tagged("mail_link_preview", "mail_controller", "-at_install", "post_install")
class TestLinkPreviewController(MailControllerCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.channel = cls.env["discuss.channel"].create({"group_public_id": None, "name": "Public Channel"})
        cls.channel._add_members(guests=cls.guest, users=cls.user_employee)
        # sudo: discuss.channel - posting as guest in a test is acceptable
        cls.message = cls.channel.with_user(cls.user_public).with_context(guest=cls.guest).sudo().message_post(
            body=Markup('<a href="https://example.com">Link</a>'),
            message_type="comment",
            subtype_xmlid="mail.mt_comment",
        )
        cls.link_preview = cls.env["mail.link.preview"].create({"source_url": "https://example.com"})

    def test_link_preview_access(self):
        """ Adding or hiding link previews updates message content: it is
        reserved to the author and admins, see '_get_with_update_access'. """
        LinkPreview = self.registry["mail.link.preview"]
        for pseudo_user, allowed in (
            (self.guest, True),
            (self.user_admin, True),
            (self.user_employee, False),
            (self.user_portal, False),
            (self.user_public, False),
        ):
            user, guest = self._authenticate_pseudo_user(pseudo_user)
            with self.subTest(user=user.name, guest=guest.name):
                with patch.object(LinkPreview, "_create_from_message_and_notify", autospec=True) as create_mock:
                    self.make_jsonrpc_request("/mail/link_preview", {"message_id": self.message.id})
                self.assertEqual(create_mock.call_count, 1 if allowed else 0)

                message_link_preview = self.env["mail.message.link.preview"].create({
                    "link_preview_id": self.link_preview.id,
                    "message_id": self.message.id,
                })
                self.make_jsonrpc_request(
                    "/mail/link_preview/hide",
                    {"message_link_preview_ids": message_link_preview.ids},
                )
                message_link_preview.invalidate_recordset()
                self.assertEqual(message_link_preview.is_hidden, allowed)
                message_link_preview.unlink()
