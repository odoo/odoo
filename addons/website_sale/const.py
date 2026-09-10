import re

from odoo.tools.translate import LazyTranslate

_lt = LazyTranslate(__name__, default_lang="en_US")

DEFAULT_SHOP_PRODUCTS_GRID_GAP = "16px"

# Wishlist defaults
DEFAULT_WISHLIST_DESIGN_CLASSES = (
    "o_wsale_products_opt_layout_catalog o_wsale_products_opt_design_thumbs "
    "o_wsale_products_opt_name_color_regular o_wsale_products_opt_thumb_cover "
    "o_wsale_products_opt_img_secondary_show "
    "o_wsale_products_opt_img_hover_zoom_out_light o_wsale_products_opt_has_cta "
    "o_wsale_products_opt_actions_inline o_wsale_products_opt_has_description "
    "o_wsale_products_opt_actions_promote o_wsale_products_opt_cc1"
)

WISHLIST_EXCLUDED_SHOP_DESIGN_CLASSES = {
    "o_wsale_products_opt_has_wishlist",
    "o_wsale_products_opt_has_comparison",
    "o_wsale_products_opt_actions_onhover",
    "o_wsale_products_opt_wishlist_fixed",
    "o_wsale_products_opt_wishlist_fixed_onhover",
    "o_wsale_products_opt_wishlist_inline",
}

# Website configurator

