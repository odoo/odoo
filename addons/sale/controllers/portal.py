# Part of Odoo. See LICENSE file for full copyright and licensing details.

import binascii

from odoo import SUPERUSER_ID, fields, http
from odoo.exceptions import AccessError, MissingError, ValidationError
from odoo.fields import Command
from odoo.http import request

from odoo.addons.payment import utils as payment_utils
from odoo.addons.payment.controllers import portal as payment_portal
from odoo.addons.portal.controllers.portal import pager as portal_pager


class CustomerPortal(payment_portal.PaymentPortal):
    def _prepare_portal_counter_values(self, counter):
        partner = self.env.user.partner_id
        if counter == "quotation_count":
            return "sale.order", self._prepare_quotations_domain(partner), "read"
        if counter == "order_count":
            return "sale.order", self._prepare_orders_domain(partner), "read"
        return super()._prepare_portal_counter_values(counter)

    def _prepare_quotations_domain(self, partner):
        return [
            ("partner_id", "child_of", [partner.commercial_partner_id.id]),
            ("state", "=", "sent"),
        ]

    def _prepare_orders_domain(self, partner):
        return [
            ("partner_id", "child_of", [partner.commercial_partner_id.id]),
            ("state", "=", "sale"),
        ]

    def _get_sale_searchbar_sortings(self):
        return {"date": {"label": self.env._("Order Date"), "order": "date_order desc"}}

    def _prepare_sale_portal_rendering_values(
        self,
        page=1,
        date_begin=None,
        date_end=None,
        sortby=None,
        quotation_page=False,
        **kwargs,  # noqa: ARG002
    ):
        SaleOrder = self.env["sale.order"]

        if not sortby:
            sortby = "date"

        partner = self.env.user.partner_id
        values = self._prepare_portal_layout_values()

        if quotation_page:
            url = "/my/quotes"
            domain = self._prepare_quotations_domain(partner)
        else:
            url = "/my/orders"
            domain = self._prepare_orders_domain(partner)

        searchbar_sortings = self._get_sale_searchbar_sortings()

        sort_order = searchbar_sortings[sortby]["order"]

        if date_begin and date_end:
            domain += [("create_date", ">", date_begin), ("create_date", "<=", date_end)]

        url_args = {"date_begin": date_begin, "date_end": date_end}

        if len(searchbar_sortings) > 1:
            url_args["sortby"] = sortby

        pager_values = portal_pager(
            url=url,
            total=SaleOrder.search_count(domain) if SaleOrder.has_access("read") else 0,
            page=page,
            step=self._items_per_page,
            url_args=url_args,
        )
        orders = (
            SaleOrder.search(
                domain, order=sort_order, limit=self._items_per_page, offset=pager_values["offset"]
            )
            if SaleOrder.has_access("read")
            else SaleOrder
        )

        values.update({
            "date": date_begin,
            "quotations": orders.sudo() if quotation_page else SaleOrder,
            "orders": orders.sudo() if not quotation_page else SaleOrder,
            "page_name": "quote" if quotation_page else "order",
            "pager": pager_values,
            "default_url": url,
        })

        if len(searchbar_sortings) > 1:
            values.update({"sortby": sortby, "searchbar_sortings": searchbar_sortings})

        return values

    # Two following routes cannot be readonly because of the call to `_portal_ensure_token` on all
    # displayed orders, to assign an access token (triggering a sql update on flush)
    @http.route(
        ["/my/quotes", "/my/quotes/page/<int:page>"], type="http", auth="user", website=True
    )
    def portal_my_quotes(self, **kwargs):
        values = self._prepare_sale_portal_rendering_values(quotation_page=True, **kwargs)
        request.session["my_quotations_history"] = values["quotations"].ids[:100]
        return request.render("sale.portal_my_quotations", values)

    @http.route(
        ["/my/orders", "/my/orders/page/<int:page>"], type="http", auth="user", website=True
    )
    def portal_my_orders(self, **kwargs):
        values = self._prepare_sale_portal_rendering_values(quotation_page=False, **kwargs)
        request.session["my_orders_history"] = values["orders"].ids[:100]
        return request.render("sale.portal_my_orders", values)

    # ------------------------------------------------------------
    # My Order
    # ------------------------------------------------------------
    def _sale_order_get_page_view_values(
        self, order_sudo, access_token, values, history_session_key, **kwargs
    ):
        return self._get_page_view_values(
            order_sudo, access_token, values, history_session_key, False, **kwargs
        )

    @http.route(["/my/orders/<int:order_id>"], type="http", auth="public", website=True)
    def portal_order_page(
        self,
        order_id,
        report_type=None,
        access_token=None,
        message=False,
        download=False,
        payment_amount=None,
        payment_token=None,
        amount_selection=None,
        **kw,
    ):
        try:
            order_sudo = self._document_check_access(
                "sale.order", order_id, access_token=access_token
            )
        except (AccessError, MissingError):
            return request.redirect("/my")

        payment_amount = self._cast_as_float(payment_amount)
        prepayment_amount = order_sudo._get_prepayment_required_amount()
        if (
            payment_amount
            and payment_amount < prepayment_amount
            and order_sudo.state != "sale"
            and not payment_utils.check_access_token(payment_token, order_sudo.id, payment_amount)
        ):
            raise MissingError(self.env._("The amount is lower than the prepayment amount."))

        advantage_tax_excl, advantage_tax_incl = order_sudo._get_advantages()

        if report_type in ("html", "pdf", "text"):
            return self._show_report(
                model=order_sudo,
                report_type=report_type,
                report_ref="sale.action_report_saleorder",
                download=download,
            )

        # If the route is fetched from the link previewer avoid triggering that quotation is viewed.
        is_link_preview = request.httprequest.headers.get("Odoo-Link-Preview")
        if (
            self.env.user.share
            and access_token
            and is_link_preview != "True"
            and order_sudo.state in ["draft", "sent"]
        ):
            # If a public/portal user accesses the order which is in draft or sent state with the
            # access token. Log a note on the chatter.
            today = fields.Date.today().isoformat()
            session_obj_date = request.session.get("view_quote_%s" % order_sudo.id)
            if session_obj_date != today:
                # store the date as a string in the session to allow serialization
                request.session["view_quote_%s" % order_sudo.id] = today
                # The "Quotation viewed by customer" log note is an information
                # dedicated to the salesman and shouldn't be translated in the customer/website lgg
                context = {
                    "lang": order_sudo.user_id.partner_id.lang
                    or order_sudo.company_id.partner_id.lang
                }
                author = (
                    order_sudo.partner_id
                    if self.env.user._is_public()
                    else self.env.user.partner_id
                )
                msg = self.env._("Quotation viewed by customer %s", author.name)
                del context
                order_sudo.with_user(SUPERUSER_ID).message_post(
                    body=msg, message_type="notification", subtype_xmlid="sale.mt_order_viewed"
                )

        backend_url = f"/odoo/action-{order_sudo._get_portal_return_action().id}/{order_sudo.id}"
        prepayment_available = order_sudo.prepayment_percent and order_sudo.prepayment_percent < 1.0
        values = {
            "sale_order": order_sudo.with_context(lang=order_sudo._get_lang()),
            "product_documents": order_sudo._get_product_documents(),
            "message": message,
            "report_type": "html",
            "backend_url": backend_url,
            "res_company": order_sudo.company_id,  # Used to display correct company logo
            "payment_amount": payment_amount,
            "prepayment_available": prepayment_available,
            "advantage_tax_excl": advantage_tax_excl,
            "advantage_tax_incl": advantage_tax_incl,
        }

        # Payment values
        if order_sudo._has_to_be_paid() or (payment_amount and not order_sudo.is_expired):
            if payment_amount and (
                order_sudo.currency_id.compare_amounts(prepayment_amount, payment_amount)
                or order_sudo.currency_id.compare_amounts(order_sudo.amount_to_pay, payment_amount)
            ):
                # If requested amount is different from total/down payment %, force the payment of
                # the requested amount, without displaying the choice of down payment/full amount.
                prepayment_available = False
                values["from_payment_link"] = True
                values["prepayment_available"] = False

            values.update(
                self._get_payment_values(
                    order_sudo,
                    is_down_payment=self._determine_is_down_payment(
                        order_sudo, amount_selection, payment_amount
                    ),
                    payment_amount=payment_amount,
                    prepayment_available=prepayment_available,
                )
            )
        else:
            values["payment_amount"] = None

        if order_sudo.state in ("draft", "sent", "cancel"):
            history_session_key = "my_quotations_history"
        else:
            history_session_key = "my_orders_history"

        values = self._sale_order_get_page_view_values(
            order_sudo, access_token, values, history_session_key, **kw
        )

        return request.render("sale.sale_order_portal_template", values)

    def _determine_is_down_payment(self, order_sudo, amount_selection, payment_amount):
        """Determine whether the current payment is a down payment.

        :param sale.order order_sudo: The sales order being paid.
        :param str amount_selection: The amount selection specified in the payment link.
        :param float payment_amount: The amount suggested in the payment link.
        :return: Whether the current payment is a down payment.
        :rtype: bool
        """
        if amount_selection == "down_payment":  # The customer chose to pay a down payment.
            is_down_payment = True
        elif amount_selection == "full_amount":  # The customer chose to pay the full amount.
            is_down_payment = False
        else:  # No choice has been specified yet.
            is_down_payment = (
                order_sudo.prepayment_percent < 1.0
                if payment_amount is None
                else payment_amount < order_sudo.amount_to_pay
            )
        return is_down_payment

    def _get_payment_values(
        self,
        order_sudo,
        is_down_payment=False,
        payment_amount=None,
        prepayment_available=False,
        **kwargs,
    ):
        """Return the payment-specific QWeb context values.

        :param sale.order order_sudo: The sales order being paid.
        :param bool is_down_payment: Whether the current payment is a down payment.
        :param float payment_amount: The amount suggested in the payment link.
        :param bool prepayment_available: Whether pre-payment is allowed
        :param dict kwargs: Forwarded to underlying methods
        :return: The payment-specific values.
        :rtype: dict
        """
        company = order_sudo.company_id
        currency = order_sudo.currency_id

        if is_down_payment:
            if payment_amount and payment_amount < order_sudo.amount_to_pay:
                amount = payment_amount
            else:
                amount = order_sudo._get_prepayment_required_amount()
        elif payment_amount:
            amount = payment_amount
        elif order_sudo.state == "sale":
            amount = order_sudo.amount_total
        else:
            amount = currency.round(order_sudo.amount_to_pay - order_sudo.amount_paid)
        payment_options_context = CustomerPortal._get_order_payment_options_context(
            self, order_sudo, amount
        )
        partner_sudo = self.env["res.partner"].sudo().browse(payment_options_context["partner_id"])

        # Prepare the portal page values
        company_mismatch = not payment_portal.PaymentPortal._can_partner_pay_in_company(
            partner_sudo, company
        )
        portal_page_values = {
            "company_mismatch": company_mismatch,
            "expected_company": company,
            "payment_amount": payment_amount,
        }

        # Prepare the payment form values
        payment_form_values = self._prepare_payment_form_values(
            **(kwargs | payment_options_context)
        )
        payment_form_values["show_amount_input"] = not payment_amount and not prepayment_available

        payment_context = {
            "amount": amount,
            "currency": currency,
            "partner_id": partner_sudo.id,
            "transaction_route": order_sudo.get_portal_url(suffix="/transaction"),
            "landing_route": order_sudo.get_portal_url(),
            "access_token": order_sudo._portal_ensure_token(),
        }
        return {
            **portal_page_values,
            **payment_form_values,
            **payment_context,
            **self._get_extra_payment_form_values(**kwargs),
        }

    def _get_order_payment_options_context(self, order_sudo, amount):
        """Return the payment context from which the available payment options of an order are
        computed.

        The order pages and the order transaction routes use this context, so the transaction
        routes accept the same payment options that the pages show.

        Like `_get_payment_values`, call this method unbound: the `website_sale` controllers that
        use it do not inherit from `CustomerPortal`. To add a filter, override
        `_get_payment_options_context` or `payment.provider._find_available_providers`.

        :param sale.order order_sudo: The sales order to pay.
        :param float amount: The amount to pay.
        :return: The kwargs of `_get_available_payment_options`.
        :rtype: dict
        """
        logged_in = not self.env.user._is_public()
        partner_sudo = self.env.user.partner_id if logged_in else order_sudo.partner_id
        return {
            **self._get_payment_options_context(
                order_sudo.company_id.id, partner_sudo.id, amount, order_sudo.currency_id.id
            ),
            "sale_order_id": order_sudo.id,
        }

    @http.route(["/my/orders/<int:order_id>/accept"], type="jsonrpc", auth="public", website=True)
    def portal_quote_accept(self, order_id, access_token=None, name=None, signature=None):
        # get from query string if not on json param
        access_token = access_token or request.httprequest.args.get("access_token")
        try:
            order_sudo = self._document_check_access(
                "sale.order", order_id, access_token=access_token
            )
        except (AccessError, MissingError):
            return {"error": self.env._("Invalid order.")}

        if not order_sudo._has_to_be_signed():
            return {
                "error": self.env._("The order is not in a state requiring customer signature.")
            }
        if not signature:
            return {"error": self.env._("Signature is missing.")}

        try:
            order_sudo.write({
                "signed_by": name,
                "signed_on": fields.Datetime.now(),
                "signature": signature,
            })
            # flush now to make signature data available to PDF render request
            self.env.cr.flush()
        except (TypeError, binascii.Error):
            return {"error": self.env._("Invalid signature data.")}

        if not order_sudo._has_to_be_paid():
            order_sudo.with_context(sale_include_signature=True)._validate_order()

        pdf = (
            self
            .env["ir.actions.report"]
            .sudo()
            .with_context(sale_include_signature=True)
            ._render_qweb_pdf("sale.action_report_saleorder", [order_sudo.id])[0]
        )

        order_sudo.message_post(
            attachments=[("%s.pdf" % order_sudo.name, pdf)],
            author_id=(
                order_sudo.partner_id.id
                if self.env.user._is_public()
                else self.env.user.partner_id.id
            ),
            body=self.env._("Order signed by %s", name),
            message_type="auto_comment",
            subtype_xmlid="mail.mt_comment",
        )

        query_string = "&message=sign_ok"
        if order_sudo._has_to_be_paid():
            query_string += "&allow_payment=yes"
        return {
            "force_refresh": True,
            "redirect_url": order_sudo.get_portal_url(query_string=query_string),
        }

    @http.route(
        ["/my/orders/<int:order_id>/decline"],
        type="http",
        auth="public",
        methods=["POST"],
        website=True,
    )
    def portal_quote_decline(self, order_id, access_token=None, decline_message=None, **kwargs):  # noqa: ARG002
        try:
            order_sudo = self._document_check_access(
                "sale.order", order_id, access_token=access_token
            )
        except (AccessError, MissingError):
            return request.redirect("/my")

        if order_sudo._has_to_be_signed() and decline_message:
            order_sudo._action_cancel()
            # The currency is manually cached while in a sudoed environment to prevent an
            # AccessError. The state of the Sales Order is a dependency of
            # `untaxed_amount_to_invoice`, which is a monetary field. They require the currency to
            # ensure the values are saved in the correct format. However, the currency cannot be
            # read directly during the flush due to access rights, necessitating manual caching.
            order_sudo.order_line.currency_id  # noqa: B018

            order_sudo.message_post(
                author_id=(
                    order_sudo.partner_id.id
                    if self.env.user._is_public()
                    else self.env.user.partner_id.id
                ),
                body=decline_message,
                message_type="comment",
                subtype_xmlid="mail.mt_comment",
            )
            redirect_url = order_sudo.get_portal_url()
        else:
            redirect_url = order_sudo.get_portal_url(query_string="&message=cant_reject")

        return request.redirect(redirect_url)

    @http.route(
        "/my/orders/<int:order_id>/document/<int:document_id>",
        type="http",
        auth="public",
        replica=True,
    )
    def portal_quote_document(self, order_id, document_id, access_token):
        try:
            order_sudo = self._document_check_access(
                "sale.order", order_id, access_token=access_token
            )
        except (AccessError, MissingError):
            return request.redirect("/my")

        document = self.env["product.document"].browse(document_id).sudo().exists()
        if not document or not document.active:
            return request.redirect("/my")

        if document not in order_sudo._get_product_documents():
            return request.redirect("/my")

        return (
            self
            .env["ir.binary"]
            ._get_stream_from(document.ir_attachment_id)
            .get_response(as_attachment=True)
        )

    @http.route(["/my/orders/<int:order_id>/download_edi"], auth="public", website=True)
    def portal_my_sale_order_download_edi(self, order_id=None, access_token=None, **kwargs):  # noqa: ARG002
        """Download EDI file representation."""
        try:
            order_sudo = self._document_check_access(
                "sale.order", order_id, access_token=access_token
            )
        except (AccessError, MissingError):
            return request.redirect("/my")

        builders = order_sudo._get_edi_builders()

        # This handles only one builder for now, more can be added in the future
        # TODO: add builder choice on modal
        if len(builders) == 0:
            return request.redirect("/my")
        builder = builders[0]

        xml_content = builder._export_order(order_sudo)

        download_name = builder._export_invoice_filename(
            order_sudo
        )  # works even if it's a SO or PO

        http_headers = [
            ("Content-Type", "text/xml"),
            ("Content-Length", len(xml_content)),
            ("Content-Disposition", f"attachment; filename={download_name}"),
        ]
        return request.make_response(xml_content, headers=http_headers)


