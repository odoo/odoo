import { Component, proxy, signal, t, useProps } from "@odoo/owl";
import { Input } from "@point_of_sale/app/components/inputs/input/input";
import { usePos } from "@point_of_sale/app/hooks/pos_hook";
import { useInfiniteScroll } from "@point_of_sale/app/hooks/infinite_scroll_hook";
import { ResPartner } from "@point_of_sale/app/models/res_partner";
import { PartnerLine } from "@point_of_sale/app/screens/partner_list/partner_line/partner_line";
import { PosOrder } from "@point_of_sale/app/models/pos_order";
import { Dialog } from "@web/core/dialog/dialog";
import { useHotkey } from "@web/core/hotkeys/hotkey_hook";
import { _t } from "@web/core/l10n/translation";
import { localeCompare, normalize } from "@web/core/l10n/utils";

export class PartnerList extends Component {
    static components = { PartnerLine, Dialog, Input };
    static template = "point_of_sale.PartnerList";
    props = useProps({
        partner: t.or([t.instanceOf(ResPartner), t.literal(null)]).optional(),
        getPayload: t.function(),
        close: t.function(),
        order: t.instanceOf(PosOrder).optional(),
    });

    setup() {
        this.pos = usePos();
        this.ui = this.pos.ui;
        this.notification = this.pos.notification;
        this.dialog = this.pos.dialog;
        this.searchInputRef = signal.ref();
        // Sorted once: the list does not change while the dialog is open.
        this.initialPartners = this.sortPartners(
            this.pos.models["res.partner"].filter((p) => {
                const par = p.property_account_receivable_id;
                return !par || par.non_trade !== true;
            })
        );
        this.state = proxy({
            loadedPartners: [],
            query: "",
            searchedQueries: {},
        });
        this.loadedPartnerIds = new Set();
        useHotkey("enter", () => this.onEnter(), {
            bypassEditableProtection: true,
        });
        this.partnerScroll = useInfiniteScroll({
            batchSize: this.pos.config._limited_partner_count,
            getKey: () => this.state.query.trim(),
            // A query is first searched on the server with Enter, then scrolling continues.
            isEnabled: () =>
                !this.state.query.trim() || this.state.searchedQueries[this.state.query.trim()],
            store: this.pos.screenState.partnerList,
            fetch: async ({ key, offset, limit }) => ({
                records: await this.fetchPartners(key, offset, limit),
            }),
            onBatch: (partners) => this.onPartnersLoaded(partners),
        });
    }
    async editPartner(p = false) {
        if (this.state.query) {
            this.pos.partnerSearchContext = this.state.query;
        }
        try {
            const partner = await this.pos.editPartner(p);
            if (partner) {
                this.clickPartner(partner);
            }
        } finally {
            delete this.pos.partnerSearchContext;
        }
    }
    async onEnter() {
        // The search input uses a debounce, so state.query may lag behind what the user
        // typed. Read the live DOM value and sync it before triggering the server search.
        if (this.searchInputRef()) {
            this.state.query = this.searchInputRef().value;
        }
        if (!this.state.query) {
            return;
        }
        const result = await this.searchPartner();
        if (result.length > 0) {
            this.notification.add(
                _t('%s customer(s) found for "%s".', result.length, this.state.query),
                3000
            );
        } else {
            this.notification.add(_t('No more customer found for "%s".', this.state.query));
        }
    }

    goToOrders(partner) {
        this.clickPartner(this.props.partner);
        const partnerHasActiveOrders = this.pos
            .getOpenOrders()
            .some((order) => order.partner?.id === partner.id);
        const stateOverride = {
            search: {
                fieldName: "PARTNER",
                searchTerm: partner.name,
                partnerId: partner.id,
            },
            filter: partnerHasActiveOrders ? "" : "SYNCED",
        };
        this.pos.navigate("TicketScreen", { stateOverride });
    }

    confirm() {
        this.props.resolve({ confirmed: true, payload: this.state.selectedPartner });
        this.pos.closeTempScreen();
    }
    getInitialPartners() {
        // Capped so that a big local cache does not render thousands of lines. The loaded
        // partners are shown in their own list, which each batch grows.
        const partners = this.initialPartners.filter((p) => !this.loadedPartnerIds.has(p.id));
        if (!this.state.query.trim()) {
            return partners.slice(0, 1000);
        }
        return this.getPartners(partners).slice(0, 50);
    }
    sortPartners(partners) {
        return partners.toSorted((a, b) =>
            this.props.partner?.id === a.id
                ? -1
                : this.props.partner?.id === b.id
                ? 1
                : localeCompare(a.name, b.name)
        );
    }
    getPartners(partners) {
        const searchWord = normalize(this.state.query?.trim() ?? "");
        const exactMatches = partners.filter((partner) => partner.exactMatch(searchWord));

        if (exactMatches.length > 0) {
            return exactMatches;
        }
        const numberString = searchWord.replace(/[+\s()-]/g, "");
        const isSearchWordNumber = /^[0-9]+$/.test(numberString);

        const patternBase = isSearchWordNumber ? numberString : searchWord;
        // Build a RegExp that mimics SQL ILIKE behavior:
        // 1) Escape all RegExp metacharacters so user input is treated literally
        //    (e.g. '.', '+', '[', ']' should not change regex meaning or cause errors)
        // 2) Replace SQL wildcard '%' with RegExp wildcard '.*'
        const regex = new RegExp(
            patternBase
                .replace(/[.*+?^${}()|[\]\\]/g, "\\$&") // escape regex special characters
                .replace(/%/g, ".*") // convert SQL wildcard to regex wildcard
        );

        const availablePartners = searchWord
            ? partners.filter((p) => regex.test(normalize(p.searchString)))
            : this.sortPartners(partners);

        return availablePartners;
    }
    _getSearchFields(query) {
        if (query.includes("@")) {
            return ["email"];
        }
        const stripped = query.replace(/[+\s()\-./]/g, "");
        if (/^\d+$/.test(stripped) && stripped.length >= 3) {
            return ["phone_mobile_search", "barcode", "vat", "zip"];
        }
        return [
            "complete_name",
            "ref",
            "vat",
            "street",
            "zip",
            "email",
            "phone_mobile_search",
            "barcode",
        ];
    }
    get isBalanceDisplayed() {
        return false;
    }
    clickPartner(partner) {
        this.props.getPayload(partner);
        this.state.query = "";
        delete this.pos.partnerSearchContext;
        this.props.close();
    }
    searchPartner() {
        this.state.searchedQueries[this.state.query.trim()] = true;
        return this.partnerScroll.load();
    }
    async fetchPartners(query, offset, limit) {
        let domain = false;
        if (query) {
            const searchFields = this._getSearchFields(query);
            domain = [
                ...Array(searchFields.length - 1).fill("|"),
                ...searchFields.map((field) => [field, "ilike", query]),
            ];
        }
        // Without query, the server loads the next `_limited_partner_count` partners by
        // order count. The local cache is not sent: the server would skip the cached
        // partners and the batch would look like the last one.
        const result = await this.pos.data.loadRecordsFromPos(
            ["res.partner", "account.fiscal.position"],
            { "res.partner": domain },
            { "res.partner": offset },
            { "res.partner": domain && limit },
            {},
            false,
            false
        );
        return result["res.partner"];
    }
    async onPartnersLoaded(partners) {
        const newPartners = [];
        for (const partner of partners) {
            if (!this.loadedPartnerIds.has(partner.id)) {
                this.loadedPartnerIds.add(partner.id);
                newPartners.push(partner);
            }
        }
        this.state.loadedPartners.push(...newPartners);
    }
}
