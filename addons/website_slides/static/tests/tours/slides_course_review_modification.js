import { registry } from "@web/core/registry";
import slidesTourTools from "@website_slides/../tests/tours/slides_tour_tools";

/** Clicking the average stars of the course header shows the "Reviews" tab. */
const clickStarsShowsReviewsTab = [
    {
        content: "[stars → Reviews tab] Start on the Course tab",
        trigger: "a[id=home-tab].active",
    },
    {
        content: "[stars → Reviews tab] Click the average stars of the course header",
        trigger:
            ".o_wslides_course_header .o_rating_popup_composer_stars.cursor-pointer[role=button][tabindex='0'][aria-label]",
        run: "click",
    },
    {
        content: "[stars → Reviews tab] The Reviews tab is shown",
        trigger: "a[id=review-tab].active",
    },
];

/** A rating without text keeps both buttons visible, labeled "Edit Review". */
const ratingOnlyKeepsReviewButtons = [
    ...slidesTourTools.writeReview({ stars: 3, submit: "Post review" }),
    {
        content: "[rating only] Check the average stars",
        trigger: ".o_wslides_course_header .o_website_rating_static[title='3 stars on 5']",
    },
    {
        content: "[rating only] Check the number of review displayed on the tab",
        trigger: "a[id=review-tab]:contains(Reviews (1))",
    },
    {
        content: '[rating only] The header button stays visible, labelled "Edit Review"',
        trigger:
            ".o_wslides_course_header .o_wslides_review_btn:not(.d-none):contains(Edit Review)",
    },
    {
        content: '[rating only] The Reviews tab button stays visible, labelled "Edit Review"',
        trigger: "#review .o_wslides_review_btn:not(.d-none):contains(Edit Review)",
    },
];

