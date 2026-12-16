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

const DISPLAY_LIMIT_STEP = 100;
const MAX_DISPLAY_LIMIT = 1000;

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
        this.initialPartners = this.pos.models["res.partner"].toRaw().filter((p) => {
            const par = p.property_account_receivable_id;
            return !par || par.non_trade !== true;
        });
        this.sortedInitialPartners = this.sortPartners(this.initialPartners);
        this.state = proxy({
            loadedPartners: [],
            query: "",
            searchedQueries: {},
            displayLimit: DISPLAY_LIMIT_STEP,
        });
        this.loadedPartnerIds = new Set(this.initialPartners.map((p) => p.id));
        useHotkey("enter", () => this.onEnter(), {
            bypassEditableProtection: true,
        });
        this.partnerScroll = useInfiniteScroll({
            batchSize: DISPLAY_LIMIT_STEP,
            getKey: () => this.searchKey,
            isEnabled: () => {
                const query = this.searchKey;
                if (query) {
                    return Boolean(this.state.searchedQueries[query]);
                }
                return (
                    this.hasHiddenLocalPartners ||
                    this.sortedInitialPartners.length + this.state.loadedPartners.length <
                        MAX_DISPLAY_LIMIT
                );
            },
            fetch: ({ key, offset, limit }) => this.fetchNextPartners(key, offset, limit),
            onBatch: (partners) => this.onPartnersLoaded(partners),
        });
    }
    get hasHiddenLocalPartners() {
        return !this.searchKey && this.state.displayLimit < this.sortedInitialPartners.length;
    }
    async fetchNextPartners(query, offset, limit) {
        if (this.hasHiddenLocalPartners) {
            this.state.displayLimit += DISPLAY_LIMIT_STEP;
            return { records: [], done: false };
        }
        if (query) {
            const records = await this.fetchPartners(query, offset, limit);
            return { records, done: records.length < limit };
        }
        // The first batch of `_limited_partner_count` partners is loaded with the POS.
        const batchSize = this.pos.config._limited_partner_count;
        const records = await this.fetchPartners(query, offset + batchSize, limit);
        return { records, done: records.length < batchSize };
    }
    get searchKey() {
        return this.state.query.trim();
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
        if (!result) {
            return;
        }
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
        if (this.searchKey) {
            return this.getPartners(this.initialPartners);
        }
        return this.sortedInitialPartners.slice(0, this.state.displayLimit);
    }
    sortPartners(partners) {
        const selectedPartnerId = this.props.partner?.id;
        return partners
            .slice(0, MAX_DISPLAY_LIMIT)
            .toSorted(
                (a, b) =>
                    (b.id === selectedPartnerId) - (a.id === selectedPartnerId) ||
                    localeCompare(a.name, b.name) ||
                    a.id - b.id
            );
    }
    getPartners(partners, limit = MAX_DISPLAY_LIMIT) {
        const searchWord = normalize(this.state.query?.trim() ?? "");
        if (!searchWord) {
            if (partners === this.initialPartners) {
                return this.sortedInitialPartners.slice(0, limit);
            }
            return this.sortPartners(partners).slice(0, limit);
        }

        const exactMatches = partners.filter((partner) => partner.exactMatch(searchWord));
        if (exactMatches.length > 0) {
            return exactMatches;
        }

        const numberString = searchWord.replace(/[+\s()-]/g, "");
        const isSearchWordNumber = /^[0-9]+$/.test(numberString);
        const patternBase = isSearchWordNumber ? numberString : searchWord;
        const regex = new RegExp(
            patternBase.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/%/g, ".*")
        );

        const availablePartners = [];
        for (const partner of partners) {
            if (regex.test(partner.searchString)) {
                availablePartners.push(partner);
                if (availablePartners.length === 50) {
                    break;
                }
            }
        }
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
        this.state.searchedQueries[this.searchKey] = true;
        return this.partnerScroll.load();
    }
    async fetchPartners(query, offset, limit) {
        let domain = false;
        let searchLimit = false;
        if (query) {
            const searchFields = this._getSearchFields(query);
            domain = [
                ...Array(searchFields.length - 1).fill("|"),
                ...searchFields.map((field) => [field, "ilike", query]),
            ];
            searchLimit = limit;
        }
        // Without the local cache: the server would skip the cached partners, so the batch
        // would look like the last one.
        const result = await this.pos.data.loadRecordsFromPos(
            ["res.partner", "account.fiscal.position"],
            { "res.partner": domain },
            { "res.partner": offset },
            { "res.partner": searchLimit },
            {},
            { useLocalCache: false }
        );
        return result["res.partner"];
    }
    onPartnersLoaded(partners) {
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
