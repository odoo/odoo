import { Interaction } from "@web/public/interaction";
import { registry } from "@web/core/registry";
import { rpc } from "@web/core/network/rpc";

export class MailingPreferences extends Interaction {
    static selector = "#o_mailing_subscription_form:not([data-preview])";
    dynamicContent = {
        _root: { "t-on-submit.prevent": this.onSubmit },
        "input[name='mailing_list_ids']": {
            "t-on-change": this.onSelectionChange,
            "t-att-disabled": () => this.status === "saving",
        },
        "#button_subscription_update_preferences": {
            "t-att-disabled": () => !this.hasChanges() || this.status === "saving",
        },
        ".o_mailing_portal_error": {
            "t-att-class": () => ({ "d-none": this.status !== "error" }),
        },
        "#o_mailing_subscription_update_info": {
            "t-att-class": () => ({ "d-none": this.status !== "saved" }),
        },
    };

    setup() {
        this.status = "idle";
        this.savedListIds = this.getSelectedListIds();
    }

    getSelectedListIds() {
        return [...this.el.querySelectorAll("input[name='mailing_list_ids']:checked")].map((el) =>
            parseInt(el.value)
        );
    }

    hasChanges() {
        return this.getSelectedListIds().join() !== this.savedListIds.join();
    }

    onSelectionChange() {
        this.status = "idle";
    }

    async onSubmit() {
        const listIds = this.getSelectedListIds();
        this.status = "saving";
        const { documentId, email, hashToken, mailingId } = this.el.dataset;
        const result = await this.waitFor(
            rpc("/mailing/list/update", {
                document_id: parseInt(documentId) || null,
                email,
                hash_token: hashToken,
                lists_optin_ids: listIds,
                mailing_id: parseInt(mailingId) || null,
            }).catch(() => "error")
        );
        if (["error", "unauthorized"].includes(result)) {
            this.status = "error";
        } else {
            this.savedListIds = listIds;
            this.status = "saved";
        }
    }
}

registry
    .category("public.interactions")
    .add("mass_mailing.mailing_preferences", MailingPreferences);
