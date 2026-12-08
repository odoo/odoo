import { Composer } from "@mail/core/common/composer";
import { computed, onPatched, useOnChange } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { useVoiceRecorder, VoiceRecorder } from "./voice_recorder";

patch(Composer, {
    components: { ...Composer.components, VoiceRecorder },
});

patch(Composer.prototype, {
    setup() {
        super.setup();
        this.voiceRecorder = useVoiceRecorder(
            {
                onRecordReady: (file) => {
                    if (this.props.composer().targetThread) {
                        return this.attachmentUploader.uploadFile(file, { voice: true });
                    }
                },
                onTextReady: (text) => (this.voiceText = text),
            },
            { rootRef: this.rootRef }
        );
        this.hasVoiceTranscript = computed(() =>
            Boolean(this.voiceRecorder.transcript || this.voiceRecorder.interimTranscript)
        );
        useOnChange(
            () => [this.isVoiceRecorderBusy()],
            (isBusy) => {
                if (!isBusy) {
                    this.props.composer().autofocus++;
                }
            },
            { initialRun: false }
        );
        onPatched(() => {
            if (this.voiceText && !this.isVoiceRecorderBusy()) {
                this.editor?.shared.mail_composer.insert(this.voiceText, {
                    replaceSelection: false,
                    spaceBefore: true,
                });
                this.voiceText = "";
            }
        });
    },
    isVoiceRecorderBusy() {
        return this.voiceRecorder?.recording || this.voiceRecorder?.transcribing;
    },
    get areAllActionsDisabled() {
        return this.isVoiceRecorderBusy() || super.areAllActionsDisabled;
    },
    get composerActionsParams() {
        return {
            ...super.composerActionsParams,
            voiceRecorder: () => this.voiceRecorder,
        };
    },
    get isEditorDisabled() {
        return this.isVoiceRecorderBusy() || super.isEditorDisabled;
    },
    getEditorAttClass() {
        return {
            ...super.getEditorAttClass(),
            "o-mail-Composer-recordingEditor": this.isVoiceRecorderBusy(),
            "d-none": this.isVoiceRecorderBusy() && this.hasVoiceTranscript(),
        };
    },
    get isSendButtonDisabled() {
        return this.isVoiceRecorderBusy() || super.isSendButtonDisabled;
    },
    async editMessage() {
        if (this.voiceRecorder?.transcribing) {
            return;
        }
        if (this.voiceRecorder?.recording) {
            return this.voiceRecorder.canStopAsText
                ? this.voiceRecorder.stopAsText()
                : this.voiceRecorder.onClick();
        }
        return super.editMessage();
    },
});
