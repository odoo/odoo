import { defineMailModels, start } from "@mail/../tests/mail_test_helpers";
import { Action, UseActions } from "@mail/core/common/action";
import { ActionList } from "@mail/core/common/action_list";

import { describe, expect, test } from "@odoo/hoot";
import { Component, signal, xml } from "@odoo/owl";
import { mountWithCleanup } from "@web/../tests/web_test_helpers";
import { useService } from "@web/core/utils/hooks";

describe.current.tags("desktop");
defineMailModels();

/**
 * Actions opening a panel in the panel of the component, which log when their panel opens and closes.
 *
 * @param {string[]} ids
 * @param {Object} [options]
 * @param {Object<string, boolean|() => boolean>} [options.conditions] condition of the action, by id
 * @param {Object<string, string>} [options.parents] id of the action listing the panel, by id
 * @returns {[UseActions, ...Action[]]}
 */
function makePanelActions(ids, { conditions = {}, parents = {} } = {}) {
    const store = {};
    const actions = new UseActions(store, []);
    actions.transformedActions = ids.map(
        (id) =>
            new Action({
                actions,
                id,
                store,
                definition: {
                    condition: conditions[id] ?? true,
                    panel: {
                        component: Component,
                        parentActionId: parents[id],
                        onClose: ({ nextActiveAction }) =>
                            expect.step(
                                nextActiveAction
                                    ? `close ${id} for ${nextActiveAction.id}`
                                    : `close ${id}`
                            ),
                        onOpen: () => expect.step(`open ${id}`),
                    },
                },
            })
    );
    return [actions, ...actions.transformedActions];
}

describe("panel stack", () => {
    test("one panel at a time: selecting its action opens then closes it", async () => {
        const [actions, a] = makePanelActions(["a"]);
        a.onSelected();
        expect(actions.currentPanelAction?.id).toBe("a");
        expect(a.isActive).toBe(true);
        a.onSelected();
        expect(actions.currentPanelAction).toBe(null);
        expect(a.isActive).toBe(false);
        expect.verifySteps(["open a", "close a"]);
    });

    test("opening a panel without keeping the shown one closes it", async () => {
        const [actions, a, b] = makePanelActions(["a", "b"]);
        a.openPanel();
        b.openPanel();
        expect(actions.currentPanelAction?.id).toBe("b");
        expect(actions.previousPanelActions).toEqual([]);
        expect.verifySteps(["open a", "close a for b", "open b"]);
    });

    test("closing the panel on top goes back to the one kept under it", async () => {
        const [actions, a, b] = makePanelActions(["a", "b"]);
        a.openPanel();
        b.openPanel({ keepPrevious: true });
        expect(a.isActive).toBe(false);
        expect(b.isActive).toBe(true);
        b.closePanel();
        expect(actions.currentPanelAction?.id).toBe("a");
        expect(a.isActive).toBe(true);
        expect.verifySteps(["open a", "open b", "close b"]);
    });

    test("closing a panel kept under others closes the ones above it first", async () => {
        const [actions, a, b, c] = makePanelActions(["a", "b", "c"]);
        a.openPanel();
        b.openPanel({ keepPrevious: true });
        c.openPanel({ keepPrevious: true });
        expect.verifySteps(["open a", "open b", "open c"]);
        b.closePanel();
        expect(actions.currentPanelAction?.id).toBe("a");
        expect(actions.previousPanelActions).toEqual([]);
        expect.verifySteps(["close c", "close b"]);
    });

    test("closing all panels closes each of them, from the top", async () => {
        const [actions, a, b, c] = makePanelActions(["a", "b", "c"]);
        a.openPanel();
        b.openPanel({ keepPrevious: true });
        c.openPanel({ keepPrevious: true });
        expect.verifySteps(["open a", "open b", "open c"]);
        c.closePanel({ closeAll: true });
        expect(actions.currentPanelAction).toBe(null);
        expect(actions.previousPanelActions).toEqual([]);
        expect.verifySteps(["close c", "close b", "close a"]);
    });

    test("closing a panel that is not open leaves the shown one", async () => {
        const [actions, a, b] = makePanelActions(["a", "b"]);
        a.openPanel();
        b.closePanel();
        b.closePanel({ closeAll: true });
        expect(actions.currentPanelAction?.id).toBe("a");
        expect.verifySteps(["open a"]);
    });

    test("opening a panel kept under others goes back to it", async () => {
        const [actions, a, b, c] = makePanelActions(["a", "b", "c"]);
        a.openPanel();
        b.openPanel({ keepPrevious: true });
        c.openPanel({ keepPrevious: true });
        expect.verifySteps(["open a", "open b", "open c"]);
        a.openPanel();
        expect(actions.currentPanelAction?.id).toBe("a");
        expect(actions.previousPanelActions).toEqual([]);
        expect.verifySteps(["close c for a", "close b for a"]);
    });

    test("opening a panel without keeping the shown ones closes all of them", async () => {
        const [actions, a, b, c] = makePanelActions(["a", "b", "c"]);
        a.openPanel();
        b.openPanel({ keepPrevious: true });
        expect.verifySteps(["open a", "open b"]);
        c.openPanel();
        expect(actions.currentPanelAction?.id).toBe("c");
        expect(actions.previousPanelActions).toEqual([]);
        expect.verifySteps(["close b for c", "close a for c", "open c"]);
    });

    test("a panel that is not available anymore gives way to the one kept under it", async () => {
        const isAvailable = signal(true);
        const [actions, a, b] = makePanelActions(["a", "b"], {
            conditions: { b: () => isAvailable() },
        });
        a.openPanel();
        b.openPanel({ keepPrevious: true });
        expect(actions.currentPanelContent.action.id).toBe("b");
        isAvailable.set(false);
        expect(actions.currentPanelContent.action.id).toBe("a");
        expect(a.isActive).toBe(true);
        expect.verifySteps(["open a", "open b"]);
        a.onSelected();
        expect(actions.currentPanelAction).toBe(null);
        expect(a.isActive).toBe(false);
        expect.verifySteps(["close a"]);
    });
});

