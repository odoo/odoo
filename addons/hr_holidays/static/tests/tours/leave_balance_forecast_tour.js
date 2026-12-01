import { registry } from "@web/core/registry";
import { stepUtils } from "@web_tour/tour_utils";

registry.category("web_tour.tours").add("leave_balance_forecast_tour", {
    steps: () => [
        stepUtils.showAppsMenuItem(),
        {
            content: "Open the Time Off app",
            trigger: ".o_app[data-menu-xmlid='hr_holidays.menu_hr_holidays_root']",
            run: "click",
        },
        {
            content: "Wait for the Time Off app to be loaded",
            trigger: ".o_calendar_day_top",
        },
        {
            content: "Open the Reporting menu",
            trigger: ".o-dropdown[data-menu-xmlid='hr_holidays.menu_hr_holidays_report']",
            run: "click",
        },
        {
            content: "Open the Balance Forecast, which is right after the Balance menu",
            trigger:
                ".o-dropdown-item[data-menu-xmlid='hr_holidays.menu_hr_holidays_balance'] + .o-dropdown-item[data-menu-xmlid='hr_holidays.menu_hr_holidays_balance_forecast']",
            run: "click",
        },
        {
            content: "The forecast opens on the employee of the user",
            trigger: ".o_searchview_facet:contains('Forecast Alice')",
        },
        {
            content: "The forecast opens on the next 12 months",
            trigger: ".o_searchview_facet:contains('Next 12 Months')",
        },
        {
            content: "There is no graph button",
            trigger: ".o_graph_view:not(:has(.o_graph_button))",
        },
        {
            content: "The forecast of the employee of the user is displayed",
            trigger: ".o_graph_view:not(:has(.o_view_nocontent)) .o_graph_canvas_container canvas",
        },
        {
            content: "The remaining hours are displayed by default",
            trigger: ".o_report_measures:contains('Remaining Hours')",
            run: "click",
        },
        {
            content: "The 'Count' option of the measures dropdown button can't be displayed",
            trigger: ".o-dropdown--menu:not(:has(.o_menu_item:contains('Count')))",
        },
        {
            content: "The employees pager shows the only searched employee",
            trigger: ".o_time_off_forecast_pager .o_pager_limit:contains('1')",
        },
    ],
});
