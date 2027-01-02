import { parseRequestParams, registerRoute } from "@mail/../tests/mock_server/mail_mock_server";
import { Store } from "@mail/../tests/mock_server/store";
import { Command, serverState } from "@web/../tests/web_test_helpers";
import { loadBundle } from "@web/core/assets";
import { session } from "@web/session";

/**
 * @template [T={}]
 * @typedef {import("@web/../tests/web_test_helpers").RouteCallback<T>} RouteCallback
 */

registerRoute("/im_livechat/get_session", get_session);
/** @type {RouteCallback} */
async function get_session(request) {
    /** @type {import("mock_models").ChatbotScript} */
    const ChatbotScript = this.env["chatbot.script"];
    /** @type {import("mock_models").ChatbotScriptStep} */
    const ChatbotScriptStep = this.env["chatbot.script.step"];
    /** @type {import("mock_models").DiscussChannel} */
    const DiscussChannel = this.env["discuss.channel"];
    /** @type {import("mock_models").LivechatChannel} */
    const LivechatChannel = this.env["im_livechat.channel"];
    /** @type {import("mock_models").ResCountry} */
    const ResCountry = this.env["res.country"];
    /** @type {import("mock_models").ResPartner} */
    const ResPartner = this.env["res.partner"];
    /** @type {import("mock_models").ResUsers} */
    const ResUsers = this.env["res.users"];

    let {
        channel_id,
        chatbot_script_id,
        previous_operator_id,
        persisted,
        context = {},
    } = await parseRequestParams(request);
    previous_operator_id = parseInt(previous_operator_id);
    const agent = LivechatChannel._get_operator(channel_id, previous_operator_id);
    if (!agent) {
        return false;
    }
    let country_id;
    if (this.env.user && !ResUsers._is_public(this.env.uid)) {
        country_id = this.env.user.country_id;
    } else if (context.mockedCountryCode) {
        // simulate geoip
        const country = ResCountry._filter([["code", "=", context.mockedCountryCode]])[0];
        if (country) {
            country_id = country.id;
        }
    }
    const [chatbotScript] = chatbot_script_id ? ChatbotScript.browse(chatbot_script_id) : [];
    const welcomeSteps = chatbot_script_id
        ? ChatbotScript._get_welcome_steps(chatbot_script_id)
        : [];
    if (!persisted) {
        const store = new Store();
        ResUsers._init_store_data(store);
        if (chatbot_script_id) {
            store.add(ChatbotScript.browse(chatbot_script_id), "_store_script_fields");
            store.add(
                ChatbotScriptStep.browse(welcomeSteps.map((step) => step.id)),
                "_store_script_step_fields"
            );
        }
        store.add_model_values(
            "discuss.channel",
            {
                channel_type: "livechat",
                chatbot: chatbot_script_id
                    ? {
                          script: chatbot_script_id,
                          steps: welcomeSteps.map((step) => ({ scriptStep: step.id })),
                      }
                    : null,
                fetchChannelInfoState: "fetched",
                isLoaded: true,
                livechat_channel_member_history_ids: [-1],
                scrollUnread: false,
            },
            { id_data: { id: -1 } }
        );
        store.add_model_values(
            "im_livechat.channel.member.history",
            (res) => {
                res.attr("channel_id", -1);
                res.attr("livechat_member_type", chatbot_script_id ? "bot" : "agent");
                res.one("partner_id", "_store_livechat_member_fields", {
                    value: ResPartner.browse(
                        chatbotScript ? chatbotScript.operator_partner_id : agent.partner_id
                    ),
                });
            },
            { id_data: { id: -1 } }
        );
        return { bus_info: session.bus_info, store_data: store.as_dict(), channel_id: -1 };
    }
    const channelVals = LivechatChannel._get_livechat_discuss_channel_vals(channel_id, {
        agent: agent,
        chatbot_script: chatbotScript,
    });
    channelVals.country_id = country_id;
    const channelId = DiscussChannel.create(channelVals);
    const store = new Store();
    ResUsers._init_store_data(store);
    store.add(DiscussChannel.browse(channelId), "_store_channel_fields");
    store.add(DiscussChannel.browse(channelId), {
        isLoaded: true,
        scrollUnread: false,
    });
    if (chatbot_script_id) {
        // Post the welcome steps, the current step being the last one.
        const messageIds = welcomeSteps.map((step) =>
            this.env["mail.message"].create({
                author_id: chatbotScript.operator_partner_id,
                body: step.message,
                message_type: "comment",
                model: "discuss.channel",
                res_id: channelId,
            })
        );
        const currentStep = { scriptStep: welcomeSteps.at(-1).id, message: messageIds.at(-1) };
        store.add(ChatbotScript.browse(chatbot_script_id), "_store_script_fields");
        store.add(ChatbotScriptStep.browse(currentStep.scriptStep), "_store_script_step_fields");
        store.add(DiscussChannel.browse(channelId), {
            chatbot: { script: chatbot_script_id, steps: [currentStep], currentStep },
        });
    }
    return { bus_info: session.bus_info, store_data: store.as_dict(), channel_id: channelId };
}