describe("panels listing other panels", () => {
    test("a listed panel opens on top of the panel listing it", async () => {
        const [actions, a, b] = makePanelActions(["a", "b"], { parents: { b: "a" } });
        a.openPanel();
        b.openPanel();
        expect(actions.currentPanelAction?.id).toBe("b");
        expect(actions.previousPanelActions.map((action) => action.id)).toEqual(["a"]);
        b.closePanel();
        expect(actions.currentPanelAction?.id).toBe("a");
        expect.verifySteps(["open a", "open b", "close b"]);
    });

    test("a listed panel opened over another panel replaces it", async () => {
        const [actions, , b, c] = makePanelActions(["a", "b", "c"], { parents: { b: "a" } });
        c.openPanel();
        b.openPanel();
        expect(actions.currentPanelAction?.id).toBe("b");
        expect(actions.previousPanelActions).toEqual([]);
        expect.verifySteps(["open c", "close c for b", "open b"]);
    });

    test("an action is shown on its own only when none lists it", async () => {
        const isAvailable = signal(true);
        const [actions, a] = makePanelActions(["a", "b", "c"], {
            conditions: { a: () => isAvailable() },
            parents: { b: "a" },
        });
        const getShownIds = () => actions.partition.other.map((action) => action.id);
        expect(getShownIds()).toEqual(["a", "c"]);
        expect(actions.getListedActions(a).map((action) => action.id)).toEqual(["b"]);
        isAvailable.set(false);
        expect(getShownIds()).toEqual(["b", "c"]);
    });
});

test("actions available offline are tagged in default inline and dropdown actions", async () => {
    await start();
    class Parent extends Component {
        static components = { ActionList };
        static template = xml`
            <div class="o-inline-list"><ActionList actions="this.actions" inline="true"/></div>
            <div class="o-dropdown-list"><ActionList actions="this.actions" dropdown="true"/></div>
        `;

        setup() {
            const store = useService("mail.store");
            this.actions = signal([
                new Action({
                    id: "offline",
                    definition: { availableOffline: true, icon: "close", name: "Offline" },
                    store,
                }),
                new Action({
                    id: "online",
                    definition: { icon: "edit", name: "Online" },
                    store,
                }),
            ]);
        }
    }
    await mountWithCleanup(Parent);
    for (const list of [".o-inline-list", ".o-dropdown-list"]) {
        expect(`${list} button[name='offline']`).toHaveAttribute("data-available-offline");
        expect(`${list} button[name='online']`).not.toHaveAttribute("data-available-offline");
    }
});
