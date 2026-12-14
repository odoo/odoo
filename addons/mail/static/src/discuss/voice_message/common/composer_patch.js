import { Composer } from "@mail/core/common/composer";
import { onWillUnmount, signal, useOnChange } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { getSpeechRecognition, VoiceDictation } from "./voice_dictation";
import { useVoiceRecorder, VoiceRecorder } from "./voice_recorder";

patch(Composer, {
    components: { ...Composer.components, VoiceDictation, VoiceRecorder },
});

patch(Composer.prototype, {
    setup() {
        this.dictationDraft = signal(null);
        super.setup();
        // AI chats replace `voiceRecorder` with their own.
        this.composerRecorder = useVoiceRecorder(
            {
                onRecordReady: (file) => {
                    if (!this.isDictating() && this.props.composer().targetThread) {
                        return this.attachmentUploader.uploadFile(file, { voice: true });
                    }
                },
            },
            { rootRef: this.rootRef }
        );
        this.voiceRecorder = this.composerRecorder;
        // Registered last to run first: the handler of the recorder keeps the recording.
        onWillUnmount(() => {
            if (this.isDictating()) {
                this.composerRecorder.cancelRecording();
            }
        });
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
    canDictate() {
        return getSpeechRecognition() && this.voiceRecorder === this.composerRecorder;
    },
    isDictating() {
        return this.dictationDraft() !== null;
    },
    isVoiceBusy() {
        return this.isDictating() || this.composerRecorder?.recording;
    },
    onDictationEnd(text) {
        this.dictationDraft.set(null);
        if (!text) {
            return;
        }
        const { mail_composer } = this.editor.shared;
        mail_composer?.updateEditableState();
        if (!this.editor.editable?.isContentEditable) {
            this.props.composer().appendText(text);
            this.saveContent();
            return;
        }
        const { after } = mail_composer.getTextAroundCursor();
        const spaceAfter = /^[^\s.,;:!?)\]}]/.test(after) ? " " : "";
        mail_composer.insert(text + spaceAfter, { replaceSelection: false, spaceBefore: true });
    },
    get areAllActionsDisabled() {
        return this.isVoiceBusy() || super.areAllActionsDisabled;
    },
    get composerActionsParams() {
        return {
            ...super.composerActionsParams,
            canDictate: () => this.canDictate(),
            isVoiceBusy: () => this.isVoiceBusy(),
            startDictation: () =>
                this.dictationDraft.set(this.editor.shared.mail_composer.getTextAroundCursor()),
            voiceRecorder: () => this.voiceRecorder,
        };
    },
    get isEditorDisabled() {
        return this.isVoiceBusy() || super.isEditorDisabled;
    },
    getCoreMainAttClass() {
        return {
            ...super.getCoreMainAttClass(),
            "o-dictating": this.isDictating(),
            "o-recording": this.isVoiceBusy() && !this.isDictating(),
            "position-relative": this.canDictate(),
        };
    },
    get isSendButtonDisabled() {
        return this.isVoiceBusy() || super.isSendButtonDisabled;
    },
    async editMessage() {
        if (!this.isVoiceBusy()) {
            return super.editMessage();
        }
        if (this.composerRecorder.recording) {
            this.composerRecorder.onClick();
        }
    },
});
