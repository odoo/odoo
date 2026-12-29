/** @odoo-module **/

import { Component, onWillUnmount, onWillUpdateProps, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { pick } from "@web/core/utils/objects";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";

function getRemainingSeconds(nextRetry) {
    if (!nextRetry) {
        return 0;
    }
    return Math.max(0, Math.ceil((nextRetry.toMillis() - Date.now()) / 1000));
}

function formatCountdown(totalSeconds) {
    const minutes = Math.floor(totalSeconds / 60);
    const seconds = totalSeconds % 60;
    return `${minutes}:${String(seconds).padStart(2, "0")}`;
}

class PeppolCbeCountdown extends Component {
    static props = { ...standardWidgetProps };
    static template = "account_peppol.PeppolCbeCountdown";

    setup() {
        this.state = useState({ remainingSeconds: 0 });
        this._interval = null;
        this._syncTimer(this.props.record.data.peppol_cbe_next_retry);

        onWillUpdateProps((nextProps) => {
            this._syncTimer(nextProps.record.data.peppol_cbe_next_retry);
        });
        onWillUnmount(() => this._clearTimer());
    }

    get formattedRemaining() {
        return formatCountdown(this.state.remainingSeconds);
    }

    get isRateLimited() {
        return this.state.remainingSeconds > 0;
    }

    _clearTimer() {
        if (this._interval) {
            clearInterval(this._interval);
            this._interval = null;
        }
    }

    _syncTimer(nextRetry) {
        this._clearTimer();
        this.state.remainingSeconds = getRemainingSeconds(nextRetry);
        if (this.state.remainingSeconds > 0) {
            this._interval = setInterval(() => {
                const remaining = getRemainingSeconds(nextRetry);
                this.state.remainingSeconds = remaining;
                if (remaining <= 0) {
                    this._clearTimer();
                }
            }, 1000);
        }
    }
}

class PeppolActivateButton extends PeppolCbeCountdown {
    static template = "account_peppol.PeppolActivateButton";

    async onActivate() {
        if (this.isRateLimited) {
            return;
        }
        await this.env.onClickViewButton({
            clickParams: {
                name: "action_open_peppol_form",
                type: "object",
            },
            getResParams: () =>
                pick(this.env.model.root, "context", "evalContext", "resModel", "resId", "resIds"),
        });
    }
}

registry.category("view_widgets").add("peppol_cbe_countdown", {
    component: PeppolCbeCountdown,
});

registry.category("view_widgets").add("peppol_activate_button", {
    component: PeppolActivateButton,
});
