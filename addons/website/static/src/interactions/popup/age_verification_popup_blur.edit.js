import { Interaction } from "@web/public/interaction";
import { registry } from "@web/core/registry";

/**
 * Applies the background blur of the age verification popup in edit mode. The
 * blur overlay is drawn on `#wrapwrap`, which cannot read the value set on the
 * popup. On the website, `age_verification_content_blur.js` does it on load.
 * The overlay is only shown with a popup, so the blur is the one of the shown
 * popup: there can be several popups on the page.
 */
export class AgeVerificationPopupBlurEdit extends Interaction {
    static selector = ".s_age_verification_popup .modal[data-blur-background]";
    dynamicContent = {
        _root: {
            "t-on-shown.bs.modal": this.applyBlur,
        },
    };

    setup() {
        // Kept to clean up after the popup is removed from the page.
        this.wrapwrapEl = this.el.closest("#wrapwrap");
    }

    start() {
        if (this.el.classList.contains("show")) {
            this.applyBlur();
        }
    }

    destroy() {
        if (this.el.classList.contains("show")) {
            this.wrapwrapEl.style.removeProperty("--age-verification-popup-blur");
        }
    }

    applyBlur() {
        const { blurBackground } = this.el.dataset;
        // "true" (popups saved before the blur became a slider) and an empty
        // value use the default blur of the stylesheet.
        if (blurBackground && blurBackground !== "true") {
            this.wrapwrapEl.style.setProperty("--age-verification-popup-blur", blurBackground);
        } else {
            this.wrapwrapEl.style.removeProperty("--age-verification-popup-blur");
        }
    }

    getConfigurationSnapshot() {
        // Only restart when the blur changes.
        return this.el.dataset.blurBackground;
    }
}

registry.category("public.interactions.edit").add("website.age_verification_popup_blur", {
    Interaction: AgeVerificationPopupBlurEdit,
});
