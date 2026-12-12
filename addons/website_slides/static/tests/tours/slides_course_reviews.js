import { registry } from "@web/core/registry";
import slidesTourTools from "@website_slides/../tests/tours/slides_tour_tools";

/**
 * This tour test that a log note isn't considered
 * as a course review. And also that a member can
 * add only one review and react to them.
 */
registry.category("web_tour.tours").add("course_reviews", {
    steps: () => [
        {
            trigger:
                '.card:has(a:contains("Basics of Gardening - Test")) .card-footer a:contains("Start now"), a:contains("Continue")',
            run: "click",
            expectUnloadPage: true,
        },
        {
            trigger: "a[id=review-tab]",
            run: "click",
        },
        {
            // If it fails here, it means that the portal chatter has fetched the notes.
            trigger: "#chatterRoot:shadow .o-mail-Chatter:contains(No reviews yet.)",
        },
        {
            // If it fails here, it means the log note is considered as a review
            content: "Add your review",
            trigger: ".o_rating_popup_composer_btn",
            run: "click",
        },
        ...slidesTourTools.writeReview({ text: "Great course!", submit: "Post review" }),
        {
            trigger: "a[id=review-tab]:contains('Reviews (1)')",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message-textContent:contains(Great course!)",
        },
        {
            // If it fails here, it means the system is allowing you to add another review.
            content: "The review buttons are hidden: the review is edited from the chatter",
            trigger: ".o_rating_popup_composer:has(.o_wslides_review_btn.d-none)",
        },
        ...slidesTourTools.openMessageAction("Great course!", "edit"),
        {
            content: "The popup is pre-filled with the review",
            trigger: "div.o_portal_chatter_composer_body textarea:value(Great course!)",
        },
        ...slidesTourTools.writeReview({ text: "Mid course!", submit: "Update review" }),
        {
            trigger: "a[id=review-tab]",
            run: "click",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message-textContent:contains(Mid course!)",
            run: "hover && click",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message [title='Add a Reaction']",
            run: "click",
        },
        {
            trigger:
                "#chatterRoot:shadow .o-mail-QuickReactionMenu-emoji span:contains('👍'):not(:visible)",
            run: "click",
        },
        {
            trigger:
                "#chatterRoot:shadow .o-mail-Message .o-mail-MessageReactions:not([title='Add a Reaction'])",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message .o-mail-MessageReaction",
            run: "click",
        },
        { trigger: '#chatterRoot:shadow .o-mail-Message button:contains("Comment")', run: "click" },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message .o-mail-Composer-html",
            run: "editor Thanks for enjoying my 'mid' course, you mid student",
        },
        {
            trigger: "#chatterRoot:shadow .o-mail-Message .o-mail-Composer-html",
            run: "press ctrl+Enter",
        },
        {
            trigger: `#chatterRoot:shadow .o_wrating_publisher_comment:contains("Thanks for enjoying my 'mid' course, you mid student")`,
        },
    ],
});
