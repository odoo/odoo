import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("test_survey_qanda_participant", {
    steps: () => [
        {
            trigger: ".o_survey_qanda_form textarea.o_survey_qanda_input",
            run: "edit Is this the real life?",
        },
        {
            trigger: ".o_survey_qanda_form button.o_survey_qanda_send",
            run: "click",
        },
        {
            content: "The question is listed at once",
            trigger: ".o_survey_qanda_list .o_survey_qanda_card:contains(Is this the real life?)",
        },
    ],
});

registry.category("web_tour.tours").add("test_survey_qanda_board", {
    steps: () => [
        {
            trigger: ".o_form_view button[name=action_open_qanda_board]",
            run: "click",
        },
        {
            trigger: ".o_survey_qanda_board_card:contains(Is this the real life?) textarea",
            run: "edit Is this just fantasy?",
        },
        {
            trigger: ".o_survey_qanda_board_card:contains(Is this the real life?) button:contains(Answer)",
            run: "click",
        },
        {
            content: "The question moves to the Answered column",
            trigger: ".o_survey_qanda_board_column:contains(Answered) .o_survey_qanda_board_card:contains(Is this just fantasy?)",
        },
    ],
});

registry.category("web_tour.tours").add("test_survey_qanda_presenter", {
    steps: () => [
        {
            content: "The question on screen is in the spotlight, with its answer",
            trigger: ".o_survey_qanda_present_spotlight:contains(Is this the real life?):contains(Is this just fantasy?)",
        },
        {
            content: "The other questions are listed by votes",
            trigger: ".o_survey_qanda_present_item:first:contains(Caught in a landslide?)",
        },
    ],
});
