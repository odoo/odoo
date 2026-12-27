import { Notification } from "@mail/core/common/notification_model";
import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";

/** @type {import("models").Notification} */
const notificationPatch = {
    get failureMessage() {
        switch (this.failure_type) {
            case "textsms_invalid_sender":
                return _t("Invalid Sender ID");
            case "textsms_wrong_credentials":
                return _t("TextSMS Wrong Credentials");
            default:
                return super.failureMessage;
        }
    },
};
patch(Notification.prototype, notificationPatch);
