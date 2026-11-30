from odoo import http
from odoo.exceptions import AccessError
from odoo.http import request

from .common import error_response, json_response


class StudentApiController(http.Controller):
    """Read endpoints for university.student.

    auth='bearer' means the caller sends
        Authorization: Bearer <api-key>
    and no session cookie is required. The request still runs in
    request.env, so ACLs and record rules apply to the key's owner.
    """

    @http.route(
        "/api/v1/students",
        type="http", auth="bearer", methods=["GET"], csrf=False,
    )
    def list_students(self, q=None, status=None, limit="20", offset="0", **kw):
        try:
            result = request.env["school.api.service"].search_students(
                query=q, status=status, limit=limit, offset=offset,
            )
        except AccessError:
            return error_response("forbidden", "You are not allowed to read students.", 403)
        return json_response(result)

    @http.route(
        "/api/v1/students/<int:student_id>",
        type="http", auth="bearer", methods=["GET"], csrf=False,
    )
    def get_student(self, student_id, **kw):
        student = request.env["university.student"].browse(student_id).exists()
        if not student:
            return error_response("not_found", "Student %s was not found." % student_id, 404)
        try:
            student.check_access("read")
        except AccessError:
            return error_response("forbidden", "You are not allowed to read this student.", 403)
        return json_response(request.env["school.api.service"].student_payload(student))

    @http.route(
        "/api/v1/students/<int:student_id>/enrollments",
        type="http", auth="bearer", methods=["GET"], csrf=False,
    )
    def list_student_enrollments(self, student_id, status=None, limit="20", offset="0", **kw):
        student = request.env["university.student"].browse(student_id).exists()
        if not student:
            return error_response("not_found", "Student %s was not found." % student_id, 404)
        try:
            result = request.env["school.api.service"].search_enrollments(
                student_id=student.id, status=status, limit=limit, offset=offset,
            )
        except AccessError:
            return error_response("forbidden", "You are not allowed to read enrollments.", 403)
        return json_response(result)
