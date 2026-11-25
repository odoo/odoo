import { serverState } from "../../mock_server_state.hoot";
import { ServerModel } from "../mock_model";
import { getKwArgs } from "../mock_server_utils";

export class ResUsers extends ServerModel {
    _name = "res.users";

    _records = [
        {
            id: serverState.userId,
            active: true,
            company_id: serverState.companies[0]?.id,
            company_ids: serverState.companies.map((company) => company.id),
            login: "admin",
            partner_id: serverState.partnerId,
            password: "admin",
        },
        {
            id: serverState.publicUserId,
            active: false,
            login: "public",
            partner_id: serverState.publicPartnerId,
            password: "public",
            share: true,
        },
        {
            id: serverState.odoobotUid,
            active: false,
            login: "odoobot",
            partner_id: serverState.odoobotId,
            password: "odoobot",
        },
    ];

    has_group() {
        return true;
    }

    _is_public(id) {
        return id === serverState.publicUserId;
    }

    /**
     * @override
     * @type {ServerModel["create"]}
     */
    create() {
        const userId = super.create(...arguments);
        const [user] = this.env["res.users"].browse(userId);
        if (user && !user.partner_id) {
            this.env["res.users"].write(userId, { partner_id: this.env["res.partner"].create({}) });
        }
        return userId;
    }

    /**
     * @override
     * @type {ServerModel["web_search_read"]}
     */
    web_search_read() {
        const kwargs = getKwArgs(
            arguments,
            "domain",
            "specification",
            "offset",
            "limit",
            "order",
            "count_limit"
        );
        const result = super.web_search_read(...arguments);
        const index = result.records.findIndex((record) => record.id === this.env.uid);
        if (kwargs.context?.current_user_first && index > 0) {
            result.records.unshift(...result.records.splice(index, 1));
        }
        return result;
    }
}
