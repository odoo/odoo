declare module "models" {
    export interface DiscussChannel {
        appAsLivechats: DiscussApp;
        endLivechatAsVisitorInDiscuss: () => Promise<void>;
        isLivechatFeedbackPanelOpen: boolean;
        livechatStatusLabel: Readonly<string>;
        matchesSelfExpertise: Readonly<boolean>;
        shadowedBySelf: number;
        updateLivechatStatus: (status: "in_progress"|"need_help") => void;
    }
    export interface MessagingMenu {
        livechatTab: MessagingMenuTab;
    }
}
