import { Composer } from "@mail/core/common/composer";
import { patch } from "@web/core/utils/patch";
import { useVoiceRecorder, VoiceRecorder, VoiceRecorderAction } from "./voice_recorder";

patch(Composer, {
    components: { ...Composer.components, VoiceRecorder },
});

patch(Composer.prototype, {
    setup() {
        super.setup();
        this.voiceRecorder = useVoiceRecorder(
            {
                onRecordReady: (file) => {
                    const { message, thread } = this.props.composer();
                    if (thread || message) {
                        return this.attachmentUploader.uploadFile(file, { voice: true });
                    }
                },
            },
            { rootRef: this.rootRef }
        );
    },
    get composerActionsParams() {
        return {
            ...super.composerActionsParams,
            showVoiceRecorderAbove: () => this.showVoiceRecorderAbove(),
            voiceRecorder: () => this.voiceRecorder,
        };
    },
    /** @type {import("@mail/core/common/action_list").GetActionComponent} */
    getActionComponent(params) {
        if (params.action.id === "voice-recording") {
            return VoiceRecorderAction;
        }
        return super.getActionComponent(params);
    },
    showVoiceRecorderAbove() {
        return this.ui.isSmall() || this.ancestors.inChatWindow || this.ancestors.inMeetingView;
    },
    get isSendButtonDisabled() {
        return this.voiceRecorder?.recording || super.isSendButtonDisabled;
    },
    onKeydown(ev) {
        if (
            ev.key === "Escape" &&
            this.voiceRecorder?.recording &&
            !document.querySelector(".o-we-SuggestionList .o-navigable")
        ) {
            ev.preventDefault();
            ev.stopPropagation();
            this.voiceRecorder.cancelRecording();
            return;
        }
        return super.onKeydown(ev);
    },
    async editMessage() {
        if (this.voiceRecorder?.recording) {
            return this.saveVoiceRecording();
        }
        return super.editMessage();
    },
    async sendMessage() {
        if (this.voiceRecorder?.recording) {
            return this.saveVoiceRecording();
        }
        return super.sendMessage();
    },
    saveVoiceRecording() {
        if (!this.voiceRecorder.isActionPending) {
            return this.voiceRecorder.onClick();
        }
    },
});
