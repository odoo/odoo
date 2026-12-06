import { SearchModel } from "@web/search/search_model";

export class AccountProductCatalogSearchModel extends SearchModel {
    setup() {
        super.setup(...arguments);
        this.selectedSectionId = null;
        this.filterBySection = false;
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
            const { catalog_section_id } = config.context;
            this.selectedSectionId = sections.some((section) => section.id === catalog_section_id)
                ? catalog_section_id
                : sections[sections.length - 1].id;
        }
    }

    setSelectedSection(sectionId) {
        this.selectedSectionId = sectionId;
        this._notify();
    }

    setFilterBySection(filtered) {
        this.filterBySection = filtered;
        this._notify();
    }

    _getSectionInfoParams(config) {
        return {
            child_field: config.context.child_field,
        };
    }
}
