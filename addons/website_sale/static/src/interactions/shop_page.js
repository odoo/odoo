import { Interaction } from '@web/public/interaction';
import { registry } from '@web/core/registry';
import { hasTouch, isBrowserFirefox } from '@web/core/browser/feature_detection';
import { useGridNavigation } from "@web/core/navigation/grid_navigation";
import { redirect } from '@web/core/utils/urls';
import { setElementContent } from "@web/core/utils/html";
import { _t } from "@web/core/l10n/translation";
import wSaleUtils from "@website_sale/js/website_sale_utils";

export class ShopPage extends Interaction {
    static selector = '.o_wsale_products_page';
    dynamicContent = {
        'form.js_attributes input, form.js_attributes select': {
            't-on-change.prevent': this.onChangeAttribute,
        },
        '.o_wsale_products_searchbar_form': { 't-on-submit': this.onSearch },
        '.o_wsale_ribbon_filter': { 't-on-click.prevent': this.onRibbonFilter },
        '.o_wsale_filmstrip_wrapper': {
            't-on-mousedown': this.onMouseDown,
            't-on-mouseleave': this.onMouseLeave,
            't-on-mouseup': this.onMouseUp,
            't-on-mousemove': this.onMouseMove,
            't-on-click': this.onMouseClick,
            "t-on-keydown": (ev) => this.filmstripNavigator.onKeydown(ev),
            "t-on-focusout": (ev) => this.filmstripNavigator.onFocusout(ev),
        },
        '.o_wsale_attribute_search_bar': { 't-on-input': this.searchAttributeValues },
        '.o_wsale_view_more_btn': { 't-on-click': this.onToggleViewMoreLabel },
    };

    setup() {
        this.filmStripStartX = 0;
        this.filmStripIsDown = false;
        this.filmStripScrollLeft = 0;
        this.filmStripMoved = false;
        this.filmstripNavigator = useGridNavigation({ cells: ".o_wsale_filmstrip_link" });
    }

    start() {
        // This allows conditional styling for the filmstrip.
        const filmstripContainer = this.el.querySelector('#o_wsale_categories_filmstrip');
        const filmstripWrapper = this.el.querySelector('.o_wsale_filmstrip_wrapper');
        const isFilmstripScrollable = filmstripWrapper
            ? filmstripWrapper.scrollWidth > filmstripWrapper.clientWidth
            : false;
        if (isBrowserFirefox() || hasTouch() || !isFilmstripScrollable) {
            filmstripContainer?.classList.add('o_wsale_filmstrip_fancy_disabled');
        }
        if (filmstripWrapper) {
            this.filmstripNavigator.updateDom(filmstripWrapper);
        }
    }

    /**
     * Update the URL search params based on the selected attribute values and tags.
     *
     * @param {Event} ev
     */
    async onChangeAttribute(ev) {
        const form = ev.currentTarget.closest('form');
        const searchParams = this._getSearchParams(form);
        const url = new URL(form.action);
        await wSaleUtils.updateShopContent(this, {
            url,
            searchParams,
        });
    }

    _getSearchParams(form) {
        const filters = form.querySelectorAll('input:checked, select');
        const attributeValueSlugs = Array.from(filters).filter(
            filter => filter.name === 'attribute_value' && filter.value
        ).map(filter => filter.value);
        // Ignore the ghost input created by Multirange.
        form.querySelectorAll(".o_attr_range.original").forEach((range) => {
            const min = range.valueLow;
            const max = range.valueHigh;
            const { attributeSlug, valueSlugs } = range.dataset;
            const slugs = JSON.parse(valueSlugs || "[]");
            if (!(min === 0 && max === Number(range.max))) {
                attributeValueSlugs.push(`${attributeSlug}/${slugs[min]}<${slugs[max]}`);
            }
        });
        const tagSlugs = Array.from(filters).filter(
            filter => filter.name === 'tags' && filter.value
        ).map(filter => filter.value);
        const attributeValueParams = wSaleUtils.getAttributeValueParams(attributeValueSlugs);
        const url = new URL(form.action);
        const searchParams = new URLSearchParams({
            ...Object.fromEntries(wSaleUtils.clearAttributeValueParams(url.searchParams)),
            ...Object.fromEntries(attributeValueParams),
        });
        // Aggregate all tags into a single `tags` search param, with duplicates removed.
        if (tagSlugs.length) {
            searchParams.set('tags', [...new Set(tagSlugs)].join(','));
        }
        return searchParams;
    }

    /**
     * Update the URL search params based on the search query.
     *
     * @param {Event} ev
     */
    onSearch(ev) {
        if (!this.el.querySelector('.dropdown_sorty_by')) return;
        const form = ev.currentTarget;
        if (!ev.defaultPrevented && !form.matches('.disabled')) {
            ev.preventDefault();
            const url = new URL(form.action);
            const searchParams = url.searchParams;
            if (form.querySelector('[name=noFuzzy]')?.value === 'true') {
                searchParams.set('noFuzzy', 'true');
            }
            const input = form.querySelector('input.search-query');
            searchParams.set(input.name, input.value);
            redirect(`${url.pathname}?${searchParams.toString()}`);
        }
    }

    /**
     * Apply an on-sale / in-stock ribbon filter without a full page reload.
     *
     * @param {Event} ev
     */
    async onRibbonFilter(ev) {
        const url = new URL(ev.currentTarget.href);
        await wSaleUtils.updateShopContent(this, {
            url,
            searchParams: url.searchParams,
        });
    }

    onMouseDown(ev) {
        this.filmStripIsDown = true;
        this.filmStripStartX = ev.pageX - ev.currentTarget.offsetLeft;
        this.filmStripScrollLeft = ev.currentTarget.scrollLeft;
        this.filmStripMoved = false;
    }

    onMouseLeave(ev) {
        if (!this.filmStripIsDown) {
            return;
        }
        ev.currentTarget.classList.remove('activeDrag');
        this.filmStripIsDown = false
    }

    onMouseUp(ev) {
        this.filmStripIsDown = false;
        ev.currentTarget.classList.remove('activeDrag');
    }

    onMouseMove(ev) {
        if (!this.filmStripIsDown) return;
        ev.preventDefault();
        ev.currentTarget.classList.add('activeDrag');
        this.filmStripMoved = true;
        const x = ev.pageX - ev.currentTarget.offsetLeft;
        const walk = (x - this.filmStripStartX) * 2;
        ev.currentTarget.scrollLeft = this.filmStripScrollLeft - walk;
    }

    onMouseClick(ev) {
        if (this.filmStripMoved) {
            ev.stopPropagation();
            ev.preventDefault();
        }
    }

    /**
     * Search attribute values based on the input text.
     *
     * @param {Event} ev
     */
    searchAttributeValues(ev) {
        const input = ev.target;
        const searchValue = input.value.toLowerCase();

        document.querySelectorAll(`#${input.dataset.containerId} .form-check`).forEach(item => {
            const labelText = item.querySelector('.form-check-label').textContent.toLowerCase();
            item.style.display = labelText.includes(searchValue) ? '' : 'none'
        });
    }

    /**
     * Toggle the button text between "View More" and "View Less".
     *
     * @param {MouseEvent} ev
     */
    onToggleViewMoreLabel(ev) {
        const button = ev.target;
        const isExpanded = button.getAttribute('aria-expanded') === 'true';

        setElementContent(button, isExpanded ? _t("View Less") : _t("View More"));
    }
}

registry.category('public.interactions').add('website_sale.shop_page', ShopPage);
