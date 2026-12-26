import { registry } from "@web/core/registry";
import { Interaction } from "@web/public/interaction";

/**
 * Disable the answers of the attendees registration form whose product would be selected more
 * times than it is still available, counting the answers already selected in the form.
 */
export class RegistrationAnswerQuantity extends Interaction {
    static selector = "#modal_attendees_registration";
    static selectorHas = "option[data-quantity-available]";
    dynamicContent = {
        select: {
            "t-on-change": () => (this.countPerAnswer = this.getCountPerAnswer()),
        },
        "option[data-quantity-available]": {
            "t-att-disabled": (el) => this.isSoldOut(el),
        },
    };

    setup() {
        this.countPerAnswer = this.getCountPerAnswer();
    }

    /**
     * The answer of a question asked once per order is given to every attendee it concerns.
     *
     * @param {HTMLSelectElement} selectEl
     * @returns {number} the number of attendees receiving the answer selected in `selectEl`
     */
    getAttendeeCount(selectEl) {
        return parseInt(selectEl.dataset.attendeeCount || 1);
    }

    /**
     * @returns {Object} number of times each answer is selected in the form, by answer id
     */
    getCountPerAnswer() {
        const countPerAnswer = {};
        for (const selectEl of this.el.querySelectorAll("select")) {
            if (selectEl.selectedOptions[0]?.dataset.quantityAvailable !== undefined) {
                countPerAnswer[selectEl.value] =
                    (countPerAnswer[selectEl.value] || 0) + this.getAttendeeCount(selectEl);
            }
        }
        return countPerAnswer;
    }

    /**
     * @param {HTMLOptionElement} optionEl
     * @returns {boolean} whether selecting `optionEl` would exceed the quantity available
     */
    isSoldOut(optionEl) {
        const attendeeCount = this.getAttendeeCount(optionEl.parentElement);
        const selectedElsewhereCount =
            (this.countPerAnswer[optionEl.value] || 0) - (optionEl.selected ? attendeeCount : 0);
        return selectedElsewhereCount + attendeeCount > parseInt(optionEl.dataset.quantityAvailable);
    }
}

registry
    .category("public.interactions")
    .add("website_event_sale.registration_answer_quantity", RegistrationAnswerQuantity);
