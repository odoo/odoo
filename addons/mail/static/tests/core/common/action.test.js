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
 * @param {Object<string, Object>} [definitions] by id, `parentActionId` being the one of the panel
 */
function makePanelActions(ids, definitions = {}) {
    const actions = new UseActions({}, []);
    actions.transformedActions = ids.map((id) => {
        const { condition = true, parentActionId } = definitions[id] ?? {};
        const panel = {
            component: Component,
            parentActionId,
            onClose: ({ nextActiveAction: next }) =>
                expect.step(next ? `close ${id} for ${next.id}` : `close ${id}`),
            onOpen: () => expect.step(`open ${id}`),
        };
        return new Action({ actions, id, store: {}, definition: { condition, panel } });
    });
    return [actions, ...actions.transformedActions];
}

const openPanelIds = (actions) => actions.openPanelActions.map(({ id }) => id);

test("opening a panel closes the open ones, unless they are kept to go back to", async () => {
    const [actions, a, b, c] = makePanelActions(["a", "b", "c"]);
    a.openPanel();
    b.openPanel({ keepPrevious: true });
    expect(openPanelIds(actions)).toEqual(["a", "b"]);
    b.closePanel();
    expect(openPanelIds(actions)).toEqual(["a"]);
    b.openPanel({ keepPrevious: true });
    expect.verifySteps(["open a", "open b", "close b", "open b"]);
    c.openPanel();
    expect(openPanelIds(actions)).toEqual(["c"]);
    expect.verifySteps(["close b for c", "close a for c", "open c"]);
});

test("opening a panel kept under others goes back to it", async () => {
    const [actions, a, b, c] = makePanelActions(["a", "b", "c"]);
    a.openPanel();
    b.openPanel({ keepPrevious: true });
    c.openPanel({ keepPrevious: true });
    expect.verifySteps(["open a", "open b", "open c"]);
    a.openPanel();
    expect(openPanelIds(actions)).toEqual(["a"]);
    expect.verifySteps(["close c for a", "close b for a"]);
});

test("closing all panels closes each of them, and nothing from one that is not open", async () => {
    const [actions, a, b, c] = makePanelActions(["a", "b", "c"]);
    a.openPanel();
    b.openPanel({ keepPrevious: true });
    c.closePanel({ closeAll: true });
    expect(openPanelIds(actions)).toEqual(["a", "b"]);
    b.closePanel({ closeAll: true });
    expect(openPanelIds(actions)).toEqual([]);
    expect.verifySteps(["open a", "open b", "close b", "close a"]);
});

test("a panel that is not available anymore gives way to the one kept under it", async () => {
    const isAvailable = signal(true);
    const [actions, a, b] = makePanelActions(["a", "b"], { b: { condition: () => isAvailable() } });
    a.openPanel();
    b.openPanel({ keepPrevious: true });
    expect(actions.activePanel.action.id).toBe("b");
    isAvailable.set(false);
    expect(actions.activePanel.action.id).toBe("a");
    a.onSelected();
    expect(actions.activePanel).toBe(undefined);
    expect.verifySteps(["open a", "open b", "close a"]);
});

test("an action listed by the panel of another one is only shown there, and goes back to it", async () => {
    const isAvailable = signal(true);
    const [actions, a, b, c] = makePanelActions(["a", "b", "c"], {
        a: { condition: () => isAvailable() },
        b: { parentActionId: "a" },
    });
    const getShownIds = () => actions.partition.other.map(({ id }) => id);
    expect(getShownIds()).toEqual(["a", "c"]);
    a.openPanel();
    b.openPanel();
    expect(openPanelIds(actions)).toEqual(["a", "b"]);
    c.openPanel();
    b.openPanel();
    expect(openPanelIds(actions)).toEqual(["b"]);
    isAvailable.set(false);
    expect(getShownIds()).toEqual(["b", "c"]);
    expect.verifySteps([
        "open a",
        "open b",
        "close b for c",
        "close a for c",
        "open c",
        "close c for b",
        "open b",
    ]);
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