SHOP_PAGE_STYLE_MAPPING = {
    "classic_grid": {
        "title": _lt("Classic Grid"),
        "preview_url": "/ecommerce_previews/classic_grid.html",
        "img_src": "/website_sale/static/src/img/configurator/shop/classic_grid.webp",
        "views": {"enable": [], "disable": []},
        "website_fields": {
            "show_category_title": False,
            "show_category_description": True,
            "align_category_content": False,
            "shop_opt_products_design_classes": "o_wsale_products_opt_layout_catalog "
            "o_wsale_products_opt_design_thumbs "
            "o_wsale_products_opt_name_color_regular "
            "o_wsale_products_opt_thumb_cover "
            "o_wsale_products_opt_img_secondary_show "
            "o_wsale_products_opt_img_hover_zoom_out_light "
            "o_wsale_products_opt_has_cta "
            "o_wsale_products_opt_actions_onhover "
            "o_wsale_products_opt_has_wishlist "
            "o_wsale_products_opt_wishlist_fixed "
            "o_wsale_products_opt_cc1 "
            "o_wsale_products_opt_rounded_2 "
            "o_wsale_products_opt_has_comparison "
            "o_wsale_products_opt_actions_promote",
        },
    },
    "modern_grid": {
        "title": _lt("Modern Grid"),
        "preview_url": "/ecommerce_previews/modern_grid.html",
        "img_src": "/website_sale/static/src/img/configurator/shop/modern_grid.webp",
        "views": {
            "enable": [
                "website_sale.products_mobile_cols_single",  # Mobile cols single
                "website_sale.products_attributes_top",  # Filters
                "website_sale.filmstrip_categories_grid",  # Category style
            ],
            "disable": [
                "website_sale.products_attributes"  # Filters
            ],
        },
        "website_fields": {
            "show_category_title": True,
            "show_category_description": True,
            "align_category_content": False,
            "shop_ppr": 5,
            "shop_gap": "0px",
            "shop_page_container": "fluid",  # Content fullwidth
            "shop_opt_products_design_classes": "o_wsale_products_opt_thumb_cover "
            "o_wsale_products_opt_img_hover_zoom_out_light "
            "o_wsale_products_opt_has_cta "
            "o_wsale_products_opt_has_wishlist "
            "o_wsale_products_opt_has_comparison "
            "o_wsale_products_opt_actions_onhover "
            "o_wsale_products_opt_wishlist_fixed "
            "o_wsale_products_opt_layout_catalog "
            "o_wsale_products_opt_design_grid "
            "o_wsale_products_opt_actions_theme "
            "o_wsale_products_opt_img_secondary_show "
            "o_wsale_products_opt_thumb_4_5 "
            "o_wsale_products_opt_text_align_center",
        },
    },
    "showcase": {
        "title": _lt("Showcase"),
        "preview_url": "/ecommerce_previews/showcase.html",
        "img_src": "/website_sale/static/src/img/configurator/shop/showcase.webp",
        "views": {
            "enable": [
                "website_sale.products_shop_title_align",  # Shop title centered
                "website_sale.filmstrip_categories_pills",  # Category style
                "website_sale.products_attributes_top",  # Filters
                "website_sale.floating_bar",  # Toolbar/floating
            ],
            "disable": [
                "website_sale.products_attributes"  # Filters
            ],
        },
        "website_fields": {
            "show_category_title": True,
            "show_category_description": True,
            "align_category_content": True,
            "shop_gap": "0px",
            "shop_page_container": "fluid",  # Content fullwidth
            "shop_opt_products_design_classes": "o_wsale_products_opt_name_color_regular "
            "o_wsale_products_opt_thumb_cover "
            "o_wsale_products_opt_has_cta "
            "o_wsale_products_opt_has_wishlist "
            "o_wsale_products_opt_has_description "
            "o_wsale_products_opt_actions_inline "
            "o_wsale_products_opt_cc o_wsale_products_opt_cc5 "
            " o_wsale_products_opt_actions_theme "
            "o_wsale_products_opt_thumb_4_3 "
            "o_wsale_products_opt_layout_list "
            "o_wsale_products_opt_design_showcase "
            "o_wsale_products_opt_rounded_0",
        },
    },
    "chips_contained": {
        "title": _lt("Minimal Cards"),
        "preview_url": "/ecommerce_previews/chips_contained.html",
        "img_src": "/website_sale/static/src/img/configurator/shop/chips_contained.webp",
        "views": {
            "enable": [
                "website_sale.products_shop_title_align",  # Shop title centered
                "website_sale.products_mobile_cols_single",  # Mobile cols single
                "website_sale.filmstrip_categories_bordered",  # Category style
                "website_sale.products_attributes_top",  # Filters
            ],
            "disable": [
                "website_sale.products_attributes"  # Filters
            ],
        },
        "website_fields": {
            "show_category_title": True,
            "show_category_description": True,
            "align_category_content": True,
            "shop_ppr": 4,
            "shop_gap": "16px",
            "shop_opt_products_design_classes": "o_wsale_products_opt_name_color_regular "
            "o_wsale_products_opt_thumb_cover "
            "o_wsale_products_opt_img_secondary_show "
            "o_wsale_products_opt_img_hover_zoom_out_light "
            "o_wsale_products_opt_has_cta "
            "o_wsale_products_opt_has_wishlist "
            "o_wsale_products_opt_has_comparison "
            "o_wsale_products_opt_actions_inline "
            "o_wsale_products_opt_wishlist_inline "
            "o_wsale_products_opt_actions_promote "
            "o_wsale_products_opt_cc o_wsale_products_opt_cc1 "
            "o_wsale_products_opt_rounded_4 "
            "o_wsale_products_opt_layout_catalog "
            "o_wsale_products_opt_design_chips",
        },
    },
    "condensed_list": {
        "title": _lt("Condensed List"),
        "preview_url": "/ecommerce_previews/condensed_list.html",
        "img_src": "/website_sale/static/src/img/configurator/shop/condensed_list.webp",
        "views": {
            "enable": [
                "website_sale.filmstrip_categories_images"  # Category style
            ],
            "disable": [],
        },
        "website_fields": {
            "show_category_title": True,
            "show_category_description": True,
            "align_category_content": False,
            "shop_gap": "4px",
            "shop_opt_products_design_classes": "o_wsale_products_opt_name_color_regular "
            "o_wsale_products_opt_thumb_cover "
            "o_wsale_products_opt_has_cta "
            "o_wsale_products_opt_has_wishlist "
            "o_wsale_products_opt_actions_inline "
            "o_wsale_products_opt_cc o_wsale_products_opt_cc1 "
            "o_wsale_products_opt_rounded_1 "
            "o_wsale_products_opt_actions_promote "
            "o_wsale_products_opt_layout_list "
            "o_wsale_products_opt_design_condensed "
            "o_wsale_products_opt_name_size_body",
        },
    },
    "cards": {
        "title": _lt("Visual Cards"),
        "preview_url": "/ecommerce_previews/cards.html",
        "img_src": "/website_sale/static/src/img/configurator/shop/cards.webp",
        "views": {
            "enable": [
                "website_sale.products_mobile_cols_single",  # Mobile cols single
                "website_sale.filmstrip_categories_large_images",  # Category style
                "website_sale.products_attributes_top",  # Filters
            ],
            "disable": [
                "website_sale.products_attributes"  # Filters
            ],
        },
        "website_fields": {
            "show_category_title": False,
            "show_category_description": True,
            "align_category_content": False,
            "shop_ppr": 4,
            "shop_gap": "8px",
            "shop_opt_products_design_classes": "o_wsale_products_opt_name_color_regular "
            "o_wsale_products_opt_thumb_cover "
            "o_wsale_products_opt_img_secondary_show "
            "o_wsale_products_opt_img_hover_zoom_out_light "
            "o_wsale_products_opt_has_cta "
            "o_wsale_products_opt_has_wishlist "
            "o_wsale_products_opt_actions_onhover "
            "o_wsale_products_opt_wishlist_fixed "
            "o_wsale_products_opt_actions_subtle "
            "o_wsale_products_opt_rounded_2 "
            "o_wsale_products_opt_layout_catalog "
            "o_wsale_products_opt_design_cards "
            "o_wsale_products_opt_thumb_4_5 "
            "o_wsale_products_opt_has_comparison",
        },
    },
}
PRODUCT_PAGE_STYLE_MAPPING = {
    "classic": {
        "title": _lt("Classic"),
        "preview_url": "/ecommerce_previews/classic.html",
        "img_src": "/website_sale/static/src/img/configurator/product/classic.webp",
        "views": {"enable": [], "disable": []},
        "website_fields": {"product_page_image_roundness": "medium"},
    },
    "image_grid": {
        "title": _lt("Image Grid"),
        "preview_url": "/ecommerce_previews/image_grid.html",
        "img_src": "/website_sale/static/src/img/configurator/product/image_grid.webp",
        "views": {"enable": [], "disable": []},
        "website_fields": {
            "product_page_image_width": "66_pc",
            "product_page_cols_order": "inverse",
            "product_page_image_layout": "grid",
            "product_page_image_spacing": "medium",
            "product_page_image_roundness": "medium",
            "product_page_image_ratio": "2_3",
        },
    },
    "large_grid": {
        "title": _lt("Showcase Grid"),
        "preview_url": "/ecommerce_previews/large_grid.html",
        "img_src": "/website_sale/static/src/img/configurator/product/large_grid.webp",
        "views": {
            "enable": [
                # Purchase style
                "website_sale.cta_wrapper_large",
                "website_sale.product_buy_now_large",
                "website_sale.product_quantity_large",
            ],
            "disable": [
                "website_sale.cta_separator",  # Separator
                "website_sale.cta_wrapper_boxed",  # Purchase style
            ],
        },
        "website_fields": {
            "product_page_image_width": "100_pc",
            "product_page_image_layout": "grid",
            "product_page_image_spacing": "big",
            "product_page_image_roundness": "big",
            "product_page_image_ratio": "16_9",
        },
    },
    "focused": {
        "title": _lt("Focused"),
        "preview_url": "/ecommerce_previews/focused.html",
        "img_src": "/website_sale/static/src/img/configurator/product/focused.webp",
        "views": {
            "enable": [
                # Purchase style
                "website_sale.cta_wrapper_large",
                "website_sale.product_buy_now_large",
                "website_sale.product_quantity_large",
            ],
            "disable": [
                "website_sale.cta_wrapper_boxed"  # Purchase style
            ],
        },
        "website_fields": {
            "product_page_image_width": "66_pc",
            "product_page_image_layout": "grid",
            "product_page_grid_columns": 1,
            "product_page_image_spacing": "small",
            "product_page_image_roundness": "small",
        },
    },
    "functional": {
        "title": _lt("Functional"),
        "preview_url": "/ecommerce_previews/functional.html",
        "img_src": "/website_sale/static/src/img/configurator/product/functional.webp",
        "views": {
            "enable": [
                "website_sale.carousel_product_indicators_bottom",  # Thumbnail position
                "website_sale.cta_wrapper_boxed",  # Purchase style
            ],
            "disable": [
                "website_sale.carousel_product_indicators_left",  # Thumbnail position
                # Purchase style
                "website_sale.cta_wrapper_large",
                "website_sale.product_buy_now_large",
                "website_sale.product_quantity_large",
            ],
        },
        "website_fields": {
            "product_page_image_width": "33_pc",
            "product_page_image_roundness": "small",
        },
    },
    "large_image": {
        "title": _lt("Large Image"),
        "preview_url": "/ecommerce_previews/large_image.html",
        "img_src": "/website_sale/static/src/img/configurator/product/large_image.webp",
        "views": {
            "enable": [
                "website_sale.carousel_product_indicators_bottom",  # Thumbnail position
                "website_sale.cta_wrapper_boxed",  # Purchase style
            ],
            "disable": [
                "website_sale.carousel_product_indicators_left",  # Thumbnail position
                "website_sale.cta_separator",  # Separator
                # Purchase style
                "website_sale.cta_wrapper_large",
                "website_sale.product_buy_now_large",
                "website_sale.product_quantity_large",
            ],
        },
        "website_fields": {
            "product_page_image_width": "100_pc",
            "product_page_image_ratio": "21_9",
        },
    },
}

