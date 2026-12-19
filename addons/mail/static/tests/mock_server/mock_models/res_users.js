import { DISCUSS_ACTION_ID } from "@mail/../tests/mock_server/mail_mock_server";

import { fields, serverState, webModels } from "@web/../tests/web_test_helpers";
import { serializeDate, today } from "@web/core/l10n/dates";

export class ResUsers extends webModels.ResUsers {
    im_status = fields.Selection({
        selection: [
            ["online", "Online"],
            ["away", "Away"],
            ["busy", "Do Not Disturb"],
            ["offline", "Offline"],
        ],
        default: "online",
    });
    notification_type = fields.Selection({
        selection: [
            ["email", "Handle by Emails"],
            ["inbox", "Handle in Odoo"],
        ],
        default: "email",
    });
    role_ids = fields.Many2many({ relation: "res.role", string: "Roles" });

    /** Simulates `_init_store_data` on `res.users`. */
    _init_store_data(store) {
        /** @type {import("mock_models").DiscussChannel} */
        const DiscussChannel = this.env["discuss.channel"];
        /** @type {import("mock_models").MailActivityType} */
        const MailActivityType = this.env["mail.activity.type"];
        /** @type {import("mock_models").MailGuest} */
        const MailGuest = this.env["mail.guest"];
        /** @type {import("mock_models").ResPartner} */
        const ResPartner = this.env["res.partner"];
        /** @type {import("mock_models").ResUsers} */
        const ResUsers = this.env["res.users"];
        /** @type {import("mock_models").MailMessageSubtype} */
        const MailMessageSubtype = this.env["mail.message.subtype"];
        store.add_global_values((res) => {
            res.attr("action_discuss_id", DISCUSS_ACTION_ID);
            res.attr("channel_types_with_seen_infos", DiscussChannel._types_allowing_seen_infos());
            res.attr("channel_types_with_tab", this._get_channel_types_with_tab(this.env.uid));
            res.attr(
                "emailActivityTypeId",
                MailActivityType._filter([["name", "=", "Email"]])[0]?.id ?? false
            );
            res.attr("hasGifPickerFeature", true);
            res.attr("hasLinkPreviewFeature", true);
            res.attr("hasMessageTranslationFeature", true);
            res.attr(
                "mt_comment",
                MailMessageSubtype._filter([["subtype_xmlid", "=", "mail.mt_comment"]])[0].id
            );
            res.attr(
                "mt_note",
                MailMessageSubtype._filter([["subtype_xmlid", "=", "mail.mt_note"]])[0].id
            );
            res.one("odoobot", "_store_partner_fields", {
                value: ResPartner.browse(serverState.odoobotId),
            });
            if (!this._is_public(this.env.uid)) {
                res.one("self_user", "_store_init_fields", {
                    value: ResUsers.browse(this.env.user.id),
                });
            }
            if (this.env.cookie.get("dgid")) {
                res.one(
                    "self_guest",
                    (r) => {
                        r.from_method("_store_avatar_fields");
                        r.from_method("_store_im_status_fields");
                    },
                    { value: MailGuest.browse(this.env.cookie.get("dgid")) }
                );
            }
        });
    }

