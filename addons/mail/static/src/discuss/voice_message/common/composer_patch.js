import { Composer } from "@mail/core/common/composer";
import { useOnChange } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { useVoiceRecorder, VoiceRecorder } from "./voice_recorder";

patch(Composer, {
    components: { ...Composer.components, VoiceRecorder },
});

patch(Composer.prototype, {
    setup() {
        super.setup();
        // AI chats replace `voiceRecorder` with their own.
        this.composerRecorder = useVoiceRecorder(
            {
                onRecordReady: (file) => {
                    if (this.props.composer().targetThread) {
                        return this.attachmentUploader.uploadFile(file, { voice: true });
                    }
                },
            },
            { rootRef: this.rootRef }
        );
        this.voiceRecorder = this.composerRecorder;
        useOnChange(
            () => [this.isVoiceBusy()],
            (isBusy) => {
                if (isBusy) {
                    this.composerActions.closePanels();
                    return;
                }
                if (this.isMobileOS) {
                    return;
                }
                const root = this.rootRef();
                const { activeElement } = root.getRootNode();
                if (activeElement?.contains(root) || root.contains(activeElement)) {
                    this.props.composer().autofocus++;
                }
            },
            { initialRun: false }
        );
    },
    isVoiceBusy() {
        return this.composerRecorder?.recording;
    },
    get areAllActionsDisabled() {
        return this.isVoiceBusy() || super.areAllActionsDisabled;
    },
    get composerActionsParams() {
        return {
            ...super.composerActionsParams,
            voiceRecorder: () => this.voiceRecorder,
        };
    },
    get isEditorDisabled() {
        return this.isVoiceBusy() || super.isEditorDisabled;
    },
    getCoreMainAttClass() {
        return {
            ...super.getCoreMainAttClass(),
            "o-recording": this.isVoiceBusy(),
        };
    },
    get isSendButtonDisabled() {
        return this.isVoiceBusy() || super.isSendButtonDisabled;
    },
    async editMessage() {
        if (this.isVoiceBusy()) {
            return this.composerRecorder.onClick();
        }
        return super.editMessage();
    },
});
