import { registerComposerAction } from "@mail/core/common/composer_actions";
import { isMobileOS } from "@web/core/browser/feature_detection";
import { _t } from "@web/core/l10n/translation";

registerComposerAction("voice-start", {
    condition: ({ canDictate, composer, voiceRecorder }) =>
        composer.targetThread?.channel &&
        voiceRecorder() &&
        !voiceRecorder().recording &&
        !composer.voiceAttachment &&
        // Phones keep it too: their speech recognition may conflict with the recording.
        (isMobileOS() || !canDictate()),
    icon: "mic",
    name: _t("Voice Message"),
    onSelected: ({ voiceRecorder }) => voiceRecorder().onClick(),
    sequence: 10,
});
registerComposerAction("voice-dictation", {
    condition: ({ canDictate, composer, isVoiceBusy }) =>
        composer.targetThread?.channel && canDictate() && !isVoiceBusy(),
    disabledCondition: ({ areAllActionsDisabled, voiceRecorder }) =>
        areAllActionsDisabled() || voiceRecorder().isActionPending,
    icon: "mic",
    name: _t("Dictate"),
    onSelected: ({ startDictation }) => startDictation(),
    sequenceQuick: 25,
});
