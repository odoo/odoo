import datetime
import json

from odoo.exceptions import ValidationError
from odoo.tests import HttpCase, TransactionCase, tagged
from odoo.tests.common import new_test_user


@tagged("post_install", "-at_install")
class TestApiService(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.student = cls.env["university.student"].create({
            "name": "API Test Student",
            "student_id": "API-TEST-001",
            "email": "api.test@example.com",
        })

    def test_student_payload(self):
        payload = self.env["school.api.service"].student_payload(self.student)
        self.assertEqual(payload["id"], self.student.id)
        self.assertEqual(payload["student_id"], "API-TEST-001")
        self.assertEqual(payload["name"], "API Test Student")

    def test_search_students_returns_paging_meta(self):
        result = self.env["school.api.service"].search_students(query="API Test", limit=10)
        self.assertEqual(result["limit"], 10)
        self.assertEqual(result["offset"], 0)
        self.assertIn(self.student.id, [item["id"] for item in result["items"]])

    def test_search_students_clamps_limit(self):
        result = self.env["school.api.service"].search_students(limit=10_000)
        self.assertLessEqual(result["limit"], 100)

    def test_create_enrollment_unknown_student(self):
        with self.assertRaises(ValidationError):
            self.env["school.api.service"].create_enrollment(999999999, 999999999)


@tagged("post_install", "-at_install")
class TestApiRoutes(HttpCase):

    def _bearer_headers(self, login):
        user = new_test_user(
            self.env, login=login, groups="school_management.group_school_admin",
        )
        key = self.env["res.users.apikeys"].with_user(user)._generate(
            "rpc", "api-test", datetime.datetime.now() + datetime.timedelta(days=1),
        )
        return {"Authorization": "Bearer %s" % key}

    def test_list_students_without_key_returns_401(self):
        res = self.url_open("/api/v1/students")
        self.assertEqual(res.status_code, 401)

    def test_list_students_with_key(self):
        self.env["university.student"].create({
            "name": "Route Test Student",
            "student_id": "API-ROUTE-001",
        })
        res = self.url_open("/api/v1/students", headers=self._bearer_headers("api_reader"))
        self.assertEqual(res.status_code, 200)
        body = json.loads(res.text)
        self.assertIn("items", body)
        self.assertIn("total", body)

    def test_get_unknown_student_returns_404(self):
        res = self.url_open(
            "/api/v1/students/999999999", headers=self._bearer_headers("api_reader_404"),
        )
        self.assertEqual(res.status_code, 404)

    def test_create_enrollment_bad_payload_returns_400(self):
        res = self.url_open(
            "/api/v1/enrollments",
            json={"student_id": "not-an-int"},
            headers=self._bearer_headers("api_writer"),
            method="POST",
        )
        self.assertEqual(res.status_code, 400)

    def test_auto_approve_requires_admin(self):
        user = new_test_user(self.env, login="api_plain_user", groups="base.group_user")
        key = self.env["res.users.apikeys"].with_user(user)._generate(
            "rpc", "api-test", datetime.datetime.now() + datetime.timedelta(days=1),
        )
        res = self.url_open(
            "/api/v1/enrollments",
            json={"student_id": 1, "class_section_id": 1, "auto_approve": True},
            headers={"Authorization": "Bearer %s" % key},
            method="POST",
        )
        self.assertEqual(res.status_code, 403)
