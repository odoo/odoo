import "@cloud_storage/core/common/attachment_model_patch";
import { Attachment } from "@mail/core/common/attachment_model";
import { patch } from "@web/core/utils/patch";
import { url } from "@web/core/utils/urls";

patch(Attachment.prototype, {
    _getCloudTextUrl({ head = false } = {}) {
        // From another website, such as an external livechat, the redirection
        // of /web/content to the cloud storage cannot be read: get the text
        // through a CORS-allowed route.
        return url(`/cloud_storage/cors/attachment/text/${encodeURIComponent(this.id)}`, {
            ...this.urlQueryParams,
            ...(head ? { head: 1 } : {}),
        });
    },
});
