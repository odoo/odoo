import { Plugin, shared } from "../plugin";
import { hasTouch } from "@web/core/browser/feature_detection";
import { withSequence } from "@html_editor/utils/resource";
import { _t } from "@web/core/l10n/translation";

/**
 * @typedef { Object } PreviewableOperation
 * @property { Function } commit
 * @property { Function } preview
 * @property { Function } revert
 */

/**
 * The types of the changes and state properties are the types of the data to
 * stage for these properties, and what their corresponding `apply` and `revert`
 * functions will receive as arguments.
 * These types must be serializable.
 *
 * @typedef { import("plugins").HistoryChangesProperties } HistoryChanges
 * @typedef { import("plugins").HistoryStateProperties } HistoryState
 * @typedef { keyof HistoryChanges } HistoryChangesId
 * @typedef { keyof HistoryState } HistoryStateId
 */
/**
 * A changes property provides the handlers for history changes matching its id.
 *
 * @template { HistoryChangesId } T
 * @typedef { Object } HistoryChangesProperty
 * @property { (data: HistoryChanges[T]) => unknown } apply
 * @property { (data: HistoryChanges[T]) => void } revert
 * @property { () => HistoryChanges[T][] } [takeSnapshot] callback returning data
 *                                                     for a snapshot commit
 */
/** @typedef { { [Id in HistoryChangesId]?: HistoryChangesProperty<Id> }[] } history_changes_properties */
/**
 * A state property provides the handlers for history state matching its ids.
 *
 * The state describes a commit rather than a change. It is kept when changes
 * are discarded, and save points restore it as is.
 *
 * @template { HistoryStateId } Id
 * @typedef {Object} HistoryStateProperty
 * @property {(value: HistoryState[Id]) => void} [apply]
 * @property {(value: HistoryState[Id]) => void} [revert]
 * @property {() => HistoryState[Id]} [takeSnapshot] callback returning state
 *                                                      for a snapshot commit
 */
/** @typedef { { [Id in HistoryStateId]?: HistoryStateProperty<Id> }[] } history_state_properties */
/**
 * @typedef { Object } HistoryHistoryState
 * @property { number } author_timestamp When the author started the changes of
 *                                       the draft.
 */

/**
 * @typedef { ((commit: HistoryCommit, options: { restoreSelection: boolean }) => void)[] } on_apply_history_commit_handlers
 * @typedef { ((commit: HistoryCommit) => void)[] } on_committed_to_history_handlers
 * @typedef { ((lastCommitUndone: HistoryCommit<"standard" | "redo"> | undefined) => void)[] } on_history_commit_undone_handlers
 * @typedef { ((lastCommitRedone: HistoryCommit<"undo"> | undefined) => void)[] } on_history_commit_redone_handlers
 * @typedef { (() => void)[] } on_history_rebased_handlers
 * @typedef { (() => void)[] } on_history_replayed_handlers
 * @typedef { (() => void)[] } on_history_reset_handlers
 * @typedef { ((stashedCommit: HistoryCommit<"stash">) => void)[] } on_pending_changes_unstashed_handlers
 * @typedef { ((newCommit: HistoryCommit) => void)[] } on_remote_history_commit_applied_handlers
 * @typedef { ((commit: HistoryCommit, options: { restoreFocus: boolean }) => void)[] } on_revert_history_commit_handlers
 * @typedef { ((savePoint: HistoryCommit<"savePoint">) => void)[] } on_savepoint_restored_handlers
 * @typedef { ((type: HistoryCommitType) => void)[] } on_will_collect_history_draft_handlers
 * @typedef { (() => void)[] } on_will_invalidate_pending_changes_handlers
 * @typedef { (() => void)[] } on_will_preview_handlers
 * @typedef { (() => void)[] } on_will_rebase_history_handlers
 * @typedef { ((options: { isRecorded: boolean }) => void)[] } on_will_replay_history_handlers
 * @typedef { (() => void)[] } on_will_reset_history_handlers
 *
 * @typedef { ((commit: HistoryCommit) => boolean | undefined)[] } has_history_commit_changes_predicates
 * @typedef { ((commit: HistoryCommit) => boolean | undefined)[] } is_history_commit_reversible_predicates
 */

export const COMMIT_DEBOUNCE_DELAY = 250;
export const HISTORY_COMMIT_TYPES = /** @type {const} */ ({
    STANDARD: "standard",
    UNDO: "undo",
    REDO: "redo",
    RESTORE: "restore",
    SAVEPOINT: "savePoint",
    STASH: "stash",
});