    /** mock simplification: admin is the user matching the authenticated admin session */
    _is_admin() {
        const users = this.env["res.users"].search([["login", "=", "admin"]]);
        const adminId = Number.isInteger(users?.[0]) ? users?.[0] : users?.[0]?.id;
        return this.env.cookie.get("authenticated_user_sid") === adminId;
    }
    _is_internal(id) {
        return !this._is_public(id) && !this.read(id)[0]?.share;
    }
    /**
     * Simulates `_get_channel_types_with_tab_by_role` on `res.users`.
     *
     * @param {number} _id
     * @returns {string[]}
     */
    _get_channel_types_with_tab_by_role(_id) {
        return [];
    }
    /**
     * Simulates `_get_channel_types_with_tab` on `res.users`.
     *
     * @param {number} id
     */
    _get_channel_types_with_tab(id) {
        /** @type {import("mock_models").DiscussChannel} */
        const DiscussChannel = this.env["discuss.channel"];
        /** @type {import("mock_models").DiscussChannelMember} */
        const DiscussChannelMember = this.env["discuss.channel.member"];
        const byRole = this._get_channel_types_with_tab_by_role(id);
        const toCheck = DiscussChannel._types_showing_tab_when_pinned().filter(
            (type) => !byRole.includes(type)
        );
        if (!toCheck.length || this._is_public(id)) {
            return [...byRole].sort();
        }
        const [user] = this.browse(id);
        const pinnedChannelIds = DiscussChannelMember.browse(
            DiscussChannelMember.search([["partner_id", "=", user.partner_id]])
        )
            .filter((member) => member.is_pinned)
            .map((member) => member.channel_id);
        const channels = DiscussChannel.search_read(
            [
                ["channel_type", "in", toCheck],
                ["id", "in", pinnedChannelIds],
            ],
            ["channel_type"]
        );
        return [...new Set([...byRole, ...channels.map((c) => c.channel_type)])].sort();
    }
    systray_get_activities() {
        /** @type {import("mock_models").MailActivity} */
        const MailActivity = this.env["mail.activity"];

        const activities = MailActivity.search_read([]);
        const userActivitiesByModelName = {};
        for (const activity of activities) {
            const day = serializeDate(today());
            if (day === activity["date_deadline"]) {
                activity["states"] = "today";
            } else if (day > activity["date_deadline"]) {
                activity["states"] = "overdue";
            } else {
                activity["states"] = "planned";
            }
        }
        for (const activity of activities) {
            const modelName = activity["res_model"];
            if (!userActivitiesByModelName[modelName]) {
                userActivitiesByModelName[modelName] = {
                    id: modelName, // for simplicity
                    model: modelName,
                    name: modelName,
                    overdue_count: 0,
                    planned_count: 0,
                    today_count: 0,
                    total_count: 0,
                    type: "activity",
                };
            }
            userActivitiesByModelName[modelName][`${activity["states"]}_count`] += 1;
            userActivitiesByModelName[modelName]["total_count"] += 1;
            userActivitiesByModelName[modelName].actions = [
                {
                    icon: "schedule",
                    name: "Summary",
                },
            ];
        }
        return Object.values(userActivitiesByModelName);
    }

    _get_activity_groups() {
        /** @type {import("mock_models").MailActivity} */
        const MailActivity = this.env["mail.activity"];

        const activities = MailActivity.search_read([]);
        const userActivitiesByModelName = {};
        for (const activity of activities) {
            const day = serializeDate(today());
            if (day === activity["date_deadline"]) {
                activity["states"] = "today";
            } else if (day > activity["date_deadline"]) {
                activity["states"] = "overdue";
            } else {
                activity["states"] = "planned";
            }
        }
        for (const activity of activities) {
            const modelName = activity["res_model"];
            if (!userActivitiesByModelName[modelName]) {
                userActivitiesByModelName[modelName] = {
                    id: modelName, // for simplicity
                    model: modelName,
                    name: modelName,
                    domain:
                        modelName && "active" in this.env[modelName]._fields
                            ? [["active", "in", [true, false]]]
                            : [],
                    overdue_count: 0,
                    planned_count: 0,
                    today_count: 0,
                    total_count: 0,
                    type: "activity",
                };
            }
            userActivitiesByModelName[modelName][`${activity["states"]}_count`] += 1;
            userActivitiesByModelName[modelName]["total_count"] += 1;
            userActivitiesByModelName[modelName].actions = [
                {
                    icon: "schedule",
                    name: "Summary",
                },
            ];
        }
        return Object.values(userActivitiesByModelName);
    }

    _store_avatar_card_fields(res) {
        res.attr("share");
        res.one("partner_id", "_store_avatar_card_fields");
        res.attr("is_public", (u) => this._is_public(u.id));
        res.attr("status_message", undefined, { internal: true });
        res.from_method("_store_im_status_fields", { internal: true });
    }

    _store_im_status_fields(res) {
        res.attr("im_status");
        res.attr("im_status_access_token", (p) => p.id); // mock: token is the record id
        res.one("partner_id", "_store_im_status_fields");
    }

    _store_manual_im_status_fields(res) {
        res.attr("im_status");
    }

    _store_main_user_fields(res) {
        res.extend(["active", "partner_id", "share"]);
        res.attr("status_message", undefined, { internal: true });
    }

    _store_init_fields(res) {
        res.one("partner_id", (r) => {
            r.records._compute_main_user_id(); // compute not automatically triggering
            r.extend(["active", "name", "tz"]);
            r.one("main_user_id", ["partner_id"]);
            r.from_method("_store_avatar_fields");
        });
        res.attr("is_admin", () => this._is_admin());
        res.extend(["notification_type", "share", "signature", "status_message"]);
        /** @type {import("mock_models").ResUsersSettings} */
        const ResUsersSettings = this.env["res.users.settings"];
        // mock simplification: res_users_settings_id is computed on the server
        res.one("res_users_settings_id", "_store_settings_fields", {
            value: ResUsersSettings.browse(
                ResUsersSettings._find_or_create_for_user(this.env.uid).id
            ),
        });
        res.from_method("_store_im_status_fields");
    }

    _store_user_fields(res) {
        res.one("partner_id", "_store_partner_fields");
    }
}
