import { registry } from "@web/core/registry";

/**
 * Makes sure that blog search can be used with the date filtering.
 */
registry.category("web_tour.tours").add("blog_autocomplete_with_date", {
    steps: () => [
        {
            content: "Select first month",
            trigger: "select[name=archive]",
            run: "selectByIndex 1",
            expectUnloadPage: true,
        },
        {
            trigger:
                '#o_wblog_posts_loop span:has(i[data-icon="calendar_today"]):has(a[href="/blog"])',
        },
        {
            content: "Click on search input",
            trigger: "#wrap .o_searchbar_form input",
            run: "click",
        },
        {
            content: "Enter search term",
            trigger: "#o_search_modal input.search-query ",
            run: "edit a",
        },
        {
            trigger: "#o_search_modal .o_dropdown_menu .o_search_result_item",
        },
        {
            content: "Wait for suggestions then click on search icon",
            trigger: "#o_search_modal button.oe_search_button",
            run: "click",
            expectUnloadPage: true,
        },
        {
            content: "Ensure both filters are applied",
            trigger: `#o_wblog_posts_loop:has(span a[data-post="/blog?search=a"]):has(span i[data-icon="calendar_today"]):has(span a[data-post^="/blog?date_begin"]):has(span i[data-icon="search"])`,
        },
    ],
});
