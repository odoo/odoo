import { Component, proxy, useProps, t, usePlugin, onWillUnmount, signal } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { ORM } from "@web/core/orm_plugin";

const POLL_INTERVAL_MS = 3000;

export class MpesaTransactionPopup extends Component {
    static components = { Dialog };
    static template = "pos_payment_method_safaricom.MpesaTransactionPopup";
    props = useProps({
        close: t.function([]),
        confirm: t.function([
            t.object({
                id: t.number(),
                name: t.string(),
                phone: t.string(),
                amount: t.number(),
                received_at: t.string(),
                trans_id: t.string(),
            }),
        ]),
        qrCode: t.string().optional(),
    });

    setup() {
        this.orm = usePlugin(ORM);
        this.state = proxy({
            transactions: [],
            showQrCode: false,
        });
        this.searchQuery = signal("");
        this.tx = null;
        this.intervalId = setInterval(() => this.updateTransactions(), POLL_INTERVAL_MS);

        onWillUnmount(() => {
            clearInterval(this.intervalId);
            this.intervalId = null;
        });

        this.updateTransactions();
    }

    async updateTransactions() {
        const records = await this.orm.searchRead("transaction.lipa.na.mpesa", []);
        if (!this.intervalId) {
            return;
        }
        if (records.length > 0) {
            this.state.transactions = records
                .map((r) => ({
                    id: r.id,
                    name: r.name,
                    phone: r.number,
                    amount: r.amount,
                    received_at: r.received_at,
                    trans_id: r.trans_id,
                }))
                .reverse();
        }
    }

    confirm(tx) {
        this.props.confirm(tx);
        this.props.close();
    }

    toggleQrCode() {
        this.state.showQrCode = !this.state.showQrCode;
    }

    get transactions() {
        if (!this.searchQuery()) {
            return this.state.transactions;
        }

        const search = this.searchQuery().toLowerCase().trim();
        return this.state.transactions.filter(
            (transaction) =>
                transaction.name.toLowerCase().includes(search) ||
                transaction.phone.toLowerCase().includes(search) ||
                transaction.trans_id.toLowerCase().includes(search)
        );
    }
}
