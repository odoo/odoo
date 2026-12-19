import { Dialog } from "@web/core/dialog/dialog";
import { RPCError } from "@web/core/network/rpc";
import { useService } from "@web/core/utils/hooks";
import { Component, proxy, useProps, t } from "@odoo/owl";

export class InstagramAccountDialog extends Component {
    static template = "website.InstagramAccountDialog";
    static components = { Dialog };
    props = useProps({
        onConnect: t.function(),
        close: t.function(),
    });

    setup() {
        this.orm = useService("orm");
        this.state = proxy({ accessToken: "", error: "", isConnecting: false });
    }

    async onClickConnect() {
        this.state.isConnecting = true;
        try {
            const accountId = await this.orm.call("website.instagram.account", "connect", [
                this.state.accessToken,
            ]);
            this.props.onConnect(accountId);
            this.props.close();
        } catch (error) {
            if (
                !(error instanceof RPCError) ||
                error.exceptionName !== "odoo.exceptions.UserError"
            ) {
                throw error;
            }
            this.state.error = error.data.message;
        } finally {
            this.state.isConnecting = false;
        }
    }
}