// Not implemented yet: the chat bot testing does not go further than welcome steps.
registerRoute("/chatbot/step/trigger", chatbot_trigger_step);
/** @type {RouteCallback} */
async function chatbot_trigger_step(_request) {}

registerRoute("/im_livechat/visitor_leave_session", visitor_leave_session);
/** @type {RouteCallback} */
async function visitor_leave_session(request) {
    /** @type {import("mock_models").DiscussChannel} */
    const DiscussChannel = this.env["discuss.channel"];

    const { channel_id } = await parseRequestParams(request);
    const [channel] = DiscussChannel.search_read([["id", "=", channel_id]]);
    if (!channel) {
        return;
    }
    DiscussChannel._close_livechat_session(channel_id);
}
registerRoute("/im_livechat/feedback", feedback);
/** @type {RouteCallback} */
async function feedback(request) {
    /** @type {import("mock_models").DiscussChannel} */
    const DiscussChannel = this.env["discuss.channel"];

    const { channel_id, rate } = await parseRequestParams(request);
    const [channel] = DiscussChannel.search_read([["id", "=", channel_id]]);
    if (!channel) {
        return false;
    }
    DiscussChannel.write([channel_id], { livechat_rating: String(rate) });
}

registerRoute("/im_livechat/init", livechat_init);
/** @type {RouteCallback} */
async function livechat_init(request) {
    return {
        available_for_me: true,
        rule: {},
    };
}

registerRoute("/im_livechat/history", history_pages);
registerRoute("/im_livechat/cors/history", history_pages);
/** @type {RouteCallback} */
async function history_pages(request) {
    const { pid, channel_id, request_id, page_history } = await parseRequestParams(request);
    const [channel] = this.env["discuss.channel"].browse(channel_id);
    const agentIds = this.env["discuss.channel.member"].search([
        ["channel_id", "=", channel_id],
        ["partner_id", "=", pid],
        ["livechat_member_type", "=", "agent"],
    ]);
    if (!channel || !agentIds.length) {
        return;
    }
    const [partner] = this.env["res.partner"].browse(pid);
    const pageHistory = Array.isArray(page_history)
        ? page_history
              .filter(
                  (page) =>
                      page &&
                      typeof page === "object" &&
                      ["title", "url", "visit_datetime"].every(
                          (key) => typeof page[key] === "string"
                      ) &&
                      /^(https?:\/\/)/i.test(page.url) &&
                      luxon.DateTime.fromISO(page.visit_datetime).isValid
              )
              .slice(0, 3)
        : [];
    this.env["bus.bus"]._sendone(partner, "im_livechat.history/response", {
        channel_id: channel.id,
        request_id,
        page_history: pageHistory,
    });
}

registerRoute("/im_livechat/email_livechat_transcript", email_livechat_transcript);
/** @type {RouteCallback} */
async function email_livechat_transcript(request) {
    const DiscussChannel = this.env["discuss.channel"];
    const { channel_id, email } = await parseRequestParams(request);
    const [channel] = DiscussChannel.search_read([["id", "=", channel_id]]);
    if (!channel) {
        return;
    }
    DiscussChannel._email_livechat_transcript(channel_id, email);
}

registerRoute("/im_livechat/emoji_bundle", get_emoji_bundle);
/** @type {RouteCallback} */
async function get_emoji_bundle(request) {
    await loadBundle("web.assets_emoji");
    return new Response();
}

