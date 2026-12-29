import { CardArchParser } from "@web/views/card/card_arch_parser";


export class HierarchyArchParser {
    parse(xmlDoc, models, modelName) {
        const cardArchInfo = new CardArchParser().parse(xmlDoc, models, modelName);

        const archInfo = {
            cardArchInfo,
            childLabel: xmlDoc.getAttribute("label") || "",
            parentFieldName: xmlDoc.getAttribute("parent_field"),
        };

        return archInfo;
    }
}