class PaymentPortal(payment_portal.PaymentPortal):
    @http.route("/my/orders/<int:order_id>/transaction", type="jsonrpc", auth="public")
    def portal_order_transaction(self, order_id, access_token, **kwargs):
        """Create a draft transaction and return its processing values.

        :param int order_id: The sales order to pay, as a `sale.order` id
        :param str access_token: The access token used to authenticate the request
        :param dict kwargs: Locally unused data passed to `_create_transaction`
        :return: The mandatory values for the processing of the transaction
        :rtype: dict
        :raise: ValidationError if the invoice id or the access token is invalid
        """
        # Check the order id and the access token
        try:
            order_sudo = self._document_check_access("sale.order", order_id, access_token)
        except MissingError:
            raise
        except AccessError:
            raise ValidationError(self.env._("The access token is invalid.")) from None

        logged_in = not self.env.user._is_public()
        partner_sudo = self.env.user.partner_id if logged_in else order_sudo.partner_invoice_id
        self._validate_transaction_kwargs(kwargs)
        kwargs.update({
            "partner_id": partner_sudo.id,
            "currency_id": order_sudo.currency_id.id,
            "sale_order_id": order_id,  # Include the SO to allow Subscriptions tokenizing the tx
        })
        payment_options_context = CustomerPortal._get_order_payment_options_context(
            self, order_sudo, kwargs.get("amount")
        )
        self._check_payment_option(payment_options_context, **kwargs)
        tx_sudo = self._create_transaction(
            custom_create_values={"sale_order_ids": [Command.set([order_id])]}, **kwargs
        )

        return tx_sudo._get_processing_values()
