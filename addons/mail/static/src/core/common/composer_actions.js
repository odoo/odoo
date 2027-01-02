import { signal } from "@odoo/owl";
import { CreatePollDialog } from "@mail/core/common/create_poll_dialog";

import { EmojiPicker, useEmojiPickerStoreScroll } from "@web/core/emoji_picker/emoji_picker";

import {
    Action,
    ACTION_TAGS,
    IS_ACTION_GROUP_DESCRIPTION_SYM,
    IS_ACTION_DEFINITION_SYM,
    useAction,
    UseActions,
} from "@mail/core/common/action";
import { SUGGESTION_DELIMITERS } from "@mail/core/common/suggestion_hook";
import { _t } from "@web/core/l10n/translation";
import { usePopover } from "@web/core/popover/popover_hook";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { markEventHandled } from "@web/core/utils/misc";

export const composerActionsRegistry = registry.category("mail.composer/actions");

/** @typedef {import("@odoo/owl").Component} Component */
/** @typedef {import("models").Composer} Composer */
/**
 * @typedef {Object} ComposerActionSpecificParams
 * @property {Composer} composer
 */
/** @typedef {import("@mail/core/common/action").ActionParams<ComposerAction, UseComposerActions_Def> & ComposerActionSpecificParams} ComposerActionParams */
/** @typedef {import("@mail/core/common/action").ActionDefinition<ComposerActionParams, ComposerAction>} ComposerActionDefinition */

/**
 * @param {string} id
 * @param {ComposerActionDefinition} definition
 */
export function registerComposerAction(id, definition) {
    composerActionsRegistry.add(
        id,
        Object.assign(definition, { [IS_ACTION_DEFINITION_SYM]: true })
    );
}

export function describeComposerActionGroup(id, definition) {
    composerActionsRegistry.add(
        id,
        Object.assign(definition, { [IS_ACTION_GROUP_DESCRIPTION_SYM]: true })
    );
}

export function pickerGetAnchor({ action, owner }) {
    if (owner.ui.isSmall) {
        return null;
    }
    if (action.sequenceQuick) {
        return owner.quickActionsRef();
    } else {
        return owner.moreActionsRef() ?? owner.extraActionsRef();
    }
<<<<<<< 3ec6b98c4b4d9e0afa7b5bcef6406e773f98a4c0
||||||| 9f433f34502aa8fcb7558121e2877bb81cef075d
    return anchorEl;
}

export function pickerSetup() {
    const component = useComponent();
    component.quickActionsRef = useRef("quick-actions");
    component.moreActionsRef = useRef("more-actions");
    component.extraActionsRef = useRef("extra-actions");
=======
    return anchorEl;
}

/**
 * Gives the focus back to the composer when its picker closes, unless something else took it
 * meanwhile, e.g. the composer of another chat window the user clicked into.
 *
 * @param {Component} component
 */
export async function pickerOnClose(component) {
    const focusedEl = document.activeElement;
    // Let the event that closed the picker move the focus first.
    await new Promise(setTimeout);
    if ([focusedEl, document.body].includes(document.activeElement)) {
        component.props.composer.autofocus++;
    }
}

export function pickerSetup() {
    const component = useComponent();
    component.quickActionsRef = useRef("quick-actions");
    component.moreActionsRef = useRef("more-actions");
    component.extraActionsRef = useRef("extra-actions");
>>>>>>> 2547f8d66ac87fd0d3d16b30815a37c817763de4
}

