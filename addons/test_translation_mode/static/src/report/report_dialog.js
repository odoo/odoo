import { Component, onWillStart } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { rpc } from "@web/core/network/rpc";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { downloadReport, getReportUrl } from "@web/webclient/actions/reports/utils";

/**
 * The HTML version of a PDF report, shown in translate mode instead of downloading the PDF.
 * See report_handler.js for why.
 */
export class TranslateModeReportDialog extends Component {
    static template = "test_translation_mode.ReportDialog";
    static components = { Dialog };
    static props = {
        action: Object,
        close: Function,
    };

    setup() {
        this.orm = useService("orm");
        this.fileName = false;
        onWillStart(async () => {
            // The name of the PDF file, translated from the print_report_name of the report
            // (a term of its own).
            const { report_name, context } = this.props.action;
            const ids = context?.active_ids || [];
            if (ids.length === 1) {
                this.fileName = await this.orm.silent.call(
                    "ir.actions.report",
                    "get_translate_mode_file_name",
                    [report_name, ids]
                );
            }
        });
    }

    getContext() {
        return { ...user.context, ...this.props.action.context };
    }

    getTitle() {
        return this.props.action.display_name || this.props.action.name || "";
    }

    getUrl() {
        return getReportUrl(this.props.action, "html", this.getContext());
    }

    async downloadPdf() {
        // This downloads the actual PDF, which is never marked (see ir_actions_report.py).
        await downloadReport(rpc, this.props.action, "pdf", this.getContext());
    }
}
