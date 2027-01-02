/**
 * Fuzzer for the collaboration. Its tests are skipped by default, because their
 * actions are random. Run them by hand to look for bugs, or to check a change
 * of the history or of the collaboration.
 *
 * 2 to 4 editors perform random actions. The network between them is simulated.
 * After each synchronization, all must have the same content to save. If not,
 * the list of actions is reduced to a short one that still fails, and it is
 * described step by step in the console.
 *
 * - sequential: the commits of an action are sent to the other peers at once.
 *   There is never a conflict, so any difference is a bug.
 * - concurrent: the commits are kept, and sent later. The peers act on different
 *   versions of the document, as when they type at the same time.
 * In both cases, the actions are performed one by one, in the same browser tab.
 *
 * To run one scenario, open one of these URLs, with the seed of your choice:
 *   /web/tests?id=@html_editor/collaboration_fuzz/sequential_2_peers&random=14
 *   /web/tests?id=@html_editor/collaboration_fuzz/concurrent_3_peers&random=14
 * A seed always gives the same actions. Without `random`, the seed is different
 * each time, and it is written in the console.
 * Add `_div` to the name of the test (e.g. `sequential_2_peers_div`) to use
 * `<div class="o-paragraph">` instead of `<p>`, as in the HTML fields. The actions
 * of a seed are the same in both cases.
 */
import { expect, globals, onError, test } from "@odoo/hoot";
import { advanceTime } from "@odoo/hoot-mock";
import { setupMultiEditor } from "./_helpers/collaboration";
import {
    deleteBackward,
    deleteForward,
    ensureDistinctHistoryCommit,
    insertLineBreak,
    insertText,
    keydownShiftTab,
    keydownTab,
    pasteHtml,
    pasteText,
    redo,
    splitBlock,
    undo,
} from "./_helpers/user_actions";
import { getContent, setSelection } from "./_helpers/selection";
import { execCommand } from "./_helpers/userCommands";

const ACTIONS_PER_SEED = 14;
const MAX_REPLAYS = 60;

// The cursors of the peers after c2 are added next to the one of c2.
const CONTENTS = [
    `<p>[c1}{c1][c2}{c2]<br></p>`,
    `<p>ab[c1}{c1] cd</p><p>e[c2}{c2]f</p>`,
    `<p>[c1}{c1]ab <strong>cd</strong> ef</p><ul><li>g[c2}{c2]h</li><li>ij</li></ul>`,
    `<p>ab[c1}{c1] <a href="https://odoo.com">cd</a> ef</p><p>[c2}{c2]<br></p>`,
];
const BLOCK_TYPES = {
    p: { config: { baseContainers: ["P", "DIV"] }, open: "<p>", close: "</p>" },
    // Same configuration as the HTML fields.
    div: {
        config: { baseContainers: ["DIV", "P"] },
        open: `<div class="o-paragraph">`,
        close: "</div>",
    },
};
const TEXTS = ["a", "bc ", " ", "https://odoo.com ", "`x`", "- ", "1. ", "# ", "d e"];
const PASTED_TEXTS = ["xy", "https://odoo.com", "l1\nl2"];
const PASTED_HTML = [
    `<p>p1</p><p>p2</p>`,
    `<a href="https://odoo.com">lk</a>`,
    `<ul><li>i1</li><li>i2</li></ul>`,
    `<b>bo</b>`,
];
const COMMANDS = [
    ["formatBold"],
    ["formatItalic"],
    ["applyColor", { color: "rgb(255, 0, 0)", mode: "color" }],
    ["toggleListUL"],
    ["toggleListOL"],
    ["toggleListCL"],
    ["setTagHeading", { level: 1 }],
    ["setTagParagraph"],
    ["setTagQuote"],
    ["alignCenter"],
    ["insertTable", { cols: 2, rows: 1 }],
    ["insertSeparator"],
    ["removeFormat"],
    ["removeLinkFromSelection"],
];