registerRoute("/im_livechat/session/update_status", session_update_status);
/** @type {RouteCallback} */
async function session_update_status(request) {
    /** @type {import("mock_models").DiscussChannel} */
    const DiscussChannel = this.env["discuss.channel"];
    const { channel_id, livechat_status } = await parseRequestParams(request);
    if (this.env.user.share) {
        return false;
    }
    const [channel] = DiscussChannel.search_read([["id", "=", channel_id]]);
    if (!channel) {
        return false;
    }
    DiscussChannel.write([channel_id], {
        livechat_status: livechat_status,
    });
    return true;
}

registerRoute("/im_livechat/session/update_note", session_update_note);
/** @type {RouteCallback} */
async function session_update_note(request) {
    /** @type {import("mock_models").DiscussChannel} */
    const DiscussChannel = this.env["discuss.channel"];
    const { channel_id, note } = await parseRequestParams(request);
    if (this.env.user.share) {
        return false;
    }
    const [channel] = DiscussChannel.search_read([["id", "=", channel_id]]);
    if (!channel) {
        return false;
    }
    DiscussChannel.write([channel_id], {
        livechat_note: note,
    });
    return true;
}

registerRoute("/im_livechat/session/update_lang", session_update_lang);
/** @type {RouteCallback} */
async function session_update_lang(request) {
    /** @type {import("mock_models").BusBus} */
    const BusBus = this.env["bus.bus"];
    /** @type {import("mock_models").DiscussChannel} */
    const DiscussChannel = this.env["discuss.channel"];
    /** @type {import("mock_models").ResLang} */
    const ResLang = this.env["res.lang"];
    const { channel_id, lang_code } = await parseRequestParams(request);
    if (!this.env.user.group_ids.includes(serverState.groupLivechatId)) {
        return false;
    }
    const [channel] = DiscussChannel._filter([
        ["id", "=", channel_id],
        ["channel_type", "=", "livechat"],
    ]);
    const [lang] = ResLang._filter([["code", "=", lang_code]], { active_test: false });
    if (!channel || !lang) {
        return false;
    }
    DiscussChannel.write([channel_id], { livechat_lang_id: lang.id });
    BusBus._sendone(
        channel,
        "mail.record/insert",
        new Store()
            .add(DiscussChannel.browse(channel_id), (res) =>
                res.one("livechat_lang_id", ["name", "code"], {
                    value: (channel) => ResLang.browse(channel.livechat_lang_id),
                })
            )
            .as_dict()
    );
    return true;
}

registerRoute("/im_livechat/conversation/write_expertises", livechat_conversation_write_expertises);
/** @type {RouteCallback} */
async function livechat_conversation_write_expertises(request) {
    /** @type {import("mock_models").DiscussChannel} */
    const DiscussChannel = this.env["discuss.channel"];
    const { channel_id, orm_commands } = await parseRequestParams(request);
    const [channel] = DiscussChannel.search_read([["id", "=", channel_id]]);
    if (!channel) {
        return false;
    }
    DiscussChannel.write(channel_id, { livechat_expertise_ids: orm_commands });
}

registerRoute(
    "/im_livechat/conversation/create_and_link_expertise",
    livechat_conversation_create_and_link_expertise
);
/** @type {RouteCallback} */
async function livechat_conversation_create_and_link_expertise(request) {
    /** @type {import("mock_models").DiscussChannel} */
    const DiscussChannel = this.env["discuss.channel"];
    /** @type {import("mock_models").ImLivechatExpertise} */
    const ImLivechatExpertise = this.env["im_livechat.expertise"];
    const { channel_id, expertise_name } = await parseRequestParams(request);
    const [channel] = DiscussChannel.search([["id", "=", channel_id]]);
    if (!channel) {
        return false;
    }
    const [expertise] = ImLivechatExpertise.search([["name", "=", expertise_name]]);
    let expertiseId = expertise?.id;
    if (!expertise) {
        expertiseId = ImLivechatExpertise.create({ name: expertise_name });
    }
    DiscussChannel.write(channel_id, { livechat_expertise_ids: [Command.link(expertiseId)] });
}
