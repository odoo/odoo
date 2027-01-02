import { Component, useProps, types as t } from "@odoo/owl";

export class PosReportHeader extends Component {
    static template = "point_of_sale.PosReportHeader";
    props = useProps({
        columns: t.array().optional([]),
    });
}