export class HistoryPlugin extends Plugin {
    static id = "history";
    static dependencies = ["domReferenceMap"];
    static shared = shared([
        "commit",
        "stash",
        "unstash",
        "undo",
        "redo",
        "canUndo",
        "canRedo",
        "stage",
        "getStaged",
        "apply",
        "getCommits",
        "reset",
        "createSnapshotCommit",
        "insertRemoteCommit",

        // Preview
        "getIsPreviewing",
        "makePreviewableOperation",
        "makePreviewableAsyncOperation",
        "makeSavePoint",
    ]);
    /** @type {import("plugins").EditorResources} */
    resources = {
        user_commands: [
            {
                id: "historyUndo",
                description: _t("Undo"),
                icon: "undo",
                run: this.undo.bind(this),
            },
            {
                id: "historyRedo",
                description: _t("Redo"),
                icon: "redo",
                run: this.redo.bind(this),
            },
        ],
        ...(hasTouch() && {
            toolbar_groups: withSequence(5, { id: "historyMobile" }),
            toolbar_items: [
                {
                    id: "undo",
                    groupId: "historyMobile",
                    commandId: "historyUndo",
                    isDisabled: () => !this.canUndo(),
                    namespaces: ["compact", "expanded"],
                },
                {
                    id: "redo",
                    groupId: "historyMobile",
                    commandId: "historyRedo",
                    isDisabled: () => !this.canRedo(),
                    namespaces: ["compact", "expanded"],
                },
            ],
        }),
        shortcuts: [
            { hotkey: "control+z", commandId: "historyUndo", global: true },
            { hotkey: "control+y", commandId: "historyRedo", global: true },
            { hotkey: "control+shift+z", commandId: "historyRedo", global: true },
        ],

        on_editor_started_handlers: () => {
            this.reset();
        },
        on_will_reset_history_handlers: () => this.stage("author_timestamp", Date.now()),
        on_committed_to_history_handlers: withSequence(0, () => {
            this.clearStage();
            this.stage("author_timestamp", Date.now());
        }),

        // Properties

        history_state_properties: {
            author_timestamp: { takeSnapshot: () => this.getStaged("author_timestamp") },
        },
        on_savepoint_restored_handlers: withSequence(0, (savePoint) => {
            this.replay(() => {
                for (const id of this.changesProperties.keys()) {
                    // The discarded data is applied and staged again.
                    for (const data of savePoint.changes[id] ?? []) {
                        this.apply(id, data);
                    }
                }
            });
            for (const id of this.stateProperties.keys()) {
                this.stage(id, savePoint.state[id]);
            }
        }),
        on_pending_changes_unstashed_handlers: (stashedCommit) => {
            for (const id of this.changesProperties.keys()) {
                // Applying the stash did not stage its data.
                for (const data of stashedCommit.changes[id] ?? []) {
                    this.stage(id, data);
                }
            }
        },
        has_history_commit_changes_predicates: (commit) => {
            if (this.hasChanges(commit)) {
                return true;
            }
        },
    };

    setup() {
        this.clearStage();
        /** @type {Map<HistoryChangesId, HistoryChangesProperty<HistoryChangesId>>} */
        this.changesProperties = new Map();
        /** @type {Map<HistoryStateId, HistoryStateProperty<HistoryStateId>>} */
        this.stateProperties = new Map();
        for (const type of ["history_changes_properties", "history_state_properties"]) {
            for (const [id, property] of this.getResource(type).flatMap((p) => Object.entries(p))) {
                if (this.changesProperties.has(id) || this.stateProperties.has(id)) {
                    throw new Error(`Duplicate history property: ${id}`);
                }
                const isState = type.includes("state");
                (isState ? this.stateProperties : this.changesProperties).set(id, property);
            }
        }
        this.stage("author_timestamp", Date.now());
        this._onKeyupResetContenteditableNodes = [];
        this.addDomListener(this.document, "beforeinput", this.onDocumentBeforeInput.bind(this));
        this.addDomListener(this.document, "input", this.onDocumentInput.bind(this));
        /** @type { HistoryCommit<"stash">[] } */
        this.currentStash = [];
    }

    /**
     * Reset the history. If commits are provided, apply them into the blank DOM
     * of the editor and start the history with these commits.
     *
     * @param { HistoryCommit[] } [commits]
     */
    reset(commits) {
        this.clearStage();
        this.trigger("on_will_reset_history_handlers");
        this.commits = commits || [this.createSnapshotCommit()];
        /** @type {Set<HistoryCommitId>} Commits reverted by undo/redo operations */
        this.revertedCommits = new Set();
        /** @type {Set<HistoryCommitId>} Commits reverted by restoring to a save point */
        this.discardedCommits = new Set();
        if (commits) {
            this.trigger("on_will_rebase_history_handlers");
            this.editable.replaceChildren();
            commits.forEach(this.applyCommit.bind(this));
            this.trigger("on_history_rebased_handlers");
        }
        this.trigger("on_history_reset_handlers");
    }

    clearStage() {
        /** @type { Partial<HistoryChanges | HistoryState> } */
        this.stagedData = {};
    }

    // ===============
    // Core public API
    // ===============

    /**
     * Create a commit from the draft and write it to history.
     *
     * @param { Partial<HistoryCommitHeaders<"standard">> } [initialHeaders = {}]
     * @returns { HistoryCommit<"standard"> | false }
     */
    commit(initialHeaders = {}) {
        // Set the type of the commit here. That way, the state of undo and redo
        // is truly accessible when executing the `onChange` callback. It is
        // useful for external components if they execute `can(Undo|Redo)`.
        const commit = this.createCommit(HISTORY_COMMIT_TYPES.STANDARD, {
            is_batchable: false, // possibly overridden by `initialHeaders`
            ...initialHeaders,
        });
        return this.appendCommit(commit);
    }

    /**
     * Undo the last undo-able batch of commits.
     */
    undo() {
        this.reverse(HISTORY_COMMIT_TYPES.UNDO);
    }

