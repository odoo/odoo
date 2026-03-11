import { Thread } from "@mail/core/common/thread_model";

import { patch } from "@web/core/utils/patch";

export const REVIEW_INITIAL_LIMIT = 3;
export const REVIEW_LOAD_MORE_LIMIT = 10;

patch(Thread.prototype, {
    get initialFetchLimit() {
        if (this.reviewChatter) {
            return REVIEW_INITIAL_LIMIT;
        }
        return super.initialFetchLimit;
    },

    get moreFetchLimit() {
        if (this.reviewChatter) {
            return REVIEW_LOAD_MORE_LIMIT;
        }
        return super.moreFetchLimit;
    },

    get canFetchNewMessagesIncrementally() {
        if (this.ratingChatter) {
            return false;
        }
        return super.canFetchNewMessagesIncrementally;
    },

    getFetchParams() {
        const params = super.getFetchParams(...arguments);
        if (this.ratingChatter && this.selectedRating) {
            params["rating_value"] = this.selectedRating;
        }
        return params;
    },
});
