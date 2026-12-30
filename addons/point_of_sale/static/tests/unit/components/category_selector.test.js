import { test, expect } from "@odoo/hoot";
import { queryAllTexts, queryOne } from "@odoo/hoot-dom";
import { animationFrame } from "@odoo/hoot-mock";
import { contains, mountWithCleanup, onRpc } from "@web/../tests/web_test_helpers";
import { definePosModels } from "@point_of_sale/../tests/unit/data/generate_model_definitions";
import { setupPosEnv } from "@point_of_sale/../tests/unit/utils";
import { CategorySelector } from "@point_of_sale/app/components/category_selector/category_selector";

definePosModels();

const categoryButton = (id) => `.category-button[data-category-id="${id}"]`;

async function mountCategorySelector({ canReorder = true } = {}) {
    // The access right is fetched once, when the PoS starts.
    onRpc("pos.category", "has_access", () => canReorder);
    onRpc("pos.category", "web_resequence", ({ args, kwargs }) => {
        expect.step({ ids: args[0], offset: kwargs.offset });
    });
    const store = await setupPosEnv();
    await mountWithCleanup(CategorySelector, {});
    return store;
}

test("child category is visible when parent is loaded only via a printer", async () => {
    const store = await setupPosEnv();

    const parentCategory = store.models["pos.category"].create({
        id: 1,
        name: "Parent Category",
    });
    const childCategory = store.models["pos.category"].create({
        id: 2,
        name: "Child Category",
        parent_id: parentCategory,
    });
    store.models["pos.printer"].create({
        id: 1,
        name: "Kitchen Printer",
        product_categories_ids: [parentCategory],
    });
    store.models["product.template"].create({
        id: 1,
        name: "Test Product",
        available_in_pos: true,
        pos_categ_ids: [childCategory],
    });

    store.config.limit_categories = true;
    store.config.iface_available_categ_ids = [childCategory];

    const categorySelector = await mountWithCleanup(CategorySelector, {});

    expect(categorySelector.getCategoriesAndSub().map((c) => c.name)).toInclude("Child Category");
});

test("drag and drop reorders categories", async () => {
    const store = await mountCategorySelector();
    const categories = store.models["pos.category"];
    categories.get(3).update({ sequence: 3 });
    await animationFrame();
    expect(queryAllTexts(".category-button")).toEqual(["Category 1", "Category 2", "Food"]);

    await contains(categoryButton(1)).dragAndDrop(categoryButton(2));
    await animationFrame();

    expect(queryAllTexts(".category-button")).toEqual(["Category 2", "Category 1", "Food"]);
    expect([2, 1, 3].map((id) => categories.get(id).sequence)).toEqual([2, 3, 4]);
    expect.verifySteps([{ ids: [1, 3], offset: 3 }]);
});

test("a dragged category stays among its siblings", async () => {
    const store = await mountCategorySelector();
    store.setSelectedCategory(3);
    await animationFrame();
    const rootNames = ["Category 1", "Category 2", "Food"];
    expect(queryAllTexts(".category-button")).toEqual([...rootNames, "Burger", "Pizza"]);

    // On mobile, the list scrolls horizontally and some cards are off-screen.
    queryOne(categoryButton(5)).scrollIntoView();
    await contains(categoryButton(5)).dragAndDrop(categoryButton(3));
    await animationFrame();

    expect(queryAllTexts(".category-button")).toEqual([...rootNames, "Pizza", "Burger"]);
    expect.verifySteps([{ ids: [5, 4], offset: 3 }]);

    queryOne(categoryButton(2)).scrollIntoView({ inline: "start" });
    await contains(categoryButton(2)).dragAndDrop(categoryButton(5));
    await animationFrame();

    expect(queryAllTexts(".category-button")).toEqual([
        "Category 1",
        "Food",
        "Category 2",
        "Pizza",
        "Burger",
    ]);
    expect.verifySteps([{ ids: [2], offset: 5 }]);
});

test("categories cannot be reordered without write access", async () => {
    await mountCategorySelector({ canReorder: false });
    const names = ["Category 1", "Category 2", "Food"];
    expect(queryAllTexts(".category-button")).toEqual(names);

    await contains(categoryButton(1)).dragAndDrop(categoryButton(2));
    await animationFrame();

    expect(queryAllTexts(".category-button")).toEqual(names);
    expect.verifySteps([]);
});
