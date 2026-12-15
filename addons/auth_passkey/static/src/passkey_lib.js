import { loadBundle } from "@web/core/assets";

const LIB_MODULE = "@auth_passkey/../lib/simplewebauthn";

/**
 * The WebAuthn library is only needed when the user starts a passkey flow:
 * it is not part of the frontend bundle, load it on demand.
 */
export async function loadPasskeyLib() {
    if (!odoo.loader.modules.has(LIB_MODULE)) {
        await loadBundle("auth_passkey.assets_simplewebauthn");
    }
    return odoo.loader.modules.get(LIB_MODULE);
}
