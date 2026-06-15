import { delay } from "@web/core/utils/concurrency";
import { registry } from "@web/core/registry";

function checkSidebarListItemIsCompleted(contains) {
    return {
        trigger: `.o_wslides_fs_sidebar_list_item.active:contains(${contains}):has(.o_wslides_button_complete)`,
    };
}

function checkProgressBar(pc) {
    return {
        content: `check progression is ${pc}%`,
        trigger: `.o_wslides_channel_completion_progressbar:has(.progress-bar[style*="width: ${pc}%"]):has(.o_wslides_progress_percentage:contains(${pc}))`,
    };
}

/**
 * Global use case:
 * a visitor opens their invitation to a public course, only seeing its
    previews, and logs in as the invited portal user;
 * they join the course;
 * they have access to the full course content when they are a member of the
    course;
 * they use fullscreen player to complete the course;
 * they review the course, then edit and delete their review;
 */
registry.category("web_tour.tours").add("course_member", {
    steps: () => [
        // eLearning: open the invitation as a visitor, log in and join the course
        {
            trigger: ".o_wslides_identification_banner",
        },
        {
            trigger:
                '.o_wslides_slides_list_slide:contains("Gardening: The Know-How"):not(:has(.o_wslides_js_slides_list_slide_link))',
        },
        {
            trigger: ".o_wslides_identification_banner a.o_underline:contains(Log in)",
            run: "click",
            expectUnloadPage: true,
        },
        {
            trigger: 'input[id="password"]',
            run: "edit portal",
        },
        {
            trigger: 'button:contains("Log in")',
            run: "click",
            expectUnloadPage: true,
        },
        {
            trigger: 'a:contains("Gardening: The Know-How")',
        },
        {
            trigger:
                '.o_wslides_slides_list_slide:contains("Home Gardening"):not(:has(.o_wslides_js_slides_list_slide_link))',
        },
        // Chatter is lazy loading. Wait for it.
        {
            trigger: "a[id=review-tab]",
            run: "click",
        },
        {
            content: "Wait for the whole page to load",
            trigger: "#chatterRoot:shadow .o-mail-Chatter",
        },
        {
            trigger: "a[id=home-tab]",
            run: "click",
        },
        {
            trigger: 'a:contains("Join this Course")',
            run: "click",
            expectUnloadPage: true,
        },
        {
            // check membership
            trigger: '.o_wslides_js_course_join:contains("You\'re enrolled")',
        },
        {
            trigger: 'a:contains("Gardening: The Know-How")',
            run: "click",
            expectUnloadPage: true,
        },
        // eLearning: follow course by cliking on first lesson and going to fullscreen player
        checkSidebarListItemIsCompleted("Gardening: The Know-How"),
        checkProgressBar(20),
        {
            trigger: '.o_wslides_fs_slide_name:contains("Home Gardening")',
            run: "click",
        },
        checkSidebarListItemIsCompleted("Home Gardening"),
        checkProgressBar(40),
        // eLearning: share the first slide
        {
            trigger: ".o_wslides_share",
            run: "click",
        },
        {
            trigger: ".o_wslides_js_share_email input",
            run: "edit friend@example.com",
        },
        {
            trigger: ".o_wslides_js_share_email button",
            run: "click",
        },
        {
            // check email has been sent
            trigger: '.o_wslides_js_share_email:contains("Sharing is caring")',
        },
        {
            trigger: '.modal-footer button:contains("Close")',
            run: "click",
        },
        // eLeaning: course completion
        {
            trigger: ".o_wslides_fs_sidebar_header",
            run: "press ArrowLeft",
        },
        checkSidebarListItemIsCompleted("Gardening: The Know-How"),
        checkProgressBar(40),
        {
            trigger: ".o_wslides_fs_sidebar_header",
            run: "press ArrowRight",
        },
        checkSidebarListItemIsCompleted("Home Gardening"),
        checkProgressBar(40),
        {
            trigger: ".o_wslides_fs_sidebar_header",
            run: "press ArrowRight",
        },
        checkSidebarListItemIsCompleted("Mighty Carrots"),
        checkProgressBar(60),
        {
            trigger:
                '.o_wslides_fs_slide_name:contains("How to Grow and Harvest The Best Strawberries | Basics")',
            async run({ click }) {
                // TODO: remove this delay
                await delay(500);
                await click();
            },
        },
        checkSidebarListItemIsCompleted("How to Grow and Harvest The Best Strawberries | Basics"),
        checkProgressBar(80),
        // eLearning: last slide is a quiz, complete it
        {
            trigger: '.o_wslides_fs_slide_name:contains("Test your knowledge")',
            run: "click",
        },
        {
            trigger: ".o_wslides_js_lesson_quiz_question:first .list-group a:first",
            run: "click",
        },
        {
            trigger: ".o_wslides_js_lesson_quiz_question:last .list-group a:first",
            run: "click",
        },
        {
            trigger: ".o_wslides_js_lesson_quiz_submit",
            run: "click",
        },
        checkSidebarListItemIsCompleted("Test your knowledge"),
        {
            content: "check that we have a properly motivational message to motivate us!",
            trigger:
                '.o_wslides_quiz_modal_rank_motivational > div > div:contains("Reach the next rank and gain a very nice mug!")',
            run: "click",
        },
        {
            trigger: 'a:contains("End course")',
            run: "click",
            expectUnloadPage: true,
        },
        // eLearning: ending course redirect to /slides, course is completed now
        {
            content: "check that the course is marked as completed",
            trigger: '.card:has(.card-title:contains("Basics of Gardening")) small:contains("Completed")',
        },
        // eLearning: go back on course and rate it
        {
            trigger: 'a:contains("Basics of Gardening")',
            run: "click",
            expectUnloadPage: true,
        },
        {
            trigger: "span:contains(Add Review)",
            run: "click",
        },
        {
            trigger: ".modal.modal_shown.show div.o_portal_chatter_composer textarea",
            run: "edit First review",
        },
        {
            trigger:
                ".modal.modal_shown.show button.o_portal_chatter_composer_btn:contains(Post review)",
            run: "click",
        },
        {
            trigger: ".o_wslides_course_header .o_website_rating_static[title='4 stars on 5']",
        },
        {
            trigger: "a[id=review-tab]:contains(Reviews (1))",
            run: "click",
        },
        {
            trigger:
                "#chatterRoot:shadow .o-mail-Chatter .o_website_rating_card_container .o_website_rating_table_row[data-star='4'][title='100%']",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message:contains(First review)",
            run: "hover",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message [title='Expand']",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message-moreMenu",
        },
        {
            trigger: "#chatterRoot:shadow button[name='delete']",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .modal button:contains(Delete)",
            run: "click",
        },
        {
            trigger:
                "#chatterRoot:shadow .o-mail-Chatter .o_website_rating_card_container .text-muted:text(0 reviews)",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Chatter:contains(No reviews yet.)",
        },
        {
            trigger: ".o_wslides_course_header .o_website_rating_static[title='0 stars on 5']",
        },
        {
            trigger: "a[id=review-tab]:contains(Reviews):not(:contains(1))",
            run: "click",
        },
        {
            trigger: "span:contains(Add Review)",
            run: "click",
        },
        {
            trigger: ".modal.modal_shown.show div.o_portal_chatter_composer textarea",
            run: "edit Second review",
        },
        {
            trigger: ".modal.modal_shown .modal-body i[data-icon='star'].oi-filled:eq(2)",
            run: "click",
        },
        {
            trigger:
                ".modal.modal_shown.show button.o_portal_chatter_composer_btn:contains(Post review)",
            run: "click",
        },
        {
            trigger: ".o_wslides_course_header .o_website_rating_static[title='3 stars on 5']",
        },
        {
            trigger: "a[id=review-tab]:contains(Reviews (1))",
            run: "click",
        },
        {
            trigger:
                "#chatterRoot:shadow .o-mail-Chatter .o_website_rating_card_container .o_website_rating_table_row[data-star='3'][title='100%']",
        },
        {
            trigger:
                "#chatterRoot:shadow .o-mail-Message:contains(Second review) .o_website_rating_static[title='3 stars on 5']",
        },
        // If it fails here, it means that empty messages are also being fetched.
        {
            trigger: "#chatterRoot:shadow .o-mail-Chatter .o-mail-Message:count(1)",
        },
        {
            trigger: "span:contains(Edit Review)",
            run: "click",
        },
        {
            trigger: "div.o_portal_chatter_composer textarea:value(Second review)",
            run: "edit Second review is edited in rating composer",
        },
        {
            trigger: ".modal.modal_shown .modal-body i[data-icon='star'].oi-filled:eq(1)",
            run: "click",
        },
        {
            trigger:
                ".modal.modal_shown.show button.o_portal_chatter_composer_btn:contains(Update review)",
            run: "click",
        },
        {
            trigger: ".o_wslides_course_header .o_website_rating_static[title='2 stars on 5']",
        },
        {
            trigger: "a[id=review-tab]:contains(Reviews (1))",
            run: "click",
        },
        {
            trigger:
                "#chatterRoot:shadow .o-mail-Chatter .o_website_rating_card_container .o_website_rating_table_row[data-star='2'][title='100%']",
        },
        {
            trigger:
                "#chatterRoot:shadow .o-mail-Message:contains(Second review is edited in rating composer) .o_website_rating_static[title='2 stars on 5']",
            run: "hover",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message [title='Expand']",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message-moreMenu",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message-moreMenu [name='edit']",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message .o-mail-Composer-html",
            run: "editor Second review is edited in message composer",
        },
        {
            trigger:
                "#chatterRoot:shadow .o-mail-Message .o-mail-Composer-mainActions button[title='More Actions']",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .dropdown-item:contains('Attach Files')",
            async run({ inputFiles }) {
                const file = new File(["test"], "test.txt", { type: "text/plain" });
                await inputFiles("#chatterRoot:shadow .o-mail-Composer .o_input_file", [file]);
            },
        },
        {
            trigger:
                "#chatterRoot:shadow .o-mail-Message .o-mail-Composer .o-mail-AttachmentContainer:not(.o-isUploading):contains(test.txt)",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message button:contains(save)",
            run: "click",
        },
        {
            trigger:
                "#chatterRoot:shadow .o-mail-Message:not(:has(.o-mail-Composer)):contains('Second review is edited in message composer')",
        },
        {
            trigger: "span:contains(Edit Review)",
            run: "click",
        },
        {
            trigger:
                "div.o_portal_chatter_composer textarea:value(Second review is edited in message composer)",
            run: "edit Second review is editable in rating composer after editing in message composer.",
        },
        {
            trigger:
                "div.o_portal_chatter_composer .o_portal_chatter_attachment a:contains(test.txt)",
        },
        {
            trigger:
                ".modal.modal_shown.show button.o_portal_chatter_composer_btn:contains(Update review)",
            run: "click",
        },
        {
            trigger:
                "#chatterRoot:shadow .o-mail-Message:contains(Second review is editable in rating composer after editing in message composer)",
            run: "hover",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message [title='Expand']",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message-moreMenu",
        },
        {
            trigger: "#chatterRoot:shadow button[name='delete']",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .modal button:contains(Delete)",
            run: "click",
        },
        {
            trigger:
                "#chatterRoot:shadow .o-mail-Chatter .o_website_rating_card_container .text-muted:text(0 reviews)",
        },
        {
            trigger: "span:contains(Add Review)",
            run: "click",
        },
        {
            trigger: ".modal.modal_shown.show .o-mail-Composer-starCard:has(input[value='4'])",
        },
        {
            trigger:
                ".modal.modal_shown.show button.o_portal_chatter_composer_btn:contains(Post review)",
            run: "click",
        },
        {
            trigger:
                "#chatterRoot:shadow .o-mail-Message:not(:has(.o-mail-Message-body)) .o_website_rating_static[title='4 stars on 5']",
            run: "hover",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message [title='Expand']",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message-moreMenu",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message-moreMenu [name='edit']",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message .o-mail-Composer-html",
            run: "editor Fill the message body",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message button:contains(save)",
            run: "click",
        },
        {
            trigger:
                "#chatterRoot:shadow .o-mail-Message[data-persistent]:not(:has(.o-mail-Composer)) .o-mail-Message-body:contains(Fill the message body)",
        },
        {
            trigger:
                "#chatterRoot:shadow .o-mail-Message .o-mail-Message-body:contains(Fill the message body)",
            run: "hover",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message [title='Expand']",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message-moreMenu",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message-moreMenu [name='edit']",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message .o-mail-Composer-html",
            run: "editor",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message button:contains(save)",
            run: "click",
        },
        {
            trigger:
                "#chatterRoot:shadow .o-mail-Message .o-mail-Message-body:not(:has(Fill the message body)):contains( (edited))",
        },
    ],
});
