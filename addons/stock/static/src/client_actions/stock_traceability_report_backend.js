import { _t } from "@web/core/l10n/translation";
import { Component, onWillStart, proxy } from "@odoo/owl";
import { download } from "@web/core/network/download";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { useSetupAction } from "@web/search/action_hook";
import { Layout } from "@web/search/layout";
import { standardActionServiceProps } from "@web/webclient/actions/action_service";

function processLine(line) {
    return { ...line, lines: [], isFolded: true };
}

function hasFoldedLine(lines) {
    return lines.some(
        (line) => (line.unfoldable && line.isFolded) || hasFoldedLine(line.lines)
    );
}

function extractPrintData(lines) {
    const data = [];
    for (const line of lines) {
        const { id, model_id, model, unfoldable, level } = line;
        data.push({
            id: id,
            model_id: model_id,
            model_name: model,
            unfoldable,
            level: level || 1,
        });
        if (!line.isFolded) {
            data.push(...extractPrintData(line.lines));
        }
    }
    return data;
}

export class TraceabilityReport extends Component {
    static template = "stock.TraceabilityReport";
    static components = { Layout };
    static props = { ...standardActionServiceProps };

    setup() {
        this.actionService = useService("action");
        this.orm = useService("orm");

        onWillStart(this.onWillStart);
        useSetupAction({
            getLocalState: () => ({
                lines: [...this.state.lines],
            }),
        });

        this.state = proxy({
            lines: this.props.state?.lines || [],
        });
        this.hasUnfoldableLines = this.state.lines.some((line) => line.unfoldable);

        const { active_id, active_model, auto_unfold, context, lot_name, ttype, url, lang } =
            this.props.action.context;
        this.controllerUrl =
            url || "/stock/output_format/stock?active_id=:active_id&active_model=:active_model";

        this.context = context || {};
        Object.assign(this.context, {
            active_id: active_id || this.props.action.params.active_id,
            auto_unfold: auto_unfold || false,
            model:
                active_model ||
                this.props.action.context.params?.active_model ||
                this.props.action.params?.active_model ||
                false,
            lot_name: lot_name || this.props.action.params?.lot_name || false,
            ttype: ttype || false,
            lang: lang || false,
        });

        if (this.context.model) {
            this.props.updateActionState({
                active_model: this.context.model,
                lot_name: this.context.lot_name,
            });
        }

        this.display = {
            controlPanel: {},
            searchPanel: false,
        };
    }

    async onWillStart() {
        if (!this.state.lines.length) {
            const mainLines = await this.orm.call("stock.traceability.report", "get_main_lines", [
                this.context,
            ]);
            this.state.lines = mainLines.map(processLine);
            this.hasUnfoldableLines = this.state.lines.some((line) => line.unfoldable);
        }
    }

    get hasFoldedLines() {
        return hasFoldedLine(this.state.lines);
    }

    onClickBoundLink(line) {
        this.actionService.doAction({
            type: "ir.actions.act_window",
            res_model: line.res_model,
            res_id: line.res_id,
            views: [[false, "form"]],
            target: "current",
        });
    }

    onClickPartner(line) {
        this.actionService.doAction({
            type: "ir.actions.act_window",
            res_model: "res.partner",
            res_id: line.partner_id,
            views: [[false, "form"]],
            target: "current",
        });
    }

    onClickOpenLot(line) {
        this.actionService.doAction({
            type: 'ir.actions.act_window',
            res_model: 'stock.lot',
            res_id: line.lot_id,
            views: [[false, 'form']],
            target: 'current',
        });
    }

    onClickUpDownStream(line) {
        this.actionService.doAction({
            type: "ir.actions.client",
            tag: "stock_report_generic",
            name: _t("Traceability Report"),
            context: {
                active_id: line.model_id,
                active_model: line.model,
                auto_unfold: true,
                lot_name: line.lot_name !== undefined && line.lot_name,
                url: "/stock/output_format/stock?active_id=:active_id&active_model=:active_model",
            },
        });
    }

    onClickPrint() {
        const data = JSON.stringify(extractPrintData(this.state.lines));
        const context = JSON.stringify(user.context);
        const url = this.controllerUrl
            .replace(":active_id", this.context.active_id)
            .replace(":active_model", this.context.model)
            .replace("output_format", "pdf");

        download({
            data: { data, context },
            url,
        });
    }

    async onClickUnfold() {
        const unfoldLines = async (lines) => {
            for (const line of lines) {
                if (line.unfoldable) {
                    if (line.isFolded) {
                        await this.toggleLine(line);
                    }
                    await unfoldLines(line.lines);
                }
            }
        };
        await unfoldLines(this.state.lines);
    }

    onClickFold() {
        const foldLines = (lines) => {
            for (const line of lines) {
                if (!line.isFolded) {
                    this.toggleLine(line);
                }
                foldLines(line.lines);
            }
        };
        foldLines(this.state.lines);
    }

    async toggleLine(line) {
        if (line.isFolded && !line.lines.length) {
            line.lines = (
                await this.orm.call("stock.traceability.report", "get_lines", [line.id], {
                    model_id: line.model_id,
                    model_name: line.model,
                    level: line.level + 30 || 1,
                })
            ).map(processLine);
        }
        line.isFolded = !line.isFolded;
    }
}

registry.category("actions").add("stock_report_generic", TraceabilityReport);
