from odoo import models

from .. import guard, ingress
from .purchase_order_line import OPERATION


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    def write(self, vals):
        if ingress.is_agent(self.env.user) and isinstance(vals, dict) and "order_line" in vals:
            headers = guard.request_headers(OPERATION)

            def refuse():
                guard.reject(OPERATION, "unsupported_order_update", headers=headers)

            # A nested edit must represent exactly the action checked by the
            # line adapter. Later commands must not mutate the authorized total.
            commands = vals["order_line"]
            if len(self) != 1 or set(vals) != {"order_line"} or not isinstance(commands, (list, tuple)) or len(commands) != 1:
                refuse()
            command = commands[0]
            if (not isinstance(command, (list, tuple)) or len(command) != 3
                    or type(command[0]) is not int or command[0] != 1
                    or type(command[1]) is not int or command[1] <= 0
                    or not isinstance(command[2], dict)):
                refuse()
            self.check_access("write")
            self.check_access("read")
            if command[1] not in self.order_line.ids:
                refuse()
        return super().write(vals)
