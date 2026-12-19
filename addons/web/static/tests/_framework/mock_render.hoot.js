// ! WARNING: this module cannot depend on modules not ending with ".hoot" (except libs) !

import { App } from "@odoo/owl";

//-----------------------------------------------------------------------------
// Exports
//-----------------------------------------------------------------------------

/**
 * @param {string} name
 * @param {OdooModuleFactory} factory
 */
export function mockRenderFactory(name, { fn }) {
    return (...args) => {
        const renderModule = fn(...args);
        // Each module set has its own render app: Owl must not keep them all
        App.apps.delete(renderModule.renderToString.app);
        return renderModule;
    };
}