// -----------------------------------------------------------------------------
// Random actions: [peerId, name, ...params], JSON-serializable. The params that
// choose a position are applied modulo what exists, so that an action stays
// valid when the previous ones are removed.
// -----------------------------------------------------------------------------

function createRandom(seed) {
    // mulberry32
    return (max) => {
        seed = (seed + 0x6d2b79f5) | 0;
        let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
        t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
        return ((t ^ (t >>> 14)) >>> 0) % max;
    };
}

const WEIGHTED_NAMES = Object.entries({
    type: 8,
    cursor: 4,
    select: 3,
    enter: 3,
    lineBreak: 1,
    backspace: 3,
    delete: 1,
    command: 5,
    pasteText: 2,
    pasteHtml: 1,
    undo: 2,
    redo: 1,
    tab: 1,
    shiftTab: 1,
}).flatMap(([name, weight]) => Array(weight).fill(name));

function generateScenario(seed, isConcurrent, peerCount = 2, block = "p") {
    const random = createRandom(seed * 7919 + (isConcurrent ? 1 : 0));
    // c1 acts twice as often as each other peer.
    const getPeerId = () => {
        const index = random(peerCount + 1);
        return index < peerCount - 1 ? `c${index + 2}` : "c1";
    };
    const actions = [];
    for (let i = 0; i < ACTIONS_PER_SEED; i++) {
        const name = WEIGHTED_NAMES[random(WEIGHTED_NAMES.length)];
        const params = {
            type: () => [TEXTS[random(TEXTS.length)]],
            cursor: () => [random(1000)],
            select: () => [random(1000), 1 + random(8)],
            command: () => COMMANDS[random(COMMANDS.length)],
            pasteText: () => [PASTED_TEXTS[random(PASTED_TEXTS.length)]],
            pasteHtml: () => [PASTED_HTML[random(PASTED_HTML.length)]],
        }[name];
        actions.push([getPeerId(), name, ...(params ? params() : [])]);
        if (isConcurrent && random(3) === 0) {
            actions.push(["", "sync"]);
        }
    }
    return { content: random(CONTENTS.length), block, isConcurrent, peerCount, actions };
}

// -----------------------------------------------------------------------------
// Execution
// -----------------------------------------------------------------------------

const FEFF_REGEX = /\ufeff/g;

/** Every place where the cursor can be, without the ones inside FEFFs only. */
function getPositions(editor) {
    const positions = [];
    const visit = (node) => {
        if (node.nodeType === Node.TEXT_NODE) {
            const text = node.nodeValue;
            for (let i = 0; i <= text.length; i++) {
                if (i && text[i - 1] === "\ufeff" && text[i] === "\ufeff") {
                    continue;
                }
                positions.push([node, i]);
            }
        } else if (node.nodeType === Node.ELEMENT_NODE && node.isContentEditable) {
            if (
                !node.childNodes.length ||
                (node.childNodes.length === 1 && node.firstChild.nodeName === "BR")
            ) {
                if (!["BR", "HR"].includes(node.nodeName)) {
                    positions.push([node, 0]);
                }
            } else {
                node.childNodes.forEach(visit);
            }
        }
    };
    visit(editor.editable);
    return positions;
}

function select(editor, index, length = 0) {
    const positions = getPositions(editor);
    if (!positions.length) {
        return;
    }
    const start = index % positions.length;
    const [anchorNode, anchorOffset] = positions[start];
    const [focusNode, focusOffset] = positions[Math.min(start + length, positions.length - 1)];
    setSelection({ anchorNode, anchorOffset, focusNode, focusOffset });
}

