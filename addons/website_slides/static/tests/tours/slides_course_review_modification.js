import { registry } from "@web/core/registry";

registry.category("web_tour.tours").add("course_review_modification_by_admin", {
    steps: () => [
        {
            trigger: "a:contains(Basics of Gardening - Test)",
            run: "click",
            expectUnloadPage: true,
        },
        {
            trigger: "a[id=review-tab]",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message button:contains('comment')",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message .o-mail-Composer-html",
            run: "editor Putting a comment...",
        },
        // When the comment box is closed, the content of the composer is preserved
        {
            trigger: "#chatterRoot:shadow .o-mail-Message button:contains('comment')",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message:not(:has(.o-mail-Composer-html))",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message button:contains('comment')",
            run: "click",
        },
        {
            trigger:
                "#chatterRoot:shadow .o-mail-Message .o-mail-Composer-html:text('Putting a comment...')",
        },
        // Send the comment
        {
            trigger: "#chatterRoot:shadow .o-mail-Message button:contains('save')",
            run: "click",
        },
        {
            trigger:
                "#chatterRoot:shadow .o-mail-Message:contains('Putting a comment...') :not(:has(button:contains('comment')))",
        },
        {
            trigger:
                "#chatterRoot:shadow .o_wrating_publisher_comment .o-mail-Message-date[title]:contains('Published today at')",
        },
        {
            trigger:
                "#chatterRoot:shadow .o-mail-Message:contains(Putting a comment...) .o_wrating_publisher_comment .o-dropdown",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .o-dropdown-item:contains(Edit)",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message .o-mail-Composer-html",
            run: "editor Editing the comment...",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message button:contains(save)",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message:contains(Editing the comment...)",
        },
        {
            trigger:
                "#chatterRoot:shadow .o-mail-Message:contains(Editing the comment...) .o_wrating_publisher_comment .o-dropdown",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .o-dropdown-item:contains(Delete)",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message:not(:contains(Editing the comment...)",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message button:contains(comment)",
            run: "click",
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
