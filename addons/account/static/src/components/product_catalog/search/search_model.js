import { proxy } from "@odoo/owl";
import { SearchModel } from "@web/search/search_model";

export class AccountProductCatalogSearchModel extends SearchModel {
    setup() {
        super.setup(...arguments);
        this.sectionState = proxy({ selectedSectionId: null, filterBySection: false });
        this.catalogSections = [];
        this.catalogOrderDetails = { name: "", amount_untaxed: 0.0 };
    }

    async load(config) {
        await super.load(config);

        const showSections = config.context.show_sections;
        if (!showSections) {
            return;
        }

        const { name, sections, amountUntaxed } = await this.orm.call(
            config.context.product_catalog_order_model,
            "get_catalog_section_data",
            [config.context.product_catalog_order_id],
            this._getSectionInfoParams(config)
        );
        this.catalogOrderDetails.name = name;
        this.catalogOrderDetails.amount_untaxed = amountUntaxed;
        this.catalogSections = sections;

        if (sections.length) {
            this.selectedSectionId = sections[sections.length - 1].id;
        }
    }

    get selectedSectionId() {
        return this.sectionState.selectedSectionId;
    }

    set selectedSectionId(sectionId) {
        this.sectionState.selectedSectionId = sectionId;
    }

    get filterBySection() {
        return this.sectionState.filterBySection;
    }

    set filterBySection(filterBySection) {
        this.sectionState.filterBySection = filterBySection;
    }

    setSelectedSection(sectionId) {
        this.selectedSectionId = sectionId;
        this._notify({ force: true });
    }

    setFilterBySection(filtered) {
        this.filterBySection = filtered;
        this._notify({ force: true });
    }

    _getSectionInfoParams(config) {
        return {
            child_field: config.context.child_field,
        };
    }
}
