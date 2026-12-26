import { LinkPopover } from "@html_editor/main/link/link_popover";
import { _t } from "@web/core/l10n/translation";
import { AutoComplete, autoCompleteProps } from "@web/core/autocomplete/autocomplete";
import { computed, useProps, signal, t, onMounted } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { patch } from "@web/core/utils/patch";
import wUtils from "@website/js/utils";
import { location } from "@web/core/browser/browser";
import { hasTouch } from "@web/core/browser/feature_detection";
import { session } from "@web/session";

/**
 * The goal of this patch is to handle the URL autocomplete in the LinkPopover
 * component. The URL autocomplete is used to suggest internal links, anchors.
 * Before, the autocomplete was implemented as another OWL app. Now with this
 * patch, URL autocomplete is implemented as a child component.
 */

/**
 * this class is used to create a new autocomplete component that will be used
 * in the LinkPopover component. Similar with AutoCompleteWithPages but it has
 * two new props:
 * - inputClass: to change the style of the input element in autocomplete
 * - updateValue: to update the URL of the link element
 */
export class AutoCompleteInLinkPopover extends AutoComplete {
    props = useProps({
        ...autoCompleteProps,
        inputClass: t.string().optional(),
        updateValue: t.function().optional(),
    });
    static template = "website.AutoCompleteInLinkPopover";

    // overwrite the div class to avoid breaking the popover style
    get autoCompleteRootClass() {
        return `${super.autoCompleteRootClass} col`;
    }

    // apply classes on the input element in autocomplete
    get inputClass() {
        return this.props.inputClass || "o_input pe-3";
    }

    /**
     * @override
     */
    onInput() {
        super.onInput();
        this.props.updateValue(this.dropdownTarget.value);
    }
}

patch(LinkPopover, {
    components: { ...LinkPopover.components, AutoCompleteInLinkPopover },
});

/* patch the LinkPopover component to maintain the option source for the
 * AutoCompleteInLinkPopover component. Also we make sure state.url is updated
 * when the user enters text in the autocomplete and selects an option from the
 * autocomplete.
 */
patch(LinkPopover.prototype, {
    setup() {
        super.setup();
        /**
         * The URL autocomplete is not usable in the mobile bottom sheet (same
         * condition as the link plugin): use the plain URL input there.
         */
        this.useUrlAutoComplete = computed(() => !(this.ui.isSmall && hasTouch()));
        this.urlRef = signal.ref();
        this.website = useService("website");
        onMounted(() => {
            const el = this.urlRef();
            if (el && (this.state.isImage || (!this.state.url && this.state.label))) {
                el.focus();
            }
        });
    },

    get sources() {
        return [this.optionsSource];
    },

    get optionsSource() {
        const body = this.props.linkElement.ownerDocument.body;
        return {
            placeholder: _t("Loading..."),
            options: (term) =>
                wUtils.loadOptionsSource(
                    term,
                    body,
                    this.onSelect.bind(this),
                    this.website.currentWebsite?.id
                ),
            optionSlot: "urlOption",
        };
    },

    onSelect(value) {
        this.state.url = value;
        if (!this.state.isImage) {
            this.onChange();
        }
    },

    /**
     * @override
     * Remembers the URL that was set on the link, the button or the image, to
     * suggest it first the next time a URL has to be chosen. It is only
     * remembered once it is saved.
     */
    onClickApply() {
        super.onClickApply();
        wUtils.setRecentlyUsedUrl(this.state.url, this.website.currentWebsite?.id);
    },

    updateValue(val) {
        this.state.url = val;
        if (!this.state.isImage) {
            this.onChange();
        }
    },
    isFrontendUrl(url) {
        const parsedUrl = new URL(url);
        return (
            (location.hostname === parsedUrl.hostname ||
                // Also check if the odoo-hosted domain is the current domain of the url
                new RegExp(`^https?://${session.db}\\.odoo\\.com(/.*)?$`).test(parsedUrl.origin)) &&
            !parsedUrl.pathname.startsWith("/odoo") &&
            !parsedUrl.pathname.startsWith("/web") &&
            !parsedUrl.pathname.startsWith("/@/")
        );
    },
    onClickForcePreviewMode(ev) {
        if (this.props.linkElement.href) {
            const currentUrl = new URL(this.props.linkElement.href);
            // only when we are on a frontend page (in website builder) and the link is also a frontend link
            if (
                this.isFrontendUrl(location.href) &&
                this.isFrontendUrl(this.props.linkElement.href)
            ) {
                ev.preventDefault();
                currentUrl.pathname = `/@${currentUrl.pathname}`;
                window.open(currentUrl);
            }
        }
    },
});
