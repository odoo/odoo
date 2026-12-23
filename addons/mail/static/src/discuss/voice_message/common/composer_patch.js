import { Composer } from "@mail/core/common/composer";
import { onPatched, onWillUnmount, useOnChange } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { useVoiceDictation, VoiceDictation } from "./voice_dictation";
import { useVoiceRecorder, VoiceRecorder } from "./voice_recorder";

patch(Composer, {
    components: { ...Composer.components, VoiceDictation, VoiceRecorder },
});

patch(Composer.prototype, {
    setup() {
        super.setup();
        this.voiceRecorder = useVoiceRecorder(
            {
                onRecordReady: (file) => {
                    if (this.isDictating()) {
                        return this.voiceDictation.stop();
                    }
                    if (this.props.composer().targetThread) {
                        return this.attachmentUploader.uploadFile(file, { voice: true });
                    }
                },
            },
            { rootRef: this.rootRef }
        );
        this.dictationRecorder = this.voiceRecorder;
        this.voiceDictation = useVoiceDictation({
            onEnd: (result) => this.onDictationEnd(result),
        });
        useOnChange(
            () => [this.isVoiceBusy()],
            (isBusy) => {
                if (!isBusy) {
                    this.props.composer().autofocus++;
                }
            },
            { initialRun: false }
        );
        onPatched(() => {
            if (this.dictatedText && !this.isVoiceBusy()) {
                const spaceAfter = /^\S/.test(this.dictationDraft.after) ? " " : "";
                this.editor?.shared.mail_composer.insert(this.dictatedText + spaceAfter, {
                    replaceSelection: false,
                    spaceBefore: true,
                });
                this.dictatedText = "";
            }
        });
        onWillUnmount(() => {
            // Runs before the recorder's own handler, which would keep the recording.
            if (this.isDictating()) {
                this.discardDictation();
            }
            this.closeDictationRetry?.();
        });
    },
    canDictate() {
        // Dictation records with its own recorder, so it is off when an override replaces it.
        return this.voiceDictation.isSupported && this.voiceRecorder === this.dictationRecorder;
    },
    isVoiceBusy() {
        return Boolean(this.voiceRecorder?.recording || this.isDictating());
    },
    isDictating() {
        return Boolean(this.voiceDictation?.listening || this.voiceDictation?.finishing);
    },
    canSwitchToVoiceMessage() {
        return (
            this.voiceRecorder.recording &&
            !this.voiceRecorder.isActionPending &&
            !this.props.composer().voiceAttachment
        );
    },
    /** @returns {{ before: string, after: string }} the draft on each side of the cursor */
    getDraftAroundCursor() {
        const editable = this.editor?.editable;
        if (!editable) {
            return { before: "", after: "" };
        }
        const range = editable.ownerDocument.createRange();
        range.selectNodeContents(editable);
        if (this.editor.shared.mail_composer.hasCancelledSelection()) {
            return { before: range.toString(), after: "" };
        }
        const { startContainer, startOffset } = this.editor.shared.selection.getEditableSelection();
        range.setEnd(startContainer, startOffset);
        const before = range.toString();
        range.selectNodeContents(editable);
        range.setStart(startContainer, startOffset);
        return { before, after: range.toString() };
    },
    async startDictation() {
        this.closeDictationRetry?.();
        this.dictationDraft = this.getDraftAroundCursor();
        this.voiceDictation.start();
        await this.voiceRecorder.onClick();
        if (!this.isDictating() || !this.voiceRecorder.recording) {
            this.discardDictation();
        }
    },
    switchToVoiceMessage() {
        this.voiceDictation.cancel();
    },
    discardDictation() {
        this.voiceDictation.cancel();
        this.voiceRecorder.cancelRecording();
    },
    onDictationEnd({ text, failure, hasTimedOut, isSilent }) {
        if (text) {
            this.dictatedText = text;
            this.voiceRecorder.cancelRecording();
            return;
        }
        if (failure && !hasTimedOut && this.canSwitchToVoiceMessage()) {
            this.notification.add(
                _t(
                    "Could not convert to text: %(reason)s Keep speaking to record a voice message.",
                    { reason: failure }
                ),
                { title: _t("Dictation"), type: "warning" }
            );
            return;
        }
        if (failure) {
            this.notification.add(failure, { title: _t("Dictation"), type: "warning" });
        }
        if (isSilent) {
            this.closeDictationRetry = this.notification.add(
                _t(
                    "Dictation stopped because it heard no words. If you were speaking, check your microphone."
                ),
                {
                    buttons: [
                        {
                            name: _t("Try again"),
                            onClick: () => {
                                this.closeDictationRetry();
                                if (!this.areAllActionsDisabled) {
                                    this.startDictation();
                                }
                            },
                        },
                    ],
                    sticky: true,
                    type: "warning",
                }
            );
        }
        this.voiceRecorder.cancelRecording();
    },
    get areAllActionsDisabled() {
        return this.isVoiceBusy() || super.areAllActionsDisabled;
    },
    get composerActionsParams() {
        return {
            ...super.composerActionsParams,
            canDictate: () => this.canDictate(),
            startDictation: () => this.startDictation(),
            voiceRecorder: () => this.voiceRecorder,
        };
    },
    get isEditorDisabled() {
        return this.isVoiceBusy() || super.isEditorDisabled;
    },
    getEditorAttClass() {
        return {
            ...super.getEditorAttClass(),
            "o-mail-Composer-recordingEditor": this.voiceRecorder?.recording && !this.isDictating(),
            "d-none": this.isDictating(),
        };
    },
    get isSendButtonDisabled() {
        return this.isVoiceBusy() || super.isSendButtonDisabled;
    },
    async editMessage() {
        if (this.isDictating()) {
            return this.voiceDictation.stop();
        }
        if (this.voiceRecorder?.recording) {
            return this.voiceRecorder.onClick();
        }
        return super.editMessage();
    },
});