async function perform(peerInfos, [peerId, name, ...params]) {
    const { editor } = peerInfos[peerId];
    editor.document.defaultView.focus();
    editor.editable.focus();
    if (!editor.document.getSelection().rangeCount) {
        select(editor, 0);
    }
    switch (name) {
        case "type":
            await insertText(editor, params[0]);
            break;
        case "cursor":
        case "select":
            select(editor, ...params);
            break;
        case "enter":
            splitBlock(editor);
            break;
        case "lineBreak":
            insertLineBreak(editor);
            editor.shared.history.commit();
            break;
        case "backspace":
            deleteBackward(editor);
            break;
        case "delete":
            deleteForward(editor);
            break;
        case "command":
            execCommand(editor, ...params);
            break;
        case "pasteText":
            pasteText(editor, params[0]);
            break;
        case "pasteHtml":
            pasteHtml(editor, params[0]);
            break;
        case "undo":
            undo(editor);
            break;
        case "redo":
            redo(editor);
            break;
        case "tab":
            await keydownTab(editor);
            break;
        case "shiftTab":
            await keydownShiftTab(editor);
            break;
    }
    // End the current commit, and never have 2 commits at the same time: their
    // order would be different for each peer.
    await ensureDistinctHistoryCommit();
    await advanceTime(1);
}

function synchronize(peerInfos) {
    const peers = Object.values(peerInfos);
    for (const from of peers) {
        const commits = from.commits.slice(from.sentCommits || 0);
        from.sentCommits = from.commits.length;
        for (const to of peers.filter((peer) => peer !== from)) {
            for (const commit of commits) {
                to.collaborationPlugin.insertRemoteHistoryCommits([
                    JSON.parse(JSON.stringify(commit)),
                ]);
            }
        }
    }
}

// The width of a tab is computed by each editor, from its own layout.
const TAB_WIDTH_REGEX = /(class="oe-tabs" style="width: )[^"]*/g;

const getSavedContent = ({ editor }) =>
    editor.getContent().replace(FEFF_REGEX, "").replace(TAB_WIDTH_REGEX, "$1");
const getText = (content) =>
    new DOMParser().parseFromString(content, "text/html").body.textContent.replace(/\s/g, "");

// The errors of the event handlers (e.g. on paste) are not thrown in the test.
let handlerError;
onError((ev) => {
    ev.preventDefault();
    handlerError ||= ev.error || ev.reason;
});

/**
 * @param {Object} scenario
 * @param {(action: Array | null, peerInfos: Object) => void} [onStep] called with
 *  null for the initial content, then after each action
 * @returns {Promise<{ kind: string, index: number, contents?: string[], error?: string } | undefined>}
 */
async function run({ content, block, isConcurrent, peerCount, actions }, onStep = () => {}) {
    const peerIds = Array.from({ length: peerCount }, (_, i) => `c${i + 1}`);
    const cursors = peerIds.slice(1).map((id) => `[${id}}{${id}]`);
    const { config, open, close } = BLOCK_TYPES[block];
    const peerInfos = await setupMultiEditor({
        peerIds,
        contentBefore: CONTENTS[content]
            .replace("[c2}{c2]", cursors.join(""))
            .replaceAll("<p>", open)
            .replaceAll("</p>", close),
        config: { ...config },
    });
    handlerError = null;
    let index = 0;
    try {
        onStep(null, peerInfos);
        const compare = () => {
            synchronize(peerInfos);
            const contents = peerIds.map((id) => getSavedContent(peerInfos[id]));
            if (new Set(contents).size > 1) {
                const isSameText = new Set(contents.map(getText)).size === 1;
                return { kind: isSameText ? "MARKUP" : "TEXT", index, contents };
            }
        };
        for (const action of actions) {
            if (action[1] !== "sync") {
                await perform(peerInfos, action);
            }
            if (handlerError) {
                throw handlerError;
            }
            if (!isConcurrent || action[1] === "sync") {
                const failure = compare();
                onStep(action, peerInfos);
                if (failure) {
                    return failure;
                }
            } else {
                onStep(action, peerInfos);
            }
            index++;
        }
        return compare();
    } catch (error) {
        onStep(actions[index], peerInfos);
        const stack = (error.stack || "").split("\n").slice(0, 4).join(" < ");
        return { kind: `THROW ${error.message}`.slice(0, 160), index, error: stack };
    } finally {
        for (const { editor } of Object.values(peerInfos)) {
            const frame = editor.document.defaultView.frameElement;
            editor.destroy();
            frame.remove();
        }
    }
}

