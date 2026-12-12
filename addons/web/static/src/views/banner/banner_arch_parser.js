import { exprToBoolean } from "@web/core/utils/strings";
import { visitXML } from "@web/core/utils/xml";
import { Widget } from "@web/views/widgets/widget";

/**
 * Parses the <banner> node inlined by the server in a view arch when its
 * root node has a `banner_id` attribute (it references a view of type
 * "banner").
 */
function parseBannerArchInfo(xmlDoc) {
    const widgetNodes = {};
    let nextWidgetId = 0;
    visitXML(xmlDoc, (node) => {
        if (node.tagName === "widget") {
            const widgetId = `widget_${nextWidgetId++}`;
            widgetNodes[widgetId] = Widget.parseWidgetNode(node);
            node.setAttribute("widget_id", widgetId);
        }
    });
    return {
        xmlDoc,
        widgetNodes,
        dataMethod: xmlDoc.getAttribute("data_method"),
        refresh: exprToBoolean(xmlDoc.getAttribute("refresh"), true),
        params: xmlDoc.getAttribute("params"),
        title: xmlDoc.getAttribute("string"),
    };
}

/**
 * Removes the <banner> node (if any) from the given view arch, and returns
 * its parsed version. It must be removed before parsing the arch, as the view
 * arch parsers aren't aware of it.
 *
 * @param {Element} archXmlDoc
 * @returns {Object | null}
 */
export function extractBannerArchInfo(archXmlDoc) {
    const bannerNode = [...archXmlDoc.children].find((node) => node.tagName === "banner");
    if (!bannerNode) {
        return null;
    }
    bannerNode.remove();
    return parseBannerArchInfo(bannerNode);
}
