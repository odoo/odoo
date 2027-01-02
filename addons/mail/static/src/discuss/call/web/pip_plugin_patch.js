import { PipPlugin } from "@mail/discuss/call/common/pip_plugin";

import { patch } from "@web/core/utils/patch";

patch(PipPlugin.prototype, {
    get bundle() {
        return this.store.isOdooWhiteTheme ? "mail.assets_pip_web" : "mail.assets_pip_web_dark";
    },
});
