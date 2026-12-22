import { registry } from "@web/core/registry";

const productsQuestion =
    'div.o_survey_question:contains("Which of the following words would you use to describe our products")';
const ecommerceQuestion =
    'div.o_survey_question:contains("What do your think about our new eCommerce")';
const matrixAnswers = [
    ["The new layout and design is fresh and up-to-date", "td:eq(1)"],
    ["It is easy to find the product that I want", "td:eq(2)"],
    ["The tool to compare the products is useful to make a choice", "td:eq(3)"],
    ["The checkout process is clear and secure", "td:eq(2)"],
    ["I have added products to my wishlist", "td:last"],
];

registry.category("web_tour.tours").add("test_survey_participant_flow", {
    steps: () => [
        {
            content: "Select Parseltongue",
            trigger: "select[name='lang_code']",
            run: "select pa_GB",
            expectUnloadPage: true,
        },
        {
            content: "Check Parseltongue translation",
            trigger: "h1.o_survey_main_title:contains('Parseltongue Feedback Form')",
        },
        {
            content: "Select Parseltongue",
            trigger: "select[name='lang_code']",
            run: "select pa_GB",
            expectUnloadPage: true,
        },
        {
            content: "Check Parseltongue translation",
            trigger: "h1.o_survey_main_title:contains('Parseltongue Feedback Form')",
        },
        {
            // Page-1
            content: "Click on Start",
            trigger: 'button.btn:contains("Start")',
            run: "click",
        },
        {
            content: "Check Page translation",
            trigger: ".o_survey_question h2:contains('PA: ')",
        },
        {
            content: "Answer Where do you live",
            trigger: 'div.o_survey_question:contains("Where do you live") input',
            run: "edit Grand-Rosiere",
        },
        {
            content: "Answer When is your date of birth",
            trigger: 'div.o_survey_question:contains("When is your date of birth") input',
            run: "edit 05/05/1980",
        },
        {
            content: "Answer How frequently do you buy products online",
            trigger:
                'div.o_survey_question:contains("How frequently do you buy products online") label:contains("Once a week")',
            run: "click",
        },
        {
            content: "Answer How many times did you order products on our website",
            trigger:
                'div.o_survey_question:contains("How many times did you order products on our website") input',
            run: "edit 42",
        },
        {
            content: "Submit and go to Next Page",
            trigger: 'button[value="next"]',
            run: "click",
        },
        {
            // Page-2
            content: "Check Page translation",
            trigger: ".o_survey_question h2:contains('PA: Which of the following words')",
        },
        {
            trigger: `${productsQuestion} label:contains("High quality")`,
            run: "click",
        },
        {
            trigger: `${productsQuestion} label:contains("Good value for money")`,
            run: "click",
        },
        ...matrixAnswers.map(([row, cell]) => ({
            trigger: `${ecommerceQuestion} tr:contains("${row}") ${cell} label`,
            run: "click",
        })),
        {
            content: "Answer Do you have any other comments, questions, or concerns",
            trigger:
                'div.o_survey_question:contains("Do you have any other comments, questions, or concerns") textarea',
            run: "edit Is the prefill working?",
        },
        {
            content: "Answer How would you rate your experience on our website?",
            trigger:
                'div.o_survey_question:contains("How would you rate your experience on our website") label:contains("4")',
            run: "click",
        },
        {
            // Go back to previous page
            content: "Click on the previous page name in the breadcrumb",
            trigger: "ol.breadcrumb a:first",
            run: "click",
        },
        {
            content: "Check the first page is prefilled",
            trigger:
                'div.o_survey_question:contains("How many times did you order products on our website?") input:value(42)',
        },
        {
            trigger:
                'div.o_survey_question:contains("Where do you live?") input:value(Grand-Rosiere)',
        },
        {
            trigger:
                'div.o_survey_question:contains("When is your date of birth?") input:value(05/05/1980)',
        },
        {
            trigger:
                'div.o_survey_question:contains("How frequently do you buy products online?") label:contains("Once a week") input:checked',
        },
        {
            trigger: ".o_survey_title",
            run: "click",
        },
        {
            content: "Click on Next Page",
            trigger: 'button[value="next"]',
            run: "click",
        },
        {
            content: "Check the second page is prefilled",
            trigger:
                'div.o_survey_question:contains("Do you have any other comments, questions, or concerns") textarea:value(Is the prefill working?)',
        },
        {
            trigger: `${productsQuestion} label:contains("High quality") input:checked`,
        },
        {
            trigger: `${productsQuestion} label:contains("Good value for money") input:checked`,
        },
        ...matrixAnswers.map(([row, cell]) => ({
            trigger: `${ecommerceQuestion} tr:contains("${row}") ${cell} input:checked`,
        })),
        {
            trigger:
                'div.o_survey_question:contains("How would you rate your experience on our website") label:contains("4") input:checked',
        },
        {
            content: "Click Submit and finish the survey",
            trigger: 'button[value="finish"]',
            run: "click",
        },
        {
            // Final page
            content: "Thank you",
            trigger: 'p:contains("Thank you!")',
        },
    ],
});
