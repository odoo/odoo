from odoo import http
from odoo.http import request


class GymMembershipPortal(http.Controller):
    @http.route("/my/gym-memberships", type="http", auth="user", website=True)
    def portal_my_gym_memberships(self, **kwargs):
        memberships = request.env["gym.membership"].search(
            [], order="start_date desc, id desc"
        )
        return request.render(
            "gym_membership.portal_my_memberships",
            {
                "memberships": memberships,
                "page_name": "gym_memberships",
            },
        )