_COMMON_PRODUCT_SNIPPET = {
    "filter_xmlid": "website_sale.dynamic_filter_newest_arrivals",
    "template_key": "website_sale.dynamic_filter_template_product_product_products_item",
    "data_attributes": {
        "product-category-id": "all",
        "number-of-elements": "4",
        "number-of-elements-small-devices": "2",
        "split-variants": "true",
    },
    "add_classes": [
        "o_wsale_products_opt_design_cards",
        "o_wsale_products_opt_has_comparison",
        {
            "s_dynamic_snippet_title": (
                "s_dynamic_snippet_title_aside col-lg-3 flex-lg-column justify-content-lg-start"
            )
        },
    ],
    "remove_classes": [
        "o_wsale_products_opt_design_thumbs",
        "o_wsale_products_opt_has_description",
    ],
}


def _product_snippet(snippet_name, **extra_data_attributes):
    return {
        **_COMMON_PRODUCT_SNIPPET,
        "data_attributes": {
            **_COMMON_PRODUCT_SNIPPET["data_attributes"],
            "snippet": snippet_name,
            **extra_data_attributes,
        },
    }


SNIPPET_DEFAULTS = {
    "website_sale.s_dynamic_snippet_products_carousel": _product_snippet(
        "s_dynamic_snippet_products_carousel", **{"carousel-interval": "5000"}
    ),
    "website_sale.s_dynamic_snippet_products_grid": _product_snippet(
        "s_dynamic_snippet_products_grid", **{"grid-columns": "4", "mobile-columns": "2"}
    ),
    "website_sale.s_dynamic_snippet_category_list": {
        "filter_xmlid": "website_sale.dynamic_filter_category_list",
        "template_key": (
            "website_sale.dynamic_filter_template_product_public_category_clickable_items"
        ),
        "data_attributes": {
            "snippet": "s_dynamic_snippet_category_list",
            "show-parent": "true",
            "columns": "4",
            "rounded": "2",
            "gap": "2",
            "size": "medium",
            "alignment": "center",
        },
    },
}

PRODUCT_FEED_SOFT_LIMIT = 5000
PRODUCT_FEED_HARD_LIMIT = 6000

# Google Merchant Center
GMC_SUPPORTED_UOM = {
    "oz",
    "lb",
    "mg",
    "g",
    "kg",
    "floz",
    "pt",
    "ct",
    "qt",
    "gal",
    "ml",
    "cl",
    "l",
    "cbm",
    "in",
    "ft",
    "yd",
    "cm",
    "m",
    "sqft",
    "sqm",
}
GMC_BASE_MEASURE = re.compile(r"(?P<base_count>\d+)?\s*(?P<base_unit>[a-z]+)")

SHOP_PATH = "/shop"

DIRECT_MAPPED_ATTRIBUTE_IDENTIFIERS = {"color", "size", "material", "brand", "pattern"}

MAX_EXPANDED_FILTER_SECTIONS = 4

TAX_EXCLUDED_COUNTRIES = {"CA", "US"}

DELIVERY_ESTIMATE_MARGIN_DAYS = 30
