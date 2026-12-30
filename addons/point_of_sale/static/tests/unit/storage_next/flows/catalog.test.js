import { describe, expect, test } from "@odoo/hoot";
import { advanceTime, tick } from "@odoo/hoot-mock";
import { deepImmutable } from "@point_of_sale/app/models/related_models/utils";
import {
    LATE_DELAY,
    PRODUCT_PAGE,
    ProductPages,
} from "@point_of_sale/app/storage_next/flows/catalog";

describe.current.tags("headless");

/** Pages answered by a fake worker, which steps the queries it gets and what is loaded */
function createPages(more = true) {
    return new ProductPages({
        storage: Promise.resolve({
            async request(operation, { groups, limit }) {
                expect.step(`${operation} ${JSON.stringify(groups)} ${limit}`);
                return { groups: [{ ids: [limit], hidden: [], more }], categories: [] };
            },
        }),
        load: async ({ groups }) => {
            expect.step(`read ${groups[0].ids}`);
            return () => expect.step(`load ${groups[0].ids}`);
        },
    });
}

test("a category is asked once, its products loaded before they are shown", async () => {
    const pages = createPages();
    expect(pages.get(3, { groups: [[3]] })).toBe(null);
    await tick();
    expect.verifySteps([
        `list_products [[3]] ${PRODUCT_PAGE}`,
        `read ${PRODUCT_PAGE}`,
        `load ${PRODUCT_PAGE}`,
    ]);
    const answer = pages.get(3, { groups: [[3]] });
    expect(answer.current).toBe(true);
    expect(answer.groups[0].ids).toEqual([PRODUCT_PAGE]);
    await tick();
    expect.verifySteps([]);

    // Another category: the products shown before, meanwhile
    expect(pages.get(7, { groups: [[7]] }).current).toBe(false);
    await tick();
    expect(pages.get(7, { groups: [[7]] }).current).toBe(true);
    expect.verifySteps([
        `list_products [[7]] ${PRODUCT_PAGE}`,
        `read ${PRODUCT_PAGE}`,
        `load ${PRODUCT_PAGE}`,
    ]);
});

test("a category the worker is late to list is told, and the screen renders again", async () => {
    const replies = [];
    const pages = new ProductPages({
        storage: Promise.resolve({
            request: () => new Promise((resolve) => replies.push(resolve)),
        }),
        load: async () => {},
    });
    const reply = async () => {
        replies.pop()({ groups: [{ ids: [1], hidden: [], more: false }], categories: [] });
        await tick();
    };
    pages.get(3, { groups: [[3]] });
    await tick();
    await reply();
    expect(pages.get(3, { groups: [[3]] })).toMatchObject({ current: true, isLate: false });

    const isLate = () => pages.get(7, { groups: [[7]] }).isLate;
    expect(isLate()).toBe(false);
    await advanceTime(LATE_DELAY - 1);
    expect(isLate()).toBe(false);
    const { version } = pages._answers.state;
    await advanceTime(1);
    expect(pages._answers.state.version).toBe(version + 1);
    expect(isLate()).toBe(true);
    await reply();
    expect(pages.get(7, { groups: [[7]] })).toMatchObject({ current: true, isLate: false });

    // Answered in time: the screen does not render again for nothing
    pages.get(3, { groups: [[3]] });
    await tick();
    await reply();
    pages.get(3, { groups: [[3]] });
    const { version: last } = pages._answers.state;
    await advanceTime(LATE_DELAY);
    expect(pages._answers.state.version).toBe(last);
});

test("the next page is asked once the page before is shown", async () => {
    const pages = createPages();
    pages.next(3); // nothing shown yet
    pages.get(3, { groups: [[3]] });
    await tick();
    pages.next(7); // not the category shown
    pages.next(3);
    pages.next(3); // the second page is not shown yet
    // The first page stays meanwhile
    expect(pages.get(3, { groups: [[3]] }).groups[0].ids).toEqual([PRODUCT_PAGE]);
    await tick();
    expect(pages.get(3, { groups: [[3]] }).groups[0].ids).toEqual([2 * PRODUCT_PAGE]);
    expect.verifySteps([
        `list_products [[3]] ${PRODUCT_PAGE}`,
        `read ${PRODUCT_PAGE}`,
        `load ${PRODUCT_PAGE}`,
        `list_products [[3]] ${2 * PRODUCT_PAGE}`,
        `read ${2 * PRODUCT_PAGE}`,
        `load ${2 * PRODUCT_PAGE}`,
    ]);

    // Another category, then this one again: from the first page
    pages.get(7, { groups: [[7]] });
    await tick();
    pages.next(7);
    pages.get(3, { groups: [[3]] });
    await tick();
    expect(pages.get(3, { groups: [[3]] }).groups[0].ids).toEqual([PRODUCT_PAGE]);
    expect.verifySteps([
        `list_products [[7]] ${PRODUCT_PAGE}`,
        `read ${PRODUCT_PAGE}`,
        `load ${PRODUCT_PAGE}`,
        `list_products [[3]] ${PRODUCT_PAGE}`,
        `read ${PRODUCT_PAGE}`,
        `load ${PRODUCT_PAGE}`,
    ]);
});

test("no page after the last one", async () => {
    const pages = createPages(false);
    pages.get(3, { groups: [[3]] });
    await tick();
    pages.next(3);
    pages.get(3, { groups: [[3]] });
    await tick();
    expect.verifySteps([
        `list_products [[3]] ${PRODUCT_PAGE}`,
        `read ${PRODUCT_PAGE}`,
        `load ${PRODUCT_PAGE}`,
    ]);
});

test("the products are asked again once they changed", async () => {
    const pages = createPages();
    pages.get(3, { groups: [[3]] });
    await tick();
    pages.markStale();
    expect(pages.get(3, { groups: [[3]] }).current).toBe(true);
    await tick();
    expect.verifySteps([
        `list_products [[3]] ${PRODUCT_PAGE}`,
        `read ${PRODUCT_PAGE}`,
        `load ${PRODUCT_PAGE}`,
        `list_products [[3]] ${PRODUCT_PAGE}`,
        `read ${PRODUCT_PAGE}`,
        `load ${PRODUCT_PAGE}`,
    ]);
});

test("the values of the records can be sent to the worker", async () => {
    const pages = new ProductPages({
        storage: Promise.resolve({
            async request(operation, query) {
                // As postMessage: it refuses a proxy
                expect.step(structuredClone(query).special);
                return { groups: [], categories: [] };
            },
        }),
        load: async () => {},
    });
    pages.get(0, { groups: [null], special: deepImmutable([4, 5]) });
    await tick();
    expect.verifySteps([[4, 5]]);
    expect(pages.get(0, { groups: [null], special: deepImmutable([4, 5]) }).current).toBe(true);
});
