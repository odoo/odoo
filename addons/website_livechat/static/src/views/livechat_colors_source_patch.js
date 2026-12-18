import { LivechatColorsSource } from "@im_livechat/views/livechat_color_field/livechat_color_field";

import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";

patch(LivechatColorsSource.prototype, {
    get labels() {
        if (this.props.record.data.default_colors_source === "website") {
            return {
                icon: "public",
                status: _t("Using the website colors"),
                reset: _t("Reset to the website colors"),
            };
        }
        return super.labels;
    },
});
