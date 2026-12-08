from odoo.tests import HttpCase


class TestWebsiteCustomersControllers(HttpCase):

    def test_no_results_status_code(self):
        response = self.url_open("/customers?search=aaaaaaaaaaaaa")
        self.assertEqual(response.status_code, 404)
        self.assertIn('No results found for "<span>aaaaaaaaaaaaa</span>"', response.text)