    /**
     * Redo the last redo-able batch of commits.
     */
    redo() {
        this.reverse(HISTORY_COMMIT_TYPES.REDO);
    }

    /**
     * Gather all staged changes and add them to the stash for later use. Then
     * discard those changes.
     */
    stash() {
        this.currentStash.push(this.createCommit(HISTORY_COMMIT_TYPES.STASH));
        this.discard();
    }

    /**
     * Take the commit at the given index in the stash (or the last one by
     * default), apply its changes and remove it from the stash.
     *
     * /!\ Conflicts may occur and are not handled so use with care.
     *
     * @param { number } [index = -1]
     */
    unstash(index = -1) {
        if (this.currentStash.length > index) {
            const stashedCommit = this.currentStash.splice(index, 1)[0];
            this.applyCommit(stashedCommit);
            this.trigger("on_pending_changes_unstashed_handlers", stashedCommit);
        }
    }

    /**
     * Stage the value of a registered property (by id), to be collected into the next commit:
     * - the value of a state property, which replaces the state staged for it;
     * - or data of a changes property (that is already applied), which is added
     *   to the data staged for it.
     * Staged values are immutable and should be serializable.
     *
     * @template { HistoryChangesId | HistoryStateId } T
     * @param {T} id
     * @param {T extends HistoryChangesId ? HistoryChanges[T] : HistoryState[T & HistoryStateId]} value
     */
    stage(id, value) {
        const isChanges = this.changesProperties.has(id);
        if (isChanges || this.stateProperties.has(id)) {
            try {
                structuredClone(value);
            } catch {
                console.warn(`The value staged for history property ${id} can't be serialized.`);
            }
            this.stagedData[id] = isChanges ? [...(this.stagedData[id] ?? []), value] : value;
        } else {
            console.warn(`Cannot stage unknown history property: ${id}`);
        }
    }

    /**
     * Return the value of a registered property in the draft.
     *
     * @template { HistoryChangesId | HistoryStateId } T
     * @param {T} id
     * @returns {(T extends HistoryChangesId ? HistoryChanges[T][] : HistoryState[T & HistoryStateId]) | undefined}
     */
    getStaged(id) {
        if (this.changesProperties.has(id) || this.stateProperties.has(id)) {
            return this.stagedData[id];
        } else {
            console.warn(`Cannot get the value of unknown history property: ${id}`);
        }
    }

    /**
     * Discard the pending changes of the draft: notify plugins to discard
     * theirs, then revert the data of the changes properties and clear it.
     * State properties keep their draft.
     */
    discard() {
        this.trigger("on_will_invalidate_pending_changes_handlers");
        this.replay(() => {
            for (const [id, { revert }] of this.changesProperties) {
                const stagedData = this.stagedData[id] ?? [];
                delete this.stagedData[id];
                for (const data of stagedData.toReversed()) {
                    revert(data);
                }
            }
        });
    }

    /**
     * Apply data of a changes property and stage it, to be replayed with the
     * commit it ends up in: applied again on redo, reverted on undo.
     *
     * @template { HistoryChangesId } Id
     * @param {Id} id The registered changes property.
     * @param {HistoryChanges[Id]} data Serializable data passed to the property's handlers.
     * @returns {unknown} The value returned by the property's `apply` handler, a
     *          promise if it is asynchronous.
     */
    apply(id, data) {
        const property = /** @type {HistoryChangesProperty<Id>} */ (this.changesProperties.get(id));
        if (property) {
            try {
                data = structuredClone(data);
            } catch {
                // Will be handled in staging.
            }
            this.stage(id, data);
            return property.apply(data);
        } else {
            console.warn(`Cannot apply unknown history property: ${id}`);
        }
    }

    /**
     * Apply the changes properties of the given commit: apply its changes, then
     * revert the commits it reverts and reapply the commits it reapplies, for
     * an undo or restore commit. The data is replayed in a replay that isn't
     * recorded, as the history holds it already: the plugins that record what
     * replaying their data changes stage it themselves (see `getReplayedChanges`).
     *
     * @param {HistoryReplayedCommit} commit
     * @returns {void}
     */
    applyChangesProperties(commit) {
        this.replay(() => {
            this.applyChanges(commit.changes);
            for (const revertedCommit of commit.reverted_commits ?? []) {
                this.revertChangesProperties(revertedCommit);
            }
            for (const reappliedCommit of commit.reapplied_commits ?? []) {
                this.applyChangesProperties(reappliedCommit);
            }
        });
    }

    /**
     * Revert the changes properties of the given commit: the inverse of
     * `applyChangesProperties`.
     *
     * @param {HistoryReplayedCommit} commit
     * @returns {void}
     */
    revertChangesProperties(commit) {
        this.replay(() => {
            this.revertChanges(commit.changes);
            for (const reappliedCommit of (commit.reapplied_commits ?? []).toReversed()) {
                this.revertChangesProperties(reappliedCommit);
            }
            for (const revertedCommit of (commit.reverted_commits ?? []).toReversed()) {
                this.applyChangesProperties(revertedCommit);
            }
        });
    }

