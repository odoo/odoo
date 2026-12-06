declare module "models" {
    export interface DiscussChannel {
        hasActiveChatbot: Readonly<boolean>;
        hasWelcomeMessage: Readonly<boolean>;
        isLastCommentFromVisitor: Readonly<boolean>;
    }
    export interface Store {
        loadTranslationLanguages: () => Promise<void>;
    }
    export interface Thread {
        hasVisitorTranslation: () => boolean;
        selectTranslationLang: (lang: string) => Promise<void>;
        showOriginalMessages: () => void;
        translationTargetLangName: () => string|undefined;
    }
}
