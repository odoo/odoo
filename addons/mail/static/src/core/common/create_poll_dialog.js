import { CreatePollOptionDialog } from "@mail/core/common/create_poll_option_dialog";

import { Component, computed, proxy, signal, types, useOnChange, useProps } from "@odoo/owl";

import { useDateTimePicker } from "@web/core/datetime/datetime_picker_hook";
import { Dialog } from "@web/core/dialog/dialog";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { CheckboxItem } from "@web/core/dropdown/checkbox_item";
import { EmojiPicker } from "@web/core/emoji_picker/emoji_picker";
import { serializeDateTime, toLocaleDateTimeString } from "@web/core/l10n/dates";
import { localization } from "@web/core/l10n/localization";
import { _t } from "@web/core/l10n/translation";
import { rpc } from "@web/core/network/rpc";
import { uniqueId } from "@web/core/utils/functions";
import { useAutofocus, useService } from "@web/core/utils/hooks";
import { useSortable } from "@web/core/utils/sortable_owl";

const { DateTime } = luxon;

const DURATION_OPTIONS = [
    { value: "10", label: _t("10 minutes") },
    { value: "60", label: _t("1 hour") },
    { value: "240", label: _t("4 hours") },
    { value: "480", label: _t("8 hours") },
    { value: "1440", label: _t("24 hours") },
    { value: "4320", label: _t("3 days") },
    { value: "10080", label: _t("1 week") },
    { value: "20160", label: _t("2 weeks") },
    { value: "custom", label: _t("Custom") },
];

export class CreatePollDialog extends Component {
    static template = "mail.CreatePollDialog";
    static components = {
        CheckboxItem,
        CreatePollOptionDialog,
        Dialog,
        Dropdown,
        EmojiPicker,
    };

    durationId = uniqueId("o-mail-CreatePollDialog-duration-");
    durationOptions = DURATION_OPTIONS;
    endDtLabelRef = signal.ref();
    endDtRef = signal.ref();
    optionsRef = signal.ref();
    questionRef = signal.ref();
    durationLabel = computed(
        () => DURATION_OPTIONS.find(({ value }) => value === this.state.duration).label
    );
    endDtLabel = computed(() => toLocaleDateTimeString(this.state.customEndDt));
    isCustomDuration = computed(() => this.state.duration === "custom");
    showEndDtLabel = computed(() => !this.state.editingEndDt && this.state.customEndDt);

    setup() {
        super.setup(...arguments);
        this.store = useService("mail.store");
        this.props = useProps({
            close: types.function([types.instanceOf(MouseEvent)]),
            thread: types.instanceOf(this.store["mail.thread"]),
        });
        useAutofocus({ ref: this.questionRef, mobile: true });
        this.state = proxy({
            allowMultipleOptions: false,
            // Undefined until "Custom" is first selected, null once cleared.
            customEndDt: undefined,
            duration: "10",
            editingEndDt: false,
            endDtError: false,
            options: [this.makeOption(), this.makeOption()],
            question: "",
            submitted: false,
        });
        useSortable({
            ref: this.optionsRef,
            elements: ".o-mail-CreatePollOptionDialog",
            handle: ".o-mail-CreatePollOptionDialog-handle",
            cursor: "grabbing",
            onDrop: ({ element, previous }) =>
                this.moveOption(element.dataset.optionId, previous?.dataset.optionId),
        });
        const getPickerProps = () => ({
            // Past days are disabled, but a past time of today is accepted so
            // that the user gets an error instead of a silently ignored choice.
            minDate: "today",
            rounding: 1,
            type: "datetime",
            value: this.state.customEndDt,
        });
        this.endDtPicker = useDateTimePicker({
            inputRefs: [this.endDtRef],
            format: localization.dateTimeFormat.replace(":ss", ""),
            onChange: (value) => {
                this.state.customEndDt = value || null;
                this.state.endDtError = this.getEndDtError(value);
            },
            onClose: () => {
                this.state.editingEndDt = document.activeElement === this.endDtRef();
            },
            get pickerProps() {
                return getPickerProps();
            },
            showResetButton: true,
        });
        // Open the picker on the end time input when "Custom" renders the label. The
        // Dialog renders it, so its ref is watched (see useAutofocus).
        useOnChange(
            () => [this.endDtLabelRef()],
            (labelEl) => labelEl && this.endDtPicker.open(0)
        );
    }

    makeOption(values = {}) {
        return { id: uniqueId("option_"), label: "", ...values };
    }

    /**
     * @param {string} optionId
     * @param {string} [previousOptionId] id of the option it is dropped after,
     *  undefined when dropped first
     */
    moveOption(optionId, previousOptionId) {
        const options = this.state.options;
        const [option] = options.splice(
            options.findIndex(({ id }) => id === optionId),
            1
        );
        const index = previousOptionId
            ? options.findIndex(({ id }) => id === previousOptionId) + 1
            : 0;
        options.splice(index, 0, option);
    }

    /**
     * @param {luxon.DateTime|false|null} endDt
     * @returns {false | "missing" | "past"}
     */
    getEndDtError(endDt) {
        if (!endDt) {
            return this.state.submitted && "missing";
        }
        return endDt > DateTime.now() ? false : "past";
    }

    onClickAddOption() {
        this.state.options.push(this.makeOption({ isUserAdded: true }));
    }

    onClickRemoveOption(index) {
        this.state.options.splice(index, 1);
    }

    async onClickSubmit() {
        this.state.submitted = true;
        const isCustom = this.isCustomDuration();
        this.state.endDtError = isCustom && this.getEndDtError(this.state.customEndDt);
        if (this.optionsMissing || this.questionMissing || this.state.endDtError) {
            return;
        }
        await rpc("/mail/poll/create", {
            allow_multiple_options: this.state.allowMultipleOptions,
            options: this.state.options
                .map(({ emoji, label }) => ({ emoji, label: label.trim() }))
                .filter(({ label }) => label),
            duration: isCustom ? undefined : parseInt(this.state.duration),
            end_dt: isCustom ? serializeDateTime(this.state.customEndDt) : undefined,
            question: this.state.question,
            thread_id: this.props.thread.id,
            thread_model: this.props.thread.model,
        });
        this.props.close();
    }

    /** @param {string} value */
    onSelectDuration(value) {
        this.state.duration = value;
        if (value === "custom" && this.state.customEndDt === undefined) {
            // One hour from when "Custom" is picked, not from when the dialog opened.
            const now = DateTime.now();
            this.state.customEndDt = now
                .plus({ hours: 1 })
                .set({ minutes: Math.ceil(now.minute / 5) * 5, seconds: 0, milliseconds: 0 });
        }
        // A custom end time may have passed since it was set.
        this.state.endDtError = value === "custom" && this.getEndDtError(this.state.customEndDt);
    }

    get optionsMissing() {
        return (
            this.state.submitted &&
            this.state.options.filter(({ label }) => Boolean(label.trim())).length < 2
        );
    }

    get questionMissing() {
        return this.state.submitted && !this.state.question?.trim();
    }
}
