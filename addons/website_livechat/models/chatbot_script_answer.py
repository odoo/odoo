# Part of Odoo. See LICENSE file for full copyright and licensing details.

from urllib.parse import urlsplit

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools.urls import urljoin


class ChatbotScriptAnswer(models.Model):
    _inherit = "chatbot.script.answer"

    redirect_record_ref = fields.Reference(
        selection="_selection_redirect_record_ref", string="Redirect Page",
        help="The visitor will be redirected to the website page of this record upon clicking the option. "
             "Takes precedence over the redirect link.")

    @api.model
    def _selection_redirect_record_ref(self):
        located_mixin = self.env.registry["website.located.mixin"]
        searchable_mixin = self.env.registry["website.searchable.mixin"]
        model_names = [
            name for name, model_cls in self.env.registry.items()
            if not model_cls._abstract and not model_cls._transient
            and issubclass(model_cls, located_mixin) and issubclass(model_cls, searchable_mixin)
            and model_cls._compute_website_url is not located_mixin._compute_website_url
        ]
        # sudo - ir.model: livechat managers can read models names to pick a record
        return [(model.model, model.name) for model in self.env["ir.model"].sudo().search([("model", "in", model_names)])]

    @api.constrains("redirect_record_ref")
    def _check_redirect_record_ref_published(self):
        if unpublished := self.filtered(
            lambda answer: answer.redirect_record_ref
            and "is_published" in answer.redirect_record_ref._fields
            and not answer.redirect_record_ref.is_published,
        ):
            raise ValidationError(self.env._(
                "The following pages must be published to be used as chatbot redirection:\n%(pages)s",
                pages="\n".join(f"- {answer.redirect_record_ref.display_name}" for answer in unpublished),
            ))

    def _get_redirect_record_sudo(self):
        """Return the redirect record, or its copy on the current website if it is a generic page edited there."""
        self.ensure_one()
        # sudo - website.searchable.mixin: visitor can be redirected to records linked by the chatbot
        record_sudo = self.sudo().redirect_record_ref
        website_id = self.env.context.get("website_id") or self.env.context.get("host_id")
        if website_id and record_sudo and record_sudo._name == "website.page" and record_sudo.exists() and not record_sudo.website_id:
            return record_sudo.search([("key", "=", record_sudo.key), ("website_id", "=", website_id)], limit=1) or record_sudo
        return record_sudo

    def _get_redirect_record_warning(self):
        """Return why visitors cannot see the redirect record, or an empty string if they can."""
        record_sudo = self._get_redirect_record_sudo()
        if not record_sudo:
            return ""
        model = self.env["ir.model"]._get(record_sudo._name).name
        # The reference is kept when the record is deleted, so that the chatbot manager is warned.
        if not record_sudo.exists():
            return self.env._("%(model)s was deleted", model=model)
        if "active" in record_sudo and not record_sudo.active:
            return self.env._('%(model)s "%(record)s" is archived', model=model, record=record_sudo.display_name)
        if "is_published" in record_sudo and not record_sudo.is_published:
            return self.env._('%(model)s "%(record)s" is unpublished', model=model, record=record_sudo.display_name)
        return ""

    def _get_redirect_link(self):
        record_sudo = self._get_redirect_record_sudo()
        # The website fields disappear when the module adding them to the model is uninstalled (e.g. website_sale).
        if not record_sudo or "website_url" not in record_sudo or self._get_redirect_record_warning():
            return super()._get_redirect_link()

        # Shared records use the visitor's website; links must remain absolute for embedded livechat
        is_shared = "website_id" not in record_sudo or not record_sudo.website_id
        website = self.env.website or self.env["website"].browse(self.env.context.get("host_id"))
        if is_shared and website:
            # some records have an absolute website_url (e.g. knowledge.article), only keep its relative part
            relative_url = urlsplit(record_sudo.website_url)._replace(scheme="", netloc="").geturl()
            return urljoin(website.get_base_url(), relative_url)
        return record_sudo.website_absolute_url