    /**
     * Apply the data of the changes properties, in order.
     *
     * @param {HistoryCommitChanges} changes
     * @returns {void}
     */
    applyChanges(changes) {
        for (const [id, { apply }] of this.changesProperties) {
            for (const item of changes[id] ?? []) {
                apply(item);
            }
        }
    }

    /**
     * Revert the data of the changes properties, last first.
     *
     * @param {HistoryCommitChanges} changes
     * @returns {void}
     */
    revertChanges(changes) {
        for (const [id, { revert }] of this.changesProperties) {
            for (const item of (changes[id] ?? []).toReversed()) {
                revert(item);
            }
        }
    }

    /**
     * Return whether the given commit has changes, directly or through the
     * commits it holds.
     *
     * @param {HistoryReplayedCommit} commit
     * @returns {boolean}
     */
    hasChanges(commit) {
        if ([...this.changesProperties.keys()].some((id) => commit.changes[id]?.length)) {
            return true;
        }
        return [...(commit.reverted_commits ?? []), ...(commit.reapplied_commits ?? [])].some(
            (replayedCommit) => this.hasChanges(replayedCommit)
        );
    }

    /**
     * Return the changes of the given commit that the history replays, for a
     * commit that replays it. The changes of the properties for which the
     * commit that replays it holds its own changes are left out: what plugins
     * staged while replaying it, such as the DOM mutations that replaying it
     * actually made, replaces them. Those changes are immutable: they are
     * shared rather than cloned.
     *
     * @param {HistoryReplayedCommit} commit
     * @param {HistoryCommitChanges} ownChanges The changes of the commit that replays it.
     * @returns {HistoryCommitChanges}
     */
    getReplayedChanges(commit, ownChanges) {
        const changes = {};
        for (const id of this.changesProperties.keys()) {
            if (commit.changes[id] && !ownChanges[id]) {
                changes[id] = commit.changes[id];
            }
        }
        return changes;
    }

    /**
     * Return the given commit as a commit that replays it holds it: the
     * changes the history replays (see `getReplayedChanges`) and, for an undo
     * or restore commit, the commits it reverts and reapplies.
     *
     * @param {HistoryReplayedCommit} commit
     * @param {HistoryCommitChanges} ownChanges The changes of the commit that replays it.
     * @returns {HistoryReplayedCommit}
     */
    getReplayedCommit(commit, ownChanges) {
        return {
            changes: this.getReplayedChanges(commit, ownChanges),
            ...(commit.reverted_commits && { reverted_commits: commit.reverted_commits }),
            ...(commit.reapplied_commits && { reapplied_commits: commit.reapplied_commits }),
        };
    }

    /**
     * Return a copy of the list of commits recorded in history.
     *
     * @returns { HistoryCommit[] }
     */
    getCommits() {
        return [...this.commits];
    }

    // ====================
    // Commit data handling
    // ====================

    /**
     * Create a commit of the given type from the draft: with the given headers,
     * completed by this plugin, and the properties collected from the draft.
     *
     * @template { Exclude<HistoryCommitType, "savePoint"> } [T="standard"]
     * @param { T } type The type of the commit.
     * @param { Partial<HistoryCommitHeaders<T>> } [headers = {}]
     * @returns { HistoryCommit<T> }
     */
    createCommit(type, headers = {}) {
        // Set the timestamp of the commit or keep the timestamp of the commit
        // it reverts:
        headers.timestamp ??= Date.now();
        headers.previous_commit_id = this.commits?.at(-1)?.id;
        const commit = new HistoryCommit({ type, headers });
        this.collectStagedProperties(type, commit.changes, commit.state);
        return commit;
    }

    /**
     * Let plugins stage the values they compute when the draft is collected,
     * then add the values of the properties staged in the draft to the given
     * changes and state.
     *
     * @param { HistoryCommitType } type The type of the commit or savepoint.
     * @param { HistoryCommitChanges } changes
     * @param { HistoryCommitState } state
     * @returns { void }
     */
    collectStagedProperties(type, changes, state) {
        this.trigger("on_will_collect_history_draft_handlers", type);
        for (const [properties, values] of [
            [this.changesProperties, changes],
            [this.stateProperties, state],
        ]) {
            for (const id of properties.keys()) {
                if (this.stagedData[id] !== undefined) {
                    values[id] = this.stagedData[id];
                }
            }
        }
    }

    // =======================
    // Commit creation/writing
    // =======================

    /**
     * Record the given commit in the history, if it contains any changes.
     * Otherwise, return `false`.
     *
     * @template { WritableHistoryCommitType } T
     * @param { HistoryCommit<T> } commit
     * @returns { HistoryCommit<T> | false }
     */
    appendCommit(commit) {
        // @todo @phoenix should we allow to pause the making of a commit?
        // if (!this.commitsActive) {
        //     return;
        // }
        // @todo @phoenix link zws plugin
        // this._resetLinkZws();
        // @todo @phoenix sanitize plugin
        // this.sanitize();
        if (this.checkPredicates("has_history_commit_changes_predicates", commit) ?? false) {
            this.commits.push(commit);
            // @todo @phoenix add this in the linkzws plugin.
            // this._setLinkZws();
            // Notify of changes.
            this.trigger("on_committed_to_history_handlers", commit);
            this.config.onChange?.({ isPreviewing: this.isPreviewing });
            return commit;
        } else {
            return false;
        }
    }

