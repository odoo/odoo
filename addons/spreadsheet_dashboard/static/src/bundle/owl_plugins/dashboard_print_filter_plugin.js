import { owlPlugins, registries } from "@odoo/o-spreadsheet";
import { usePlugin } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { getFacetInfo } from "@spreadsheet/global_filters/helpers";

const { SpreadsheetPrintFirstPagePlugin, ModelPlugin } = owlPlugins;
const { DateTime } = luxon;
const { spreadsheetProvidersRegistry } = registries;

const MAX_ELEMENTS_PER_FILTERS = 30;
const MAX_ELEMENTS_PER_FILTERS_IF_AGGREGATED = 15;

const FIRST_PAGE_CSS = /* css */ `
    .o-title-filter-page {
        height: 100%;
        overflow: hidden;
        display: flex;
        min-width: 0;
        flex-direction: column;
    }

    h1 {
        display: flex;
        justify-content: center;
    }

    h3 {
        display: flex;
        justify-content: right;
    }

    .o-ul-filters {
        display: flex;
        overflow: hidden;
        text-overflow: ellipsis;
    }
`;

export class DashboardPrintFilterPlugin extends SpreadsheetPrintFirstPagePlugin {
    static id = "SpreadsheetPrintFirstPagePlugin";

    modelPlugin = usePlugin(ModelPlugin);
    env = this.modelPlugin.model().config.custom.env;

    getFirstPageCSS() {
        return FIRST_PAGE_CSS;
    }

    getFirstPage() {
        const innerPage = document.createElement("div");
        innerPage.classList.add("o-title-filter-page");
        return innerPage;
    }

    getTitle() {
        const title = document.createElement("h1");
        title.textContent = document.querySelector(".o_search_panel_category_value.active").title;
        return title;
    }

    getDate() {
        const printDate = document.createElement("h3");
        printDate.textContent = _t("Printed on: ") + DateTime.now().toLocaleString();
        return printDate;
    }

    getFilters() {
        const ulDiv = document.createElement("div");
        ulDiv.classList.add("o-ul-filters");
        
        const filters = this.modelPlugin.model().getters.getGlobalFilters();
        const promises = [];
        const elements = [];

        filters.forEach(async filter => {
            if (this.modelPlugin.model().getters.isGlobalFilterActive(filter.id)) {
                const filterValue = this.modelPlugin.model().getters.getGlobalFilterValue(filter.id);
                promises.push(getFacetInfo(this.env, filter, filterValue, this.modelPlugin.model().getters).then((info) => {
                    switch (filter.type) {
                        case "date": {
                            if (info.values.length > MAX_ELEMENTS_PER_FILTERS) {
                                const tail = " and " + (info.values.length - MAX_ELEMENTS_PER_FILTERS_IF_AGGREGATED).toString() + " more";
                                elements.push(" • " + info.title + " : " + info.values.splice(0, MAX_ELEMENTS_PER_FILTERS_IF_AGGREGATED).join(" " + info.separator + " ") + tail);
                            } else {
                                elements.push(" • " + info.title + " : " + info.values.join(" " + info.separator + " "));
                            }
                            break;
                        }
                        default: {
                            if (info.values.length > MAX_ELEMENTS_PER_FILTERS) {
                                const tail = " and " + (info.values.length - MAX_ELEMENTS_PER_FILTERS_IF_AGGREGATED).toString() + " more";
                                elements.push(" • " + info.title + " : " + info.operator + " " + info.values.splice(0, MAX_ELEMENTS_PER_FILTERS_IF_AGGREGATED).join(" " + info.separator + " ") + tail);
                            } else {
                                elements.push(" • " + info.title + " : " + info.operator + " " + info.values.join(" " + info.separator + " "));
                            }
                            break;
                        }
                    }
                }));
            }
        });
        Promise.all(promises).then(() => {
            ulDiv.innerText = elements.join("\n\n");
        });
        return ulDiv;
    }

    printFirstPage(page) {
        const innerPage = this.getFirstPage();
        const title = this.getTitle();
        const printDate = this.getDate();
        const filters = this.getFilters();
        
        innerPage.appendChild(title);
        innerPage.appendChild(printDate);
        innerPage.appendChild(filters);

        page.appendChild(innerPage);
        return page;
    }
}

spreadsheetProvidersRegistry.replace("SpreadsheetPrintFirstPagePlugin", DashboardPrintFilterPlugin);
