import { DISPLAY_TYPES } from "@account/components/section_and_note_fields_backend/section_and_note_fields_backend";
import { SectionLineRecord } from "@sale/js/section_line_record/section_line_record";
import { patch } from "@web/core/utils/patch";

patch(SectionLineRecord.prototype, {
    setup(_config, data, options = {}) {
        super.setup(_config, data, options);
        this._adjustOptionalSection = options.adjustOptionalSection;
    },

    /**
     * @override
     * Adjust the lines of a (sub)section when its optional state changes, see
     * `SaleOrderFormStaticList.adjustOptionalSection`.
     */
    async _getOnchangeValues(changes) {
        if (
            "is_optional" in changes &&
            changes.is_optional !== this.data.is_optional &&
            [DISPLAY_TYPES.SECTION, DISPLAY_TYPES.SUBSECTION].includes(this.data.display_type)
        ) {
            await this._adjustOptionalSection(this, changes.is_optional);
        }
        return super._getOnchangeValues(changes);
    },
});
