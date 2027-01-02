import { useEffect, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { formatMonetary } from "@web/views/fields/formatters";
import { ListRenderer } from "@web/views/list/list_renderer";
import { listView } from "@web/views/list/list_view";

const OPENING_TOTAL_COLUMNS = {
    opening_debit: "debit",
    opening_credit: "credit",
};

/**
 * The footer totals of the opening balance columns are computed by the server over the whole
 * domain, because the list only loads one page of accounts.
 */
export class AccountOpeningListRenderer extends ListRenderer {
    setup() {
        super.setup();
        this.orm = useService("orm");
        this.openingTotals = useState({ debit: 0, credit: 0 });
        this.lastTotalsRequest = 0;
        // Reload the totals whenever the value of openingTotalsKey changes. Owl compares the
        // returned array element by element, so the key must be a string to compare by value.
        useEffect(() => {
            this.loadOpeningTotals();
        }, () => [this.openingTotalsKey]);
    }

    get openingTotalsKey() {
        return JSON.stringify([
            this.props.list.domain,
            this.props.list.records.map((record) => [record.data.opening_debit, record.data.opening_credit, record.dirty]),
        ]);
    }

    computeAggregates() {
        const aggregates = super.computeAggregates();
        if (this.props.list.selection.length) {
            // The footer sums the selected records, as in any list.
            return aggregates;
        }
        for (const column of this.columns) {
            const totalKey = OPENING_TOTAL_COLUMNS[column.name];
            if (column.type !== "field" || !totalKey) {
                continue;
            }
            const value = this.openingTotals[totalKey];
            aggregates[column.name] = {
                help: column.attrs.sum,
                value: formatMonetary(value, {
                    currencyId: user.activeCompany.currency_id,
                    noSymbol: true,
                }),
                multiCurrency: false,
                rawValue: value,
            };
        }
        return aggregates;
    }

    async loadOpeningTotals() {
        const requestId = ++this.lastTotalsRequest;
        const totals = await this.orm.call(
            "account.account",
            "get_opening_balance_totals",
            [this.props.list.domain],
        );
        // Several requests can overlap (typing, saving, changing the search). Only the latest one
        // may update the footer, so that an older, slower response cannot overwrite a newer total.
        if (requestId === this.lastTotalsRequest) {
            Object.assign(this.openingTotals, totals);
        }
    }
}

export const accountOpeningListView = {
    ...listView,
    Renderer: AccountOpeningListRenderer,
};

registry.category("views").add("account_opening_list", accountOpeningListView);
