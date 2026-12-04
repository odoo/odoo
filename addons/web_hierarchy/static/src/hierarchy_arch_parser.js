import { visitXML } from "@web/core/utils/xml";
import { stringToOrderBy } from "@web/search/utils/order_by";
import { CardArchParser } from "@web/views/card/card_arch_parser";


export class HierarchyArchParser {
    parse(xmlDoc, models, modelName) {
        const cardArchInfo = new CardArchParser().parse(xmlDoc, models, modelName);

        const archInfo = {
            ...cardArchInfo,
            cardArchInfo,
            defaultOrder: stringToOrderBy(xmlDoc.getAttribute("default_order") || null),
            label: xmlDoc.getAttribute("label") || "",
        };

        visitXML(xmlDoc, (node) => {
            if (node.tagName === "hierarchy") {
                if (node.hasAttribute("parent_field")) {
                    archInfo.parentFieldName = node.getAttribute("parent_field");
                }
            }
        });

        if (!archInfo.parentFieldName) {
            throw new Error('A valid parent field (type: many2one) is required.');
        }

        return archInfo;
    }
}
