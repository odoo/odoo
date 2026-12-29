import { _t } from "@web/core/l10n/translation";
import {
    MoOverviewComponentsBlock
} from "@mrp/components/mo_overview_components_block/mrp_mo_overview_components_block";
import {patch} from "@web/core/utils/patch";


patch(MoOverviewComponentsBlock.prototype, {
    get extraCostTitle() {
        if (this.props.summary.is_subcontract) {
            return _t("Subcontracting Cost");
        }
        return super.extraCostTitle;
    },
});