    /**
     * Create and return a "snapshot" commit, which recreates the current state
     * from an empty one with the snapshots of the properties.
     *
     * @returns { HistoryCommit<"standard"> }
     */
    createSnapshotCommit() {
        /** @type { HistoryCommitChanges } */
        const changes = {};
        /** @type { HistoryCommitState } */
        const state = {};
        for (const [properties, values] of [
            [this.changesProperties, changes],
            [this.stateProperties, state],
        ]) {
            for (const [id, { takeSnapshot }] of properties) {
                if (takeSnapshot) {
                    values[id] = takeSnapshot();
                }
            }
        }
        return new HistoryCommit({ id: this.commits?.at(-1)?.id, changes, state });
    }

    // ===========================
    // Commit application/reversal
    // ===========================

    /**
     * Replay changes that the history already holds (applying, reverting or
     * discarding them), notifying plugins before and after, so that they don't
     * record them again. A recorded replay creates a commit, which holds what
     * the replay changes: plugins stage it as changes of that commit, except in
     * the replays nested in it that aren't recorded. The data of the changes
     * properties is replayed in such a nested replay, as the commit holds a copy
     * of it, unless the plugin of a property stages what replaying its data
     * changes instead (see `getReplayedChanges`).
     *
     * @param { () => void } operation
     * @param { Object } [options]
     * @param { boolean } [options.isRecorded = false] whether the replay creates
     *        a commit, which holds what it changes
     * @returns { void }
     */
    replay(operation, { isRecorded = false } = {}) {
        this.trigger("on_will_replay_history_handlers", { isRecorded });
        try {
            operation();
        } finally {
            this.trigger("on_history_replayed_handlers");
        }
    }

    /**
     * Apply the changes of the given commit, then let the plugins that subscribe
     * to `on_apply_history_commit_handlers` react to it.
     *
     * @param { HistoryCommit } commit
     * @param { Object } [params = {}]
     * @param { boolean } [params.ensureNewMutations = false] whether the replay
     *        creates a commit, which records it
     * @param { boolean } [params.restoreSelection = false]
     */
    applyCommit(commit, { ensureNewMutations = false, restoreSelection = false } = {}) {
        this.replay(
            () => {
                this.applyChangesProperties(commit);
                this.trigger("on_apply_history_commit_handlers", commit, { restoreSelection });
            },
            { isRecorded: ensureNewMutations }
        );
    }

    /**
     * Revert the changes of the given commit, then let the plugins that subscribe
     * to `on_revert_history_commit_handlers` react to it.
     *
     * @param { HistoryCommit } commit
     * @param { Object } [params = {}]
     * @param { boolean } [params.ensureNewMutations = false] whether the replay
     *        creates a commit, which records it
     * @param { boolean } [params.restoreFocus = true]
     */
    revertCommit(commit, { ensureNewMutations = false, restoreFocus = true } = {}) {
        this.replay(
            () => {
                this.revertChangesProperties(commit);
                this.trigger("on_revert_history_commit_handlers", commit, { restoreFocus });
            },
            { isRecorded: ensureNewMutations }
        );
    }

    /**
     * Call the `apply` hooks of the state properties with the values of the
     * given commit, which is applied to create a new commit.
     *
     * @param { HistoryCommit } commit
     * @returns { void }
     */
    applyStateProperties(commit) {
        for (const [id, { apply }] of this.stateProperties) {
            if (id in commit.state) {
                apply?.(commit.state[id]);
            }
        }
    }

    /**
     * Call the `revert` hooks of the state properties with the values of the
     * given commit, which is reverted to create a new commit.
     *
     * @param { HistoryCommit } commit
     * @returns { void }
     */
    revertStateProperties(commit) {
        for (const [id, { revert }] of this.stateProperties) {
            if (id in commit.state) {
                revert?.(commit.state[id]);
            }
        }
    }

    // ============================
    // Reversal (undo/redo) helpers
    // ============================

    /**
     * Undo or redo the last batch of commits that can be undone or redone.
     *
     * @template { Extract<HistoryCommitType, "undo" | "redo"> } T
     * @param {T} type
     */
    reverse(type) {
        this.discard();
        const commitsToReverse = this.getNextCommitsToReverse(type);
        if (!commitsToReverse.length) {
            return;
        }
        /** @type { type extends "undo" ? HistoryCommit<"standard" | "redo"> : HistoryCommit<"undo"> } */
        let reversedCommit;
        for (reversedCommit of commitsToReverse) {
            this.revertCommit(reversedCommit, { ensureNewMutations: true });
            this.revertStateProperties(reversedCommit);
            this.revertedCommits.add(reversedCommit.id);
            const commit = this.createCommit(type, {
                is_batchable: reversedCommit.headers.is_batchable,
                timestamp: reversedCommit.headers.timestamp,
                related_commit_id: reversedCommit.id,
            });
            if (type === HISTORY_COMMIT_TYPES.UNDO) {
                commit.reverted_commits.push(
                    this.getReplayedCommit(reversedCommit, commit.changes)
                );
            } else {
                // Apply again the changes of the commit that the undo commit reverts.
                const [undoneCommit] = reversedCommit.reverted_commits;
                Object.assign(
                    commit.changes,
                    this.getReplayedChanges(undoneCommit, commit.changes)
                );
            }
            this.appendCommit(commit);
        }
        this.trigger(
            type === HISTORY_COMMIT_TYPES.UNDO
                ? "on_history_commit_undone_handlers"
                : "on_history_commit_redone_handlers",
            reversedCommit
        );
    }

