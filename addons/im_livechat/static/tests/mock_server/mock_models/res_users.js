import { mailModels } from "@mail/../tests/mail_test_helpers";
import { serverState } from "@web/../tests/web_test_helpers";

export class ResUsers extends mailModels.ResUsers {
    _get_channel_types_with_tab_by_role(id) {
        const types = super._get_channel_types_with_tab_by_role(...arguments);
        const [user] = this.browse(id);
        return user?.group_ids.includes(serverState.groupLivechatId)
            ? [...types, "livechat"]
            : types;
    }
    /**
     * @override
     */
    _init_store_data(store) {
        super._init_store_data(...arguments);
        store.add_global_values({
            has_access_livechat: this.env.user?.group_ids.includes(serverState.groupLivechatId),
        });
        store.add(this.browse(this.env.uid), {
            is_livechat_manager: this.env.user?.group_ids.includes(
                serverState.groupLivechatManagerId
            ),
        });
    }
}
