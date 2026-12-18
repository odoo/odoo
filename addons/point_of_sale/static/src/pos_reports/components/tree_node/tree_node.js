import { Component, useProps, types as t } from "@odoo/owl";
import { usePosReport, SLOT_LINE_NAME } from "../../pos_report_plugin";

export class PosReportTreeNode extends Component {
    static template = "point_of_sale.PosReportTreeNode";
    static components = { PosReportTreeNode };

    props = useProps({
        line: t.object(),
        columns: t.array(t.object()),
        depth: t.number().optional(0),
    });

    setup() {
        this.report = usePosReport();
        this.nameExtensions = this.report.getExtensions(SLOT_LINE_NAME);
    }

    get currentLine() {
        return this.props.line;
    }

    get lineClasses() {
        const classes = [];
        if (this.props.depth === 0) {
            classes.push("fw-bold");
        }
        if (this.currentLine.foldability === "expanded") {
            classes.push("o_report_unfolded");
        }
        classes.push(`line_level_${this.props.depth}`);
        return classes.join(" ");
    }

    get isFoldable() {
        return this.currentLine.foldability !== "static";
    }

    async toggleFold() {
        if (!this.isFoldable) {
            return;
        }
        await this.report.toggleUnfold(this.currentLine);
    }

    getFormattedValue(column) {
        return this.report.formatValue(this.currentLine.values[column.id], column.type, {
            digits: column.digits,
            uom: this.currentLine.values.uom,
        });
    }
}