    /**
     * Return the index in the history of the next commit to undo or redo, or -1
     * if none could be found.
     *
     * @param {Extract<HistoryCommitType, "undo" | "redo">} type
     * @param { number } [fromIndex = this.commits.length] commit index from which to search
     * @returns { number }
     */
    getNextCommitToReverseIndex(type, fromIndex = this.commits.length) {
        // Do not undo/redo the initial commit.
        for (let index = fromIndex - 1; index > 0; index--) {
            const commit = this.commits[index];
            if (this.isCommitReversible(commit) && !this.discardedCommits.has(commit.id)) {
                if (
                    type === HISTORY_COMMIT_TYPES.REDO &&
                    commit.type === HISTORY_COMMIT_TYPES.STANDARD
                ) {
                    return -1;
                } else if (
                    !this.revertedCommits.has(commit.id) &&
                    // Go back to first commit that can be undone.
                    ((type === HISTORY_COMMIT_TYPES.UNDO &&
                        [HISTORY_COMMIT_TYPES.STANDARD, HISTORY_COMMIT_TYPES.REDO].includes(
                            commit.type
                        )) ||
                        // Look for an "undo" commit that has not yet been redone.
                        (type === HISTORY_COMMIT_TYPES.REDO &&
                            commit.type === HISTORY_COMMIT_TYPES.UNDO))
                ) {
                    return index;
                }
            }
        }
        // There are no commits left to be undone/redone, return an index that
        // does not point to any commit
        return -1;
    }

    /**
     * Return the commits to be reverted/redone by a single undo or redo.
     *
     * @template { Extract<HistoryCommitType, "undo" | "redo"> } T
     * @param { T } type
     * @returns { (T extends "undo" ? HistoryCommit<"standard" | "redo"> : HistoryCommit<"undo">)[] }
     */
    getNextCommitsToReverse(type) {
        let referenceCommitIndex = this.getNextCommitToReverseIndex(type);
        // Do not undo/redo the initial commit.
        if (referenceCommitIndex <= 0) {
            return [];
        }
        let nextCommitIndex = this.getNextCommitToReverseIndex(type, referenceCommitIndex);
        const result = [this.commits[referenceCommitIndex]];
        while (
            nextCommitIndex >= 0 &&
            this.canCommitsBeBatched(referenceCommitIndex, nextCommitIndex)
        ) {
            result.push(this.commits[nextCommitIndex]);
            referenceCommitIndex = nextCommitIndex;
            nextCommitIndex = this.getNextCommitToReverseIndex(type, nextCommitIndex);
        }
        return result;
    }

    /**
     * Return true if there is at least one commit in history that can be
     * undone, false otherwise.
     *
     * @returns { boolean }
     */
    canUndo() {
        return this.getNextCommitToReverseIndex(HISTORY_COMMIT_TYPES.UNDO) > 0;
    }

    /**
     * Return true if there is at least one commit in history that can be
     * redone, false otherwise.
     *
     * @returns { boolean }
     */
    canRedo() {
        return this.getNextCommitToReverseIndex(HISTORY_COMMIT_TYPES.REDO) > 0;
    }

    /**
     * Return true if commits can be batched in a single revision (undo/redo),
     * false otherwise.
     * Currrently: commits with a single mutation on the same text node.
     *
     * @param { number } index1
     * @param { number } index2
     * @returns { boolean }
     */
    canCommitsBeBatched(index1, index2) {
        const commit1 = this.commits[index1];
        const commit2 = this.commits[index2];
        if (!commit1.headers.is_batchable || !commit2.headers.is_batchable) {
            return false;
        }
        // Keep only if close enough in time.
        if (
            Math.abs(commit1.headers.timestamp - commit2.headers.timestamp) > COMMIT_DEBOUNCE_DELAY
        ) {
            return false;
        }
        return true;
    }

    // ===========================
    // Collaboration compatibility
    // ===========================

    /**
     * Insert a commit at the given index in the history.
     *
     * @param { HistoryCommit } newCommit
     * @param { number } index
     */
    insertRemoteCommit(newCommit, index) {
        this.trigger("on_will_rebase_history_handlers");
        // The last commit is an uncommited draft, revert it first.
        this.stash();
        const commitsAfterNewCommit = this.commits.slice(index);
        for (const commitToRevert of commitsAfterNewCommit.slice().reverse()) {
            this.revertCommit(commitToRevert);
        }
        this.applyCommit(newCommit);
        this.trigger("on_remote_history_commit_applied_handlers", newCommit);
        this.commits.splice(index, 0, newCommit);
        for (const commitToApply of commitsAfterNewCommit) {
            this.applyCommit(commitToApply);
        }
        // Reapply the uncommitted draft, since this is not an operation that
        // should cancel it.
        this.unstash();
        this.trigger("on_history_rebased_handlers");
    }

