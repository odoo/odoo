import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("test_click_and_dblclick_event_from_calendar", {
    steps: () => [
        {
            content: "Open the popover of the request",
            trigger: 'a[data-event-id="1"]',
            run: "click",
        },
        {
            content: "Check that the popover shows the correct request",
            trigger: ".o_popover_header:contains('clean the room')",
        },
        {
            content: "Check that the popover fields are readonly",
            trigger: ".o_popover_body:not(:has(.o_select_menu)) .o_field_widget[name='maintenance_type'] span:contains('Preventive')",
        },
        {
            content: "Close the popover",
            trigger: ".o_card_popover_close",
            run: "click",
        },
        {
            content: "Enter event form",
            trigger: 'a[data-event-id="1"]',
            run: "dblclick",
        },
        {
            content: "Change the name of the form",
            trigger: "input#name_0",
            run: "edit make your bed",
        },
        {
            content: "Save name change",
            trigger: 'button[data-hotkey="s"]',
            run: "click",
        },
        {
            content: "Return to calendar",
            trigger: ".o_back_button",
            run: "click",
        },
        {
            content: "Move to next week",
            trigger: ".o_calendar_button_next",
            run: "click",
        },
        {
            content: "Access occurrence",
            trigger: 'a[data-event-id="2"]',
            run: "dblclick",
        },
        {
            content: "Change Scheduled End",
            trigger: "button.o_daterange_end",
            run: "click",
        },
        {
            trigger: 'input[data-field="schedule_end"]',
            async run({ edit, anchor }) {
                const value = luxon.DateTime.fromFormat(anchor.value, "MM/dd/yyyy hh:mm:ss a")
                    .plus({ hours: 1 })
                    .toFormat("MM/dd/yyyy hh:mm:ss a");
                await edit(value);
            },
        },
        {
            content: "Return to calendar",
            trigger: ".o_back_button",
            run: "click",
        },
        {
            content: "Open the popover of the occurrence",
            trigger: 'a[data-event-id="2"]',
            run: "click",
        },
        {
            content: "Check that the popover shows the original request",
            trigger: ".o_popover_header:contains('make your bed')",
        },
        {
            content: "Close the popover",
            trigger: ".o_card_popover_close",
            run: "click",
        },
    ],
});

registry.category("web_tour.tours").add("test_drag_and_drop_event_in_calendar", {
    steps: () => [
        {
            content: "Open calendar display selector",
            trigger: ".scale_button_selection",
            run: "click",
        },
        {
            content: "Select monthly display",
            trigger: ".o_scale_button_month",
            run: "click",
        },
        {
            content: 'Wait for monthly view to load',
            trigger: '.fc-dayGridMonth-view',
        },
        {
            content: "Move event to 15th of the month",
            trigger: 'a[data-event-id="1"]',
            run: 'drag_and_drop .fc-daygrid-day[data-date$="15"] .fc-daygrid-day-events',
        },
        {
            content: "Move occurrence to 20th of the month (nothing should happen)",
            trigger: 'a[data-event-id="2"]',
            run: 'drag_and_drop .fc-daygrid-day[data-date$="20"] .fc-daygrid-day-events',
        },
    ],
});
