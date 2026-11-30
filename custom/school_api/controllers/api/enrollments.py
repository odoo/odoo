from odoo import http
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.http import request

from .common import error_response, json_response, parse_bool, parse_int


class EnrollmentApiController(http.Controller):

    @http.route(
        "/api/v1/enrollments",
        type="http", auth="bearer", methods=["GET"], csrf=False,
    )
    def list_enrollments(self, student_id=None, status=None, limit="20", offset="0", **kw):
        sid = None
        if student_id is not None:
            sid = parse_int(student_id)
            if sid is None:
                return error_response("bad_request", "'student_id' must be an integer.", 400)

        try:
            result = request.env["school.api.service"].search_enrollments(
                student_id=sid, status=status, limit=limit, offset=offset,
            )
        except AccessError:
            return error_response("forbidden", "You are not allowed to read enrollments.", 403)
        return json_response(result)

    @http.route(
        "/api/v1/enrollments",
        type="http", auth="bearer", methods=["POST"], csrf=False,
    )
    def create_enrollment(self, **kw):
        # Accept a JSON body first, then fall back to form fields.
        body = request.httprequest.get_json(silent=True) or {}
        if not isinstance(body, dict):
            return error_response("bad_request", "Request body must be a JSON object.", 400)

        student_id = parse_int(body.get("student_id", kw.get("student_id")))
        class_section_id = parse_int(
            body.get("class_section_id", kw.get("class_section_id"))
        )
        if student_id is None or class_section_id is None:
            return error_response(
                "bad_request",
                "'student_id' and 'class_section_id' are required integers.",
                400,
            )

        # Auto-approval skips the draft step, so restrict it to administrators.
        auto_approve = parse_bool(body.get("auto_approve", kw.get("auto_approve")))
        if auto_approve and not request.env.user.has_group(
            "school_management.group_school_admin"
        ):
            return error_response(
                "forbidden",
                "Only university administrators can auto-approve enrollments.",
                403,
            )

        try:
            data = request.env["school.api.service"].create_enrollment(
                student_id, class_section_id, auto_approve=auto_approve,
            )
        except AccessError:
            return error_response("forbidden", "You are not allowed to create enrollments.", 403)
        except (ValidationError, UserError) as exc:
            # A failed write can leave the cursor transaction aborted; roll
            # back before building the response.
            request.env.cr.rollback()
            return error_response("validation_error", str(exc), 400)

        return json_response(data, status=201)
