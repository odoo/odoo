declare module "models" {
    import { Chatbot as ChatbotClass } from "@im_livechat/core/common/chatbot_model";
    import { ChatbotMessage as ChatbotMessageClass } from "@im_livechat/core/common/chatbot_message_model";
    import { ChatbotScript as ChatbotScriptClass } from "@im_livechat/core/common/chatbot_script_model";
    import { ChatbotScriptStep as ChatbotScriptStepClass } from "@im_livechat/core/common/chatbot_script_step_model";
    import { ChatbotScriptStepAnswer as ChatbotScriptStepAnswerClass } from "@im_livechat/core/common/chatbot_script_step_answer_model";
    import { ChatbotStep as ChatbotStepClass } from "@im_livechat/core/common/chatbot_step_model";
    import { LivechatChannel as LivechatChannelClass } from "@im_livechat/core/common/livechat_channel_model";
    import { LivechatChannelMemberHistory as LivechatChannelMemberHistoryClass } from "@im_livechat/core/common/livechat_channel_member_history_model";
    import { LivechatChannelRule as LivechatChannelRuleClass } from "@im_livechat/core/common/livechat_channel_rule_model";
    import { LivechatExpertise as LivechatExpertiseClass } from "@im_livechat/core/common/livechat_expertise_model";

    export interface Chatbot extends ChatbotClass {}
    export interface ChatbotMessage extends ChatbotMessageClass {}
    export interface ChatbotScript extends ChatbotScriptClass {}
    export interface ChatbotScriptStep extends ChatbotScriptStepClass {}
    export interface ChatbotScriptStepAnswer extends ChatbotScriptStepAnswerClass {}
    export interface ChatbotStep extends ChatbotStepClass {}
    export interface LivechatChannel extends LivechatChannelClass {}
    export interface LivechatChannelMemberHistory extends LivechatChannelMemberHistoryClass {}
    export interface LivechatChannelRule extends LivechatChannelRuleClass {}
    export interface LivechatExpertise extends LivechatExpertiseClass {}

    export interface ChannelMember {
        livechat_member_type: "agent"|"bot"|"visitor";
    }
    export interface ChatWindow {
        confirmCloseResolver: PromiseWithResolvers<boolean>;
        feedbackDoneResolver: PromiseWithResolvers<void>;
    }
    export interface DataResponse {
        chatbot_step: ChatbotStep;
    }
    export interface DiscussChannel {
        chatbot: Chatbot;
        chatbot_current_step_id: ChatbotScriptStep;
        chatbotTriggerFailedError: import("@web/core/network/rpc").RPCError|import("@web/core/network/rpc").ConnectionLostError|import("@web/core/network/rpc").ConnectionAbortedError|undefined;
        country_id: Country;
        hasActiveChatbot: boolean;
        has_more_recent_channels: boolean|undefined;
        isLastCommentFromVisitor: () => boolean;
        livechat_agent_history_ids: LivechatChannelMemberHistory[];
        livechat_bot_history_ids: LivechatChannelMemberHistory[];
        livechat_channel_id: LivechatChannel;
        livechat_channel_member_history_ids: LivechatChannelMemberHistory[];
        livechat_customer_history_ids: LivechatChannelMemberHistory[];
        livechat_customer_partner_ids: ResPartner[];
        livechat_end_dt: import("luxon").DateTime;
        livechat_expertise_ids: LivechatExpertise[];
        livechat_lang_id: ResLang;
        livechat_looking_for_help_since_dt: import("luxon").DateTime;
        livechat_note: ReturnType<typeof import("@odoo/owl").markup>|string;
        livechat_operator_id: ResPartner;
        livechat_outcome: string|undefined;
        livechat_rating: "1"|"3"|"5"|false|undefined;
        livechat_status: "in_progress"|"need_help"|undefined;
        livechatNoteText: string|undefined;
        livechatRecentChannelsFetcher: ReturnType<Store['makeCachedFetchData']>;
        livechatSessionDataFetcher: ReturnType<Store['makeCachedFetchData']>;
        livechatShouldAskLeaveConfirmation: Readonly<boolean>;
        livechatVisitorMember: ChannelMember;
        livechatWelcomeMessage: Message;
        recent_channel_ids: DiscussChannel[];
        selfMemberType: "agent"|"bot"|"visitor"|undefined;
        storeAsActiveVisitorLivechats: Store;
        transcriptUrl: Readonly<string>;
    }
    export interface LivechatChannel {
        channel_ids: DiscussChannel[];
    }
    export interface Message {
        chatbotStep: ChatbotStep;
        disableChatbotAnswers: boolean;
        isWelcomeMessage: boolean;
    }
    export interface ResPartner {
        invite_by_self_count: number|undefined;
        is_available: boolean|undefined;
        lang_name: string|undefined;
        livechat_languages: String[];
        user_livechat_username: string|undefined;
    }
    export interface ResUsers {
        is_livechat_manager: boolean;
        livechat_expertise_ids: LivechatExpertise[];
    }
    export interface ResUsersSettings {
        livechat_expertise_ids: number[];
        livechat_lang_ids: number[];
        livechat_username: string|undefined;
    }
    export interface Store {
        activeVisitorLivechats: DiscussChannel[];
        can_download_transcript: boolean|undefined;
        Chatbot: StaticMailRecord<Chatbot, typeof ChatbotClass>;
        "chatbot.message": StaticMailRecord<ChatbotMessage, typeof ChatbotMessageClass>;
        "chatbot.script": StaticMailRecord<ChatbotScript, typeof ChatbotScriptClass>;
        "chatbot.script.answer": StaticMailRecord<ChatbotScriptStepAnswer, typeof ChatbotScriptStepAnswerClass>;
        "chatbot.script.step": StaticMailRecord<ChatbotScriptStep, typeof ChatbotScriptStepClass>;
        ChatbotStep: StaticMailRecord<ChatbotStep, typeof ChatbotStepClass>;
        guest_token: string|null;
        has_access_livechat: boolean;
        "im_livechat.channel": StaticMailRecord<LivechatChannel, typeof LivechatChannelClass>;
        "im_livechat.channel.member.history": StaticMailRecord<LivechatChannelMemberHistory, typeof LivechatChannelMemberHistoryClass>;
        "im_livechat.channel.rule": StaticMailRecord<LivechatChannelRule, typeof LivechatChannelRuleClass>;
        "im_livechat.expertise": StaticMailRecord<LivechatExpertise, typeof LivechatExpertiseClass>;
        livechat_available: boolean;
        livechat_rule: LivechatChannelRule;
        loadTranslationLanguages: () => Promise<void>;
        translationLanguagesRequested: boolean;
    }
    export interface Thread {
        _prevComposerDisabled: boolean;
        hasVisitorTranslation: () => boolean;
        livechatTranslationLang: string|undefined;
        readyToSwapPromise: Promise<void>|undefined;
        resolveReadyToSwap: ((value: unknown) => void)|undefined;
        selectTranslationLang: (lang: string) => Promise<void>;
        showOriginalMessages: () => void;
        translationTargetLangName: () => string|undefined;
    }

    export interface Models {
        Chatbot: Chatbot;
        "chatbot.message": ChatbotMessage;
        "chatbot.script": ChatbotScript;
        "chatbot.script.answer": ChatbotScriptStepAnswer;
        "chatbot.script.step": ChatbotScriptStep;
        ChatbotStep: ChatbotStep;
        "im_livechat.channel": LivechatChannel;
        "im_livechat.channel.member.history": LivechatChannelMemberHistory;
        "im_livechat.channel.rule": LivechatChannelRule;
        "im_livechat.expertise": LivechatExpertise;
    }
}
