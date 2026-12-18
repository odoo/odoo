import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("test_favorite_management", {
    steps: () => [
        {
            trigger:
                ".o_kanban_renderer:not(:has(.o_kanban_record:contains(France - Localizations)))",
        },
        {
            trigger: ".o_facet_remove",
            run: "click",
        },
        {
            trigger: ".o_kanban_renderer:has(.o_kanban_record:contains(France - Localizations))",
        },
        {
            trigger: ".o_searchview_input",
            run: "click",
        },
        {
            trigger: ".o_favorite_menu .o_accordion > .o_menu_item",
            run: "click",
        },
        {
            trigger: ".o_favorite_menu .o_accordion_values .o_input",
            run: "edit Apps1",
        },
        {
            trigger: ".o_save_favorite",
            run: "click",
        },
        {
            trigger: ".o_searchview_facet .o_facet_value:contains(Apps1)",
        },
        {
            trigger: ".o_group_by_menu > .o-dropdown-item:contains(Category)",
            run: "click",
        },
        {
            trigger: ".o_kanban_header:contains(Account Charts)",
        },
        {
            trigger: ".o_favorite_menu .o_add_favorite",
            run: "click",
        },
        {
            trigger: ".o_favorite_menu .o_accordion_values .o_input",
            run: "edit Apps2",
        },
        {
            trigger: ".o_save_favorite",
            run: "click",
        },
        {
            trigger: ".o_favorite_menu .o-dropdown-item:contains(Apps2)",
        },
        {
            trigger: ".o_favorite_menu .o-dropdown-item:contains(Apps1) i:not(:visible)",
            run: "click",
        },
        {
            trigger: ".o_field_domain > div > div",
            run: "click",
        },
        {
            trigger: ".o_model_field_selector",
            run: "click",
        },
        {
            trigger:
                '.o_model_field_selector_popover_item[data-name="id"] .o_model_field_selector_popover_item_name',
            run: "click",
        },
        {
            // "id" is edited with a record selector: pick a single record
            trigger: ".o_field_domain .o_multi_record_selector input",
            run: "edit Base",
        },
        {
            trigger: ".o-autocomplete--dropdown-item:contains(Base):first",
            run: "click",
        },
        {
            trigger: ".o_field_domain .o_multi_record_selector .o_tag",
        },
        {
            trigger: ".o_form_button_save",
            run: "click",
        },
        {
            trigger: ".o_back_button > a",
            run: "click",
        },
        {
            trigger: ".o_facet_values:contains('Apps2')",
        },
        {
            trigger: ".o_kanban_header:contains(Account Charts)",
        },
        {
            trigger: ".o_searchview_input",
            run: "click",
        },
        {
            trigger: ".o_favorite_menu .o-dropdown-item:contains(Apps1)",
            run: "click",
        },
        {
            trigger: ".o_kanban_record:not(.o_kanban_ghost):only",
        },
        {
            trigger: ".o_favorite_menu .o-dropdown-item:contains(Apps1) i:not(:visible)",
            run: "click",
        },
        {
            trigger: ".o_form_view .o_cp_action_menus .o-dropdown",
            run: "click",
        },
        {
            trigger: ".o_popover > .o-dropdown-item:contains(Delete)",
            run: "click",
        },
        {
            trigger: ".o_technical_modal button:contains(Delete)",
            run: "click",
        },
        {
            trigger: ".o_searchview_input",
            run: "click",
        },
        {
            trigger: ".o_favorite_menu .o-dropdown-item:contains(Apps2)",
        },
        {
            content: "There should not be any facet inside the search bar",
            trigger: "body:not(:has(.o_searchview_facet))",
        },
        {
            content: "The Apps1 filter should be deleted",
            trigger: "body:not(:has(.o_favorite_menu .o-dropdown-item:contains(Apps1)))",
        },
    ],
});
