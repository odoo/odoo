import { DiscussClientAction } from "@mail/core/public_web/discuss_app/client_action";
import { location, browser } from "@web/core/browser/browser";
import { patch } from "@web/core/utils/patch";

patch(DiscussClientAction.prototype, {
    setup() {
        if (location.pathname.startsWith("/my/conversations/")) {
            browser.history.replaceState(
                browser.history.state,
                null,
                location.href.replace("/my/conversations/", "/discuss/channel/")
            );
        }
        super.setup(...arguments);
    },
});
