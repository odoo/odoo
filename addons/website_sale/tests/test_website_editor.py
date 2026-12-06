# Part of Odoo. See LICENSE file for full copyright and licensing details.

import base64
import binascii
import io
import logging
from unittest.mock import Mock, patch

import requests
from PIL import Image

from odoo.exceptions import ValidationError
from odoo.fields import Command
from odoo.tests import HttpCase, tagged
from odoo.tools import BinaryBytes, mute_logger

from odoo.addons.http_routing.tests.common import MockRequest
from odoo.addons.website.tests.common import HttpCaseWithWebsiteUser
from odoo.addons.website_sale.controllers.main import WebsiteSale

_logger = logging.getLogger(__name__)

ATTACHMENT_DATA = [
    BinaryBytes(base64.b64decode(b))
    for b in (
        b"iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAAEElEQVR4nGKqf3geEAAA//8EGgIyYKYzzgAAAABJRU5ErkJggg==",
        b"iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAAEElEQVR4nGKqvvQEEAAA//8EBQI0GMlQsAAAAABJRU5ErkJggg==",
        b"iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAAEElEQVR4nGKKLakBBAAA//8ChwFQsvFlAwAAAABJRU5ErkJggg==",
        b"iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAAEElEQVR4nGJqkdoACAAA//8CfAFRzSyOUAAAAABJRU5ErkJggg==",
        b"iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAAEElEQVR4nGLSfxgICAAA//8CrAFkoLBhpQAAAABJRU5ErkJggg==",
    )
]
ATTACHMENT_COUNT = 5