registerComposerAction("send-message", {
    btnClass: ({ action }) => (action.isActive ? "o-sendMessageActive o-text-white shadow-sm" : ""),
    condition: ({ composer, owner, store }) =>
        (store.env.services.ui.isSmall && composer.message) ||
        (!owner.env.inChatter && !composer.message),
    disabledCondition: ({ owner }) => owner.isSendButtonDisabled,
    hasBtnBg: true,
    icon: "send",
    isActive: ({ owner }) => !owner.isSendButtonDisabled,
    name: ({ composer, owner }) =>
        composer.message
            ? _t("Save editing")
            : composer.targetThread?.channel
            ? _t("Send")
            : owner.props.type === "note"
            ? _t("Log")
            : _t("Send"),
    onSelected: ({ owner }) => owner.sendMessage(),
    sequenceQuick: 30,
    tags: ({ action }) => (action.isActive ? ACTION_TAGS.PRIMARY : undefined),
});
registerComposerAction("add-emoji", {
    actionPanelComponent: EmojiPicker,
    actionPanelComponentProps: ({ action, owner }) => ({
        onSelect: (emoji) => owner.addEmoji(emoji),
        onClose: () => action.actionPanelClose(),
        storeScroll: action.emojiStoreScroll,
    }),
    actionPanelName: _t("Emoji"),
    actionPanelOpen(...args) {
        const anchorEl = pickerGetAnchor(...args);
        this.popover?.open(anchorEl, this.actionPanelComponentProps);
    },
    disabledCondition: ({ owner }) => owner.areAllActionsDisabled,
    icon: "sentiment_satisfied",
    name: _t("Add Emojis"),
    onSelected(params, ev) {
        markEventHandled(ev, "Composer.onClickAddEmoji");
    },
<<<<<<< 3ec6b98c4b4d9e0afa7b5bcef6406e773f98a4c0
    setup({ store }) {
||||||| 9f433f34502aa8fcb7558121e2877bb81cef075d
    setup({ store }) {
        pickerSetup();
=======
    setup({ owner, store }) {
        pickerSetup();
>>>>>>> 2547f8d66ac87fd0d3d16b30815a37c817763de4
        if (store.env.services.ui.isSmall) {
            return;
        }
        this.emojiStoreScroll = useEmojiPickerStoreScroll();
        this.popover = usePopover(EmojiPicker, {
            arrow: false,
            onClose: () => {
                this.actionPanelClose();
                pickerOnClose(owner);
            },
        });
    },
    sequenceQuick: 20,
});
registerComposerAction("upload-files", {
    disabledCondition: ({ owner }) => owner.areAllActionsDisabled,
    condition: ({ owner }) => owner.allowUpload,
    icon: "attach_file",
    name: _t("Attach Files"),
    onSelected: ({ composer, owner }, ev) => {
        owner.fileUploaderRef()?.click();
        markEventHandled(ev, "composer.clickOnAddAttachment");
        composer.autofocus++;
    },
    setup: ({ owner }) => (owner.fileUploaderRef = signal.ref()),
    sequence: 20,
});
registerComposerAction("open-full-composer", {
    condition: ({ composer, owner }) =>
        owner.props.showFullComposer &&
        composer.targetThread &&
        composer.targetThread.model !== "discuss.channel" &&
        !owner.env.inFrontendPortalChatter,
    hasBtnBg: ({ composer, owner }) =>
        (composer.restoredFromFullComposer && !owner.state.isFullComposerOpen) || undefined,
    hotkey: "shift+c",
    icon: "expand_content",
    isActive: ({ composer, owner }) =>
        (composer.restoredFromFullComposer && !owner.state.isFullComposerOpen) || undefined,
    name: ({ composer }) =>
        composer.message ? _t("Edit in Full Composer") : _t("Open Full Composer"),
    onSelected: ({ owner }) => owner.onClickFullComposer(),
    sequence: 30,
    tags: ({ composer, owner }) =>
        composer.restoredFromFullComposer && !owner.state.isFullComposerOpen
            ? [ACTION_TAGS.PRIMARY]
            : undefined,
});
registerComposerAction("add-canned-response", {
    condition: ({ composer, store }) =>
        store.hasCannedResponses &&
        composer.targetThread &&
        store.env.services["mail.suggestion"]
            .getSupportedDelimiters(composer.targetThread)
            .find(([delimiter]) => delimiter === SUGGESTION_DELIMITERS.CANNED_RESPONSE),
    icon: "article",
    name: _t("Insert Canned Response"),
    onSelected: ({ owner }, ev) => owner.onClickInsertCannedResponse(ev),
    sequence: 5,
});
registerComposerAction("create-poll", {
    name: _t("Create Poll"),
    icon: "oi_view-cohort",
    condition: ({ composer, store }) => {
        if (!store.self_user || store.self_user.share || composer.message) {
            return false;
        }
        return ["channel", "group"].includes(composer.targetThread?.channel?.channel_type);
    },
    onSelected: ({ action, composer, owner }) => {
        owner.dialogService.add(
            CreatePollDialog,
            { thread: composer.targetThread },
            { rootRef: action.actionRef }
        );
    },
    setup: ({ owner }) => {
        owner.dialogService = useService("dialog");
    },
});

export class ComposerAction extends Action {
    /** @type {() => Composer} */
    composerFn;

    /**
     * @param {Object} param0
     * @param {Composer|() => Composer} composer
     */
    constructor({ composer }) {
        super(...arguments);
        this.composerFn = typeof composer === "function" ? composer : () => composer;
    }

    /**
     * @param {Object} param0
     * @param {Composer|() => Composer} composer
     */
    _disabledCondition({ composer }) {
        if (composer.restoredFromFullComposer && this.id !== "open-full-composer") {
            return true;
        }
        return super._disabledCondition(...arguments);
    }

    get params() {
        return Object.assign(super.params, { composer: this.composerFn() });
    }
}

/** @typedef {UseActions<ComposerActionParams, ComposerAction>} UseComposerActions_Def */
class UseComposerActions extends UseActions {
    ActionClass = ComposerAction;
}

/**
 * @param {import("@mail/core/common/action").ActionRootRefParam & {composer?: Composer|() => Composer}} [params0={}]
 * @returns {UseComposerActions_Def}
 */
export function useComposerActions({ composer, rootRef } = {}) {
    return useAction(composerActionsRegistry, UseComposerActions, ComposerAction, {
        composer,
        rootRef,
    });
}
