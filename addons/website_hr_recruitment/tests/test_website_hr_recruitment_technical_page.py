from odoo.tests import tagged
from odoo.addons.website.tests.test_website_technical_page import TestWebsiteTechnicalPage


@tagged("post_install", "-at_install")
class TestWebsiteHrRecruitmentTechnicalPage(TestWebsiteTechnicalPage):

    def test_load_website_hr_recruitment_technical_pages(self):
        """The /jobs technical page loads without error."""
        self._validate_routes(["/jobs"])
