import { EvaluationError, registries } from "@odoo/o-spreadsheet";
import { onWillDestroy, Plugin, usePlugin } from "@odoo/owl";

import {
    isMarkdownIrMenuIdUrl,
    isIrMenuXmlUrl,
    isMarkdownViewUrl,
    parseIrMenuXmlUrl,
    parseViewLink,
    parseIrMenuIdLink,
} from "./odoo_menu_link_cell";
import { _t } from "@web/core/l10n/translation";
import { services } from "@web/core/services";
import { MenuPlugin } from "@web/webclient/menus/menu_plugin";
import { navigateTo } from "../actions/helpers";

const { urlRegistry, errorTypes } = registries;

const LINK_ERROR = "#LINK";
errorTypes.add(LINK_ERROR);

class BadOdooLinkError extends EvaluationError {
    constructor(menuId) {
        super(
            _t("Menu %s not found. You may not have the required access rights.", menuId),
            LINK_ERROR
        );
    }
}

/**
 * Registers the links to Odoo menus and views in the o_spreadsheet url registry.
 */
export class SpreadsheetLinkMenuCellPlugin extends Plugin {
    #menu = usePlugin(MenuPlugin);

    setup() {
        const menuPlugin = this.#menu;
        const getIrMenuByXmlId = this.#getIrMenuByXmlId.bind(this);

        urlRegistry
            .replace("OdooMenuIdLink", {
                sequence: 65,
                match: isMarkdownIrMenuIdUrl,
                createLink(url, label) {
                    const menuId = parseIrMenuIdLink(url);
                    const menu = menuPlugin.getMenu(menuId);
                    if (!menu) {
                        throw new BadOdooLinkError(menuId);
                    }
                    return {
                        url,
                        label,
                        isExternal: false,
                        isUrlEditable: false,
                    };
                },
                urlRepresentation(url) {
                    const menuId = parseIrMenuIdLink(url);
                    return menuPlugin.getMenu(menuId).name;
                },
                open(url, env, newWindow) {
                    const menuId = parseIrMenuIdLink(url);
                    const menu = menuPlugin.getMenu(menuId);
                    env.services.action.doAction(menu.actionID, { newWindow });
                },
            })
            .replace("OdooMenuXmlLink", {
                sequence: 66,
                match: isIrMenuXmlUrl,
                createLink(url, label) {
                    const xmlId = parseIrMenuXmlUrl(url);
                    getIrMenuByXmlId(xmlId); // Validate the XML ID exists
                    return {
                        url,
                        label,
                        isExternal: false,
                        isUrlEditable: false,
                    };
                },
                urlRepresentation(url) {
                    const xmlId = parseIrMenuXmlUrl(url);
                    const menuId = getIrMenuByXmlId(xmlId).id;
                    return menuPlugin.getMenu(menuId).name;
                },
                open(url, env, newWindow) {
                    const xmlId = parseIrMenuXmlUrl(url);
                    const menuId = getIrMenuByXmlId(xmlId).id;
                    const menu = menuPlugin.getMenu(menuId);
                    env.services.action.doAction(menu.actionID, { newWindow });
                },
            })
            .replace("OdooViewLink", {
                sequence: 67,
                match: isMarkdownViewUrl,
                createLink(url, label) {
                    return {
                        url,
                        label,
                        isExternal: false,
                        isUrlEditable: false,
                    };
                },
                urlRepresentation(url) {
                    const actionDescription = parseViewLink(url);
                    return actionDescription.name;
                },
                async open(url, env, newWindow) {
                    const { viewType, action, name } = parseViewLink(url);
                    await navigateTo(
                        env,
                        action.xmlId,
                        {
                            type: "ir.actions.act_window",
                            name: name,
                            res_model: action.modelName,
                            views: action.views,
                            target: "current",
                            domain: action.domain,
                            context: action.context,
                        },
                        { viewType, newWindow }
                    );
                },
            });

        onWillDestroy(() => {
            urlRegistry.remove("OdooMenuIdLink");
            urlRegistry.remove("OdooMenuXmlLink");
            urlRegistry.remove("OdooViewLink");
        });
    }

    #getIrMenuByXmlId(xmlId) {
        const menu = this.#menu.getAll().find((menu) => menu.xmlid === xmlId);
        if (!menu) {
            throw new BadOdooLinkError(xmlId);
        }
        return menu;
    }
}

services.add(SpreadsheetLinkMenuCellPlugin);
