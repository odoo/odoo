import { usePlugin } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { BootstrapInstance } from "@web/core/utils/bootstrap_plugin";
import { Interaction } from "@web/public/interaction";

export class Many2ManySelection extends Interaction {
    static selector = ".s_website_form_m2m_selection";
    dynamicSelectors = {
        ...this.dynamicSelectors,
        _form: () => this.el.closest("form"),
    };
    dynamicContent = {
        ".dropdown-item[data-value]": {
            "t-on-click": this.onOptionClick,
            "t-att-aria-checked": (el) => String(this.options.get(el.dataset.value).selected),
        },
        ".s_website_form_m2m_pill": {
            "t-att-class": (el) => ({ "d-none": !this.options.get(el.dataset.value).selected }),
        },
        ".s_website_form_m2m_pill_remove": { "t-on-click.stop": this.onPillRemove },
        ".s_website_form_m2m_placeholder": {
            "t-att-class": () => ({ "d-none": this.hasSelection() }),
        },
        ".s_website_form_m2m_remove_all": {
            "t-on-click.stop": this.onRemoveAll,
            "t-att-class": () => ({ "d-none": !this.hasSelection() }),
        },
        ".s_website_form_m2m_toggle_all": {
            "t-on-click": () => this.setAll(!this.areAllSelected()),
            "t-att-aria-checked": () => String(this.areAllSelected()),
            "t-out": () => (this.areAllSelected() ? _t("Deselect all") : _t("Select all")),
        },
        _form: { "t-on-reset": this.restoreInitialSelection },
    };

    setup() {
        const bootstrap = usePlugin(BootstrapInstance);
        this.selectEl = this.el.querySelector("select.s_website_form_input");
        this.toggleEl = this.el.querySelector("[data-bs-toggle='dropdown']");
        this.options = new Map(
            [...this.selectEl.querySelectorAll("option:not(.s_website_form_empty_option)")].map(
                (optionEl) => [optionEl.value, optionEl]
            )
        );
        this.pills = new Map(
            [...this.el.querySelectorAll(".s_website_form_m2m_pill")].map((pillEl) => [
                pillEl.dataset.value,
                pillEl,
            ])
        );
        this.registerCleanup(() => {
            bootstrap.getInstance(window.Dropdown, this.toggleEl)?.hide();
            this.restoreInitialSelection();
        });
    }

    /**
     * Restores the saved selection and puts the pills back in option order.
     */
    restoreInitialSelection() {
        for (const [value, optionEl] of this.options) {
            optionEl.selected = optionEl.defaultSelected;
            this.movePillLast(value);
        }
    }

    /**
     * Moves the pill of the given option after all the other pills, so that
     * pills are displayed in selection order.
     *
     * @param {string} value option value
     */
    movePillLast(value) {
        this.el.querySelector(".s_website_form_m2m_remove_all").before(this.pills.get(value));
    }

    hasSelection() {
        return this.selectEl.selectedOptions.length > 0;
    }

    areAllSelected() {
        return this.selectEl.selectedOptions.length === this.options.size;
    }

    notifyChange() {
        this.selectEl.dispatchEvent(new Event("input", { bubbles: true }));
    }

    setAll(selected) {
        for (const [value, optionEl] of this.options) {
            if (selected && !optionEl.selected) {
                this.movePillLast(value);
            }
            optionEl.selected = selected;
        }
        this.notifyChange();
    }

    onOptionClick(ev) {
        const value = ev.currentTarget.dataset.value;
        const optionEl = this.options.get(value);
        optionEl.selected = !optionEl.selected;
        if (optionEl.selected) {
            this.movePillLast(value);
        }
        this.notifyChange();
    }

    onPillRemove(ev) {
        const value = ev.currentTarget.closest(".s_website_form_m2m_pill").dataset.value;
        this.options.get(value).selected = false;
        this.notifyChange();
        this.toggleEl.focus();
    }

    onRemoveAll() {
        this.setAll(false);
        this.toggleEl.focus();
    }
}

registry.category("public.interactions").add("website.many2many_selection", Many2ManySelection);
