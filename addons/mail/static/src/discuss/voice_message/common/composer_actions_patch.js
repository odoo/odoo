import { registerComposerAction } from "@mail/core/common/composer_actions";
import { _t } from "@web/core/l10n/translation";

const canRecordVoice = ({ composer, voiceRecorder }) =>
    composer.targetThread?.channel && voiceRecorder() && !voiceRecorder().recording;

registerComposerAction("voice-start", {
    condition: (params) =>
        canRecordVoice(params) && !params.composer.voiceAttachment && !params.canDictate(),
    icon: "mic",
    name: _t("Voice Message"),
    onSelected: ({ voiceRecorder }) => voiceRecorder().onClick(),
    sequence: 10,
});
registerComposerAction("voice-dictation", {
    condition: (params) => canRecordVoice(params) && params.canDictate(),
    disabledCondition: ({ areAllActionsDisabled }) => areAllActionsDisabled(),
    icon: "mic",
    name: _t("Dictate"),
    onSelected: ({ startDictation }) => startDictation(),
    sequenceQuick: 25,
});