    /**
     * Give a chance to other plugins to prevent the reversal of the given
     * commit. Return true if it's reversible, false otherwise.
     *
     * @param { HistoryCommit } commit
     * @returns { boolean }
     */
    isCommitReversible(commit) {
        return this.checkPredicates("is_history_commit_reversible_predicates", commit) ?? true;
    }

    // =======
    // Preview
    // =======

    /**
     * Returns a function that can be later called to revert history to the
     * current state.
     *
     * @returns { Function }
     */
    makeSavePoint() {
        const savePoint = new HistoryCommit({ type: HISTORY_COMMIT_TYPES.SAVEPOINT });
        this.collectStagedProperties(
            HISTORY_COMMIT_TYPES.SAVEPOINT,
            savePoint.changes,
            savePoint.state
        );
        // The last commit when the savepoint is made, which restoring it goes
        // back to.
        const relatedCommitId = this.commits.at(-1).id;
        let hasBeenRestored = false;
        return () => {
            if (hasBeenRestored) {
                return;
            }
            this.discard();
            const isLastCommit = relatedCommitId === this.commits.at(-1).id;
            const index = this.commits.findLastIndex((commit) => commit?.id === relatedCommitId);
            const commitsToRestore = this.commits.slice(index === -1 ? 1 : index + 1).reverse();
            /** @type { HistoryCommit[] } */
            const irreversibleCommits = [];
            for (const commitToRestore of commitsToRestore) {
                const isReversible = this.isCommitReversible(commitToRestore);
                // Savepoint restoration is used for previews, so keep focus on the
                // external UI (for example the color picker) while reverting the
                // underlying history commit.
                this.revertCommit(commitToRestore, {
                    ensureNewMutations: true,
                    restoreFocus: false,
                });
                this.revertStateProperties(commitToRestore);
                if (isReversible) {
                    this.discardedCommits.add(commitToRestore.id);
                } else {
                    irreversibleCommits.unshift(commitToRestore);
                }
            }
            // Re-apply every non reversible commit (typically collaborators commits).
            for (const irreversibleCommit of irreversibleCommits) {
                this.applyCommit(irreversibleCommit, {
                    ensureNewMutations: true,
                    restoreSelection: true,
                });
                this.applyStateProperties(irreversibleCommit);
            }
            if (!isLastCommit) {
                // Register the restoration as a new "restore" commit (prevent
                // undo).
                const restoreCommit = this.createCommit(HISTORY_COMMIT_TYPES.RESTORE, {
                    related_commit_id: relatedCommitId,
                });
                const toReplayedCommit = (commit) =>
                    this.getReplayedCommit(commit, restoreCommit.changes);
                restoreCommit.reverted_commits = commitsToRestore.map(toReplayedCommit);
                restoreCommit.reapplied_commits = irreversibleCommits.map(toReplayedCommit);
                this.appendCommit(restoreCommit);
            }
            hasBeenRestored = true;
            this.trigger("on_savepoint_restored_handlers", savePoint);
        };
    }

    /**
     * Return a object containing functions meant to preview, apply, and revert
     * an operation.
     *
     * @param { Function } operation
     * @returns { PreviewableOperation }
     */
    makePreviewableOperation(operation) {
        let revertOperation = () => {};

        return {
            preview: (...args) => {
                revertOperation();
                revertOperation = this.makeSavePoint();
                this.isPreviewing = true;
                this.trigger("on_will_preview_handlers");
                operation(...args);
                // todo: We should not add a commit on preview as it would send
                // unnecessary commits in collaboration and let the other peer
                // see what we preview.
                //
                // The operation should be similar to the 'commit' (normalize
                // etc...) hence the call to 'commit' (but we need to remove it
                // for the collaboration).
                this.commit();
            },
            commit: (...args) => {
                revertOperation();
                this.isPreviewing = false;
                operation(...args);
                this.commit();
            },
            revert: () => {
                revertOperation();
                revertOperation = () => {};
                this.isPreviewing = false;
            },
        };
    }

    /**
     * Return a object containing functions meant to preview, apply, and revert
     * an asynchronous operation.
     *
     * @param { Function } operation
     * @returns { PreviewableOperation }
     */
    makePreviewableAsyncOperation(operation) {
        let revertOperation = async () => {};

        return {
            preview: async (...args) => {
                await revertOperation();
                const { promise, resolve } = Promise.withResolvers();
                const revertSavePoint = this.makeSavePoint();
                revertOperation = async () => {
                    await promise;
                    revertSavePoint();
                };
                this.isPreviewing = true;
                this.trigger("on_will_preview_handlers");
                try {
                    await operation(...args);
                } catch (error) {
                    revertSavePoint();
                    throw error;
                } finally {
                    resolve();
                }
                if (this.isDestroyed) {
                    return;
                }
                // todo: We should not add a commit on preview as it would send
                // unnecessary commits in collaboration and let the other peer
                // see what we preview.
                //
                // The operation should be similar to the 'commit' (normalize
                // etc...) hence the call to 'commit' (but we need to remove it
                // for the collaboration).
                this.commit();
            },
            commit: async (...args) => {
                await revertOperation();
                this.isPreviewing = false;
                const revertSavePoint = this.makeSavePoint();
                try {
                    await operation(...args);
                } catch (error) {
                    revertSavePoint();
                    throw error;
                }
                if (this.isDestroyed) {
                    return;
                }
                this.commit();
            },
            revert: async () => {
                if (this.isDestroyed) {
                    return;
                }
                await revertOperation();
                revertOperation = () => {};
                this.isPreviewing = false;
            },
        };
    }

