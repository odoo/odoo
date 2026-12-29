import { livechatColorsSourceRegistry } from "@im_livechat/views/livechat_color_field/livechat_color_field";

import { _t } from "@web/core/l10n/translation";

livechatColorsSourceRegistry.add("website", {
    icon: "public",
    status: _t("Using the website colors"),
    reset: _t("Reset to the website colors"),
});
