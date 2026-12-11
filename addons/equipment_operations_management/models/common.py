from odoo import fields, models, _
from odoo.exceptions import AccessError
from odoo.tools import SQL


class OperationMixin(models.AbstractModel):
    _name = "equipment.operation.mixin"
    _description = "Equipment Company and Security Helpers"
    _check_company_auto = True

    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company, index=True
    )

    def _require_group(self, group):
        if not self.env.su and not self.env.user.has_group(
            "equipment_operations_management." + group
        ):
            raise AccessError(
                _("Your equipment operations role does not permit this action.")
            )
        self.check_access("write")

    def _lock(self):
        # A revision update forces a serialization retry on an old REPEATABLE READ
        # snapshot. A row lock alone does not make later conflict searches fresh.
        self.check_access("read")
        self.flush_recordset()
        # NO KEY UPDATE stays compatible with FK KEY SHARE locks already taken
        # by new assignments/readings, avoiding a lock-upgrade deadlock.
        self.env.cr.execute(
            SQL(
                "SELECT id FROM %s WHERE id IN %s ORDER BY id FOR NO KEY UPDATE",
                SQL.identifier(self._table),
                tuple(self.ids) or (0,),
            )
        )
        self.env.cr.execute(
            SQL(
                "UPDATE %s SET lock_revision = lock_revision + 1 WHERE id IN %s",
                SQL.identifier(self._table),
                tuple(self.ids) or (0,),
            )
        )
        self.invalidate_recordset()


class ResUsers(models.Model):
    _inherit = "res.users"

    equipment_location_ids = fields.Many2many(
        "equipment.operation.location",
        string="Allowed Equipment Locations",
        groups="base.group_system",
        help="Empty means all locations in allowed companies. Managed only by system administrators.",
    )

    def write(self, vals):
        result = super().write(vals)
        if "equipment_location_ids" in vals:
            self.env.registry.clear_cache()
        return result

    equipment_lock_revision = fields.Integer(
        default=0, readonly=True, copy=False, groups="base.group_system"
    )
