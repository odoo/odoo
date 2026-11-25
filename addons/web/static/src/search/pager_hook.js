import { Pager } from "@web/core/pager/pager";
import { useEnv, useSubEnv } from "@web/owl2/utils";

/**
 * @typedef PagerUpdateParams
 * @property {number} offset
 * @property {number} limit
 */

/**
 * @typedef PagerProps
 * @property {number} offset
 * @property {number} limit
 * @property {number} total
 * @property {(params: PagerUpdateParams) => any} onUpdate
 * @property {boolean} [isEditable]
 * @property {boolean} [withAccessKey]
 */

/**
 * @param {() => PagerProps} getProps
 */
export function usePager(getProps, component = Pager) {
    const env = useEnv();

    useSubEnv({
        config: {
            ...env.config,
            getPagerProps: () => ({ component, props: getProps() || { total: 0 } }),
        },
    });
}
