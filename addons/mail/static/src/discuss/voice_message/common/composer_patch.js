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
        this.voiceRecorder = useVoiceRecorder(
            {
                onRecordReady: (file) => {
                    if (this.props.composer().targetThread) {
                        return this.attachmentUploader.uploadFile(file, { voice: true });
                    }
                },
            },
            { rootRef: this.rootRef }
        );
        useOnChange(
            () => [this.voiceRecorder.recording],
            (recording) => {
                if (!recording) {
                    this.props.composer().autofocus++;
                }
            },
            { initialRun: false }
        );
    },
    get areAllActionsDisabled() {
        return this.voiceRecorder?.recording || super.areAllActionsDisabled;
    },
    get composerActionsParams() {
        return {
            ...super.composerActionsParams,
            voiceRecorder: () => this.voiceRecorder,
        };
    },
    get isEditorDisabled() {
        return this.voiceRecorder?.recording || super.isEditorDisabled;
    },
    getEditorAttClass() {
        return {
            ...super.getEditorAttClass(),
            "o-mail-Composer-recordingEditor": this.voiceRecorder?.recording,
        };
    },
    get isSendButtonDisabled() {
        return this.voiceRecorder?.recording || super.isSendButtonDisabled;
    },
    async editMessage() {
        if (this.voiceRecorder?.recording) {
            return this.voiceRecorder.onClick();
        }
        return super.editMessage();
    },
});
