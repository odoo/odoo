import { StorePlugin } from "@mail/core/common/store_plugin";
import { Component, signal, usePlugin } from "@odoo/owl";
import { useNavigation } from "@web/core/navigation/navigation";

export class DiscussNotificationSettings extends Component {
    static template = "mail.DiscussNotificationSettings";

    notificationsRef = signal.ref();

    setup() {
        this.store = usePlugin(StorePlugin);
        this.focusedLabel = signal(this.store.self_user.res_users_settings_id.channelNotifications);
        useNavigation(this.notificationsRef, {
            shouldFocusChildInput: false,
            hotkeys: {
                enter: {
                    allowRepeat: false,
                },
                space: {
                    callback: (navigator) => navigator.activeItem?.select(),
                    allowRepeat: false,
                },
            },
            isNavigationAvailable: ({ target }) =>
                this.notificationsRef()?.contains(target) && target === document.activeElement,
        });
    }

    onChangeMessageSound() {
        this.store.settings.messageSound = !this.store.settings.messageSound;
    }

    /**
     * @param {string|false} label
     */
    onClickOption(label) {
        this.focusedLabel.set(label);
        this.store.settings.setCustomNotifications(label);
    }

    /**
     * Prevent a held Enter or Space from clicking the button again.
     *
     * @param {KeyboardEvent} ev
     */
    onKeydownOption(ev) {
        if ((ev.key === "Enter" || ev.key === " ") && ev.repeat) {
            ev.preventDefault();
        }
    }
}
