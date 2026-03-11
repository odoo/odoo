import { Plugin, t, useConfig } from "@odoo/owl";

/**
 * Route params added to the requests fetching the messages of a thread, e.g.
 * to tell the server that the request comes from a share context.
 *
 * Config:
 * - `messageFetchRouteParams` (optional): the route params, none by default.
 *   When another plugin requests this one without it being provided, it is
 *   started with the config of the requester, which may not include
 *   `messageFetchRouteParams`, hence the default.
 */
export class MessageFetchRouteParamsPlugin extends Plugin {
    messageFetchRouteParams = useConfig("messageFetchRouteParams", t.object().optional()) ?? {};
}
