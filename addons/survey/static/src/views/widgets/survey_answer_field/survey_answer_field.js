import { registry } from "@web/core/registry";
import { CharField, charField } from "@web/views/fields/char/char_field";

/**
 * Show the answer of a user input line, with a download link when it is an uploaded file.
 */
export class SurveyAnswerField extends CharField {
    static template = "survey.SurveyAnswerField";

    getDownloadUrl() {
        const attachment = this.props.record.data.value_attachment_id;
        return attachment ? `/web/content/${attachment.id}?download=true` : false;
    }
}

registry.category("fields").add("survey_answer", {
    ...charField,
    component: SurveyAnswerField,
});
