import { mailModels } from "@mail/../tests/mail_test_helpers";
import { serverState } from "@web/../tests/web_test_helpers";

export class ResUsers extends mailModels.ResUsers {
    /**
     * @override
     */
    _init_store_data(store) {
        super._init_store_data(...arguments);
        const hasAccessLivechat = this.env.user?.group_ids.includes(serverState.groupLivechatId);
        store.add_global_values({
            has_access_livechat: hasAccessLivechat,
            show_livechat_tab: Boolean(
                hasAccessLivechat ||
                    (this.env.user &&
                        !this._is_public(this.env.uid) &&
                        this._has_pinned_channel(this.env.uid, "livechat"))
            ),
        });
        store.add(this.browse(this.env.uid), {
            is_livechat_manager: this.env.user?.group_ids.includes(
                serverState.groupLivechatManagerId
            ),
        });
    }
}
