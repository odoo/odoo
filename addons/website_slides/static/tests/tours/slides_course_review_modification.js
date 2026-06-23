import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("course_review_modification", {
    steps: () => [
        {
            trigger: "a:contains(Basics of Gardening - Test)",
            run: "click",
            expectUnloadPage: true,
        },
        {
            trigger: "a.o_wslides_js_course_join_link:contains(Enroll now)",
            run: "click",
            expectUnloadPage: true,
        },
        {
            trigger: ".o_wslides_course_sidebar .dropdown-toggle:contains(Enrolled)",
        },
        {
            trigger: "a[id=review-tab]",
            run: "click",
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
            trigger: ".o_rating_popup_composer_text:contains(Edit Review)",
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
            trigger: ".o_rating_popup_composer_text:contains(Add Review)",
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
            trigger: ".o_rating_popup_composer_text:contains(Edit Review)",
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
            trigger: ".o_rating_popup_composer_text:contains(Edit Review)",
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
            async run({ queryFirst }) {
                //FIXME: Would prefer to use setInputFiles(), but it doesn't work at the moment because of the Shadow DOM (:shadow).
                const file = new File(["test"], "test.txt", { type: "text/plain" });
                const dataTransfer = new window.DataTransfer();
                dataTransfer.items.add(file);
                const el = queryFirst("#chatterRoot:shadow .o-mail-Composer .o_input_file");
                el.files = dataTransfer.files;
                el.dispatchEvent(new Event("change"));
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

registry.category("web_tour.tours").add("course_review_modification_by_admin", {
    steps: () => [
        {
            trigger: "a:text(Basics of Gardening - Test)",
            run: "click",
            expectUnloadPage: true,
        },
        {
            trigger: "a[id=review-tab]:text(Reviews (1))",
            run: "click",
        },
        {
            trigger: ".o_rating_popup_composer span:text(Add Review)",
        },
        {
            trigger:
                "#chatterRoot:shadow .o-mail-Message:contains(Non admin user review) .o_website_rating_static[title='3 stars on 5']",
            run: "hover",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message [title='Expand']",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow button[name='edit']",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message .o-mail-Composer-html",
            run: "editor Admin edited this review.",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message button:text(save)",
            run: "click",
        },
        {
            trigger:
                "#chatterRoot:shadow .o-mail-Message:not(:has(.o-mail-Composer)) .o-mail-Message-body:contains(Admin edited this review.)",
        },
        // If it fails here, it means that the default values have changed after the admin edited someone else's review.
        {
            trigger: ".o_rating_popup_composer span:text(Add Review)",
            run: "click",
        },
        {
            trigger: "div.o_portal_chatter_composer textarea",
            run: "edit New comment from admin",
        },
        {
            trigger:
                ".modal.modal_shown.show button.o_portal_chatter_composer_btn:text(Post review)",
            run: "click",
        },
        {
            trigger: "a[id=review-tab]:text(Reviews (2))",
            run: "click",
        },
        {
            trigger: ".o_rating_popup_composer span:text(Edit Review)",
        },
        // Click the 4 star row: only "New comment from admin" should remain visible.
        {
            trigger: "#chatterRoot:shadow .o_website_rating_table_row[data-star='4']",
            run: "click",
        },
        {
            trigger:
                "#chatterRoot:shadow .o-mail-Chatter .o-mail-Message:count(1) .o-mail-Message-body:text(New comment from admin)",
        },
        // Reset the filter before continuing: click the same star row again.
        {
            trigger: "#chatterRoot:shadow .o_website_rating_table_row[data-star='4']",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Chatter .o-mail-Message:count(2)",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message-body:contains(Admin edited this review.)",
            run: "hover",
        },
        {
            trigger:
                "#chatterRoot:shadow .o-mail-Message:contains(Admin edited this review.) [title='Expand']",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .o-dropdown-item:has(:text(Delete))",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .modal button:text(Delete)",
            run: "click",
        },
        {
            trigger: "a[id=review-tab]:text(Reviews (1))",
            run: "click",
        },
        // If it fails here, it means that the default values have changed after the admin deleted someone else's review.
        {
            trigger: ".o_rating_popup_composer span:text(Edit Review)",
        },
        {
            trigger: "a[id=home-tab]",
            run: "click",
        },
        {
            trigger: 'a.o_wslides_js_slides_list_slide_link:contains("Gardening: The Know-How")',
            run: "click",
            expectUnloadPage: true,
        },
        {
            trigger: 'a[title="Exit Fullscreen"]',
            run: "click",
            expectUnloadPage: true,
        },
        { trigger: "a[href='#discuss'].active:text(Comments (4))" },
        {
            trigger: "#chatterRoot:shadow .o-mail-Composer-html",
            run: "editor Test comment",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Composer-send:enabled",
            run: "click",
        },
        { trigger: "a[href='#discuss']:text(Comments (5))" },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message",
            run: "hover",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message [title='Expand']",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message-moreMenu [name='delete']",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .modal button:contains(Delete)",
            run: "click",
        },
        { trigger: "a[href='#discuss']:text(Comments (4))" },
    ],
});
