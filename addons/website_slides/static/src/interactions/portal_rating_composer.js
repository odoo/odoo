import { useListener, usePlugin } from "@odoo/owl";
import { RatingPopupComposer } from "@portal_rating/interactions/portal_rating_composer";
import { getActiveHotkey } from "@web/core/hotkeys/hotkey_utils";
import { _t } from "@web/core/l10n/translation";
import { BootstrapInstance } from "@web/core/utils/bootstrap_plugin";
import { patch } from "@web/core/utils/patch";
import { patchDynamicContent } from "@web/public/utils";

patch(RatingPopupComposer.prototype, {
    setup() {
        super.setup(...arguments);
        useListener(this.env.bus, "rating_popup_composer_attachments_removed", ({ detail }) =>
            this.onMessageAttachmentsRemoved(detail)
        );
        this.reviewTabEl =
            this.options.review_tab_id && document.getElementById(this.options.review_tab_id);
        if (this.reviewTabEl) {
            this.setupCourseHeader();
        }
    },

    /**
     * Only for the course header composer, which passes the "review_tab_id" option:
     * - clicking the average stars or the header link opens the "Reviews" tab;
     * - the number of reviews of the "Reviews" tab is kept in sync;
     * - the review buttons (header link and "Reviews" tab button) are hidden once the user's
     *   review has a text, as it is then edited from its message; the template already hides
     *   them on page load, the patch keeps them in sync;
     * - it opens the rating popup when the chatter asks to edit the user's review
     *   ("edit_rating_message" on the bus), to be able to change the rating too.
     */
    setupCourseHeader() {
        this.dynamicSelectors = {
            ...this.dynamicSelectors,
            _wslides_review_tab: () => this.reviewTabEl,
            _wslides_review_btns: () => document.querySelectorAll(".o_wslides_review_btn"),
            // Only the label of the "Reviews" tab button, outside the composer: the label of
            // the header button, inside the composer, is already updated by the base class.
            _wslides_review_btn_labels: () =>
                document.querySelectorAll(
                    "#review .o_wslides_review_btn .o_rating_popup_composer_text"
                ),
        };
        patchDynamicContent(this.dynamicContent, {
            // Number of reviews in the label of the "Reviews" tab.
            _wslides_review_tab: {
                "t-out": () =>
                    this.rating_count ? _t("Reviews (%s)", this.rating_count) : _t("Reviews"),
            },
            // Clicking the review button also shows the reviews tab.
            ".o_rating_popup_composer_btn": {
                "t-on-click.noUpdate": () => this.reviewTabEl.click(),
            },
            // The average stars act as a button, also from the keyboard and screen readers.
            ".o_rating_popup_composer_stars": {
                "t-att-class": () => ({ "cursor-pointer": true }),
                "t-att-role": () => "button",
                "t-att-tabindex": () => "0",
                "t-att-aria-label": () => _t("%s stars on 5, see the reviews", this.rating_avg),
                "t-on-click.noUpdate": () => this.reviewTabEl.click(),
                "t-on-keydown.noUpdate": (ev) => {
                    if (["enter", "space"].includes(getActiveHotkey(ev))) {
                        ev.preventDefault(); // Space would scroll the page
                        this.reviewTabEl.click();
                    }
                },
            },
            // The review can be edited from the chatter: the buttons (header and reviews tab) are
            // only shown when the user has no review yet or a review without text (not displayed).
            _wslides_review_btns: {
                "t-att-class": () => ({
                    "d-none": Boolean(
                        this.options.default_message_id && this.options.default_message
                    ),
                }),
            },
            _wslides_review_btn_labels: {
                "t-out": () => this.btnLabel,
            },
        });
        // The "edit" action of the user's review in the chatter opens the rating popup instead.
        this.bootstrap = usePlugin(BootstrapInstance);
        useListener(this.env.bus, "edit_rating_message", ({ detail }) =>
            this.onEditRatingMessage(detail)
        );
    },

    /**
     * @param {Object} detail
     * @param {import("models").Message} detail.message message to edit
     * @param {boolean} detail.handled set to true when the popup is opened
     */
    onEditRatingMessage(detail) {
        const { message } = detail;
        if (
            detail.handled ||
            message.model !== "slide.channel" ||
            message.id !== parseInt(this.options.default_message_id)
        ) {
            return;
        }
        const modalEl = this.el.querySelector("#ratingpopupcomposer");
        if (modalEl) {
            this.bootstrap.getOrCreateInstance(window.Modal, modalEl).show();
            detail.handled = true;
        }
    },

    /**
     * Drop the attachments of the user's review removed from the chatter, as posting them again would fail.
     *
     * @param {Object} detail
     * @param {number[]} detail.removedAttachmentIds attachments removed from the chatter
     */
    onMessageAttachmentsRemoved({ removedAttachmentIds }) {
        const attachments = this.options.default_attachment_ids;
        const kept = attachments?.filter(({ id }) => !removedAttachmentIds.includes(id));
        if (kept?.length === attachments?.length) {
            return;
        }
        this.options.default_attachment_ids = kept;
        this.reloadRatingPopupComposer();
    },

    // Keep "force_submit_url" (only set on page load) in sync when the review is posted or
    // deleted, to update it rather than post another one.
    updateOptions(data) {
        super.updateOptions(...arguments);
        this.options.force_submit_url =
            this.options.default_message_id && "/mail/message/update_content";
    },
});
