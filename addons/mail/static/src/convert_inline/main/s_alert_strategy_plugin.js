import { registry } from "@web/core/registry";
import { Plugin } from "@mail/convert_inline/plugin";

const ALERT_SELECTOR = ".s_alert";

export class AlertStrategyPlugin extends Plugin {
    static id = "alertStrategy";
    resources = {
        table_strategy_row_measures_processors: this.mergeSpacingCell.bind(this),
    };

    /**
     * The alert content column does not fill the row (`col-9`): give the
     * remaining space to it instead of rendering an empty spacing cell.
     */
    mergeSpacingCell(rowMeasures, { referenceNode }) {
        if (!referenceNode.matches(ALERT_SELECTOR)) {
            return rowMeasures;
        }
        for (const { children } of rowMeasures) {
            if (children.at(-1)?.type === "emptyCell") {
                const spacing = children.pop();
                children.at(-1).width += spacing.width;
            }
        }
        return rowMeasures;
    }
}

registry
    .category("mail-html-conversion-core-plugins")
    .add(AlertStrategyPlugin.id, AlertStrategyPlugin);
