import { DiscussContent } from "@mail/core/public_web/discuss_content";
import { getCallActionComponent } from "@mail/discuss/call/common/call_action_list";
import { CollapsibleCall } from "@mail/discuss/call/common/collapsible_call";
import { PipBanner } from "@mail/discuss/call/common/pip_banner";
import { useService } from "@web/core/utils/hooks";

import { patch } from "@web/core/utils/patch";

Object.assign(DiscussContent.components, { CollapsibleCall, PipBanner });

patch(DiscussContent.prototype, {
    setup() {
        super.setup(...arguments);
        this.rtc = useService("discuss.rtc");
    },
    /** @type {import("@mail/core/common/action_list").GetActionComponent} */
    getActionComponent(params) {
        return getCallActionComponent(params) ?? super.getActionComponent(params);
    },
});
