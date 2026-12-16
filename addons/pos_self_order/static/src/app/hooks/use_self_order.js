import { useService } from "@web/core/utils/hooks";

/**
 * @returns {import("@pos_self_order/app/services/self_order_service").SelfOrder}
 */
export function useSelfOrder() {
    return useService("self_order");
}
