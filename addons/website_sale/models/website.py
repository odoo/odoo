# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
import logging
import re
from urllib.parse import parse_qsl, urlencode, urlsplit

from requests import RequestException

from odoo import SUPERUSER_ID, api, fields, models
from odoo.exceptions import MissingError
from odoo.fields import Domain
from odoo.http import request
from odoo.tools import SQL, BinaryBytes, file_open, lazy, split_every

from odoo.addons.website_sale import const

logger = logging.getLogger(__name__)


CART_SESSION_CACHE_KEY = "sale_order_id"
FISCAL_POSITION_SESSION_CACHE_KEY = "fiscal_position_id"
PRICELIST_SESSION_CACHE_KEY = "website_sale_current_pl"
PRICELIST_SELECTED_SESSION_CACHE_KEY = "website_sale_selected_pl_id"
CTA_PRIORITY_SHOP = 80


class Website(models.Model):
    _inherit = "website"
    _check_company_auto = True

    # === DEFAULT METHODS ===#

    def _default_salesteam_id(self):
        team = self.env.ref("sales_team.salesteam_website_sales", raise_if_not_found=False)
        if team and team.active:
            return team.id
        return None

    def _default_recovery_mail_template(self):
        try:
            return self.env.ref("website_sale.mail_template_sale_cart_recovery").id
        except ValueError:
            return False

    def _default_confirmation_email_template(self):
        template_id = (
            self.env["ir.config_parameter"].sudo().get_int("sale.default_confirmation_template")
        )
        default_template = template_id and self.env["mail.template"].browse(template_id).exists()
        if default_template:
            return default_template
        return self.env.ref("sale.mail_template_sale_confirmation", raise_if_not_found=False)

    # === FIELDS ===#

    salesperson_id = fields.Many2one(
        string="Salesperson", comodel_name="res.users", domain=[("share", "=", False)]
    )
    salesteam_id = fields.Many2one(
        string="Sales Team",
        comodel_name="crm.team",
        index="btree_not_null",
        ondelete="set null",
        default=_default_salesteam_id,
    )
    show_line_subtotals_tax_selection = fields.Selection(
        string="Display Product Prices",
        selection=[("tax_excluded", "Tax Excluded"), ("tax_included", "Tax Included")],
        compute="_compute_show_line_subtotals_tax_selection",
        precompute=True,
        readonly=False,
        required=True,
        store=True,
    )

    auth_signup_uninvited = fields.Selection(default="b2c")
    account_on_checkout = fields.Selection(
        string="Customer Accounts",
        selection=[
            ("optional", "Optional"),
            ("disabled", "Disabled (buy as guest)"),
            ("mandatory", "Mandatory (no guest checkout)"),
        ],
        default="optional",
    )
    cart_recovery_mail_template_id = fields.Many2one(
        string="Cart Recovery Email",
        comodel_name="mail.template",
        domain=[("model", "=", "sale.order")],
        default=_default_recovery_mail_template,
    )
    contact_us_link_url = fields.Char(string="Link URL", translate=True, default="/contactus")
    cart_abandoned_delay = fields.Float(string="Abandoned Delay", default=10.0)
    send_abandoned_cart_followup = fields.Boolean(string="Send Follow-up")
    send_abandoned_cart_email_activation_time = fields.Datetime(
        string="Time when the 'Send abandoned cart' feature was activated for emails followup.",
        compute="_compute_send_abandoned_cart_email_activation_time",
        store=True,
    )
    send_order_rating_emails = fields.Boolean(string="Request ratings", default=False)
    rating_email_delay = fields.Integer(string="Days After Order to Send Rating Email", default=5)
    rating_email_template_id = fields.Many2one(
        comodel_name="mail.template",
        domain=[("model", "=", "sale.order")],
        default=lambda self: self.env.ref(
            "website_sale.mail_template_sale_order_rating", raise_if_not_found=False
        ),
    )
    shop_page_container = fields.Selection(
        selection=[("regular", "Regular"), ("fluid", "Full-width")], default="regular"
    )
    shop_ppg = fields.Integer(string="Number of products in the grid on the shop", default=21)
    shop_ppr = fields.Integer(string="Number of grid columns on the shop", default=3)

    shop_gap = fields.Char(string="Grid-gap on the shop", default="16px", required=False)

    # Options of the checkout address form labels
    address_form_marked_fields = fields.Selection(
        selection=[("none", "None"), ("required", "Required"), ("optional", "Optional")],
        required=True,
        default="required",
    )
    address_form_label_marker = fields.Char()
    address_form_label_marker_color = fields.Char()
    address_form_label_position = fields.Selection(
        selection=[("floating", "Floating"), ("top", "Top"), ("left", "Left"), ("right", "Right")],
        required=True,
        default="floating",
    )
    address_form_label_width = fields.Char()

    shop_opt_products_design_classes = fields.Char(
        string="Shop Design Class",
        default=(
            "o_wsale_products_opt_layout_catalog o_wsale_products_opt_design_thumbs "
            "o_wsale_products_opt_name_color_regular o_wsale_products_opt_rounded_2 "
            "o_wsale_products_opt_thumb_cover o_wsale_products_opt_img_secondary_show "
            "o_wsale_products_opt_img_hover_zoom_out_light o_wsale_products_opt_has_cta "
            "o_wsale_products_opt_actions_onhover o_wsale_products_opt_has_wishlist "
            "o_wsale_products_opt_wishlist_fixed o_wsale_products_opt_has_description "
            "o_wsale_products_opt_actions_subtle o_wsale_products_opt_cc1"
        ),
        help="CSS class for shop products design",
    )

    shop_default_sort = fields.Selection(
        selection=[
            ("website_sequence asc", "Featured"),
            ("publish_date desc", "Newest Arrivals"),
            ("name asc", "Name (A-Z)"),
            ("list_price asc", "Price - Low to High"),
            ("list_price desc", "Price - High to Low"),
        ],
        required=True,
        default="website_sequence asc",
    )

    product_page_container = fields.Selection(
        selection=[("unset", "Unset"), ("regular", "Regular"), ("fluid", "Full-width")],
        default="unset",
    )

    product_page_cols_order = fields.Selection(
        selection=[("regular", "Regular order"), ("inverse", "Inverse order")],
        string="Product Page main columns order",
        default="regular",
    )

    product_page_image_layout = fields.Selection(
        selection=[("carousel", "Carousel"), ("grid", "Grid")], required=True, default="carousel"
    )
    product_page_image_width = fields.Selection(
        selection=[
            ("none", "Hidden"),
            ("33_pc", "33 %"),
            ("50_pc", "50 %"),
            ("66_pc", "66 %"),
            ("100_pc", "100 %"),
        ],
        required=True,
        default="50_pc",
    )
    product_page_image_spacing = fields.Selection(
        selection=[("none", "None"), ("small", "Small"), ("medium", "Medium"), ("big", "Big")],
        required=True,
        default="none",
    )
    product_page_image_roundness = fields.Selection(
        selection=[("none", "None"), ("small", "Small"), ("medium", "Medium"), ("big", "Big")],
        required=True,
        default="none",
    )
    product_page_image_ratio = fields.Selection(
        selection=[
            ("auto", "Auto"),
            ("21_9", "Wider (21/9)"),
            ("16_9", "Wide (16/9)"),
            ("4_3", "Landscape (4/3)"),
            ("6_5", "Horizontal (6/5)"),
            ("1_1", "Default (1/1)"),
            ("4_5", "Portrait (4/5)"),
            ("2_3", "Vertical (2/3)"),
        ],
        required=True,
        default="1_1",
    )
    product_page_image_ratio_mobile = fields.Selection(
        selection=[
            ("auto", "Auto"),
            ("21_9", "Wider (21/9)"),
            ("16_9", "Wide (16/9)"),
            ("4_3", "Landscape (4/3)"),
            ("6_5", "Horizontal (6/5)"),
            ("1_1", "Default (1/1)"),
            ("4_5", "Portrait (4/5)"),
            ("2_3", "Vertical (2/3)"),
        ],
        required=True,
        default="auto",
    )
    ecommerce_access = fields.Selection(
        selection=[("everyone", "All users"), ("logged_in", "Logged in users")],
        required=True,
        default="everyone",
    )
    product_page_grid_columns = fields.Integer(default=2)

    wishlist_opt_products_design_classes = fields.Char(
        string="Wishlist Page Design Class",
        help="CSS class for wishlist page design",
        default=(
            "o_wsale_products_opt_layout_catalog o_wsale_products_opt_design_thumbs "
            "o_wsale_products_opt_name_color_regular "
            "o_wsale_products_opt_thumb_cover o_wsale_products_opt_img_secondary_show "
            "o_wsale_products_opt_img_hover_zoom_out_light o_wsale_products_opt_has_cta "
            "o_wsale_products_opt_actions_inline o_wsale_products_opt_has_description "
            "o_wsale_products_opt_actions_promote o_wsale_products_opt_cc1 "
        ),
    )

    wishlist_grid_columns = fields.Integer(
        string="Wishlist Grid Columns",
        help="Number of columns to display on the wishlist page",
        default=5,
    )

    wishlist_mobile_columns = fields.Integer(
        string="Wishlist Mobile Columns",
        help="Number of columns to display on mobile for the wishlist page (1 or 2)",
        default=2,
    )

    wishlist_gap = fields.Char(
        string="Wishlist Grid Gap", help="Gap between products on the wishlist page", default="16px"
    )

    prevent_sale = fields.Boolean(string="Hide Add To Cart")

    prevent_sale_for = fields.Selection(
        string="Prevent Sale For",
        selection=[
            ("zero_price", "0 price products"),
            ("specific_categories", "Specific categories"),
        ],
        default="zero_price",
    )

    prevent_sale_for_categories = fields.Many2many(
        string="Categories", comodel_name="product.public.category"
    )

    pricelist_ids = fields.One2many(
        string="Price list available for this Ecommerce/Website",
        comodel_name="product.pricelist",
        compute="_compute_pricelist_ids",
    )
    confirmation_email_template_id = fields.Many2one(
        comodel_name="mail.template",
        domain=[("model", "=", "sale.order")],
        default=_default_confirmation_email_template,
    )
    restricted_uom_ids = fields.Many2many(string="Restrict Packagings", comodel_name="uom.uom")
    journal_id = fields.Many2one(
        string="Default Website Journal",
        comodel_name="account.journal",
        domain=[("type", "=", "sale")],
        check_company=True,
    )
    show_product_reference_price = fields.Boolean(string="Product Reference Price")

    extra_step_category_ids = fields.Many2many(
        string="Extra Step Categories",
        help="If set, the extra step is only shown when the cart contains"
        " products from these eCommerce categories.",
        comodel_name="product.public.category",
        relation="website_extra_step_category_rel",
    )

    show_category_title = fields.Boolean(
        string="Show Category Title",
        default=False,
        help="Display the category title on the shop page. Corresponds to the 'Show Title' editor"
        " option.",
    )

    show_category_description = fields.Boolean(
        string="Show Category Description",
        default=True,
        help="Display the category description on the shop page. Corresponds to the"
        " 'Show Description' editor option.",
    )

    align_category_content = fields.Boolean(
        string="Align Category Content",
        default=False,
        help="Align the category content on the shop page. Corresponds to the 'Center Content'"
        " editor option.",
    )

    # Session dependant
    pricelist_id = fields.Many2one(
        comodel_name="product.pricelist",
        compute="_compute_pricelist_id",
        compute_sudo=True,
    )
    currency_id = fields.Many2one(
        string="Default Currency",
        comodel_name="res.currency",
        compute="_compute_currency_id",
        compute_sql="_compute_sql_currency_id",
        compute_sudo=True,
    )
    tax_display = fields.Selection(
        selection=[("tax_excluded", "Tax Excluded"), ("tax_included", "Tax Included")],
        compute="_compute_tax_display",
    )

    # === COMPUTE METHODS ===#

    def _compute_pricelist_ids(self):
        for website in self:
            website = website.with_company(website.company_id)  # noqa: PLW2901
            ProductPricelist = website.env["product.pricelist"]  # with correct company in env
            website.pricelist_ids = ProductPricelist.sudo().search_fetch(
                ProductPricelist._get_website_pricelists_domain(website)
            )

    def _compute_pricelist_id(self):
        self.pricelist_id = self.env["product.pricelist"].browse(
            request and hasattr(request, "pricelist") and request.pricelist.id
        )

    @api.depends("pricelist_id", "company_id")
    def _compute_currency_id(self):
        for website in self:
            website.currency_id = website.pricelist_id.currency_id or website.company_id.currency_id

    def _compute_sql_currency_id(self, table):  # noqa: ARG002
        msg = "website.currency_id is not searchable"
        raise ValueError(msg)  # depends on request

    @api.depends("send_abandoned_cart_followup", "cart_recovery_mail_template_id")
    def _compute_send_abandoned_cart_email_activation_time(self):
        for website in self:
            if website.send_abandoned_cart_followup and website.cart_recovery_mail_template_id:
                website.send_abandoned_cart_email_activation_time = fields.Datetime.now()

    @api.depends("company_id.account_fiscal_country_id")
    def _compute_show_line_subtotals_tax_selection(self):
        for country_code, websites in self.grouped(
            lambda website: website.company_id.account_fiscal_country_id.code
        ).items():
            websites.show_line_subtotals_tax_selection = (
                "tax_excluded" if country_code in const.TAX_EXCLUDED_COUNTRIES else "tax_included"
            )

    @api.depends("pricelist_id", "show_line_subtotals_tax_selection")
    def _compute_tax_display(self):
        for website in self:
            website.tax_display = (
                website.pricelist_id.tax_display or website.show_line_subtotals_tax_selection
            )

    # === SELECTION METHODS ===#

    def _get_product_sort_mapping(self):
        return self._fields["shop_default_sort"]._description_selection(self.env)

    # === BUSINESS METHODS ===#

    @api.model
    def _get_shop_config_fields(self):
        """Return the website fields the shop and product page builder options can write."""
        return {
            "shop_page_container",
            "shop_ppg",
            "shop_ppr",
            "shop_default_sort",
            "shop_gap",
            "shop_opt_products_design_classes",
            "address_form_marked_fields",
            "address_form_label_marker",
            "address_form_label_marker_color",
            "address_form_label_position",
            "address_form_label_width",
            "product_page_container",
            "product_page_image_layout",
            "product_page_image_width",
            "product_page_grid_columns",
            "product_page_image_spacing",
            "product_page_image_ratio",
            "product_page_image_ratio_mobile",
            "product_page_cols_order",
            "product_page_image_roundness",
            # category
            "align_category_content",
            "show_category_title",
            "show_category_description",
            # wishlist
            "wishlist_opt_products_design_classes",
            "wishlist_grid_columns",
            "wishlist_mobile_columns",
            "wishlist_gap",
        }

    def _write_shop_config(self, vals):
        self.ensure_one()
        shop_fields = self._get_shop_config_fields()
        vals = {key: value for key, value in vals.items() if key in shop_fields}
        if "shop_ppg" in vals:
            vals["shop_ppg"] = max(1, int(vals["shop_ppg"] or 0))
        if "product_page_grid_columns" in vals:
            vals["product_page_grid_columns"] = int(vals["product_page_grid_columns"])
        if vals:
            self.write(vals)

    @api.model
    def _render_template(self, template, values=None):
        self.ensure_one()

        if self.env["res.groups"]._is_feature_enabled("product.group_product_pricelist"):
            values = values or {}
            values.setdefault(
                "website_sale_pricelists", lazy(self.get_pricelist_available, show_visible=True)
            )

        return super()._render_template(template, values=values)

    def get_cta_data(self, website_type):
        cta_data = super().get_cta_data(website_type)
        cta_data["shop_btn_href"] = "/shop"
        return cta_data

    def _get_cta_candidates(self, website_type):
        candidates = super()._get_cta_candidates(website_type)
        candidates.append((CTA_PRIORITY_SHOP, {
            'cta_btn_text': self.env._("Shop Now"),
            'cta_btn_href': '/shop',
        }))
        return candidates

    def _get_configurator_preview_urls(self):
        return super()._get_configurator_preview_urls() | {
            style["preview_url"]
            for mapping in (const.SHOP_PAGE_STYLE_MAPPING, const.PRODUCT_PAGE_STYLE_MAPPING)
            for style in mapping.values()
        }

    @api.model
    def get_configurator_shop_page_styles(self):
        """Format and return the ids and previews of each shop page style for website onboarding.

        :return: The shop page style information.
        :rtype: list[dict]
        """
        self._check_configurator_access()
        return [
            {
                "option": option,
                "preview_url": config["preview_url"],
                "img_src": config["img_src"],
                "title": config["title"],
            }
            for option, config in const.SHOP_PAGE_STYLE_MAPPING.items()
        ]

    @api.model
    def get_configurator_product_page_styles(self):
        """Format and return ids and previews of each product page style for website onboarding.

        :return: The product page style information.
        :rtype: list[dict]
        """
        self._check_configurator_access()
        return [
            {
                "option": option,
                "preview_url": config["preview_url"],
                "img_src": config["img_src"],
                "title": config["title"],
            }
            for option, config in const.PRODUCT_PAGE_STYLE_MAPPING.items()
        ]

    @api.model
    def configurator_apply(
        self, *, shop_page_style_option=None, product_page_style_option=None, **kwargs
    ):
        """Override of `website` to apply eCommerce page style configurations.

        :param str shop_page_style_option: The key of the selected shop page style option. See
                                           `const.SHOP_PAGE_STYLE_MAPPING`.
        :param str product_page_style_option: The key of the selected product page style option. See
                                              `const.PRODUCT_PAGE_STYLE_MAPPING`.
        """
        res = super().configurator_apply(**kwargs)

        website = self.env["website"].browse(res["website_id"])
        website_settings = {}
        views_to_disable = []
        views_to_enable = []
        ThemeUtils = self.env["theme.utils"].with_context(website_id=website.id)

        def parse_style_config(style_config_):
            website_settings.update(style_config_["website_fields"])
            views_to_disable.extend(style_config_["views"]["disable"])
            views_to_enable.extend(style_config_["views"]["enable"])

        # Extract shop page settings.
        if shop_page_style_option:
            style_config = const.SHOP_PAGE_STYLE_MAPPING[shop_page_style_option]
            parse_style_config(style_config)

        # Extract product page settings.
        if product_page_style_option:
            style_config = const.PRODUCT_PAGE_STYLE_MAPPING[product_page_style_option]
            parse_style_config(style_config)

        # Apply eCommerce page style configurations.
        if website_settings:
            website.write(website_settings)
        for xml_id in views_to_disable:
            ThemeUtils.disable_view(xml_id)
        for xml_id in views_to_enable:
            ThemeUtils.enable_view(xml_id)

        return res

    def configurator_addons_apply(self, industry_name=None, **kwargs):
        """Override of `website` to generate eCommerce categories for a given industry using AI."""

        def generate_categories(industry_name_):
            lang = self.env.context.get("lang")
            prompt = (
                f"You are a seasoned Marketing Expert specializing in crafting high-converting"
                f" eCommerce experiences.\n"
                f"Your task is to develop compelling category names and descriptions for a"
                f" {industry_name_}'s new online store.\n"
                f"The goal is to create categories that are persuasive, attention-grabbing, and"
                f" concise, encouraging visitors to explore the offerings.\n"
                f"All content should be in {lang}.\n"
                f"Here's the format you will use to generate the categories:\n"
                f'{{"categories": ['
                f'{{"name": "$category_name_1", "description": "$category_description_1"}}, '
                f'{{"name": "$category_name_2", "description": "$category_description_2"}}, '
                f'{{"name": "$category_name_3", "description": "$category_description_3"}}, '
                f'{{"name": "$category_name_4", "description": "$category_description_4"}}, '
                f'{{"name": "$category_name_5", "description": "$category_description_5"}}, '
                f'{{"name": "$category_name_6", "description": "$category_description_6"}}, '
                f'{{"name": "$category_name_7", "description": "$category_description_7"}}, '
                f'{{"name": "$category_name_8", "description": "$category_description_8"}}'
                f"]}}\n"
                f"Constraints:\n"
                f"Language: {lang}\n"
                f"Category Names: Must be nouns only (no adjectives).\n"
                f"Description Length: Keep descriptions very short and to the point"
                f" (ideally under 20 words).\n"
                f"Persuasion: Descriptions should be persuasive and designed to attract attention."
                f"\nNumber of Categories: Exactly 8 categories are required.\n"
                f"Now, generate the 8 eCommerce categories for the {industry_name_}, adhering to"
                f" the specified format and constraints."
            )
            IrConfigParameterSudo = self.env["ir.config_parameter"].sudo()
            database_id = IrConfigParameterSudo.get_str("database.uuid")
            try:
                response = self._OLG_api_rpc(
                    "/api/olg/1/chat",
                    {"prompt": prompt, "conversation_history": [], "database_id": database_id},
                )
            except RequestException:
                logger.warning("API is unreachable for the category generation")
                return None

            if response["status"] == "success":
                content = response["content"].replace("```json\n", "").replace("\n```", "")
                try:
                    return json.loads(content)
                except json.JSONDecodeError:
                    logger.warning("API response is not a valid JSON for the category generation")
            elif response["status"] == "error_prompt_too_long":
                logger.warning("Prompt is too long for the category generation")
            elif response["status"] == "limit_call_reached":
                logger.warning("Limit call reached for the category generation")
            else:
                logger.warning("Response could not be generated for the category generation")
            return None

        res = super().configurator_addons_apply(industry_name=industry_name, **kwargs)

        if self.env["product.public.category"].search_count([], limit=1):
            logger.info("Categories already exist, skipping AI generation.")
            return None

        category_specs = generate_categories(industry_name)
        if not isinstance(category_specs, dict):
            return None

        if len(category_specs.get("categories")) == 8:
            images_names = [f"shape_mixed_{i}.png" for i in range(1, 9)]
            categories = []
            for idx, cat in enumerate(category_specs["categories"]):
                image_name = images_names[idx]
                img_path = "website_sale/static/src/img/categories/" + image_name
                with file_open(img_path, "rb") as f:
                    image_bin = BinaryBytes(f.read())
                categories.append({
                    "name": cat["name"],
                    "website_description": cat["description"],
                    "image_1920": image_bin,
                    "cover_image": image_bin,
                })
            self.env["product.public.category"].sudo().create(categories)
        return res

    # This method is cached, must not return records! See also #8795
    @api.ormcache(
        "country_code", "show_visible", "current_pl_id", "website_pricelist_ids", "partner_pl_id"
    )
    def _get_pl_partner_order(
        self, country_code, show_visible, current_pl_id, website_pricelist_ids, partner_pl_id=False
    ):
        """Return the list of pricelists that can be used on website for the current user.

        :param str country_code: code iso or False, If set, we search only price list available for
                                 this country.
        :param bool show_visible: if True, we don't display pricelist where selectable is False
                                  (Eg: Code promo)
        :param int current_pl_id: The current pricelist used on the website
            (If not selectable but currently used anyway, e.g. pricelist with promo code)
        :param tuple website_pricelist_ids: List of ids of pricelists available for this website
        :param int partner_pl_id: the partner pricelist
        :returns: list of product.pricelist ids
        :rtype: list
        """
        self.ensure_one()
        pricelists = self.env["product.pricelist"]

        def check_pricelist(pricelist):
            if show_visible:
                return pricelist.selectable or pricelist.id == current_pl_id
            return True

        # Note: 1. pricelists from all_pl are already website compliant (went through
        #          `_get_website_pricelists_domain`)
        #       2. do not read `specific_property_product_pricelist` here as `_get_pl_partner_order`
        #          is cached and the result of this method will be impacted by that field value.
        #          Pass it through `partner_pl_id` parameter instead to invalidate the cache.

        # If there is a GeoIP country, find a pricelist for it
        if country_code:
            pricelists |= (
                self
                .env["res.country.group"]
                .search([("country_ids.code", "=", country_code)])
                .sudo()
                .pricelist_ids.filtered(
                    lambda pl: pl._is_available_on_website(self) and check_pricelist(pl)
                )
            )

        # no GeoIP or no pricelist for this country
        if not pricelists:
            pricelists = (
                pricelists
                .browse(website_pricelist_ids)
                .sudo()
                .filtered(
                    lambda pl: check_pricelist(pl) and not (country_code and pl.country_group_ids)
                )
            )

        # if logged in, add partner pl (which is `specific_property_product_pricelist`, might not be
        # website compliant)
        if partner_pl_id and not self.env.user._is_public():
            # keep partner_pricelist only if website compliant
            partner_pricelist = pricelists.browse(partner_pl_id).filtered(
                lambda pl: (
                    pl._is_available_on_website(self)
                    and check_pricelist(pl)
                    and pl._is_available_in_country(country_code)
                )
            )
            pricelists |= partner_pricelist

        # This method is cached, must not return records! See also #8795
        # sudo is needed to ensure no records rules are applied during the sorted call,
        # we only want to reorder the records on hand, not filter them.
        return pricelists.sudo().sorted().ids

    def get_pricelist_available(self, show_visible=False):
        """Return the list of pricelists that can be used on website for the current user.
        Country restrictions will be detected with GeoIP (if installed).

        :param bool show_visible: if True, we don't display pricelist where selectable is False
                                  (Eg: Code promo)
        :returns: pricelist recordset
        """
        self.ensure_one()
        self = self.with_context(website_id=self.id)  # noqa: PLW0642

        ProductPricelist = self.env["product.pricelist"]

        if not self.env["res.groups"]._is_feature_enabled("product.group_product_pricelist"):
            return ProductPricelist  # Skip pricelist computation if pricelists are disabled.

        website = self.with_company(self.company_id)

        country_code = False
        if request and not self.env["ir.http"].is_a_bot():
            # Crawler agents should always see the default prices, otherwise, prices crawled from
            # the US would be indexed for european customers.
            country_code = self._get_geoip_country_code()

        partner_sudo = website.env.user.partner_id
        if not self.env.user._is_public():
            partner_pricelist_id = partner_sudo.specific_property_product_pricelist.id
        else:  # public user: do not compute partner pl (not used)
            partner_pricelist_id = False
        website_pricelists = website.sudo().pricelist_ids

        current_pricelist_id = (
            request and request.session.get(PRICELIST_SESSION_CACHE_KEY)
        ) or None

        pricelist_ids = website._get_pl_partner_order(
            country_code,
            show_visible,
            current_pl_id=current_pricelist_id,
            website_pricelist_ids=tuple(website_pricelists.ids),
            partner_pl_id=partner_pricelist_id,
        )

        return ProductPricelist.browse(pricelist_ids)

    def is_pricelist_available(self, pl_id):
        """Return a boolean to specify if a specific pricelist can be manually set on the website.
        Warning: It check only if pricelist is in the 'selectable' pricelists or the current
        pricelist.

        :param int pl_id: The pricelist id to check
        :returns: Boolean, True if valid / available
        """
        return pl_id in self.get_pricelist_available(show_visible=False).ids

    def _get_geoip_country_code(self):  # noqa: PLR6301
        return (request and request.geoip.country_code) or False

    def sale_product_domain(self):
        website = self or self.env.website
        website_domain = website.website_domain()
        if self.env.user._is_internal():
            user_domain = Domain.TRUE
        else:
            user_domain = [
                ("is_published", "=", True),
                (
                    "service_tracking",
                    "in",
                    self.env["product.template"]._get_saleable_tracking_types(),
                ),
            ]
        company_domain = [("company_id", "in", [False, website.company_id.id])]
        return Domain.AND([website._product_domain(), website_domain, user_domain, company_domain])

    def _product_domain(self):  # noqa: PLR6301
        return [("sale_ok", "=", True)]

    def _create_cart(self):
        self.ensure_one()

        partner_sudo = self.env.user.partner_id

        so_data = self._prepare_sale_order_values(partner_sudo)
        sale_order_sudo = (
            self
            .env["sale.order"]
            .with_user(SUPERUSER_ID)
            .with_company(self.company_id)
            .create(so_data)
        )

        # The order was created with SUPERUSER_ID, revert back to request user.
        sale_order_sudo = sale_order_sudo.with_user(self.env.user).sudo()

        request.session[CART_SESSION_CACHE_KEY] = sale_order_sudo.id
        request.session["website_sale_cart_quantity"] = sale_order_sudo.cart_quantity
        request.cart = sale_order_sudo

        return sale_order_sudo

    def _prepare_sale_order_values(self, partner_sudo):
        self.ensure_one()

        return {
            "company_id": self.company_id.id,
            "partner_id": partner_sudo.id,
            **(
                (self.is_public_user() and {"fiscal_position_id": request.fiscal_position.id}) or {}
            ),
            "pricelist_id": request.pricelist.id,
            "team_id": self.salesteam_id.id,
            "website_id": self.id,
        }

    def _set_current_pricelist(self, pricelist):
        """Set the pricelist of the current request, or reset it if `pricelist` is falsy.

        Use it instead of assigning `pricelist_id`: assigning it writes the website, which clears
        the page cache of every worker.
        """
        self.ensure_one()
        if not request:
            return
        if pricelist:
            request.session[PRICELIST_SESSION_CACHE_KEY] = pricelist.id
            request.pricelist = pricelist.with_env(request.env).sudo()
        else:
            request.session.pop(PRICELIST_SESSION_CACHE_KEY, None)
            request.pricelist = lazy(self.with_env(request.env)._get_and_cache_current_pricelist)
        self.modified(["pricelist_id"])
        self.invalidate_model(["pricelist_id"], flush=False)

    def _get_and_cache_current_pricelist(self):
        """Retrieve and cache the current pricelist for the session.

        Note: self.ensure_one()

        :return: The determined pricelist, which could be empty, as a sudoed record.
        :rtype: product.pricelist
        """
        self.ensure_one()

        self = self.with_context(website_id=self.id)  # noqa: PLW0642

        ProductPricelistSudo = self.env["product.pricelist"].sudo()
        if not self.env["res.groups"]._is_feature_enabled("product.group_product_pricelist"):
            return ProductPricelistSudo  # Skip pricelist computation if pricelists are disabled.

        if PRICELIST_SESSION_CACHE_KEY in request.session:
            pricelist_id = request.session[PRICELIST_SESSION_CACHE_KEY]
            if not pricelist_id:
                return ProductPricelistSudo
            pricelist_sudo = ProductPricelistSudo.search_fetch([("id", "=", pricelist_id)])
            if pricelist_sudo and (
                pricelist_sudo._is_available_on_website(self)
                and pricelist_sudo._is_available_in_country(self._get_geoip_country_code())
            ):
                return pricelist_sudo.sudo()

        if cart_sudo := request.cart:
            if not self.env.cr.readonly:
                # If there is a cart, recompute on the cart and take it from there
                cart_sudo._compute_pricelist_id()
            pricelist_sudo = cart_sudo.pricelist_id
        elif available_pricelists := self.get_pricelist_available():
            pricelist_sudo = self.env.user.partner_id.specific_property_product_pricelist
            if pricelist_sudo not in available_pricelists:
                pricelist_sudo = available_pricelists[0].sudo()
        else:
            pricelist_sudo = ProductPricelistSudo

        if not request.session.is_new or request.session.is_dirty:
            # Only cache in a session that will be persisted anyway: one already stored on disk, or
            # one already modified during this request. Otherwise, caching the pricelist would force
            # the session to be saved on disk for every visitor on all the pages of the website
            # showing the pricelist selector.
            request.session[PRICELIST_SESSION_CACHE_KEY] = pricelist_sudo.id

        return pricelist_sudo

    def _get_and_cache_current_fiscal_position(self):
        """Retrieve and cache the current fiscal position for the session.

        Note: self.ensure_one()

        :return: A sudoed fiscal position record.
        :rtype: account.fiscal.position
        """
        self.ensure_one()

        AccountFiscalPositionSudo = self.env["account.fiscal.position"].sudo()
        fpos_sudo = AccountFiscalPositionSudo

        if FISCAL_POSITION_SESSION_CACHE_KEY in request.session:
            fpos_sudo = AccountFiscalPositionSudo.browse(
                request.session[FISCAL_POSITION_SESSION_CACHE_KEY]
            )
            if not fpos_sudo or fpos_sudo.exists():
                return fpos_sudo

        partner_sudo = self.env.user.partner_id

        # If the current user is the website public user, the fiscal position
        # is computed according to geolocation.
        if request and request.geoip.country_code and self.partner_id.id == partner_sudo.id:
            country = self.env["res.country"].search(
                [("code", "=", request.geoip.country_code)], limit=1
            )
            partner_geoip = self.env["res.partner"].sudo().new({"country_id": country.id})
            fpos_sudo = AccountFiscalPositionSudo._get_fiscal_position(partner_geoip)

        if not fpos_sudo:
            fpos_sudo = AccountFiscalPositionSudo._get_fiscal_position(partner_sudo)

        if not request.session.is_new or request.session.is_dirty:
            # Only cache in a session that will be persisted anyway. Otherwise, it
            # would force the session to be saved on disk
            request.session[FISCAL_POSITION_SESSION_CACHE_KEY] = fpos_sudo.id

        return fpos_sudo

    def _get_and_cache_current_cart(self):
        """Retrieve and cache the current cart for the session.

        Note: self.ensure_one()

        :return: A sudoed Sales order record.
        :rtype: sale.order
        """
        self.ensure_one()

        SaleOrderSudo = self.env["sale.order"].sudo()

        sale_order_sudo = SaleOrderSudo
        if CART_SESSION_CACHE_KEY in request.session:
            sale_order_sudo = SaleOrderSudo.browse(request.session[CART_SESSION_CACHE_KEY])

            try:
                # fetch the record field or raise a missingError
                # avoids a query with the use of exists()
                sale_order_sudo and sale_order_sudo.state  # noqa: B018
            except MissingError:
                self.sale_reset()
                sale_order_sudo = SaleOrderSudo

            if (
                sale_order_sudo
                and not sale_order_sudo._is_partially_paid()
                and (
                    sale_order_sudo.state != "draft"
                    or sale_order_sudo.get_portal_last_transaction().state
                    in {"pending", "authorized", "done"}
                    or sale_order_sudo.website_id != self
                )
            ):
                self.sale_reset()
                sale_order_sudo = SaleOrderSudo

            # If customer logs in, the cart must be recomputed based on his information (in the
            # first non readonly request).
            if (
                sale_order_sudo
                and not self.env.user._is_public()
                and self.env.user.partner_id.id != sale_order_sudo.partner_id.id
                and not self.env.cr.readonly
            ):
                sale_order_sudo._update_address(self.env.user.partner_id.id, ["partner_id"])
        elif (
            self.env.user
            and not self.env.user._is_public()
            # If the company of the partner doesn't allow them to buy from this website, updating
            # the cart customer would raise because of multi-company checks.
            # No abandoned cart should be returned in this situation.
            and self.env.user.partner_id.filtered_domain(
                self.env["res.partner"]._check_company_domain(self.company_id.id)
            )
        ):  # Search for abandoned cart.
            partner_sudo = self.env.user.partner_id
            abandoned_cart_sudo = SaleOrderSudo.search(
                [
                    ("partner_id", "=", partner_sudo.id),
                    ("website_id", "=", self.id),
                    ("state", "=", "draft"),
                ],
                limit=1,
            )
            if abandoned_cart_sudo:
                # Do not resurrect an abandoned cart if a payment transaction is currently in
                # progress or paid. Canceled/errored transactions are excluded so the user
                # can still recover the cart after a failed attempt.
                if abandoned_cart_sudo.get_portal_last_transaction().state in {
                    "pending",
                    "authorized",
                    "done",
                }:
                    abandoned_cart_sudo = SaleOrderSudo
                elif not self.env.cr.readonly:
                    # The checks below end up reading `request.cart`, which is only filled in
                    # once this method returns, so set it now to avoid looping back into it.
                    request.cart = abandoned_cart_sudo
                    # Force the recomputation of the pricelist and fiscal position when resurrecting
                    # an abandoned cart
                    abandoned_cart_sudo._update_address(partner_sudo.id, ["partner_id"])
                    abandoned_cart_sudo._cleanup_cart()
                sale_order_sudo = abandoned_cart_sudo

        if (
            sale_order_sudo or not self.env.user._is_public()
        ) and sale_order_sudo.id != request.session.get(CART_SESSION_CACHE_KEY):
            # Store the id of the cart if there is one, or False if the user is logged in, to avoid
            # searching for an abandoned cart again for that user.
            request.session[CART_SESSION_CACHE_KEY] = sale_order_sudo.id
            if "website_sale_cart_quantity" not in request.session:
                request.session["website_sale_cart_quantity"] = sale_order_sudo.cart_quantity
        return sale_order_sudo

    def sale_reset(self):  # noqa: PLR6301
        request.session.pop(CART_SESSION_CACHE_KEY, None)
        request.session.pop("website_sale_cart_quantity", None)
        self.env.website._set_current_pricelist(False)
        request.session.pop(FISCAL_POSITION_SESSION_CACHE_KEY, None)
        request.session.pop(PRICELIST_SELECTED_SESSION_CACHE_KEY, None)

    @api.model
    def action_dashboard_redirect(self):
        if self.env.user.has_group("sales_team.group_sale_salesman"):
            return self.env["ir.actions.actions"]._for_xml_id("website.backend_dashboard")
        return super().action_dashboard_redirect()

    def get_suggested_controllers(self):
        suggested_controllers = super().get_suggested_controllers()
        suggested_controllers.append((
            self.env._("eCommerce"),
            self.env["ir.http"]._url_for("/shop"),
            "website_sale",
        ))
        return suggested_controllers

    def _get_search_scopes(self):
        return {
            **super()._get_search_scopes(),
            "products": {"label": self.env._("Products"), "url": const.SHOP_PATH},
        }

    def _search_get_details(self, search_type, order, options):
        result = super()._search_get_details(search_type, order, options)
        if not self.has_ecommerce_access():
            return result
        if search_type in ["products", "product_public_category", "all"]:
            result.append(
                self.env["product.public.category"]._search_get_detail(self, order, options)
            )
        if search_type in ["products", "product_template", "all"]:
            result.append(self.env["product.template"]._search_get_detail(self, order, options))
        return result

    def _get_product_page_proportions(self):
        """Return the number of columns (css) that both the images and the product details should
        take."""
        self.ensure_one()

        return {"none": (0, 12), "50_pc": (6, 6), "66_pc": (8, 4), "100_pc": (12, 12)}.get(
            self.product_page_image_width
        )

    def _get_product_page_grid_image_spacing_classes(self):
        spacing_map = {"none": "gap-0", "small": "gap-1", "medium": "gap-2", "big": "gap-3"}
        return spacing_map.get(self.product_page_image_spacing)

    def _get_product_page_image_radius(self):
        radius_map = {
            "none": "0",
            "small": "var(--border-radius-sm)",
            "medium": "var(--border-radius)",
            "big": "var(--border-radius-lg)",
        }
        return radius_map.get(self.product_page_image_roundness)

    def _get_product_page_container(self):
        return (
            self.shop_page_container
            if self.product_page_container == "unset"
            else self.product_page_container
        )

    def _prepare_product_spec_groups(self, product_variant, product_template):
        """Return grouped product page specifications and their extra field values.
        The groups contain product attributes and website's configured extra fields.

        :param product.product product_variant: The selected variant, if any.
        :param product.template product_template: The product template being displayed.
        :return: The spec groups and the extra field values.
        :rtype: dict
        """
        self.ensure_one()

        ExtraField = self.env["website.sale.extra.field"]
        ProductTemplateAttributeLine = self.env["product.template.attribute.line"]
        attribute_lines = product_template.valid_product_template_attribute_line_ids
        attribute_lines_by_category = attribute_lines._prepare_categories_for_display()
        extra_fields = ExtraField.search_fetch(
            [("website_id", "=", self.id)], ["field_id", "category_id"]
        )
        extra_field_values = extra_fields._get_values_for_display(product_variant, product_template)
        # Keep only extra fields with a value, grouped by their display category.
        visible_extra_fields = extra_fields.filtered(
            lambda extra_field: extra_field in extra_field_values
        )
        visible_extra_fields_by_category = visible_extra_fields.grouped("category_id")

        spec_groups = []
        # Follow the configured category order, uncategorized specs last
        categories = (
            attribute_lines.attribute_id.category_id | visible_extra_fields.category_id
        ).sorted()
        for category in (*categories, self.env["product.attribute.category"]):
            category_attribute_lines = attribute_lines_by_category.get(
                category, ProductTemplateAttributeLine
            )
            category_extra_fields = visible_extra_fields_by_category.get(category, ExtraField)
            if category_attribute_lines or category_extra_fields:
                spec_groups.append({
                    "category": category,
                    "attribute_lines": category_attribute_lines,
                    "extra_fields": category_extra_fields,
                })

        return {"spec_groups": spec_groups, "extra_field_values": extra_field_values}

    @api.model
    def _cron_send_abandoned_cart_email(self):
        website_domain = Domain([
            ("send_abandoned_cart_followup", "=", True),
            ("cart_recovery_mail_template_id", "!=", False),
        ])

        all_abandoned_carts = self.env["sale.order"]._read_group(
            Domain([
                ("is_abandoned_cart", "=", True),
                ("website_id", "in", website_domain),
                ("cart_recovery_email_sent", "=", False),
            ])
            & Domain.custom(
                to_sql=lambda table: SQL(
                    "%s >= %s",
                    table.date_order,
                    table._join("website_id").send_abandoned_cart_email_activation_time,
                )
            ),
            groupby=["website_id"],
            aggregates=["id:recordset", "id:count"],
        )
        if not all_abandoned_carts:
            return

        self.env["ir.cron"]._commit_progress(
            remaining=sum(count for _website, _cart, count in all_abandoned_carts)
        )

        # `_filter_can_send_abandoned_cart_followup` has to be called per `website_id`
        for _website, cart_group, _count in all_abandoned_carts:
            abandoned_carts = cart_group._filter_can_send_abandoned_cart_followup().filtered(
                "partner_id.email"
            )
            # Mark abandoned carts that failed the filter as sent to avoid rechecking them more
            # than once.
            failed_carts = cart_group - abandoned_carts
            failed_carts.write({"cart_recovery_email_sent": True})
            self.env["ir.cron"]._commit_progress(len(failed_carts))
            for carts_batch in split_every(10, abandoned_carts.ids, self.env["sale.order"].browse):
                carts_batch._cart_recovery_email_send()
                self.env["ir.cron"]._commit_progress(len(carts_batch))

    @api.model
    def _toggle_abandoned_cart_email_cron(self):
        """Enable the abandoned cart email cron if the feature is enabled on some website,
        disable it otherwise."""
        cron = self.env.ref("website_sale.ir_cron_send_abandoned_email", raise_if_not_found=False)
        if not cron:
            return
        cron.sudo().active = bool(
            self.sudo().search_count(
                [
                    ("send_abandoned_cart_followup", "=", True),
                    ("cart_recovery_mail_template_id", "!=", False),
                ],
                limit=1,
            )
        )

    def write(self, vals):
        res = super().write(vals)
        if "send_abandoned_cart_followup" in vals or "cart_recovery_mail_template_id" in vals:
            self._toggle_abandoned_cart_email_cron()
        return res

    @api.model_create_multi
    def create(self, vals_list):
        websites = super().create(vals_list)
        for website in websites:
            website._create_checkout_steps()
        return websites

    def _create_checkout_steps(self):
        generic_steps = (
            self.env["website.checkout.step"].sudo().search([("website_id", "=", False)])
        )
        for step in generic_steps:
            is_published = True
            if step.step_href == "/shop/extra_info":
                is_published = (
                    self.with_context(website_id=self.id).viewref("website_sale.extra_info").active
                )
            step.copy({"website_id": self.id, "is_published": is_published})

    def _get_checkout_step_values(self, href, order_sudo):
        """Prepare the common rendering values of checkout step pages.

        :param str href: the technical step href.
        :param sale.order order_sudo: the current cart.
        :return: rendering values.
        :rtype: dict
        """
        next_href = self._get_next_breadcrumb_step_href(href, order_sudo)

        # /shop/address is a "hidden" step of /shop/checkout
        if href == "/shop/address":
            href = "/shop/checkout"
        current_step_sudo = self._get_checkout_step(href)
        next_step_sudo = self._get_next_breadcrumb_step(href, order_sudo)
        previous_step_sudo = self._get_previous_breadcrumb_step(href, order_sudo)

        return {
            "current_website_checkout_step_href": current_step_sudo.step_href,
            "previous_website_checkout_step": previous_step_sudo,
            "next_website_checkout_step": next_step_sudo,
            "next_website_checkout_step_href": next_href,
        }

    def _get_checkout_step(self, href):
        return self.env["website.checkout.step"].sudo().browse(self._get_checkout_step_id(href))

    @api.ormcache("self.id", "href")
    def _get_checkout_step_id(self, href):
        self.ensure_one()
        return self.env["website.checkout.step"].sudo()._get_step_by_href(href, self).id

    def _get_next_breadcrumb_step(self, href, order_sudo):
        return self._get_checkout_step(href)._get_next_steps(
            additional_domain=self._get_breadcrumb_checkout_steps_domain(order_sudo), limit=1
        )

    def _get_previous_breadcrumb_step(self, href, order_sudo):
        return self._get_checkout_step(href)._get_previous_steps(
            additional_domain=self._get_breadcrumb_checkout_steps_domain(order_sudo), limit=1
        )

    def _get_next_breadcrumb_step_href(self, href, order_sudo):
        # redirect handled by '/shop/address/submit' route when all values are properly filled
        if href == "/shop/address":
            return False

        next_step_sudo = self._get_next_breadcrumb_step(href, order_sudo)

        # try_skip_step option required on /shop/checkout next button
        if next_step_sudo.step_href == "/shop/checkout":
            return "/shop/checkout?try_skip_step=true"
        return next_step_sudo.step_href

    def _get_checkout_breadcrumb_steps(self, order_sudo):
        return (
            self
            .env["website.checkout.step"]
            .sudo()
            .search(self._get_breadcrumb_checkout_steps_domain(order_sudo), order="sequence")
        )

    def _get_breadcrumb_checkout_steps_domain(self, order_sudo):
        return self._get_allowed_checkout_steps_domain(order_sudo) & Domain(
            "show_in_breadcrumb", "=", True
        )

    def _get_allowed_checkout_steps_domain(self, order_sudo):
        domain = Domain([("website_id", "=", self.id), ("is_published", "=", True)])
        if not self._cart_has_extra_step_category(order_sudo):
            domain &= Domain("step_href", "!=", "/shop/extra_info")
        return domain

    def _cart_has_extra_step_category(self, order_sudo):
        """Whether the cart contains a product from the restricted extra-step
        categories."""
        restricted_categories = self.sudo().extra_step_category_ids
        if not restricted_categories:
            return True
        order_categories = order_sudo.order_line.product_id.public_categ_ids
        return bool(
            order_categories.filtered_domain([("id", "child_of", restricted_categories.ids)])
        )

    def has_ecommerce_access(self):
        """Return whether the current user is allowed to access eCommerce-related content."""
        return not (self.env.user._is_public() and self.ecommerce_access == "logged_in")

    def _get_snippet_defaults(self, snippet):
        return super()._get_snippet_defaults(snippet) | const.SNIPPET_DEFAULTS.get(snippet, {})

    def _prevent_product_sale(self, product_or_template, is_zero_price_product=None):
        """Return whether selling the provided product online should be prevented, depending on
        price and categories.

        :param product.product|product.template product_or_template: The product to check.
        :param bool is_zero_price_product: Whether the product price is zero or not. If not
            provided, it is computed from the contextual price, only when prevent zero price is on.
        :return: Whether selling the product online should be prevented.
        :rtype: bool
        """
        if not self.prevent_sale:
            return False

        # If the sale of zero-priced products should be prevented.
        if self.prevent_sale_for == "zero_price":
            if is_zero_price_product is None:
                is_zero_price_product = self.currency_id.is_zero(
                    product_or_template._get_contextual_price()
                )
            return is_zero_price_product

        # If the sale of products in specific categories should be prevented.
        if self.prevent_sale_for == "specific_categories" and self.prevent_sale_for_categories:
            return bool(
                product_or_template.public_categ_ids.filtered_domain([
                    ("id", "child_of", self.prevent_sale_for_categories.ids)
                ])
            )

        return False

    def _get_contact_us_url(self, subject=""):
        """Build the contact us URL with an optional subject parameter.

        :param str subject: Optional subject to add as a query parameter.
        :return: The contact us URL with properly encoded parameters.
        :rtype: str
        """
        base_url = self.contact_us_link_url or "/contactus"
        if not subject:
            return base_url

        parsed = urlsplit(base_url)
        query = urlencode([*parse_qsl(parsed.query), ("subject", subject)])
        return parsed._replace(query=query).geturl()

    def _get_basic_feed_product_domain(self):
        return (
            Domain("type", "in", {"consu", "combo"})
            & self.with_user(self.user_id).sale_product_domain()
        )

    def _default_feed_is_valid(self):
        self.ensure_one()
        product_count = self.env["product.product"].search_count(
            self._get_basic_feed_product_domain(), limit=const.PRODUCT_FEED_SOFT_LIMIT + 1
        )
        return product_count <= const.PRODUCT_FEED_SOFT_LIMIT

    def _populate_product_feeds(self):
        """Populate product feeds for the website with default values."""
        self.env["product.feed"].create([
            {"name": website.env._("GMC 1"), "website_id": website.id}
            for website in self.filtered(lambda w: w._default_feed_is_valid())
        ])

    def _get_product_available_qty(self, product, **kwargs):
        """Give the available quantity of a given product.

        :param product: product.product record
        :param dict kwargs: unused parameters, available for overrides
        :return: available quantity
        :rtype: float
        """
        return product._get_free_qty(**kwargs)

    @api.model
    def _get_settings_to_copy_onto_new_default_website(self):
        """Provide a list of settings that should always be set on the default website.

        When the default website changes, a check is performed. If some of these settings are not
        already set on the new default website, they are copied from the previous default website.
        """
        return super()._get_settings_to_copy_onto_new_default_website() + [
            "salesperson_id",
            "salesteam_id",
        ]

    # === STYLING METHODS === #

    def _is_shop_grid_layout(self):
        """Return whether the shop product design uses the catalog layout."""
        return "o_wsale_products_opt_layout_catalog" in (
            self.shop_opt_products_design_classes or ""
        )

    def _get_shop_products_design_classes(self):
        """Return the website's design classes for the product cards, as configured on the
        shop page, falling back to the default catalog layout if not yet configured.
        """
        design_classes = self.shop_opt_products_design_classes or ""
        if not self._is_shop_grid_layout():
            return (
                "o_wsale_products_opt_name_color_regular "
                "o_wsale_products_opt_thumb_cover o_wsale_products_opt_img_secondary_show "
                "o_wsale_products_opt_img_hover_zoom_out_light o_wsale_products_opt_cc1 "
                "o_wsale_products_opt_rounded_2 o_wsale_products_opt_layout_catalog "
                "o_wsale_products_opt_design_thumbs o_wsale_products_opt_has_description "
                "o_wsale_products_opt_name_size_body o_wsale_products_opt_actions_onhover "
                "o_wsale_products_opt_wishlist_fixed o_wsale_products_opt_actions_theme "
                "o_wsale_products_opt_has_cta"
            )
        return design_classes

    def _get_shop_products_grid_gap(self):
        """Return the shop grid gap when its catalog design is reused by product snippets."""
        if self._is_shop_grid_layout():
            return self.shop_gap or const.DEFAULT_SHOP_PRODUCTS_GRID_GAP
        return const.DEFAULT_SHOP_PRODUCTS_GRID_GAP

    def _get_address_form_style(self):
        """Return the address form options as custom properties for its stylesheet.

        The marker is text, so it is quoted as a css string, the others are css values.
        """
        self.ensure_one()
        style_variables = []
        # Unset, the stylesheet falls back to a "*" in the label's colour and default-width labels
        if self.address_form_label_marker:
            marker = json.dumps(self.address_form_label_marker, ensure_ascii=False)
            style_variables.append(f"--form-label-marker: {marker}")
        if self.address_form_label_marker_color:
            style_variables.append(
                f"--form-label-marker-color: {self.address_form_label_marker_color}"
            )
        if self.address_form_label_width:
            style_variables.append(f"--form-label-width: {self.address_form_label_width}")
        return "; ".join(style_variables)

    def _get_product_image_ratio_style(self):
        """Return the custom properties giving the product image aspect ratios from the website's
        design classes, the mobile one only for the designs that have one.
        """
        if design_classes := self.shop_opt_products_design_classes:
            image_ratio_class_regex = r"o_wsale_products_opt_thumb_(\d+)_(\d+)(_mobile)?\b"
            ratios = {
                mobile: f"calc({width} / {height})"
                for width, height, mobile in re.findall(image_ratio_class_regex, design_classes)
            }
            style = f"--o-wsale-shop-thumb-ratio: {ratios.get('', 1)};"
            has_mobile_ratio = (
                "o_wsale_products_opt_design_list_large" in design_classes
                or "o_wsale_products_opt_design_showcase" in design_classes
            )
            if has_mobile_ratio:
                style += f" --o-wsale-shop-thumb-ratio-mobile: {ratios.get('_mobile', 1)};"
            return style
        return ""

    def _get_product_image_ratio_height(self):
        """Return the image height of products images, used in `sale.mail_template_data.xml`."""
        design_classes = self.shop_opt_products_design_classes or ""
        image_ratio_height_mapping = {
            "o_wsale_products_opt_thumb_16_9": "36px",
            "o_wsale_products_opt_thumb_4_3": "48px",
            "o_wsale_products_opt_thumb_6_5": "53px",
            "o_wsale_products_opt_thumb_4_5": "96px",
        }
        for class_name, image_height in image_ratio_height_mapping.items():
            if class_name in design_classes:
                return image_height
        return "64px"
