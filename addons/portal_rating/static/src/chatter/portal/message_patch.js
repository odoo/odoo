import { PortalChatterPlugin } from "@portal/chatter/portal/portal_chatter_plugin";
import { Message } from "@mail/core/common/message";
import { useMaybePlugin } from "@mail/utils/common/hooks";

import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { rpc } from "@web/core/network/rpc";
import { patch } from "@web/core/utils/patch";

Message.components = { ...Message.components, DropdownItem };

patch(Message.prototype, {
    setup() {
        super.setup(...arguments);
        this.state.editRating = false;
        this.portalChatterPlugin = useMaybePlugin(PortalChatterPlugin);
    },

    get displayRating() {
        return this.portalChatterPlugin?.displayRating() ?? false;
    },

    get isBodyCollapsible() {
        return Boolean(this.displayRating && this.ratingValue) || super.isBodyCollapsible;
    },

    get bodyClampLines() {
        return this.displayRating && this.ratingValue ? 5 : super.bodyClampLines;
    },

    get isEditing() {
        return !this.state.editRating && super.isEditing;
    },

    get ratingValue() {
        return this.message.rating_value || this.message.rating_id?.rating;
    },

    get attClass() {
        const hasRating = this.displayRating && this.ratingValue;
        return {
            ...super.attClass,
            "h-100 mt-0": hasRating,
        };
    },

    getCoreAttClass() {
        return {
            ...super.getCoreAttClass(),
            "o-review-Message-core": this.displayRating,
        };
    },

    getSidebarAttClass() {
        return {
            ...super.getSidebarAttClass(),
            "o-review-Message-sidebar me-2": this.displayRating,
        };
    },

    getContentAttClass() {
        return {
            ...super.getContentAttClass(),
            "o-review-Message-content": this.displayRating,
        };
    },

    onClikEditComment() {
        this.state.editRating = !this.state.editRating;
        if (this.state.editRating) {
            // reopened with its unsent comment: the composer saves it locally asynchronously,
            // which can be too late for the reopened composer to restore it
            this.props.message.composer = {
                message: this.props.message,
                composerHtml:
                    this.publisherCommentDraft ?? this.props.message.rating_id.publisher_comment,
                portalComment: true,
            };
        } else {
            const composer = this.message.composer;
            this.publisherCommentDraft = composer?.isComposerHtmlEmpty
                ? undefined
                : composer?.composerHtml;
            this.message.composer = null;
        }
    },

    exitEditCommentMode() {
        this.props.message.composer.clear();
        this.message.composer = null;
        this.publisherCommentDraft = undefined;
        this.state.editRating = false;
    },

    async deleteComment() {
        const data = await rpc("/website/rating/comment", {
            rating_id: this.message.rating_id.id,
            publisher_comment: "",
        });
        this.message.rating_id = data;
    },
});
