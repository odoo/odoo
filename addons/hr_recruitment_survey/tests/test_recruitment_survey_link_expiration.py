from odoo.tests import TransactionCase, tagged

from odoo.addons.hr_recruitment_survey.tests.recruitment_survey_common import (
    RecruitmentSurveyCommon,
)


@tagged('-at_install', 'post_install')
class TestRecruitmentSurveyLinkExpiration(RecruitmentSurveyCommon):
    """
    Links to surveys should expire, and not be accessible anymore in some
    specific cases.
    This suite tests all the cases where surveys should automatically expire.
    """

    def _is_survey_closed(self, survey_url: str) -> bool:
        survey_closed_text = (
            "This survey is now closed. Thank you for your interest!"
        )
        res = self.url_open(survey_url)
        self.assertEqual(
            res.status_code,
            200,
            f"url_open did not succeed for survey url at {survey_url}",
        )
        return survey_closed_text in res.content.decode('utf-8')


    def test_unlink_expires_survey(self) -> None:
        survey_url = self._send_new_survey_and_get_url()
        self.assertFalse(self._is_survey_closed(survey_url))
        self.test_applicant.unlink()
        self.assertTrue(
            self._is_survey_closed(survey_url),
            "Deleting an applicant should expire its surveys",
        )


