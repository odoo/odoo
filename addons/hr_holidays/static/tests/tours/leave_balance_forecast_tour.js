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
            content: "There is no filters, group by nor favorites menu in the search bar",
            trigger: ".o_control_panel:not(:has(.o_searchview_dropdown_toggler))",
        },
        {
            content: "The forecast opens on the next 12 months",
            trigger: ".o_time_off_forecast_months:contains('Next 12 Months')",
            run: "click",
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
        {
            content: "Type a part of the name of an employee",
            trigger: ".o_searchview_input",
            run: "edit Forecast",
        },
        {
            content: "The employee can be searched",
            trigger: ".o_searchview_autocomplete .o-dropdown-item:contains('Employee')",
        },
        {
            content: "No custom filter can be added",
            trigger: ".o_searchview_autocomplete:not(:contains('Custom Filter'))",
        },
        {
            content: "Search the employees whose name contains the typed text",
            trigger: ".o_searchview_input",
            run: "press Enter",
        },
        {
            content: "Click on the employee facet, which can't be edited",
            trigger:
                ".o_searchview_facet:contains('Forecast Alice or Forecast') .o_searchview_facet_label",
            run: "click",
        },
        {
            content: "Go back to the next 12 months, to let the time to a dialog to be opened",
            trigger: ".o_time_off_forecast_months",
            run: "click",
        },
        {
            content: "Display the next 12 months",
            trigger: ".o-dropdown--menu .o_menu_item:contains('Next 12 Months')",
            run: "click",
        },
        {
            content:
                "The forecast is on the next 12 months, and the custom filter dialog wasn't opened",
            trigger:
                "body:not(:has(.modal)) .o_time_off_forecast_months:contains('Next 12 Months')",
        },
    ],
});
