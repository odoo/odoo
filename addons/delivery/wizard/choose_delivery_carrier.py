# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models
from odoo.exceptions import UserError


class ChooseDeliveryCarrier(models.TransientModel):
    _name = "choose.delivery.carrier"
    _description = "Delivery Method Selection Wizard"

    def _get_default_weight_uom(self):
        return self.env["product.template"]._get_weight_uom_name_from_ir_config_parameter()

    order_id = fields.Many2one(comodel_name="sale.order", ondelete="cascade", required=True)
    partner_id = fields.Many2one(
        comodel_name="res.partner", related="order_id.partner_id", required=True
    )
    carrier_id = fields.Many2one(
        string="Delivery Method",
        comodel_name="delivery.carrier",
        ui_domain="[('id', 'in', available_carrier_ids)]",
        required=True,
    )
    rate_ids = fields.One2many(
        string="Rates", comodel_name="choose.delivery.carrier.rate", inverse_name="wizard_id"
    )
    delivery_type = fields.Selection(related="carrier_id.delivery_type")
    delivery_price = fields.Float()
    display_price = fields.Float(string="Cost", readonly=True)
    currency_id = fields.Many2one(comodel_name="res.currency", related="order_id.currency_id")
    company_id = fields.Many2one(comodel_name="res.company", related="order_id.company_id")
    available_carrier_ids = fields.Many2many(
        string="Available Carriers",
        comodel_name="delivery.carrier",
        compute="_compute_available_carrier",
    )
    invoicing_message = fields.Text(compute="_compute_invoicing_message")
    delivery_message = fields.Text(readonly=True)
    total_weight = fields.Float(
        string="Total Order Weight", related="order_id.shipping_weight", readonly=False
    )
    weight_uom_name = fields.Char(default=_get_default_weight_uom, readonly=True)
    is_loading_prices = fields.Boolean(default=False)
    show_delivery_rates_button = fields.Integer("Number of carriers", compute="_compute_show_delivery_rates_button")

    @api.onchange("carrier_id")
    def _onchange_carrier_id(self):
        self._retrieve_delivery_rate()

    @api.onchange("total_weight")
    def _onchange_total_weight(self):
        self._retrieve_delivery_rate()  # The rates cached for the previous weight are not used

    @api.onchange("order_id")
    def _onchange_order_id(self):
        # In-house delivery price will compute on each carrier change so no need to
        # recompute here
        if (
            self.carrier_id
            and self.order_id.delivery_set
            and self.delivery_type != "in_house"
        ):
            vals = self._get_carrier_delivery_rate(self.carrier_id)
            self._set_delivery_vals(vals)
            if vals.get("error_message"):
                warning = {
                    "title": self.env._("%(carrier)s Error", carrier=self.carrier_id.name),
                    "message": vals["error_message"],
                    "type": "notification",
                }
                return {"warning": warning}

    @api.depends("carrier_id")
    def _compute_invoicing_message(self):
        self.ensure_one()
        self.invoicing_message = ""

    @api.depends("partner_id")
    def _compute_available_carrier(self):
        for rec in self:
            carriers = self.env["delivery.carrier"].search(
                self.env["delivery.carrier"]._check_company_domain(rec.order_id.company_id)
            )
            rec.available_carrier_ids = (
                carriers.available_carriers(rec.order_id.partner_shipping_id, rec.order_id)
                if rec.partner_id
                else carriers
            )

    @api.depends("available_carrier_ids", "rate_ids.carrier_id", "rate_ids.weight", "total_weight")
    def _compute_show_delivery_rates_button(self):
        for wizard in self:
            wizard.show_delivery_rates_button = len(wizard.available_carrier_ids) > 1 and any(
                not wizard._get_rate(carrier) for carrier in wizard.available_carrier_ids
            )

    def _set_delivery_vals(self, delivery_vals):
        self.ensure_one()

        if "display_price" in delivery_vals:
            self.delivery_message = delivery_vals["delivery_message"]
            self.delivery_price = delivery_vals["delivery_price"]
            self.display_price = delivery_vals["display_price"]

    def _handle_delivery_vals(self, delivery_vals):
        if delivery_vals.get("error_message"):
            raise UserError(delivery_vals.get("error_message"))

        self._set_delivery_vals(delivery_vals)

    def update_price(self):
        vals = self._get_carrier_delivery_rate(self.carrier_id)
        self._handle_delivery_vals(vals)
        return {
            "name": self.env._("Add a delivery method"),
            "type": "ir.actions.act_window",
            "view_mode": "form",
            "res_model": "choose.delivery.carrier",
            "res_id": self.id,
            "target": "new",
            "context": vals,
        }

    def _get_carrier_delivery_rate(self, carrier):
        self.ensure_one()

        try:
            vals = carrier.with_context(order_weight=self.total_weight).rate_shipment(
                self.order_id
            )
            if vals.get("success"):
                return {
                    "delivery_message": vals.get("warning_message", False),
                    "delivery_price": vals["price"],
                    "display_price": vals["carrier_price"],
                    "no_rate": vals.get("no_rate", False),
                }
            return {"error_message": vals["error_message"]}
        except Exception as e:  # noqa: BLE001
            return {"error_message": e.args[0]}

    def _retrieve_delivery_rate(self):
        self.ensure_one()

        delivery_vals = {}
        if rate := self._get_rate(self.carrier_id):
            delivery_vals = rate._get_delivery_vals()
        elif self.carrier_id:
            delivery_vals = self._get_carrier_delivery_rate(self.carrier_id)

        self._handle_delivery_vals(delivery_vals)

    def _get_rate(self, carrier):
        """Return the cached rate of the carrier if it was computed for the current weight.

        The weights are compared exactly since the rate stores the wizard's own value.
        """
        self.ensure_one()
        return self.rate_ids.filtered(
            lambda r: r.carrier_id == carrier and r.weight == self.total_weight
        )

    def button_confirm(self):
        self.order_id.set_delivery_line(self.carrier_id, self.delivery_price)
        self.order_id.write({
            "recompute_delivery_price": False,
            "delivery_message": self.delivery_message,
        })

    def load_carrier_rate(self, carrier_id):
        """Fetch and cache the rate of a carrier, called once per carrier by "Get all rates"."""
        self.ensure_one()
        rate = self.rate_ids.filtered(lambda r: r.carrier_id.id == carrier_id)
        if not rate:
            rate = self.env["choose.delivery.carrier.rate"].create({
                "wizard_id": self.id,
                "carrier_id": carrier_id,
            })
        rate._fetch()
