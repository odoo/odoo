import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { parseDate, parseDateTime, serializeDate, serializeDateTime } from "@web/core/l10n/dates";
import { Form } from "./form";

/**
 * Unlike the other form snippets, the signup form is submitted by the browser
 * to `auth_signup`, which handles the signup (captcha, redirection, errors...).
 * The fields added to it in the editor are only checked here, and sent apart
 * from the ones of `auth_signup` (see `WebsiteAuthSignupHome`).
 */
export class SignupForm extends Form {
    static selector = ".s_website_form form.oe_signup_form";
    dynamicContent = {
        ...this.dynamicContent,
        ".s_website_form_send, .o_website_form_send": {},
        _root: {
            "t-att-novalidate": () => true,
            "t-on-submit.capture": this.onSubmit,
            "t-on-formdata": this.onFormData,
        },
    };

    /**
     * Checks the fields of `auth_signup` as the browser does without website,
     * and the ones added in the editor as in the other form snippets (e.g. one
     * box is enough in a required group of checkboxes, which all have the
     * `required` attribute).
     *
     * @param {SubmitEvent} ev
     */
    onSubmit(ev) {
        this.el.querySelector("#s_website_form_result").replaceChildren();
        this.removeErrorMessages();
        const invalidSignupEl = [...this.el.elements].find(
            (el) => !el.closest(".s_website_form_rows") && !el.checkValidity()
        );
        const areAddedFieldsValid = this.checkErrorFields({});
        if (!areAddedFieldsValid) {
            this.updateStatus("error", _t("Please fill in the form correctly."));
        }
        if (invalidSignupEl || !areAddedFieldsValid) {
            invalidSignupEl?.reportValidity();
            ev.preventDefault();
            // Neither the captcha nor the loading effect of the button apply.
            ev.stopImmediatePropagation();
        }
    }

    /**
     * Sends the fields added in the editor as the other form snippets do, under
     * a prefix, so that `auth_signup` never gets them as one of its parameters
     * (e.g. a "type" field would be taken as the type of the credential). Done
     * on the data of the form, which is also built when the captcha submits
     * it, so that the inputs are left untouched.
     *
     * @param {FormDataEvent} ev
     */
    onFormData({ formData }) {
        for (const dateEl of this.el.querySelectorAll(
            ".s_website_form_rows .s_website_form_field:not(.s_website_form_custom) :is(.s_website_form_date, .s_website_form_datetime)"
        )) {
            const inputEl = dateEl.querySelector("input");
            if (inputEl.value && formData.has(inputEl.name)) {
                formData.set(
                    inputEl.name,
                    dateEl.matches(".s_website_form_date")
                        ? serializeDate(parseDate(inputEl.value))
                        : serializeDateTime(parseDateTime(inputEl.value))
                );
            }
        }
        const names = new Set();
        for (const inputEl of this.el.querySelectorAll(
            ".s_website_form_rows .s_website_form_input[name]:enabled"
        )) {
            if (this.hasOnlyPhonePrefix(inputEl)) {
                formData.delete(inputEl.name);
            } else {
                names.add(inputEl.name);
            }
        }
        for (const name of names) {
            // A name also given to an input of `auth_signup` is left to it.
            const isSignupName = [...this.el.querySelectorAll(`[name="${CSS.escape(name)}"]`)].some(
                (el) => !el.closest(".s_website_form_rows")
            );
            if (!isSignupName) {
                for (const value of formData.getAll(name)) {
                    formData.append(`website_signup_field_${name}`, value);
                }
                formData.delete(name);
            }
        }
    }
}

registry.category("public.interactions").add("website.signup_form", SignupForm);
