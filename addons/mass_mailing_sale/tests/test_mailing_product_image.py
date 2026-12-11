# Part of Odoo. See LICENSE file for full copyright and licensing details.

import base64
import re

from odoo.tests import HttpCase, new_test_user, tagged
from odoo.tools.binary import BinaryBytes

BASE_64_STRING = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII='


@tagged('post_install', '-at_install')
class TestMailingProductImage(HttpCase):

    def test_mailing_product_image(self):
        """ The recipients of a mailing are anonymous: they must get the images of
        the product blocks even if the product is not published. """
        user = new_test_user(self.env, login='mailing_user', groups='base.group_user,mass_mailing.group_mass_mailing_user')
        product = self.env['product.template'].create({
            'name': 'Unpublished product',
            'image_1920': BinaryBytes(base64.b64decode(BASE_64_STRING)),
        })
        url = f'/web/image/product.template/{product.id}/image_1024'
        logo_url = f'/web/image/res.company/{self.env.company.id}/logo'
        mailings = self.env['mailing.mailing'].with_user(user).create([{
            'subject': subject,
            'mailing_model_id': self.env['ir.model']._get_id('mailing.list'),
        } for subject in ('First', 'Second')])

        alt_img = f"""<img alt='Example src="{url}"' src="{logo_url}">"""
        outlook = (
            f'<!--[if mso]><img src="{url}"><img src="{url}/100x100"><a href="{url}">Link</a>'
            f'<img alt="Size > medium" src="{url}">{alt_img}<![endif]-->'
        )
        mailings.write({'body_html': f'<div><img src="{url}">{outlook}<img src="{logo_url}"></div>'})

        for mailing in mailings:
            html_url, outlook_url, resized_url, other_url = re.findall(r'<img src="([^"]+)"', mailing.body_html)
            self.assertEqual(resized_url, f'{url}/100x100')
            self.assertIn(f'<a href="{url}">', mailing.body_html)
            self.assertEqual(other_url, logo_url)
            self.assertIn(alt_img, mailing.body_html)
            quoted_url = re.search(r'<img alt="Size > medium" src="([^"]+)"', mailing.body_html)[1]
            for image_url in (html_url, outlook_url, quoted_url):
                self.assertEqual(self.url_open(image_url).content, product.image_1024.content)
                attachment = self.env['ir.attachment'].browse(int(re.search(r'/web/image/(\d+)', image_url)[1]))
                self.assertEqual((attachment.res_model, attachment.res_id), ('mailing.mailing', mailing.id))

        # The source is read from the parsed HTML: here, its id is written as character references.
        encoded_id = ''.join(f'&#{ord(digit)};' for digit in str(product.id))
        mailings.write({'body_html': f'<img src="/web/image/product.template/{encoded_id}/image_1024">'})
        for mailing in mailings:
            attachment = self.env['ir.attachment'].browse(int(re.search(r'/web/image/(\d+)', mailing.body_html)[1]))
            self.assertEqual((attachment.res_model, attachment.res_id), ('mailing.mailing', mailing.id))

        # A link to the image or a resized image is not a product image source.
        body = f'<div><a href="{url}">Link</a><img src="{url}/100x100"></div>'
        mailings.write({'body_html': body})
        for mailing in mailings:
            self.assertEqual(mailing.body_html, body)
