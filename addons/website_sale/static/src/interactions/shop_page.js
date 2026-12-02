import { Interaction } from '@web/public/interaction';
import { registry } from '@web/core/registry';
import { hasTouch, isBrowserFirefox } from '@web/core/browser/feature_detection';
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
        '.o_wsale_filmstrip_wrapper': {
            't-on-mousedown': this.onMouseDown,
            't-on-mouseleave': this.onMouseLeave,
            't-on-mouseup': this.onMouseUp,
            't-on-mousemove': this.onMouseMove,
            't-on-click': this.onMouseClick,
        },
        '.o_wsale_attribute_search_bar': { 't-on-input': this.searchAttributeValues },
        '.o_wsale_view_more_btn': { 't-on-click': this.onToggleViewMoreLabel },
    };

    setup() {
        this.filmStripStartX = 0;
        this.filmStripIsDown = false;
        this.filmStripScrollLeft = 0;
        this.filmStripMoved = false;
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
    }

    /**
     * Update the URL search params based on the selected attribute values and tags.
     *
     * @param {Event} ev
     */
    async onChangeAttribute(ev) {
        const form = ev.currentTarget.closest('form');
<<<<<<< 5922132d66dc7deee5a02a4da0102eca56e4b3c0
        const searchParams = this._getSearchParams(form);
||||||| 9d6046a471edb926e92ba87dbf98318ae38e8f04
        const filters = form.querySelectorAll('input:checked, select');
        const attributeValues = new Map();
        const tags = new Set();
        for (const filter of filters) {
            if (filter.value) {
                if (filter.name === 'attribute_value') {
                    // Group attribute value ids by attribute id.
                    const [attributeId, attributeValueId] = filter.value.split('-');
                    const valueIds = attributeValues.get(attributeId) ?? new Set();
                    valueIds.add(attributeValueId);
                    attributeValues.set(attributeId, valueIds);
                } else if (filter.name === 'tags') {
                    tags.add(filter.value);
                }
            }
        }
=======
        const filters = form.querySelectorAll('input:checked, select');
        const attributeValues = new Map();
        const tags = new Set();
>>>>>>> 5e17a6c61645614c9c27ab688530e06ba0a2dc32
        const url = new URL(form.action);
<<<<<<< 5922132d66dc7deee5a02a4da0102eca56e4b3c0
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
||||||| 9d6046a471edb926e92ba87dbf98318ae38e8f04
        const searchParams = url.searchParams;
        // Aggregate all attribute values belonging to the same attribute into a single
        // `attribute_values` search param.
        for (const entry of attributeValues.entries()) {
            searchParams.append('attribute_values', `${entry[0]}-${[...entry[1]].join(',')}`);
=======
        const searchParams = url.searchParams;
        for (const filter of filters) {
            if (filter.value) {
                this._applyFilter(filter, searchParams, attributeValues, tags);
            }
        }
        // Aggregate all attribute values belonging to the same attribute into a single
        // `attribute_values` search param.
        for (const entry of attributeValues.entries()) {
            searchParams.append('attribute_values', `${entry[0]}-${[...entry[1]].join(',')}`);
>>>>>>> 5e17a6c61645614c9c27ab688530e06ba0a2dc32
        }
        return searchParams;
    }

    /**
     * Apply the value of a single checked filter to the shop search.
     *
     * Override this method to support additional filters.
     *
     * @param {HTMLInputElement|HTMLSelectElement} filter - The filter input, with a value.
     * @param {URLSearchParams} searchParams - The search params of the redirection URL.
     * @param {Map<string, Set<string>>} attributeValues - The selected attribute value ids, grouped by attribute id.
     * @param {Set<string>} tags - The selected tag ids.
     * @return {void}
     */
     _applyFilter(filter, searchParams, attributeValues, tags) {
        switch (filter.name) {
            case 'attribute_value': {
                // Group attribute value ids by attribute id.
                const [attributeId, attributeValueId] = filter.value.split('-');
                const valueIds = attributeValues.get(attributeId) ?? new Set();
                valueIds.add(attributeValueId);
                attributeValues.set(attributeId, valueIds);
                break;
            }
            case 'tags':
                tags.add(filter.value);
                break;
        }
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
