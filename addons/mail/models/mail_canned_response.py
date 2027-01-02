# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models, api
from odoo.tools import LazyTranslate, html2plaintext
from odoo.tools.translate import mark_as_copy
from odoo.addons.mail.tools.discuss import Store

_lt = LazyTranslate(__name__)


class MailCannedResponse(models.Model):
    """ Canned Response: content that automatically replaces shortcuts of your
    choosing. This content can still be adapted before sending your message. """
    _name = 'mail.canned.response'
    _description = "Canned Response"
    _order = "id desc"
    _rec_name = "source"

    source = fields.Char(
        "Shortcut", required=True, index="trigram",
        copy=mark_as_copy('source'),
        help="Canned response that will automatically be substituted with longer content in your messages."
        " Type '::' followed by the name of your shortcut (e.g. ::hello) to use in your messages.",
    )
    substitution = fields.Html(
        "Substitution",
        required=True,
        help="Content that will automatically replace the shortcut of your choosing. This content can still be adapted before sending your message.",
    )
    substitution_text = fields.Text("Substitution Text", compute="_compute_substitution_text")
    last_used = fields.Datetime("Last Used", help="Last time this canned_response was used")
    group_ids = fields.Many2many(
        "res.groups",
        string="Authorized Groups",
        domain=lambda self: [("id", "in", self.env.user.all_group_ids.ids)],
        falsy_value_label=_lt("🔒 Private"),
    )
    is_shared = fields.Boolean(
        string="Determines if the canned_response is currently shared with other users",
        compute="_compute_is_shared",
        store=True,
    )
    is_editable = fields.Boolean(
        string="Determines if the canned response can be edited by the current user",
        compute="_compute_is_editable"
    )

    @api.depends("substitution")
    def _compute_substitution_text(self):
        for canned_response in self:
            canned_response.substitution_text = html2plaintext(
                canned_response.substitution, include_references=False,
            )

    @api.depends("group_ids")
    def _compute_is_shared(self):
        for canned_response in self:
            canned_response.is_shared = bool(canned_response.group_ids)

    @api.depends_context('uid')
    @api.depends("create_uid")
    def _compute_is_editable(self):
        creating, updating = self.partitioned(lambda c: not c.id)
        editable = creating._filtered_access("create") + updating._filtered_access("write")
        editable.is_editable = True
        (self - editable).is_editable = False

    @api.model_create_multi
    def create(self, vals_list):
        res = super().create(vals_list)
        res._broadcast()
        return res

    def write(self, vals):
        res = super().write(vals)
        self._broadcast()
        return res

    @api.ondelete(at_uninstall=False)
    def _unlink_broadcast(self):
        self._broadcast(delete=True)

    @api.model
    def _update_last_used(self, canned_response_ids):
        canned_response_ids = tuple(cid for cid in canned_response_ids if isinstance(cid, int))
        if not canned_response_ids:
            return
        # Avoid serialization errors since last used update is not
        # essential and should not block message post.
        self.env.cr.execute("""
            UPDATE mail_canned_response SET last_used=%(last_used)s
            WHERE id IN (
                SELECT id from mail_canned_response WHERE id IN %(ids)s
                FOR NO KEY UPDATE SKIP LOCKED
            )
        """, {
            'last_used': fields.Datetime.now(),
            'ids': canned_response_ids,
        })

    def _broadcast(self, /, *, delete=False):
        stores = Store.Stores()
        for canned_response in self:
            targets = list(canned_response.group_ids)
            for user in self.env.user | canned_response.create_uid:
                if not user.all_group_ids & canned_response.group_ids:
                    targets.append(user)
            current_stores = Store.Stores({target: stores[target] for target in targets})
            if delete:
                current_stores.delete(canned_response)
            else:
                current_stores.add(canned_response, "_store_canned_response_fields")

    def _store_canned_response_fields(self, res: Store.FieldList):
        res.extend(["source", "substitution", "last_used"])
