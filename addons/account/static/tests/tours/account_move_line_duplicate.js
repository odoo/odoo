import { registry } from "@web/core/registry";
import { stepUtils } from "@web_tour/tour_utils";

const ROW = (field) => `.o_field_widget[name=${field}] .o_data_row`;

/**
 * Press Ctrl+D on the step anchor and check whether the browser default action
 * (add a bookmark) was prevented, i.e. whether the shortcut was handled.
 */
function pressCtrlD(expectHandled) {
    return function () {
        const ev = new KeyboardEvent("keydown", {
            key: "d",
            ctrlKey: true,
            bubbles: true,
            cancelable: true,
        });
        this.anchor.dispatchEvent(ev);
        if (ev.defaultPrevented !== expectHandled) {
            throw new Error(`Ctrl+D ${expectHandled ? "should" : "should not"} have been handled`);
        }
    };
}

registry.category("web_tour.tours").add("account_move_line_duplicate_entry", {
    steps: () => [
        {
            content: "Ctrl+D outside the lines keeps the browser behaviour",
            trigger: "div[name=ref] input",
            run: pressCtrlD(false),
        },
        {
            trigger: `${ROW("line_ids")}:nth-child(2) > td[name=label]`,
            run: "click",
        },
        {
            content: "Ctrl+D on the 2nd journal item",
            trigger: `${ROW("line_ids")}:nth-child(2).o_selected_row td[name=label]`,
            run: pressCtrlD(true),
        },
        {
            content: "The copy is right below, in edit mode, focus on the debit",
            trigger: `${ROW("line_ids")}:nth-child(3).o_selected_row td[name=debit] input:focus`,
            run: "edit 50",
        },
        {
            content: "The lines above did not move",
            trigger: `${ROW("line_ids")}:nth-child(1) > td[name=label]:contains(Line A)`,
        },
        {
            trigger: `${ROW("line_ids")}:nth-child(2) > td[name=label]:contains(Line B)`,
        },
        {
            trigger: `${ROW("line_ids")}:nth-child(4) > td[name=credit]`,
            run: "click",
        },
        {
            trigger: `${ROW("line_ids")}:nth-child(4).o_selected_row td[name=credit] input`,
            run: "edit 1250",
        },
        ...stepUtils.saveForm(),
    ],
});

registry.category("web_tour.tours").add("account_move_line_duplicate_entry_with_tax", {
    steps: () => [
        {
            trigger: `${ROW("line_ids")}:nth-child(1) > td[name=label]`,
            run: "click",
        },
        {
            content: "Ctrl+D on the taxed line",
            trigger: `${ROW("line_ids")}:nth-child(1).o_selected_row td[name=label]`,
            run: pressCtrlD(true),
        },
        {
            trigger: `${ROW("line_ids")}:nth-child(2).o_selected_row td[name=debit] input:focus`,
            run: "edit 0",
        },
        ...stepUtils.saveForm(),
    ],
});

registry.category("web_tour.tours").add("account_move_line_duplicate_posted_entry", {
    steps: () => [
        {
            content: "Ctrl+D on a posted move is not handled",
            trigger: `${ROW("line_ids")}:nth-child(1) > td[name=label]`,
            run: pressCtrlD(false),
        },
        {
            trigger: `.o_field_widget[name=line_ids]:not(:has(.o_data_row:nth-child(3)))`,
        },
    ],
});

registry.category("web_tour.tours").add("account_move_line_duplicate_bill", {
    steps: () => [
        {
            trigger: `${ROW("invoice_line_ids")}:nth-child(2) > td[name=quantity]`,
            run: "click",
        },
        {
            content: "Ctrl+D on the line of the first section",
            trigger: `${ROW("invoice_line_ids")}:nth-child(2).o_selected_row td[name=quantity]`,
            run: pressCtrlD(true),
        },
        {
            content: "The copy is right below, still in the first section, focus on the quantity",
            trigger: `${ROW("invoice_line_ids")}:nth-child(3).o_selected_row td[name=quantity] input:focus`,
            run: "edit 2",
        },
        ...stepUtils.saveForm(),
    ],
});

registry.category("web_tour.tours").add("account_move_line_duplicate_bill_not_duplicable", {
    steps: () => [
        {
            trigger: ".o_notebook .nav-link:contains(Journal Items)",
            run: "click",
        },
        {
            content: "Journal Items of a bill: Ctrl+D on the product line is not handled",
            trigger: `${ROW("line_ids")}:nth-child(1) > td[name=account_id]`,
            run: pressCtrlD(false),
        },
        {
            content: "Journal Items of a bill: Ctrl+D on a tax line is not handled",
            trigger: `${ROW("line_ids")}:nth-child(2) > td[name=account_id]`,
            run: pressCtrlD(false),
        },
        {
            content: "Journal Items of a bill: Ctrl+D on the payable line is not handled",
            trigger: `${ROW("line_ids")}:last > td[name=account_id]`,
            run: pressCtrlD(false),
        },
        {
            trigger: ".o_notebook .nav-link:contains(Invoice Lines)",
            run: "click",
        },
        {
            trigger: ".o_field_widget[name=invoice_line_ids] .o_field_x2many_list_row_add button:contains(Add a line)",
            run: "click",
        },
        {
            content: "Ctrl+D on a new empty line does nothing and raises no error",
            trigger: `${ROW("invoice_line_ids")}:nth-child(2).o_selected_row td[name=quantity]`,
            run: pressCtrlD(true),
        },
        {
            trigger: `.o_field_widget[name=invoice_line_ids]:not(:has(.o_data_row:nth-child(2)))`,
        },
        {
            trigger: "div[name=ref] input",
            run: "edit BILL-REF",
        },
        ...stepUtils.saveForm(),
    ],
});
