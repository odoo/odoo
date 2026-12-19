import { usePlugin } from "@odoo/owl";
import { BootstrapInstance } from "@web/core/utils/bootstrap_plugin";
import { _t } from "@web/core/l10n/translation";
import { rpc } from "@web/core/network/rpc";
import { Interaction } from "@web/public/interaction";
import { registry } from "@web/core/registry";
import { session } from "@web/session";
import { isEmail } from "@web/core/utils/strings";

export class WebsiteEventTrackReminder extends Interaction {
    static selector = ".o_wetrack_js_reminder";

    dynamicSelectors = {
        ...this.dynamicSelectors,
        _emailReminderModal: () => this.emailReminderModalEl,
    };
    dynamicContent = {
        ".o_wetrack_js_reminder_on, .o_wetrack_js_reminder_off": {
            "t-on-click.prevent.stop": this.debounced(this.onReminderToggleClick, 500, true),
        },
        _emailReminderModal: {
            "t-on-hidden.bs.modal": () => {
                if (this.favoriteAddedConfirmation) {
                    this.notification.add(this.favoriteAddedConfirmation, {type: "info"});
                }
            },
        }
    };

    setup() {
        this.notification = this.services.notification;
        this.orm = this.services.orm;
        this.bootstrap = usePlugin(BootstrapInstance);
        this.trackId = parseInt(this.el.dataset.trackId);
        this.reminderOn = this.el.dataset.reminderOn;
        this.lastFocusedButtonEl = null;
    }

    async onReminderToggleClick(ev) {
        const reminderOnValue = !this.reminderOn;
        await this._toggleReminder(reminderOnValue);

        if (reminderOnValue) {
            this._checkEmailReminder();
        }
        this.lastFocusedButtonEl = reminderOnValue ? ev.target.closest("button") : null;
    }

    async _toggleReminder(reminderOnValue) {
        await rpc("/event/track/toggle_reminder", {
            track_id: this.trackId,
            set_reminder_on: reminderOnValue,
        }).then((result) => {
            if (result.error && result.error === "ignored") {
                this.notification.add(
                    _t("Talk already in your Favorites. The page does not seem to be up-to-date and needs a refresh."),
                    {type: "info"}
                 );
            } else {
                this.reminderOn = reminderOnValue;
                if (this.reminderOn) {
                    this.favoriteAddedConfirmation = _t("Track added to favorites");
                    // When the `social_push_notifications` module is installed,
                    // we display a popup that allows the user to enable push
                    // notifications to receive reminders:
                    this.env.bus.trigger("SOCIAL_PUSH_NOTIFICATIONS:SHOW_PUSH_NOTIFICATION_REQUEST", {
                        title: _t("Allow push notifications?"),
                        body: _t("You have to enable push notifications to get reminders for your favorite tracks."),
                    });
                } else {
                    this.favoriteAddedConfirmation = "";
                }
                this.el.classList.toggle("reminder_on", reminderOnValue);
                this.el.classList.toggle("reminder_off", !reminderOnValue);

                this.env.bus.trigger("WEBSITE_EVENT_TRACK:ADD_ONE_TO_WISHLIST", { reminderOn: reminderOnValue });
            }
        });
    }

    async _checkEmailReminder() {
        const emailReminder = sessionStorage.getItem("website_event_track.email_reminder_email");
        if (emailReminder || !session.is_public) {
            this._sendEmailReminder(session.is_public ? emailReminder : null);
        }
        else if (!sessionStorage.getItem("website_event_track.email_reminder_off")) {
            if (!this.emailReminderForm) {
                this.emailReminderForm = this.renderAt(
                    "website_event_track.email_reminder_modal",
                    { "track_id": this.trackId },
                    document.body
                )[0];
                this.addListener(this.emailReminderForm.querySelector("#o_wetrack_email_reminder_form"), "submit", this.modalEmailReminderSubmit);
                this.addListener(this.emailReminderForm.querySelectorAll(".o_form_button_cancel"), "click", this.hideEmailReminderModal);
                this.addListener(this.emailReminderForm.querySelector(".o_form_button_dont_ask_again"), "click", () => {
                    sessionStorage.setItem("website_event_track.email_reminder_off", "true");
                    this.hideEmailReminderModal();
                });
                this.emailReminderModalEl = this.emailReminderForm.querySelector(".modal");
            }
            this.bootstrap.getOrCreateInstance(window.Modal, this.emailReminderModalEl).show();
            this.emailReminderModalEl.focus();
        }
        else if (this.favoriteAddedConfirmation) {
            this.notification.add(this.favoriteAddedConfirmation, {type: "info"});
        }
    }

    hideEmailReminderModal() {
        this.lastFocusedButtonEl?.previousElementSibling.focus();
        this.bootstrap.getOrCreateInstance(window.Modal, this.emailReminderModalEl).hide();
    }

    modalEmailReminderSubmit(ev) {
        ev.preventDefault();
        const data = Object.fromEntries(new FormData(ev.target).entries());
        if (data.track_id && !isNaN(data.track_id) && isEmail(data.email)) {
            sessionStorage.setItem("website_event_track.email_reminder_email", data.email);
            this._sendEmailReminder(data.email);
        }
        else if (!isEmail(data.email)) {
            this.notification.add(_t("Invalid email"), {type: "danger", title: _t("Email Error")});
        }
        else {
            this.notification.add(_t("Invalid data"), {type: "danger", title: _t("Email Error")});
        }
        this.hideEmailReminderModal();
    }

    async _sendEmailReminder(emailTo) {
         await rpc("/event/track/send_email_reminder", {
            track_id: this.trackId,
            email_to: emailTo
        }).then(async (result) => {
            if (!(result.success || result.error == "missing_template")){
                if (this.favoriteAddedConfirmation) {
                    this.notification.add(this.favoriteAddedConfirmation, {type: "info"});
                }
                this.notification.add(result.message, {type: "danger", title: _t("Email Error")});
            }
        });
    }
}

registry
    .category("public.interactions")
    .add("website_event_track.website_event_track_reminder", WebsiteEventTrackReminder);
