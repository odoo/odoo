import { Interaction } from "@web/public/interaction";
import { registry } from "@web/core/registry";
import { rpc } from "@web/core/network/rpc";

export class SlotDetails extends Interaction {
    static selector = ".o_wevent_js_slot_details";
    dynamicSelectors = {
        ...this.dynamicSelectors,
        _envBus: () => this.env.bus,
        _modal: () => this.el.closest(".modal"),
    };
    dynamicContent = {
        _envBus: {
            "t-on-websiteEvent.enableSubmit": () => this.buttonDisabled = false,
        },
        _modal: {
            "t-on-show.bs.modal": (ev) => {
                const slotId = ev.relatedTarget?.dataset.slotId;
                this.el.querySelector(`.o_wevent_slot_btn[data-slot-id="${slotId}"]`)?.click();
            },
        },
        ".a-submit": {
            "t-on-click.prevent.stop": this._onSubmitClick,
            "t-att-disabled": () => !this.selectedSlotId || this.buttonDisabled,
        },
        "li.page-item": {
            "t-on-click.prevent.stop": this._onChangePageClick,
        },
        ".o_wevent_slot_btn": {
            "t-on-click.prevent.stop": this._onSlotSelected,
            "t-att-class": (el) => ({
                "btn-light": el.dataset.slotId !== this.selectedSlotId,
                "btn-primary": el.dataset.slotId === this.selectedSlotId,
            })
        },
        ".o_wevent_slot_btn_cancel, .btn-close": {
            "t-on-click": this._onClose,
        },
    };

    setup() {
        this.currentSlotPage = 0;
        this.weeks = [...this.el.querySelectorAll(".o_wevent_slot_week")];
        this.form = this.el.querySelector("#slot_registration_form");
        // Init first slot page
        if (this.el.querySelector(".pagination")) {
            this._changePage(0);
        }
    }

    get selectedSlotId() {
        return this.form.getAttribute("data-selected-slot-id");
    }

    //--------------------------------------------------------------------------
    // Handlers
    //--------------------------------------------------------------------------

    /**
     * Update the displayed slots page.
     * @param {MouseEvent} ev
     */
    _onChangePageClick(ev) {
        const numPage = ev.currentTarget.classList.contains("o_wevent_slot_next") ? this.currentSlotPage + 1 : this.currentSlotPage - 1;
        if (numPage < 0 || numPage >= this.weeks.length) {
            return;
        }
        this._changePage(numPage);
    }

    /**
     * Reset slot selection and pagination
     * @param {MouseEvent} ev
     */
    _onClose(ev) {
        this.form.removeAttribute("data-selected-slot-id");
        this._changePage(0);
    }

    /**
     * Select a slot
     * @param {MouseEvent} ev
     */
    _onSlotSelected(ev) {
        this.form.setAttribute("data-selected-slot-id", parseInt(ev.currentTarget.dataset.slotId));
        this._changePage(this.weeks.indexOf(ev.currentTarget.closest(".o_wevent_slot_week")));
    }

    /**
     * @param {MouseEvent} ev
     */
    async _onSubmitClick(ev) {
        const formEl = ev.currentTarget.closest("form");
        const eventId = parseInt(formEl.getAttribute("action").match(/\/event\/[^/]*?(\d+)\//)?.[1]);
        const slotId = parseInt(this.selectedSlotId);
        if (!eventId || !slotId) {
            return;
        }
        this.buttonDisabled = true;
        const modal = await this.waitFor(rpc(`/event/${eventId}/registration/slot/${slotId}/tickets`));
        const modalEl = new DOMParser().parseFromString(modal, "text/html").body.firstChild;
        this.insert(modalEl, document.body);
    }

    //--------------------------------------------------------------------------
    // Methods
    //--------------------------------------------------------------------------

    /**
     * Display the specified slot page. Index starting at 0.
     * @param {Integer} numPage
     */
    _changePage(numPage) {
        this.currentSlotPage = numPage;
        this.weeks.forEach((week, index) => week.classList.toggle("d-none", index !== numPage));
        // Handle previous/next buttons display
        const previousBtn = this.el.querySelector(".o_wevent_slot_previous button");
        const nextBtn = this.el.querySelector(".o_wevent_slot_next button");
        if (this.weeks.length <= 1) {
            [previousBtn, nextBtn].forEach((button) => button.classList.add("d-none"));
        } else {
            [previousBtn, nextBtn].forEach((button) => {
                button.classList.remove("disabled");
            });
            if (this.currentSlotPage === 0) {
                previousBtn.classList.add("disabled");
            } else if (numPage === this.weeks.length - 1) {
                nextBtn.classList.add("disabled");
            }
        }
    }
}

registry
    .category("public.interactions")
    .add("website_event.slot_details", SlotDetails);
