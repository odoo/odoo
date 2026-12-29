import { Rtc } from "@mail/discuss/call/common/rtc_service";
import { patch } from "@web/core/utils/patch";

// Tours cannot answer the permission prompt of media capture elements: show the regular buttons
patch(Rtc.prototype, {
    supportsMediaCaptureElement() {
        return false;
    },
});
