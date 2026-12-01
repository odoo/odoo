import { owlPlugins, components } from "@odoo/o-spreadsheet";
import { patch } from "@web/core/utils/patch";
import { providePlugins, t, useConfig, usePlugin } from "@odoo/owl";
import { getFacetInfo } from "@spreadsheet/global_filters/helpers";

const { SpreadsheetPrintFirstPagePlugin, ModelPlugin } = owlPlugins;
const { SpreadsheetPrint } = components;
const { DateTime } = luxon;

const MAX_ELEMENTS_PER_FILTERS = 30;
const MAX_ELEMENTS_PER_FILTERS_IF_AGGREGATED = 15;

const TITLE_PAGE_CSS = /* css */ `
    height: 100%;
    overflow: hidden;
    display: flex;
    min-width: 0;
    flex-direction: column;
`;

const H1_CSS = /* css */ `
    display: flex;
    justify-content: center;
`;

const H3_CSS = /* css */ `
    display: flex;
    justify-content: right;
`;      

const FILTERS_CSS = /* css */ `
    display: flex;
    overflow: hidden;
    text-overflow: ellipsis;
`;

patch(SpreadsheetPrint.prototype, {
    setup() {
        if (this.model().getters.isDashboard()) {
            providePlugins([DashboardPrintFilterPlugin], { env: this.env });
        }
        super.setup();
    }
});

export class DashboardPrintFilterPlugin extends SpreadsheetPrintFirstPagePlugin {
    static id = "SpreadsheetPrintFirstPagePlugin";

    env = useConfig("env", t.object().optional({}));
    modelPlugin = usePlugin(ModelPlugin);

    printFirstPage(page) {
        const innerPage = document.createElement("div");
        innerPage.classList.add("o-title-filter-page");
        innerPage.style = TITLE_PAGE_CSS
        const title = document.createElement("h1");
        title.textContent = document.querySelector(".o_search_panel_category_value.active").title;
        title.style = H1_CSS;
        page.appendChild(title);
        const printDate = document.createElement("h3");
        printDate.textContent = ("Printed on: " + DateTime.now().toLocaleString());
        printDate.style = H3_CSS;
        page.appendChild(printDate);
        const filters = this.modelPlugin.model().getters.getGlobalFilters();
        const ulDiv = document.createElement("div");
        ulDiv.classList.add("o-ul-filters");
        ulDiv.style = FILTERS_CSS;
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
            innerPage.appendChild(ulDiv);
            page.appendChild(innerPage);
        });
        return page;
    }
}
