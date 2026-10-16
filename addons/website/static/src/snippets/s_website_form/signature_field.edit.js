import { Interaction } from "@web/public/interaction";
import { registry } from "@web/core/registry";
import { SIGNATURE_FIELD_HINT_TEXT } from "./form";

export class SignatureFieldEdit extends Interaction {
    static selector = ".s_website_form_signature";
    dynamicContent = {
        ".s_website_form_signature_hint_text": { "t-out": () => SIGNATURE_FIELD_HINT_TEXT },
    };
}

registry.category("public.interactions.edit").add("website.form.signature_field", {
    Interaction: SignatureFieldEdit,
});