/** Remove actions as long as the same kind of failure remains. */
async function reduce(scenario, failure) {
    let best = {
        ...scenario,
        actions: scenario.actions.slice(0, failure.index + 1),
    };
    let bestFailure = failure;
    let replays = 0;
    const attempt = async (candidate) => {
        if (replays++ >= MAX_REPLAYS) {
            return false;
        }
        const result = await run(candidate);
        if (result?.kind !== failure.kind) {
            return false;
        }
        best = {
            ...candidate,
            actions: candidate.actions.slice(0, result.index + 1),
        };
        bestFailure = result;
        return true;
    };
    for (let size = Math.ceil(best.actions.length / 2); size >= 1; size = Math.floor(size / 2)) {
        for (let start = best.actions.length - size; start >= 0; start -= size) {
            await attempt({ ...best, actions: best.actions.toSpliced(start, size) });
            start = Math.min(start, best.actions.length);
        }
    }
    if (best.content) {
        await attempt({ ...best, content: 0 });
    }
    return { scenario: best, failure: bestFailure, replays };
}

const visible = (text = "") => text.replace(FEFF_REGEX, "~").replace(/\u200b/g, "^");

const HINT_REGEX = / o-we-hint-text=(?:"[^"]*"|'[^']*')| class="o-we-hint"/g;

/** Replay a scenario and return its description, step by step. */
async function describeScenario(scenario) {
    const lines = [];
    await run(scenario, (action, peerInfos) => {
        if (!action) {
            lines.push("Start");
        } else if (action[1] === "sync") {
            lines.push(`${lines.length}. synchronize`);
        } else {
            const [peerId, name, ...params] = action;
            const description = params.map((param) => JSON.stringify(param)).join(" ");
            lines.push(`${lines.length}. ${peerId}: ${name} ${description}`.trimEnd());
        }
        lines[lines.length - 1] += Object.entries(peerInfos)
            .map(([peerId, { editor }]) => {
                const content = getContent(editor.editable).replace(HINT_REGEX, "");
                return `\n     ${peerId} ${visible(content)}`;
            })
            .join("");
    });
    return lines.join("\n");
}

function getSeed() {
    // Hoot mocks `location` and `Date`, but not the URL of the document.
    const seed = new URL(document.URL).searchParams.get("random");
    return seed ? parseInt(seed) : new globals.Date().getTime() % 1_000_000;
}

for (const mode of ["sequential", "concurrent"]) {
    for (const peerCount of [2, 3, 4]) {
        for (const block of Object.keys(BLOCK_TYPES)) {
            const suffix = block === "p" ? "" : `_${block}`;
            test.timeout(60_000);
            test.skip(`${mode}_${peerCount}_peers${suffix}`, async () => {
                const seed = getSeed();
                const title = `Seed ${seed} (${mode}, ${peerCount} peers, ${block})`;
                const scenario = generateScenario(seed, mode === "concurrent", peerCount, block);
                const firstFailure = await run(scenario);
                if (!firstFailure) {
                    console.log(`${title}: no difference\n${await describeScenario(scenario)}`);
                    expect(firstFailure).toBe(undefined);
                    return;
                }
                const { scenario: reduced, failure } = await reduce(scenario, firstFailure);
                const contents = (failure.contents || []).map(visible);
                console.log(
                    [
                        `${title}: ${failure.kind}`,
                        `Reduced from ${scenario.actions.length} to ${reduced.actions.length} actions (~: FEFF, ^: ZWS)`,
                        await describeScenario(reduced),
                        ...contents.map((content, i) => `Saved by c${i + 1}: ${content}`),
                    ].join("\n")
                );
                expect(failure.error).toBe(undefined, { message: `seed ${seed}: no crash` });
                expect(contents).toEqual(
                    contents.map(() => contents[0]),
                    { message: `seed ${seed}: all peers should save the same content` }
                );
            });
        }
    }
}