    /**
     * Return true if a preview is in progress, false otherwise.
     *
     * @returns { boolean }
     */
    getIsPreviewing() {
        return !!this.isPreviewing;
    }

    // =============
    // DOM Listeners
    // =============

    /**
     * @param { InputEvent } ev
     */
    onDocumentBeforeInput(ev) {
        if (this.editable.contains(ev.target)) {
            return;
        }
        if (["historyUndo", "historyRedo"].includes(ev.inputType)) {
            this._onKeyupResetContenteditableNodes.push(
                ...this.editable.querySelectorAll("[contenteditable=true]")
            );
            if (this.editable.getAttribute("contenteditable") === "true") {
                this._onKeyupResetContenteditableNodes.push(this.editable);
            }

            for (const node of this._onKeyupResetContenteditableNodes) {
                node.setAttribute("contenteditable", false);
            }
        }
    }

    /**
     * @param { InputEvent } ev
     */
    onDocumentInput(ev) {
        if (
            ["historyUndo", "historyRedo"].includes(ev.inputType) &&
            this._onKeyupResetContenteditableNodes.length
        ) {
            for (const node of this._onKeyupResetContenteditableNodes) {
                node.setAttribute("contenteditable", true);
            }
            this._onKeyupResetContenteditableNodes = [];
        }
    }
}

/**
 * @typedef { string } HistoryCommitId
 * @typedef { typeof HISTORY_COMMIT_TYPES[keyof typeof HISTORY_COMMIT_TYPES] } HistoryCommitType
 * @typedef { Exclude<HistoryCommitType, "savePoint" | "stash"> } WritableHistoryCommitType
 */
/**
 * The changes of a commit: the data of its changes properties, which applying
 * the commit applies. A redo commit holds the changes of the commit that its
 * undo commit reverts, which it applies again; an undo or restore commit holds
 * the commits it reverts and reapplies apart from its changes. For the
 * properties whose plugin staged what replaying their data changed, such as
 * the DOM mutations, a commit created by the history holds that instead.
 *
 * @typedef { { [Id in HistoryChangesId]?: HistoryChanges[Id][] } } HistoryCommitChanges
 */
/**
 * A commit as an undo or restore commit holds it: the changes the history
 * replays and, for an undo or restore commit, the commits it reverts and
 * reapplies.
 *
 * @typedef { {
 *   changes: HistoryCommitChanges,
 *   reverted_commits?: HistoryReplayedCommit[],
 *   reapplied_commits?: HistoryReplayedCommit[],
 * } } HistoryReplayedCommit
 */
/**
 * What the history records of a commit when it writes it: the commit before
 * it, the commit that an undo, redo or restore commit replays, when it was
 * made, and whether it can be undone together with the commits next to it.
 *
 * @template { HistoryCommitType } [T=WritableHistoryCommitType]
 * @typedef { {
 *   timestamp?: number,
 *   previous_commit_id?: HistoryCommitId,
 * } & (
 *   T extends "savePoint" | "restore" | "stash"
 *     ? {}
 *     : { is_batchable: boolean }
 * ) & (
 *   T extends "standard" | "stash" | "savePoint"
 *     ? {}
 *     : { related_commit_id: HistoryCommitId }
 * ) } HistoryCommitHeaders<T>
 */
/**
 * @typedef { { [Id in HistoryStateId]?: HistoryState[Id] } } HistoryCommitState
 */

/**
 * @template { HistoryCommitType } [T=WritableHistoryCommitType]
 */
export class HistoryCommit {
    /**
     * @param { Object } [params = {}]
     * @param { HistoryCommitId } [params.id = this.generateId()]
     * @param { T } [params.type = HISTORY_COMMIT_TYPES.STANDARD]
     * @param { HistoryCommitHeaders<T> } [params.headers = {}]
     * @param { HistoryCommitChanges } [params.changes = {}]
     * @param { HistoryCommitState } [params.state = {}]
     */
    constructor({
        id = this.generateId(),
        type = HISTORY_COMMIT_TYPES.STANDARD,
        headers = {},
        changes = {},
        state = {},
    } = {}) {
        /** @type { HistoryCommitId } */
        this.id = id;
        /** @type { T } */
        this.type = type;
        /** @type { HistoryCommitHeaders<T> } */
        this.headers = headers;
        /** @type { HistoryCommitChanges } */
        this.changes = changes;
        /** @type { HistoryCommitState } */
        this.state = state;
        if (type === HISTORY_COMMIT_TYPES.UNDO || type === HISTORY_COMMIT_TYPES.RESTORE) {
            /** @type { HistoryReplayedCommit[] } The commits it reverts, last first. */
            this.reverted_commits = [];
        }
        if (type === HISTORY_COMMIT_TYPES.RESTORE) {
            /** @type { HistoryReplayedCommit[] } The commits it reapplies, in order. */
            this.reapplied_commits = [];
        }
    }

    /**
     * @returns { HistoryCommitId }
     */
    generateId() {
        // No need for secure random number.
        return Math.floor(Math.random() * Math.pow(2, 52)).toString();
    }
}
