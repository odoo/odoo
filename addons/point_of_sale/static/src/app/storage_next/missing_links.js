/**
 * Help for the developers, in debug mode: a link to a record that the local database keeps, but
 * that is not in memory, gives nothing, without any error. The code then fails further on, or
 * shows something wrong. This tells which link it was.
 *
 * It only sees the links between records (line.product_id): code that goes through all the
 * products in memory finds fewer of them, and nothing tells it.
 */
import { NOT_FOLLOWED, PARTIAL_MODELS } from "@point_of_sale/app/storage_next/flows/records";

/**
 * Makes the listener of the missing records (see setMissingRecordListener of model_classes.js).
 * Only the models that are not whole in memory are looked at: elsewhere, a missing record is one
 * the PoS does not know. Each field is told once.
 *
 * @param {Object} params
 * @param {Object} params.models the models of the PoS (PosDataPlugin.models)
 * @param {(requests: Object[]) => Promise<Object[][]>} params.find see ServerCache.find
 * @returns {(record: Object, field: string, relation: string, id: number|string) => void}
 */
export function warnMissingLinks({ models, find }) {
    const partial = new Set(PARTIAL_MODELS);
    const seen = new Set();
    return (record, field, relation, id) => {
        const model = record.model.name;
        const link = `${model}.${field}`;
        if (
            !partial.has(relation) ||
            typeof id !== "number" ||
            NOT_FOLLOWED[model]?.includes(field) ||
            seen.has(link)
        ) {
            return;
        }
        seen.add(link);
        // Where the link was read: lost once the check below is waited for
        const { stack } = new Error(`${link} was read`);
        check(link, relation, id).then((isMissing) => {
            if (isMissing) {
                console.warn(
                    `[PoS storage: new] ${link} points to the ${relation} ${id}, which is in ` +
                        "the local database but not in memory: the link gives nothing. Load the " +
                        `product first (PosDataPlugin.loadLocalProducts).\n${stack}`
                );
            } else {
                // Not a mistake this time: the next one may be
                seen.delete(link);
            }
        });
    };

    /** Whether the record is still missing once what is being loaded is, and kept locally */
    async function check(link, relation, id) {
        await new Promise((resolve) => setTimeout(resolve));
        if (models[relation].get(id)) {
            return false;
        }
        try {
            const [found] = await find([{ model: relation, field: "id", values: [id] }]);
            return found.length > 0 && !models[relation].get(id);
        } catch {
            return false;
        }
    }
}