@tagged("post_install", "-at_install")
class TestProductPictureController(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.website = cls.env.ref("base.default_website")
        cls.WebsiteSaleController = WebsiteSale()

        f = io.BytesIO()
        Image.new("RGB", (1920, 1080), "#4169E1").save(f, "JPEG")
        f.seek(0)
        cls.image = BinaryBytes(f.read())
        cls.product = cls.env["product.product"].create({
            "name": "Storage Test Box",
            "standard_price": 70.0,
            "list_price": 79.0,
            "website_published": True,
            "image_1920": cls.image,
        })

        cls.attachments = cls.env["ir.attachment"].create([
            {"raw": ATTACHMENT_DATA[i], "name": f"image0{i}.gif", "public": True}
            for i in range(ATTACHMENT_COUNT)
        ])

    def _create_product_images(self):
        with MockRequest(self.product.env, website=self.website):
            self.WebsiteSaleController.add_product_media(
                [{"id": attachment.id} for attachment in self.attachments],
                "image",
                self.product.id,
                self.product.product_tmpl_id.id,
            )

    def _get_product_image_data(self):
        return [
            (hasattr(image, "video_url") and image.video_url) or image.image_1920.content
            for image in self.product._get_images()
        ]

    def test_bulk_image_upload(self):
        # Turns attachments to product_images
        self._create_product_images()

        # Check if the media now exists on the product :
        for i, image in enumerate(self.product.product_template_image_ids[1:]):
            # Check if all names are now in the product
            self.assertIn(image.name, self.attachments.mapped("name"))
            # Check if image content are the same
            self.assertEqual(image.image_1920.content, ATTACHMENT_DATA[i].content)
        # Check if exactly ATTACHMENT_COUNT images were saved (no dupes/misses?)
        self.assertEqual(ATTACHMENT_COUNT, len(self.product.product_template_image_ids[1:]))

    def test_replace_image_media_to_video(self):
        """The "Choose a video" builder action turns an existing product.image into a
        video by writing both its video_url and the given thumbnail."""
        self._create_product_images()
        # Not the first (main) image: a video can't be used as the main image (pre-existing,
        # unrelated restriction — see `_set_main_image_from_extra_images`).
        image = self.product._get_images()[2]

        self.authenticate("admin", "admin")
        self.make_jsonrpc_request(
            "/shop/product/replace-image-media",
            {
                "image_id": image.id,
                "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "image_1920": base64.b64encode(ATTACHMENT_DATA[0].content).decode(),
            },
        )

        image.invalidate_recordset()
        self.assertEqual(image.video_url, "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        self.assertTrue(image.image_1920)

    def test_replace_image_media_to_image(self):
        """The "Choose an image" builder action turns an existing video product.image back
        into a plain image, clearing its video_url."""
        self._create_product_images()
        image = self.product._get_images()[0]
        image.video_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

        self.authenticate("admin", "admin")
        self.make_jsonrpc_request(
            "/shop/product/replace-image-media",
            {"image_id": image.id, "attachment_id": self.attachments[0].id},
        )

        image.invalidate_recordset()
        self.assertFalse(image.video_url)
        self.assertEqual(image.image_1920.content, ATTACHMENT_DATA[0].content)

    def test_extra_images_with_new_variant(self):
        # Test that adding images for a variant that is not yet created works
        product_attribute = self.env["product.attribute"].create({
            "name": "Test attribute",
            "create_variant": "dynamic",
        })
        product_attribute_values = self.env["product.attribute.value"].create([
            {"name": "Test Dynamic 1", "attribute_id": product_attribute.id, "sequence": 1},
            {"name": "Test Dynamic 2", "attribute_id": product_attribute.id, "sequence": 2},
        ])
        product_template = self.env["product.template"].create({
            "name": "test product",
            "website_published": True,
        })
        product_template_attribute_line = self.env["product.template.attribute.line"].create({
            "attribute_id": product_attribute.id,
            "product_tmpl_id": product_template.id,
            "value_ids": product_attribute_values,
        })
        self.assertEqual(0, len(product_template.product_variant_ids))
        with MockRequest(product_template.env, website=self.website):
            self.WebsiteSaleController.add_product_media(
                [{"id": self.attachments[0].id}],
                "image",
                False,
                product_template.id,
                [product_template_attribute_line.product_template_value_ids[0].id],
            )
        self.assertEqual(1, len(product_template.product_variant_ids))

    def test_resequence_image_first(self):
        self._create_product_images()
        with MockRequest(self.product.env, website=self.website):
            images = self.product._get_images()
            i1, i2, i3, i4, i5, i6 = self._get_product_image_data()
            self.WebsiteSaleController.resequence_product_image(
                images[2].id, "first", self.product.id
            )
            # Trigger the reordering of product.image records based on their sequence.
            self.env["product.image"].invalidate_model()
            self.product.invalidate_recordset()
            self.assertListEqual(self._get_product_image_data(), [i3, i1, i2, i4, i5, i6])
            self.assertEqual(self.product.image_1920.content, i3)

    def test_resequence_image_left(self):
        self._create_product_images()
        with MockRequest(self.product.env, website=self.website):
            images = self.product._get_images()
            i1, i2, i3, i4, i5, i6 = self._get_product_image_data()
            self.WebsiteSaleController.resequence_product_image(
                images[2].id, "left", self.product.id
            )
            self.env["product.image"].invalidate_model()
            self.assertListEqual(self._get_product_image_data(), [i1, i3, i2, i4, i5, i6])

    def test_resequence_image_right(self):
        self._create_product_images()
        with MockRequest(self.product.env, website=self.website):
            images = self.product._get_images()
            i1, i2, i3, i4, i5, i6 = self._get_product_image_data()
            self.WebsiteSaleController.resequence_product_image(
                images[2].id, "right", self.product.id
            )
            self.env["product.image"].invalidate_model()
            self.assertListEqual(self._get_product_image_data(), [i1, i2, i4, i3, i5, i6])

    def test_resequence_image_last(self):
        self._create_product_images()
        with MockRequest(self.product.env, website=self.website):
            images = self.product._get_images()
            i1, i2, i3, i4, i5, i6 = self._get_product_image_data()
            self.WebsiteSaleController.resequence_product_image(
                images[2].id, "last", self.product.id
            )
            self.env["product.image"].invalidate_model()
            self.assertListEqual(self._get_product_image_data(), [i1, i2, i4, i5, i6, i3])

    def test_resequence_image_first_to_last(self):
        """Moving an image from first to last position is an edge case in the code."""
        self._create_product_images()
        with MockRequest(self.product.env, website=self.website):
            images = self.product._get_images()
            i1, i2, i3, i4, i5, i6 = self._get_product_image_data()
            self.WebsiteSaleController.resequence_product_image(
                images[0].id, "last", self.product.id
            )
            self.env["product.image"].invalidate_model()
            self.product.invalidate_recordset()
            self.assertListEqual(self._get_product_image_data(), [i2, i3, i4, i5, i6, i1])
            self.assertEqual(self.product.image_1920.content, i2)

    def test_resequence_image_first_with_main_image(self):
        """Check that reordering an extra image to the first position on a product
        template updates the template's main image accordingly."""
        self._create_product_images()
        images = self.product._get_images()
        i1, i2, i3, i4, i5, i6 = self._get_product_image_data()
        # Invalidate the cached image values so they are read lazily from their attachments
        # during the swap (as they would be on a real request).
        self.product.product_tmpl_id.invalidate_recordset(["image_1920"])
        self.product.product_template_image_ids.invalidate_recordset(["image_1920"])
        with MockRequest(self.product.env, website=self.website):
            self.WebsiteSaleController.resequence_product_image(
                images[2].id, "first", self.product.id
            )
        self.env["product.image"].invalidate_model()
        self.product.invalidate_recordset()
        self.assertListEqual(self._get_product_image_data(), [i3, i1, i2, i4, i5, i6])
        self.assertEqual(self.product.image_1920.content, i3)

    def test_resequence_video_left(self):
        self._create_product_images()
        with MockRequest(self.product.env, website=self.website):
            images = self.product._get_images()
            images[2].video_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
            i1, i2, i3, i4, i5, i6 = self._get_product_image_data()
            self.WebsiteSaleController.resequence_product_image(
                images[2].id, "left", self.product.id
            )
            self.env["product.image"].invalidate_model()
            self.assertListEqual(self._get_product_image_data(), [i1, i3, i2, i4, i5, i6])

    def test_resequence_video_first(self):
        """A video can be resequenced to the first (carousel) position: it will play when
        the product page opens, but this must not change the product's own main image
        (used e.g. by the /shop grid card, which has no notion of video)."""
        self._create_product_images()
        with MockRequest(self.product.env, website=self.website):
            images = self.product._get_images()
            images[2].video_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
            i1, i2, i3, i4, i5, i6 = self._get_product_image_data()
            main_image_before = self.product.image_1920.content
            self.WebsiteSaleController.resequence_product_image(
                images[2].id, "first", self.product.id
            )
            self.env["product.image"].invalidate_model()
            self.product.invalidate_recordset()
            self.assertListEqual(self._get_product_image_data(), [i3, i1, i2, i4, i5, i6])
            self.assertEqual(self.product.image_1920.content, main_image_before)

    def test_resequence_video_replace_first(self):
        """Resequencing an image away from the first position can promote a video into
        that position, again without changing the product's own main image."""
        self._create_product_images()
        with MockRequest(self.product.env, website=self.website):
            images = self.product._get_images()
            images[1].video_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
            i1, i2, i3, i4, i5, i6 = self._get_product_image_data()
            main_image_before = self.product.image_1920.content
            self.WebsiteSaleController.resequence_product_image(
                images[0].id, "right", self.product.id
            )
            self.env["product.image"].invalidate_model()
            self.product.invalidate_recordset()
            self.assertListEqual(self._get_product_image_data(), [i2, i1, i3, i4, i5, i6])
            self.assertEqual(self.product.image_1920.content, main_image_before)

    @mute_logger("odoo.addons.html_editor.models.ir_qweb_fields")
    def test_extra_images_from_remote_urls(self):
        url_attachments = self.env["ir.attachment"].create([
            {"name": "image.png", "public": True, "url": url}
            for url in (
                "https://example.com/timeout_image.png",
                "https://example.com/remote_image.png",
            )
        ])
        remote_image = ATTACHMENT_DATA[0]

        with (
            patch(
                "requests.get",
                side_effect=[requests.exceptions.Timeout(), Mock(content=remote_image.content)],
            ),
            MockRequest(self.product.env, website=self.website),
        ):
            self.WebsiteSaleController.add_product_media(
                [{"id": id_} for id_ in url_attachments.ids],
                "image",
                self.product.id,
                self.product.product_tmpl_id.id,
            )

        images = self.product.product_template_image_ids[-2:]
        self.assertFalse(images[0].image_1920)
        self.assertTrue(images[1].image_1920)


@tagged("post_install", "-at_install")
class TestWebsiteSaleEditor(HttpCaseWithWebsiteUser):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user_website_user.group_ids += cls.env.ref("sales_team.group_sale_manager")
        cls.user_website_user.group_ids += cls.env.ref("product.group_product_manager")

    def test_category_page_and_products_snippet(self):
        category = self.env["product.public.category"].create({"name": "Test Category"})
        self.env["product.public.category"].create({
            "parent_id": category.id,
            "name": "Test Category - Child",
        })
        self.env["product.template"].create({
            "name": "Test Product",
            "website_published": True,
            "public_categ_ids": [Command.link(category.id)],
        })
        self.env["product.template"].create({
            "name": "Test Product Outside Category",
            "website_published": True,
        })
        self.start_tour(
            self.env["website"].get_client_action_url("/shop"),
            "website_sale.category_page_and_products_snippet_edition",
            login="admin",
        )
        self.start_tour("/shop", "website_sale.category_page_and_products_snippet_use", login=None)

    def test_website_sale_restricted_editor_ui(self):
        self.env["product.template"].create({
            "name": "Test Product",
            "website_sequence": 0,
            "website_published": True,
        })
        self.start_tour(
            self.env["website"].get_client_action_url("/shop"),
            "website_sale.restricted_editor_ui",
            login="website_user",
        )

    def test_write_shop_config_empty_shop_ppg_stores_one(self):
        website = self.env.ref("base.default_website")
        website._write_shop_config({"shop_ppg": ""})
        self.assertEqual(website.shop_ppg, 1)


@tagged("post_install", "-at_install")
class TestProductVideoUpload(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.website = cls.env.ref("base.default_website")
        cls.WebsiteSaleController = WebsiteSale()
        cls.product = cls.env["product.product"].create({
            "name": "Test Video Product",
            "standard_price": 100.0,
            "list_price": 120.0,
            "website_published": True,
        })
        cls.video_data = {
            "embed_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ?enablejsapi=1&rel=0",
            "platform": "YouTube",
        }
        # 1x1 pixel PNG image, used as a mock thumbnail for video uploads
        cls.mock_b64_image = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z/D/PwAHAwL/qGeMxAAAAABJRU5ErkJggg=="  # noqa: E501

    def _upload_video(self):
        with MockRequest(self.product.env, website=self.website):
            self.WebsiteSaleController.add_product_media(
                [
                    {
                        "name": self.video_data["platform"] + " - [Video]",
                        "video_url": self.video_data["embed_url"],
                        "image_1920": self.mock_b64_image,
                    }
                ],
                "video",
                self.product.id,
                self.product.product_tmpl_id.id,
            )

    def test_video_upload(self):
        self.product.image_1920 = self.mock_b64_image

        # Upload a video to the product
        self._upload_video()

        # Retrieve the product's media data
        video_url = self.product.product_template_image_ids[1].video_url
        image_1920 = self.product.product_template_image_ids[1].image_1920

        # Check that the video URL and thumbnail are correctly saved
        self.assertEqual(video_url, self.video_data["embed_url"])
        self.assertIsNotNone(image_1920)  # Ensure a thumbnail was generated

        # Verify that the video was added as part of the media
        self.assertEqual(len(self.product.product_template_image_ids), 2)

    def test_upload_video_without_main_image(self):
        """A video can be uploaded even without an existing main image: it becomes the
        carousel's first (and only) slide, and the product's own main image field is left
        untouched."""
        self.assertFalse(self.product.image_1920)
        self._upload_video()
        video_image = self.product.product_template_image_ids[0]
        all_images = self.product._get_images()
        static_image_holder = (
            all_images.filtered(
                lambda image: image._name != "product.image" or not image.video_url
            )[:1]
            or all_images[:1]
        )

        self.assertEqual(video_image.video_url, self.video_data["embed_url"])
        self.assertFalse(self.product.image_1920)
        self.assertEqual(static_image_holder, video_image)

    def test_video_upload_invalid(self):
        # Try to upload invalid video data (e.g., empty src)
        with MockRequest(self.product.env, website=self.website):
            with self.assertRaises(ValidationError):
                self.WebsiteSaleController.add_product_media(
                    [{"video_url": "", "name": "Invalid Video"}],
                    "video",
                    self.product.id,
                    self.product.product_tmpl_id.id,
                )

    def test_video_upload_thumbnail_invalid(self):
        # Try to upload a video with invalid thumbnailUrl data
        with MockRequest(self.product.env, website=self.website):
            with self.assertRaises(binascii.Error):
                self.WebsiteSaleController.add_product_media(
                    [
                        {
                            "name": "Invalid Video",
                            "video_url": self.video_data["embed_url"],
                            "image_1920": "not-a-valid-image",
                        }
                    ],
                    "video",
                    self.product.id,
                    self.product.product_tmpl_id.id,
                )
