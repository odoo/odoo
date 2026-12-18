import { canLoadLivechat } from "@im_livechat/embed/common/misc";
import { loadEditorBundle } from "@html_editor/public/load_editor_bundle";
import { Plugin } from "@odoo/owl";
import { services } from "@web/core/services";

// Resolved by `im_livechat.boot` once the lazy loaded livechat services are started.
export const livechatStarted = Promise.withResolvers();

export async function loadLivechatAssets() {
    await loadEditorBundle("im_livechat.assets_embed_frontend");
    await livechatStarted.promise;
}

export class LivechatLoaderPlugin extends Plugin {
    setup() {
        if (canLoadLivechat()) {
            loadLivechatAssets();
        }
    }
}
services.add(LivechatLoaderPlugin);