registry.category("web_tour.tours").add("course_review_modification", {
    steps: () => [
        {
            trigger: "a:contains(Basics of Gardening - Test)",
            run: "click",
            expectUnloadPage: true,
        },
        {
            trigger: 'a:contains("Join this Course")',
            run: "click",
            expectUnloadPage: true,
        },
        {
            trigger: '.o_wslides_js_course_join:contains("You\'re enrolled")',
        },
        ...clickStarsShowsReviewsTab,
        {
            content: '[Reviews tab button] "Write a review" of the tab opens the rating popup',
            trigger: "#review .o_wslides_review_btn:contains(Write a review)",
            run: "click",
        },
        ...slidesTourTools.writeReview({ text: "First review", submit: "Post review" }),
        {
            content: "Check the average stars (4 stars as it is the default)",
            trigger: ".o_wslides_course_header .o_website_rating_static[title='4 stars on 5']",
        },
        {
            content: 'Check that the message is not tagged as "edited"',
            trigger:
                "#chatterRoot:shadow .o-mail-Message .o-mail-Message-body:not(:contains( (edited)))",
        },
        {
            content: "Check the number of review displayed on the tab",
            trigger: "a[id=review-tab]:contains(Reviews (1))",
        },
        {
            content: "The review buttons are hidden: the review is edited from the chatter",
            trigger: ".o_rating_popup_composer:has(.o_wslides_review_btn.d-none)",
        },
        ...slidesTourTools.openMessageAction("First review", "edit"),
        {
            content: "The modal is opened with the posted message",
            trigger: "div.o_portal_chatter_composer textarea:value(First review)",
        },
        {
            content: "Add an attachment to the post",
            trigger:
                ".modal.modal_shown.show div.o_portal_chatter_composer button.o_portal_chatter_attachment_btn",
            async run({ inputFiles }) {
                const text = new File(["test"], "test.txt", { type: "text/plain" });
                await inputFiles(".o_portal_chatter_composer .o_portal_chatter_file_input", [text]);
            },
        },
        {
            content: "Check that the attachment is displayed in the modal",
            trigger:
                ".o_portal_chatter_composer .o_portal_chatter_attachment_name:contains('test.txt')",
        },
        ...slidesTourTools.writeReview({
            text: "Second review",
            stars: 2,
            submit: "Update review",
        }),
        {
            content: 'Check that the message is tagged as "edited"',
            trigger: "#chatterRoot:shadow .o-mail-Message .o-mail-Message-body:contains( (edited))",
        },
        {
            content: "Check the average stars",
            trigger: ".o_wslides_course_header .o_website_rating_static[title='2 stars on 5']",
        },
        {
            content: "Check the number of review displayed on the tab",
            trigger: "a[id=review-tab]:contains(Reviews (1))",
            run: "click",
        },
        {
            content: "Check that the attachment is displayed on the posted review",
            trigger: "#chatterRoot:shadow .o-mail-AttachmentCard-info:contains('test.txt')",
        },
        {
            content: "Remove the attachment from the chatter",
            trigger:
                "#chatterRoot:shadow .o-mail-AttachmentContainer:has(.o-mail-AttachmentCard-info:contains('test.txt')) button[title='Remove']",
            run: "click",
        },
        {
            content: "Confirm the deletion of the attachment (in a dialog)",
            trigger: ".modal button:contains(Delete Attachment)",
            run: "click",
        },
        {
            content: "Check that the attachment is not displayed anymore on the review",
            trigger:
                "#chatterRoot:shadow .o-mail-Message:contains(Second review):not(:has(.o-mail-AttachmentCard-info))",
        },
        ...slidesTourTools.openMessageAction("Second review", "edit"),
        {
            content: "The modal is opened without the removed attachment",
            trigger:
                ".modal.modal_shown.show div.o_portal_chatter_composer:has(textarea:value(Second review)):not(:has(.o_portal_chatter_attachment_name))",
        },
        // Fails if the removed attachment is posted again: the popup stays open on error.
        ...slidesTourTools.writeReview({ submit: "Update review" }),
        ...slidesTourTools.openMessageAction("Second review", "delete"),
        {
            content: "Confirm the deletion (in a modal)",
            trigger: "#chatterRoot:shadow .modal button:contains(Delete)",
            run: "click",
        },
        {
            content: "Check the number of review displayed on the tab (no number as no review)",
            trigger: "a[id=review-tab]:contains(Reviews):not(:contains(1))",
            run: "click",
        },
        {
            content: "Check that the rating summary shows no review",
            trigger:
                "#chatterRoot:shadow .o-mail-Chatter .o_website_rating_card_container .text-muted:text(0 reviews)",
        },
        {
            content: "Check that the message has been deleted",
            trigger: "#chatterRoot:shadow .o-mail-Chatter:contains(No reviews yet.)",
        },
        {
            content: '[Reviews tab button] "Write a review" is back (no rating anymore), click it',
            trigger: "#review .o_wslides_review_btn:contains(Write a review)",
            run: "click",
        },
        ...ratingOnlyKeepsReviewButtons,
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
            trigger: ".o_rating_popup_composer_btn:contains(Write a review)",
        },
        {
            trigger:
                "#chatterRoot:shadow .o-mail-Message:contains(Non admin user review) .o_website_rating_static[title='3 stars on 5']",
        },
        ...slidesTourTools.openMessageAction("Non admin user review", "edit"),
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
            trigger: ".o_rating_popup_composer_btn:contains(Write a review)",
            run: "click",
        },
        ...slidesTourTools.writeReview({ text: "New comment from admin", submit: "Post review" }),
        {
            trigger: "a[id=review-tab]:text(Reviews (2))",
            run: "click",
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
        ...slidesTourTools.openMessageAction("Admin edited this review.", "delete"),
        {
            trigger: "#chatterRoot:shadow .modal button:text(Delete)",
            run: "click",
        },
        {
            trigger: "a[id=review-tab]:text(Reviews (1))",
            run: "click",
        },
        {
            content: "Wait for the reviews to be reloaded after the deletion",
            trigger:
                "#chatterRoot:shadow .o-mail-Chatter .o_website_rating_card_container .text-muted:text(1 review)",
        },
        // If it fails here, it means that the default values have changed after the admin deleted someone else's review.
        {
            content: "The review buttons are hidden: the review is edited from the chatter",
            trigger: ".o_rating_popup_composer:has(.o_wslides_review_btn.d-none)",
        },
        ...slidesTourTools.openMessageAction("New comment from admin", "edit"),
        ...slidesTourTools.writeReview({ submit: "Update review" }),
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
