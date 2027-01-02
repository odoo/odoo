/**
 * The blockdom functions a compiled template uses to build its blocks.
 */
export interface TemplateBlockDom {
	text(value: string): any;
	createBlock(template: string): (data?: any[], children?: any[]) => any;
	list(children: any[]): any;
	multi(children: any[]): any;
	html(value: string): any;
	toggler(key: string, child: any): any;
}
/**
 * The helpers a compiled template calls at render time.
 */
export interface TemplateHelpers {
	__globals__: object;
	zero: symbol;
	OwlError: new (message?: string) => Error;
	withDefault(value: any, defaultValue: any): any;
	withKey(elem: any, key: string): any;
	prepareList(collection: any): [
		any[],
		any[],
		number,
		undefined[]
	];
	toNumber(value: string): number | string;
	LazyValue: new (fn: any, ctx: any, component: any, node: any, key: any) => {
		evaluate(): any;
	};
	safeOutput(value: any, defaultValue?: any): any;
	markRaw<T extends object>(value: T): T;
	createCatcher(eventsSpec: Record<string, number>): (child: any, handlers: any[]) => any;
	callHandler(fn: any, ctx: any, ev: Event): void;
	modelExpr(value: any): any;
	createRef(ref: any, node: any): (el: any, previousEl: any) => void;
	toComputed(node: any, cacheKey: string, fn: (captures: any[]) => any, captures?: any[]): any;
	callTemplate(name: string, owner: any, app: any, ctx: any, parent: any, key: string): any;
	callSlot(ctx: any, parent: any, key: string, name: string, dynamic: boolean, extra: any, defaultContent?: (ctx: any, node: any, key: string) => any): any;
	createComponent(app: any, name: string | null, isStatic: boolean, hasSlotsProp: boolean, hasDynamicPropList: boolean, propList: string[]): (props: any, key: string, node: any, parent: any, C: any) => any;
}
export type CustomDirectives = Record<string, (node: Element, value: string, modifier: string[]) => void>;
export type Template = (context: any, vnode: any, key?: string) => any;
export type TemplateFunction = (app: any, bdom: TemplateBlockDom, helpers: TemplateHelpers) => Template;
declare class VToggler {
	key: string;
	child: VNode;
	parentEl?: HTMLElement | undefined;
	constructor(key: string, child: VNode);
	mount(parent: HTMLElement, afterNode: Node | null): void;
	moveBeforeDOMNode(node: Node | null, parent?: HTMLElement): void;
	moveBeforeVNode(other: VToggler | null, afterNode: Node | null): void;
	patch(other: VToggler, withBeforeRemove: boolean): void;
	beforeRemove(): void;
	remove(): void;
	firstNode(): Node | undefined;
	toString(): string;
}
declare function toggler(key: string, child: VNode): VNode<VToggler>;
export type BlockType = (data?: any[], children?: VNode[]) => VNode;
declare function createBlock(str: string): BlockType;
declare class VList {
	children: VNode[];
	anchor: Node | undefined;
	parentEl?: HTMLElement | undefined;
	isOnlyChild?: boolean | undefined;
	constructor(children: VNode[]);
	mount(parent: HTMLElement, afterNode: Node | null): void;
	moveBeforeDOMNode(node: Node | null, parent?: HTMLElement | undefined): void;
	moveBeforeVNode(other: VList | null, afterNode: Node | null): void;
	patch(other: VList, withBeforeRemove: boolean): void;
	beforeRemove(): void;
	remove(): void;
	firstNode(): Node | undefined;
	toString(): string;
}
declare function list(children: VNode[]): VNode<VList>;
declare class VMulti {
	children: (VNode | undefined)[];
	anchors?: Node[] | undefined;
	parentEl?: HTMLElement | undefined;
	isOnlyChild?: boolean | undefined;
	constructor(children: (VNode | undefined)[]);
	mount(parent: HTMLElement, afterNode: Node | null): void;
	moveBeforeDOMNode(node: Node | null, parent?: HTMLElement | undefined): void;
	moveBeforeVNode(other: VMulti | null, afterNode: Node | null): void;
	patch(other: VMulti, withBeforeRemove: boolean): void;
	beforeRemove(): void;
	remove(): void;
	firstNode(): Node | undefined;
	toString(): string;
}
declare function multi(children: (VNode | undefined)[]): VNode<VMulti>;
declare class VText {
	text: string | String;
	parentEl?: HTMLElement | undefined;
	el?: any;
	constructor(text: string | String);
	mount(parent: HTMLElement, afterNode: Node | null): void;
	moveBeforeDOMNode(node: Node | null, parent?: HTMLElement | undefined): void;
	moveBeforeVNode(other: VText | null, afterNode: Node | null): void;
	beforeRemove(): void;
	remove(): void;
	firstNode(): Node;
	patch(other: VText): void;
	toString(): string | String;
}
declare function text(str: string | String): VNode<VText>;
declare class VHtml {
	html: string;
	parentEl?: HTMLElement | undefined;
	content: ChildNode[];
	constructor(html: string);
	mount(parent: HTMLElement, afterNode: Node | null): void;
	moveBeforeDOMNode(node: Node | null, parent?: HTMLElement | undefined): void;
	moveBeforeVNode(other: VHtml | null, afterNode: Node | null): void;
	patch(other: VHtml): void;
	beforeRemove(): void;
	remove(): void;
	firstNode(): Node;
	toString(): string;
}
declare function html(str: string): VNode<VHtml>;
export type MountTarget = HTMLElement | ShadowRoot;
export interface VNode<T = any> {
	mount(parent: MountTarget, afterNode: Node | null): void;
	moveBeforeDOMNode(node: Node | null, parent?: MountTarget): void;
	moveBeforeVNode(other: T | null, afterNode: Node | null): void;
	patch(other: T, withBeforeRemove: boolean): void;
	beforeRemove(): void;
	remove(): void;
	firstNode(): Node | undefined;
	el?: undefined | HTMLElement | Text;
	parentEl?: undefined | HTMLElement;
	isOnlyChild?: boolean | undefined;
	key?: any;
}
export type BDom = VNode<any>;
declare function mount(vnode: VNode, fixture: MountTarget, afterNode?: Node | null): void;
declare function patch(vnode1: VNode, vnode2: VNode, withBeforeRemove?: boolean): void;
declare function remove(vnode: VNode, withBeforeRemove?: boolean): void;
export declare class OwlError extends Error {
	cause?: any;
}
export declare const STATUS: {
	readonly NEW: 0;
	readonly MOUNTED: 1;
	readonly DESTROYED: 2;
};
export type StatusValue = (typeof STATUS)[keyof typeof STATUS];
export type Callback = (...args: any[]) => void;
/**
 * Creates a batched version of a callback so that all calls to it in the same
 * microtick will only call the original callback once.
 *
 * @param callback the callback to batch
 * @returns a batched version of the original callback
 */
export declare function batched(callback: Callback): Callback;
export interface ReactiveValue<TRead, TWrite = TRead> {
	(): TRead;
	/**
	 * Update the value of the reactive with a new value. If the new value is different
	 * from the previous values, all computations that depends on this reactive will
	 * be invalidated, and effects will rerun.
	 *
	 * Absent on a read-only reactive value: read-only is checked by the absence of `set`.
	 */
	set?(nextValue: TWrite): void;
}
export interface WritableReactiveValue<TRead, TWrite = TRead> extends ReactiveValue<TRead, TWrite> {
	set(nextValue: TWrite): void;
}
/**
 * The `equals` option accepted by `signal` and `computed`: a custom equality
 * used to decide whether a new value should notify observers. Defaults to
 * `Object.is`. Pass `false` to disable the check entirely (every write or
 * recompute notifies, even with an identical value — useful for values that
 * are mutated in place). The function receives (previous, next) and runs
 * untracked: it can safely read reactive values without subscribing to them.
 */
export type Equals<T> = false | ((a: T, b: T) => boolean);
export interface Atom<T = any> {
	observers: Set<ComputationAtom>;
	value: T;
}
export interface ComputationAtom<T = any> extends Atom<T> {
	compute: () => T;
	sources: Set<Atom>;
	flags: number;
}
export declare function untrack<T>(fn: (...args: any[]) => T): T;
export type Constructor<T = any> = {
	new (...args: any[]): T;
};
export declare const hasDefault: unique symbol;
export type DefaultBrand<T> = {
	[hasDefault]: T;
};
export type WithDefault<T> = T & DefaultBrand<T> & {
	static(): Static<T & DefaultBrand<T>>;
};
export declare const isOptional: unique symbol;
export type OptionalBrand<T> = {
	[isOptional]: T;
};
export type Optional<T> = T & OptionalBrand<T> & {
	static(): Static<T & OptionalBrand<T>>;
};
export declare const isStatic: unique symbol;
export type StaticBrand<T> = {
	[isStatic]: T;
};
export type Static<T> = T & StaticBrand<T> & {
	optional(): Optional<T & StaticBrand<T>>;
	optional(value: DefaultValue<T>): WithDefault<T & StaticBrand<T>>;
};
export type DefaultValue<T> = T extends Function ? () => T : T | (() => T);
export declare const isPromotable: unique symbol;
export type Promotable<T> = {
	[isPromotable]: T;
};
export declare const typeBrand: unique symbol;
export type Type<T> = T & {
	[typeBrand]: T;
	/**
	 * Marks the type as optional: `undefined` passes validation, and an object
	 * key with an optional type may be omitted.
	 */
	optional(): Optional<T>;
	/**
	 * Marks the type as optional, with a default value to fill it: the reader
	 * of the value always gets one (the default replaces an omitted value). The
	 * default can be given as a factory (`() => value`), which is called once
	 * per consumer, so mutable defaults ([], {}) are not shared. A default for
	 * a function type must use the factory form.
	 */
	optional(value: DefaultValue<T>): WithDefault<T>;
	/**
	 * Marks the type as static: props read such a key once and keep it. Only
	 * meaningful at the top level of a prop declaration.
	 */
	static(): Static<T>;
	type: T;
};
/**
 * A {@link Type} that also carries the object shape it was built from, exposed
 * through `toShape()`: `t.object`/`t.strictObject` return their own shape, and
 * `t.and` merges the shapes of the members that have one. The shape is the
 * `{ key: type }` map (with `.optional()` brands intact), so it can be reused —
 * most notably to drive component props: `useProps(schema.toShape())`.
 */
export type ShapeType<Shape, T> = Type<T> & {
	toShape(): Shape;
};
export type MemberShape<M> = M extends {
	toShape(): infer S;
} ? S : never;
export type MergedShape<T extends any[]> = UnionToIntersection<MemberShape<T[number]>>;
export type IsAny<T> = 0 extends 1 & T ? true : false;
export type HasDefault<T> = IsAny<T> extends true ? false : T extends {
	[hasDefault]: any;
} ? true : false;
export type IsOptional<T> = IsAny<T> extends true ? false : T extends {
	[isOptional]: any;
} ? true : false;
export type StripDefault<T> = T extends {
	[hasDefault]: infer U;
} ? U : T;
export type StripOptional<T> = T extends {
	[isOptional]: infer U;
} ? U | undefined : T;
export type StripStatic<T> = T extends {
	[isStatic]: infer U;
} ? U : T;
export type StripType<T> = T extends {
	[typeBrand]: infer U;
} ? U : T;
export type StripBrands<T> = StripType<StripStatic<StripDefault<StripOptional<T>>>>;
export type StripBrandsAll<T extends any[]> = {
	[K in keyof T]: StripBrands<T[K]>;
};
export type GetOptionalEntries<T> = {
	[K in keyof T as IsOptional<T[K]> extends true ? K : HasDefault<T[K]> extends true ? K : never]?: StripBrands<T[K]>;
};
export type GetRequiredEntries<T> = {
	[K in keyof T as IsOptional<T[K]> extends true ? never : HasDefault<T[K]> extends true ? never : K]: StripBrands<T[K]>;
};
export type PrettifyShape<T> = T extends Function ? T : {
	[K in keyof T]: T[K];
};
export type ResolveOptionalEntries<T> = PrettifyShape<GetRequiredEntries<T> & GetOptionalEntries<T>>;
export type Not<B extends boolean> = B extends true ? false : true;
export type IsPromotable<T> = IsAny<T> extends true ? false : T extends Promotable<any> ? true : false;
export type PromotedValue<T> = T extends Promotable<infer U> ? U : never;
export type IsAbsentForReader<T> = IsOptional<T> extends true ? Not<IsPromotable<T>> : false;
export type IsOmittable<T> = IsOptional<T> extends true ? true : HasDefault<T>;
export type ReaderValue<T> = IsPromotable<T> extends true ? IsOptional<T> extends true ? ReactiveValue<PromotedValue<T> | undefined> : StripBrands<T> : StripBrands<T>;
export type ParentValue<T> = IsPromotable<T> extends true ? StripBrands<T> | PromotedValue<T> : StripBrands<T>;
export type ResolveReaderObjectType<T> = PrettifyShape<{
	[K in keyof T as IsAbsentForReader<T[K]> extends true ? never : K]: ReaderValue<T[K]>;
} & {
	[K in keyof T as IsAbsentForReader<T[K]> extends true ? K : never]?: StripBrands<T[K]>;
}>;
export type ResolveParentObjectType<T> = PrettifyShape<{
	[K in keyof T as IsOmittable<T[K]> extends true ? never : K]: ParentValue<T[K]>;
} & {
	[K in keyof T as IsOmittable<T[K]> extends true ? K : never]?: ParentValue<T[K]>;
}>;
export type KeyedObject<K extends string[]> = {
	[P in K[number]]: any;
};
export type ResolveShapedObject<T extends {}> = PrettifyShape<ResolveOptionalEntries<T>>;
export type ResolveObjectType<T extends {}> = ResolveShapedObject<T extends string[] ? KeyedObject<T> : T>;
export type UnionToIntersection<U> = (U extends any ? (_: U) => any : never) extends (_: infer I) => void ? I : never;
/**
 * Returns the default value factory attached to a type by `.optional(value)`,
 * if any. This is how consumers (props, config, ...) resolve defaults at
 * runtime: validation only runs in dev mode, so defaults are metadata on the
 * schema, not a validation side-effect.
 */
export declare function getDefault(type: any): (() => any) | undefined;
/**
 * Returns `value` with defaults from the schema filled in, at any depth: a
 * default fires when the value at its schema position is `undefined`. The
 * input is never mutated; objects are copied along the changed paths only, so
 * if nothing is filled in, `value` is returned as is.
 *
 * Note that this only recurses through object shapes, tuples, arrays and
 * intersections: other types expose nothing to walk.
 */
export declare function applyDefaults<T>(value: unknown, type: T): StripBrands<T>;
declare function anyType(): Type<any>;
declare function booleanType(): Type<boolean>;
declare function numberType<T extends number = number>(): Type<T>;
declare function stringType<T extends string = string>(): Type<T>;
declare function arrayType(): Type<any[]>;
declare function arrayType<T>(): Type<T[]>;
declare function arrayType<T>(elementType: T): Type<StripBrands<T>[]>;
declare function constructorType<T extends Constructor>(constructor: T): Type<T>;
declare function customValidator<T>(type: T, validator: (value: StripBrands<T>) => boolean, errorMessage?: string): Type<StripBrands<T>>;
declare function functionType(): Type<(...parameters: any[]) => any>;
declare function functionType<const P extends unknown[]>(parameters: P): Type<(...parameters: StripBrandsAll<P>) => void>;
declare function functionType<const P extends unknown[], R>(): Type<(...parameters: P) => R>;
declare function functionType<const P extends unknown[], R>(parameters: P, result: R): Type<(...parameters: StripBrandsAll<P>) => StripBrands<R>>;
declare function instanceType<T extends Constructor>(constructor: T): Type<InstanceType<T>>;
declare function intersection<T extends any[]>(types: T): ShapeType<MergedShape<T>, UnionToIntersection<StripBrands<T[number]>>>;
export type LiteralTypes = number | string | boolean | null | undefined;
declare function literalType<const T extends LiteralTypes>(literal: T): Type<T>;
declare function literalSelection<const T extends LiteralTypes>(literals: T[]): Type<T>;
declare function objectType(): ShapeType<Record<string, any>, Record<string, any>>;
declare function objectType<const Keys extends string[]>(keys: Keys): ShapeType<Keys, ResolveOptionalEntries<KeyedObject<Keys>>>;
declare function objectType<Shape extends {}>(): ShapeType<Shape, ResolveOptionalEntries<Shape>>;
declare function objectType<Shape extends {}>(shape: Shape): ShapeType<Shape, ResolveOptionalEntries<Shape>>;
declare function strictObjectType<const Keys extends string[]>(keys: Keys): ShapeType<Keys, ResolveOptionalEntries<KeyedObject<Keys>>>;
declare function strictObjectType<Shape extends {}>(shape: Shape): ShapeType<Shape, ResolveOptionalEntries<Shape>>;
declare function promiseType(): Type<Promise<void>>;
declare function promiseType<T>(type: T): Type<Promise<StripBrands<T>>>;
declare function recordType(): Type<Record<PropertyKey, any>>;
declare function recordType<V>(valueType: V): Type<Record<PropertyKey, StripBrands<V>>>;
declare function setType(): Type<Set<any>>;
declare function setType<V>(): Type<Set<V>>;
declare function setType<V>(valueType: V): Type<Set<StripBrands<V>>>;
declare function mapType(): Type<Map<any, any>>;
declare function mapType<K, V>(): Type<Map<K, V>>;
declare function mapType<K extends {}, V extends {}>(keyType: K, valueType: V): Type<Map<StripBrands<K>, StripBrands<V>>>;
declare function tuple<const T extends unknown[]>(types: T): Type<StripBrandsAll<T>>;
declare function union<T extends unknown[]>(types: T): Type<StripBrands<T[number]>>;
export type NoStatic = {
	static: never;
};
export type NotASignal<V> = V extends Function ? V & {
	set?: never;
} : V;
export type ReadonlySignalType<T> = {
	optional(): Optional<ReactiveValue<T>> & Promotable<T> & NoStatic;
	optional(value: NotASignal<DefaultValue<T>> | (() => ReactiveValue<T>)): WithDefault<ReactiveValue<T>> & Promotable<T> & NoStatic;
} & Type<ReactiveValue<T>> & Promotable<T> & NoStatic;
declare function reactiveValueType(): ReadonlySignalType<any>;
declare function reactiveValueType<T>(): ReadonlySignalType<T>;
declare function reactiveValueType<T>(type: T): ReadonlySignalType<StripBrands<T>>;
declare function reactiveValueType<T>(type: T, options: {
	settable: true;
}): Type<WritableReactiveValue<StripBrands<T>>>;
declare function ref(): Type<HTMLElement | null>;
declare function ref<T extends Constructor<HTMLElement>>(type: T): Type<InstanceType<T> | null>;
declare const types: {
	and: typeof intersection;
	any: typeof anyType;
	array: typeof arrayType;
	boolean: typeof booleanType;
	constructor: typeof constructorType;
	customValidator: typeof customValidator;
	function: typeof functionType;
	instanceOf: typeof instanceType;
	literal: typeof literalType;
	map: typeof mapType;
	number: typeof numberType;
	object: typeof objectType;
	or: typeof union;
	promise: typeof promiseType;
	record: typeof recordType;
	ref: typeof ref;
	selection: typeof literalSelection;
	set: typeof setType;
	signal: typeof reactiveValueType;
	strictObject: typeof strictObjectType;
	string: typeof stringType;
	tuple: typeof tuple;
};
export interface ResourceOptions<T> {
	name?: string;
	validation?: T;
}
export interface ResourceAddOptions {
	sequence?: number;
}
export type Item<T> = StripBrands<T>;
export declare class Resource<T> {
	private _items;
	private _name?;
	private _validation?;
	constructor(options?: ResourceOptions<T>);
	items: ReactiveValue<Item<T>[]>;
	add(item: Item<T>, options?: ResourceAddOptions): Resource<T>;
	delete(item: Item<T>): Resource<T>;
	clear(): void;
	has(item: Item<T>): boolean;
	use(item: Item<T>, options?: ResourceAddOptions): Resource<T>;
}
export interface PluginConstructor {
	new (...args: any[]): Plugin$1;
	id: string;
	sequence: number;
	/**
	 * Optional factory producing a specialized view of the plugin for a
	 * consumer scope. When defined, `usePlugin` returns
	 * `scoped(plugin, scope)` instead of the plugin itself, where `scope` is
	 * the caller's scope (a component node or a plugin manager). Typical use:
	 * wrap async methods with `scope.run` so their results are guarded by the
	 * consumer's lifetime, and expose the raw instance as an escape hatch:
	 *
	 * ```ts
	 * class ORM extends Plugin {
	 *   static scoped(self: ORM, scope: Scope): ORM {
	 *     return Object.assign(Object.create(self), {
	 *       read: scope.run.bind(scope, self.read),
	 *     });
	 *   }
	 *   unscoped = this;
	 *   read = async (...) => { ... };
	 * }
	 * ```
	 *
	 * Called once per `usePlugin` call — the returned view is not cached.
	 * It is a static (not an instance method) so the scoped view, usually
	 * created with `Object.create(plugin)`, does not inherit it.
	 */
	scoped?(plugin: any, scope: Scope): object;
}
declare class Plugin$1 {
	private static _shadowId;
	static get id(): string;
	static set id(shadowId: string);
	static sequence: number;
	setup(): void;
}
export interface PluginManagerOptions {
	parent?: PluginManager | null;
	config?: Record<string, any>;
}
declare class PluginManager extends Scope {
	config: Record<string, any>;
	plugins: Record<string, Plugin$1>;
	ready: Promise<void>;
	private hasPendingReady;
	constructor(app: ScopeApp, options?: PluginManagerOptions);
	destroy(): void;
	getPluginById<T extends Plugin$1>(id: string): T | null;
	getPlugin<T extends PluginConstructor>(pluginConstructor: T): InstanceType<T> | null;
	startPlugin<T extends PluginConstructor>(pluginConstructor: T): InstanceType<T> | null;
	startPlugins(pluginConstructors: PluginConstructor[]): void;
}
/**
 * Returns the active scope. Throws if no scope is active — use this inside
 * hooks and setup functions where the caller is expected to be in a scope.
 */
export declare function useScope(): Scope;
/**
 * What core needs from the application a scope belongs to.
 */
export interface ScopeApp {
	readonly pluginManager?: PluginManager;
	readonly dev?: boolean;
}
export declare abstract class Scope {
	app: ScopeApp;
	pluginManager: PluginManager;
	status: StatusValue;
	computations: ComputationAtom[];
	willStart: Array<() => any>;
	private _controller;
	private _destroyCbs;
	constructor(app: ScopeApp);
	/**
	 * Pushes this scope on the stack for the duration of `fn`, invoking it with
	 * the given arguments. Any code executed synchronously inside `fn` can reach
	 * this scope via `useScope()`.
	 *
	 * If the scope is already dead when `run` is called, it throws an
	 * `OwlError` (a programming error — nothing should schedule work in a
	 * destroyed scope). This is deliberately *not* an AbortError.
	 *
	 * If `fn` returns a promise, `run` guards the await with the scope's
	 * lifetime: the returned promise rejects with an AbortError if the scope
	 * dies during the await. AbortError is part of the normal async workflow,
	 * unlike the up-front OwlError above. This does not allocate an
	 * AbortController — status checks are sufficient for guarding between awaits.
	 */
	run<Args extends any[], T>(fn: (...args: Args) => T, ...args: Args): T;
	private _guard;
	/**
	 * An AbortSignal tied to this scope's lifetime. If the scope is already
	 * dead, returns a pre-aborted signal. Lazily allocates an AbortController
	 * on first access.
	 */
	get abortSignal(): AbortSignal;
	/**
	 * Returns true once the scope has been destroyed, i.e. `finalize` has run:
	 * the abort signal is aborted, onDestroy callbacks have executed and
	 * computations are disposed.
	 */
	isDestroyed(): boolean;
	/**
	 * Registers a callback to run when the scope is destroyed. If the scope is
	 * already destroyed, the callback is invoked immediately.
	 */
	onDestroy(cb: () => void): void;
	/**
	 * Aborts the scope's signal, runs all registered onDestroy callbacks in
	 * reverse registration order, disposes any computations attached to this
	 * scope, and transitions status to DESTROYED. Callbacks run *before* the
	 * status transition so they can still observe the pre-destroyed state
	 * (matching the prior onWillDestroy contract). Errors in callbacks are
	 * routed to `reportError`.
	 */
	finalize(reportError: (e: unknown) => void): void;
	/**
	 * Wrapper applied to lifecycle callbacks before they are stored. The base
	 * implementation prepends the scope as the first argument, so every
	 * lifecycle callback receives the scope it was registered in.
	 * ComponentNode overrides to additionally bind `this` to the component and,
	 * in dev mode, to rename the bound function so the hook shows up as
	 * `ComponentName.hookName` in stack traces.
	 */
	decorate(fn: Function, _hookName: string): Function;
}
/**
 * Returns the scope currently active on the stack, or null if none. Prefer
 * `useScope()` in hook-like code that expects to be called inside a scope;
 * reach for `getScope()` only when the absence of a scope is meaningful.
 */
export declare function getScope(): Scope | null;
export type Target = object;
export type Reactive<T extends Target> = T;
/**
 * Mark an object or array so that it is ignored by the reactivity system
 *
 * @param value the value to mark
 * @returns the object itself
 */
export declare function markRaw<T extends Target>(value: T): T;
/**
 * Given a proxy objet, return the raw (non proxy) underlying object
 *
 * @param value a proxy value
 * @returns the underlying value
 */
export declare function toRaw<T extends Target, U extends Reactive<T>>(value: U | T): T;
/**
 * Wraps an object so it behaves like a signal, but with the familiar
 * property-access API: instead of `count()` / `count.set(n)`, you write
 * `state.count` and `state.count = n`. Reading and writing the proxy
 * transparently looks and feels like reading and writing the original object.
 *
 * Reactivity is nested: reading a property that holds another object/array
 * returns a proxy for that value too, recursively. Arrays, Maps, Sets, and
 * WeakMaps are also wrapped, so `state.items.push(x)` or `state.map.set(k, v)`
 * notify subscribers the same way property writes do.
 *
 * Subscriptions are only created when a read happens *while a computation is
 * active* — i.e. inside a component's render, or inside an `effect`,
 * `computed`, or `asyncComputed`. Reading the proxy from a plain function
 * with no surrounding computation just returns the value without subscribing
 * anything.
 *
 * @param target the object to make reactive
 * @returns a proxy that tracks reads/writes against `target`
 */
export declare function proxy<T extends Target>(target: T): T;
export interface Signal<T> extends ReactiveValue<T> {
	/**
	 * Update the value of the signal with a new value. If the new value is different
	 * from the previous values, all computations that depends on this signal will
	 * be invalidated, and effects will rerun.
	 */
	set(nextValue: T): void;
}
export interface SignalOptions<TValue, TElem = TValue> {
	type?: TElem;
	/** Custom equality used by `set` to decide whether to notify (see Equals). */
	equals?: Equals<TValue>;
}
declare function triggerSignal(value: ReactiveValue<any, any>): void;
declare function signalRef(): Signal<HTMLElement | null>;
declare function signalRef<T extends Constructor<HTMLElement>>(type: T): Signal<InstanceType<T> | null>;
declare function signalArray<T>(): Signal<T[]>;
declare function signalArray<T>(initialValue: T[], options?: {
	equals?: Equals<T[]>;
}): Signal<T[]>;
declare function signalArray<T>(initialValue: NoInfer<T>[], options: SignalOptions<T[], T>): Signal<T[]>;
declare function signalObject<T extends Record<PropertyKey, any>>(): Signal<T>;
declare function signalObject<T extends Record<PropertyKey, any>>(initialValue: T, options?: {
	equals?: Equals<T>;
}): Signal<T>;
declare function signalObject<T extends Record<PropertyKey, any>>(initialValue: NoInfer<T>, options: SignalOptions<T>): Signal<T>;
export interface MapSignalOptions<K, V> {
	name?: string;
	keyType?: K;
	valueType?: V;
	/** Custom equality used by `set` to decide whether to notify (see Equals). */
	equals?: Equals<Map<K, V>>;
}
declare function signalMap<K, V>(): Signal<Map<K, V>>;
declare function signalMap<K, V>(initialValue: Map<K, V>, options?: {
	name?: string;
	equals?: Equals<Map<K, V>>;
}): Signal<Map<K, V>>;
declare function signalMap<K, V>(initialValue: NoInfer<Map<K, V>>, options: MapSignalOptions<K, V>): Signal<Map<K, V>>;
declare function signalSet<T>(): Signal<Set<T>>;
declare function signalSet<T>(initialValue: Set<T>, options?: {
	equals?: Equals<Set<T>>;
}): Signal<Set<T>>;
declare function signalSet<T>(initialValue: Set<NoInfer<T>>, options: SignalOptions<Set<T>, T>): Signal<Set<T>>;
export declare function signal<T>(value: T, options?: {
	equals?: Equals<T>;
}): Signal<T>;
export declare function signal<T>(value: NoInfer<T>, options: SignalOptions<T>): Signal<T>;
export declare namespace signal {
	var trigger: typeof triggerSignal;
	var ref: typeof signalRef;
	var Array: typeof signalArray;
	var Map: typeof signalMap;
	var Object: typeof signalObject;
	var Set: typeof signalSet;
}
export interface ComputedOptions<TRead, TWrite = TRead> {
	set?(value: TWrite): void;
	/**
	 * Custom equality used after a recompute to decide whether observers should
	 * be notified (see Equals). Useful when the getter builds a fresh object
	 * each time (e.g. a filtered array): with a structural equality such as
	 * `shallowEqual`, an equal result stops the propagation.
	 */
	equals?: Equals<TRead>;
}
export declare function computed<TRead, TWrite = TRead>(getter: () => TRead, options: ComputedOptions<TRead, TWrite> & {
	set(value: TWrite): void;
}): WritableReactiveValue<TRead, TWrite>;
export declare function computed<TRead>(getter: () => TRead, options?: ComputedOptions<TRead, never>): ReactiveValue<TRead, never>;
export declare function effect<T>(fn: () => T): () => void;
/**
 * Like `effect`, but re-runs synchronously, as part of the write that
 * invalidated it, instead of being batched in a microtask. An immediate effect
 * reading two signals runs once per write and sees the intermediate state, so
 * prefer `effect` unless the synchronous timing is the point.
 */
export declare function immediateEffect<T>(fn: () => T): () => void;
export interface AsyncComputedContext {
	readonly abortSignal: AbortSignal;
}
export interface AsyncComputedOptions<T> {
	initial?: T;
	/**
	 * Custom equality for the resolved value (see Equals): a fetch resolving to
	 * an equal value does not notify observers. Note that the previous value is
	 * `undefined` before the first resolution when no `initial` is given.
	 */
	equals?: Equals<T | undefined>;
}
export interface AsyncComputed<T> {
	(): T | undefined;
	loading(): boolean;
	error(): Error | null;
	/**
	 * Re-runs the fetcher, even if no dependency changed. The re-run itself is
	 * batched like any other effect, but it counts as in flight right away: the
	 * returned promise (same as `currentPromise()`) resolves once it settles.
	 */
	refresh(): Promise<void>;
	dispose(): void;
	/**
	 * Returns a promise that resolves as soon as no run is in flight: if a run
	 * is currently running it resolves once that run (or any run that supersedes
	 * it) settles, otherwise it resolves immediately. It never rejects — fetcher
	 * errors are surfaced through `error()`. Handy to await the value in
	 * `onWillStart`: `onWillStart(() => data.currentPromise())`.
	 */
	currentPromise(): Promise<void>;
}
/**
 * @experimental The exact API is subject to change in future versions.
 */
export declare function asyncComputed<T>(fetcher: (ctx: AsyncComputedContext) => Promise<T>, options?: AsyncComputedOptions<T>): AsyncComputed<T>;
export interface ValidationIssue {
	message: string;
	path?: string;
	received?: any;
	[K: string]: any;
}
export declare function assertType(value: any, validation: any, errorMessage?: string): void;
export declare function validateType(value: any, validation: any): ValidationIssue[];
export interface RegistryOptions<T> {
	name?: string;
	validation?: T;
}
export interface RegistryAddOptions extends ResourceAddOptions {
	force?: boolean;
}
type Item$1<T> = StripBrands<T>;
export declare class Registry<T> {
	private _map;
	private _name;
	private _validation?;
	constructor(options?: RegistryOptions<T>);
	entries: ReactiveValue<[
		string,
		Item$1<T>
	][]>;
	items: ReactiveValue<Item$1<T>[]>;
	addById<U extends {
		id: string;
	} & Item$1<T>>(item: U, options?: RegistryAddOptions): Registry<T>;
	add(key: string, value: Item$1<T>, options?: RegistryAddOptions): Registry<T>;
	get(key: string, defaultValue?: Item$1<T>): Item$1<T>;
	delete(key: string): Registry<T>;
	clear(): void;
	has(key: string): boolean;
	use(key: string, value: Item$1<T>, options?: RegistryAddOptions): Registry<T>;
	useById<U extends {
		id: string;
	} & Item$1<T>>(item: U, options?: RegistryAddOptions): Registry<T>;
}
/**
 * Creates a reactive effect bound to the surrounding component or plugin.
 * Equivalent to `onWillDestroy(effect(fn))`: the effect runs once immediately,
 * re-runs whenever any reactive value (signal, computed, proxy property) read
 * during its execution changes, and is disposed when the owning scope is
 * destroyed. If the callback returns a function, that function is called as
 * cleanup before each re-run and on disposal.
 */
export declare function useEffect(fn: Parameters<typeof effect>[0]): void;
/**
 * Same as `useEffect`, but creates an immediate effect: it re-runs
 * synchronously, as part of the write that invalidated it, instead of being
 * batched in a microtask. Equivalent to `onWillDestroy(immediateEffect(fn))`.
 */
export declare function useImmediateEffect(fn: Parameters<typeof immediateEffect>[0]): void;
export type Cleanup = (() => void) | void;
/**
 * Identity mapped type over a tuple. It keeps the type of each position when
 * `callback` is contextually typed, while preventing typescript from inferring
 * the dependency tuple from `callback`'s own (possibly shorter) parameter list.
 */
export type Args<T extends unknown[]> = {
	[K in keyof T]: T[K];
};
/**
 * Runs `callback` whenever the array returned by `dependencies` changes.
 * Contrary to `useEffect`, only the `dependencies` function is tracked:
 * reactive values read inside `callback` do not become dependencies, so the
 * callback cannot retrigger itself.
 *
 * The dependency array is compared with `shallowEqual`, so `callback` only
 * runs when one of the values it receives actually changed: with
 * `() => [count() > 10]`, `count` going from 2 to 3 does not run it.
 *
 * `dependencies` must return an array of values, which are spread as the
 * arguments of `callback`. As with `useEffect`, if `callback` returns a
 * function, that function is called as cleanup before the next run and when
 * the owning scope is destroyed.
 *
 * By default the callback also runs on the initial execution. Pass
 * `{ initialRun: false }` to only react to subsequent changes.
 *
 * Example — refetch a record whenever its id (a signal prop) changes, without
 * subscribing to everything `loadRecord` happens to read:
 *   useOnChange(
 *     () => [this.props.recordId()],
 *     (recordId) => {
 *       this.loadRecord(recordId);
 *     }
 *   );
 */
export declare function useOnChange<T extends unknown[]>(dependencies: () => [
	...T
], callback: (...args: Args<T>) => Cleanup, { initialRun }?: {
	initialRun?: boolean;
}): void;
/**
 * Adds an event listener to a target and automatically removes it when the
 * surrounding component or plugin is destroyed.
 *
 * `target` can be either an `EventTarget` (the listener is attached
 * immediately) or a `Signal<EventTarget | null>` such as a `t-ref` (the
 * listener is attached through a `useEffect` and re-attaches when the signal's
 * value changes; nothing is attached while the signal is null).
 *
 * The handler is not bound: it is passed as-is to `addEventListener`, so inside
 * it `this` is the event target, not the calling component. Wrap a method in an
 * arrow function (or bind it) if it relies on `this`.
 *
 * An event already being dispatched when the listener is attached is never
 * delivered to `handler` (see `currentEvent`).
 *
 * Example — close a menu when the user clicks anywhere on `window`:
 *   useListener(window, "click", () => this.close());
 */
export declare function useListener(target: EventTarget | Signal<EventTarget | null>, eventName: string, handler: EventListener, eventParams?: AddEventListenerOptions): void;
export declare function onWillStart(fn: (scope: Scope) => Promise<void> | void | any): void;
export declare function onWillDestroy(fn: (scope: Scope) => void | any): void;
export type PluginInstance<T extends PluginConstructor> = Omit<InstanceType<T>, "setup">;
export declare function usePlugin<T extends PluginConstructor>(pluginType: T): PluginInstance<T>;
export declare function useConfig<T = any>(key: string): T;
export declare function useConfig<T>(key: string, type: WithDefault<T>): T;
export declare function useConfig<T>(key: string, type: Optional<T>): T | undefined;
export declare function useConfig<T>(key: string, type: T): StripBrands<T>;
export declare class EventBus extends EventTarget {
	trigger(name: string, payload?: any): void;
}
/**
 * Compares two values one level deep: arrays element by element, plain
 * objects own key by own key (with `Object.is` on each value). Anything else
 * (Map, Set, class instances, ...) only compares equal by identity. Meant to
 * be used as the `equals` option of `signal` or `computed` when a fresh
 * array/object is produced on each recompute.
 */
export declare function shallowEqual(a: unknown, b: unknown): boolean;
declare class Markup extends String {
}
export declare function htmlEscape(str: any): Markup;
export declare function markup(strings: TemplateStringsArray, ...placeholders: unknown[]): Markup;
export declare function markup(value: string): Markup;
declare class Fiber {
	static maxRenderIterations: number;
	static renderCount: number;
	node: ComponentNode;
	bdom: BDom | null;
	root: RootFiber | null;
	parent: Fiber | null;
	children: Fiber[];
	renderState: number;
	renderedAt: number;
	deep: boolean;
	childrenMap: ComponentNode["children"];
	reachedComputedKeys: Set<string> | null;
	constructor(node: ComponentNode, parent: Fiber | null);
	render(): void;
}
declare class RootFiber extends Fiber {
	counter: number;
	willPatch: Fiber[];
	patched: Fiber[];
	mounted: Fiber[];
	locked: boolean;
	complete(): void;
	setCounter(newValue: number): void;
}
export type Position = "first-child" | "last-child";
export interface MountOptions {
	position?: Position;
	afterNode?: Node | null;
}
declare class MountFiber extends RootFiber {
	target: MountTarget | null;
	position: Position;
	afterNode: Node | null;
	prepared: boolean;
	onPrepared: (() => void) | null;
	constructor(node: ComponentNode, target: MountTarget | null, options?: MountOptions);
	complete(): void;
	commit(target: MountTarget, options?: MountOptions): void;
	private _mount;
}
export interface CachedComputed {
	value: ReactiveValue<any>;
	captures?: Signal<any[]>;
}
export type LifecycleHook = Function;
declare class ComponentNode extends Scope implements VNode<ComponentNode> {
	app: App;
	fiber: Fiber | null;
	component: Component;
	bdom: BDom | null;
	componentName: string;
	forceNextRender: boolean;
	isRenderDelayed: boolean;
	parentKey: string | null;
	props: Record<string, any>;
	defaultProps: Record<string, any> | null;
	renderFn: Function;
	parent: ComponentNode | null;
	children: {
		[key: string]: ComponentNode;
	};
	willUpdateProps: LifecycleHook[];
	propsUpdated: LifecycleHook[];
	willUnmount: LifecycleHook[];
	mounted: LifecycleHook[];
	willPatch: LifecycleHook[];
	patched: LifecycleHook[];
	signalComputation: ComputationAtom;
	trackedRefs: Map<{
		set(v: null): void;
	}, {
		value: HTMLElement | null;
	}> | null;
	rerunOnPatch: Set<Signal<undefined>> | null;
	computedCache: Map<string, CachedComputed> | null;
	constructor(C: ComponentConstructor, props: Record<string, any>, app: App, pluginManager: PluginManager, parent: ComponentNode | null, parentKey: string | null);
	decorate(f: Function, hookName: string): Function;
	initiateRender(fiber: Fiber | MountFiber): Promise<void>;
	render(deep: boolean): Promise<void>;
	cancel(): void;
	destroy(): void;
	_destroy(): void;
	/**
	 * Unset any tracked t-ref whose element is no longer in the document, and stop
	 * tracking it (createRef re-registers it on the next render if the element
	 * comes back). `isConnected` is the discriminator: a ref the block's own
	 * remove() failed to clear (bulk removal) points at a detached element and is
	 * cleared, while a ref a surviving sibling just took over (t-if/t-else with a
	 * shared signal) points at a still-connected element and is left alone.
	 *
	 * Called after this component's dom settles: at the tail of `_patch` (before
	 * user `onPatched`), so an element removed in place is caught, and — for the
	 * nodes collected during `_destroy` — after a removed subtree is detached.
	 */
	sweepRefs(): void;
	/**
	 * Finds a child that has dom that is not yet updated, and update it. This
	 * method is meant to be used only in the context of repatching the dom after
	 * a mounted hook failed and was handled.
	 */
	updateDom(): void;
	firstNode(): Node | undefined;
	mount(parent: HTMLElement, anchor: ChildNode): void;
	moveBeforeDOMNode(node: Node | null, parent?: HTMLElement): void;
	moveBeforeVNode(other: ComponentNode | null, afterNode: Node | null): void;
	/**
	 * Register a t-ref signal bound to an element this component hosts, so its
	 * lifecycle can clear it (see sweepRefs / _destroy). Idempotent — re-tracking
	 * the same signal on each render just refreshes its atom.
	 */
	trackRef(ref: {
		set(v: null): void;
	}, atom: {
		value: HTMLElement | null;
	}): void;
	patch(): void;
	_patch(): void;
	sweepComputedCache(fiber: Fiber): void;
	triggerRerunOnPatch(): void;
	beforeRemove(): void;
	remove(): void;
}
export interface StaticComponentProperties {
	template: string;
	components?: {
		[componentName: string]: ComponentConstructor;
	};
}
export interface ComponentConstructor extends StaticComponentProperties {
	new (node: ComponentNode): Component;
}
export declare class Component {
	static template: string;
	__owl__: ComponentNode;
	constructor(node: ComponentNode);
	setup(): void;
}
declare function staticProp<T = any>(key: string): T;
declare function staticProp<T>(key: string, type: WithDefault<T>): T;
declare function staticProp<T>(key: string, type: Optional<T>): T | undefined;
declare function staticProp<T>(key: string, type: T): StripBrands<T>;
export declare const isProps: unique symbol;
export type Props<T extends {}, P extends {} = T> = T & {
	[isProps]: P;
};
export type GetProps<T> = {
	[K in keyof T]: T[K] extends {
		[isProps]: infer P;
	} ? (x: P) => void : never;
}[keyof T] extends (x: infer I) => void ? {
	[K in keyof I]: I[K];
} : never;
export interface PropsFunction {
	(): Props<Record<string, any>>;
	<const Keys extends string[]>(keys: Keys): Props<ResolveObjectType<Keys>>;
	<Shape extends {}>(shape: Shape): Props<ResolveReaderObjectType<Shape>, ResolveParentObjectType<Shape>>;
	static: typeof staticProp;
}
export declare const useProps: PropsFunction;
declare class Scheduler {
	static requestAnimationFrame: (callback: FrameRequestCallback) => number;
	tasks: Set<RootFiber>;
	requestAnimationFrame: Window["requestAnimationFrame"];
	frame: number;
	delayedRenders: Fiber[];
	processing: boolean;
	recycled: Fiber[];
	resetPending: boolean;
	constructor();
	addFiber(fiber: Fiber): void;
	/**
	 * Called each time makeRootFiber recycles an uncommitted fiber. A render
	 * loop (#1968) is driven by microtasks only, so the timeout scheduled here
	 * cannot run while it spins, and the recycle count climbs until it is
	 * detected. Updates coming from separate tasks (timers, network) while
	 * commits are on hold, e.g. in a hidden tab where rAF does not run (#2062),
	 * let the timeout run in between and reset the count.
	 */
	trackRecycle(fiber: Fiber): void;
	/**
	 * Clears the recycle count of fibers whose render is complete and only
	 * waiting to be committed. Fibers whose root still waits on async work
	 * (e.g. onWillStart) keep their count: a loop going through async code keeps
	 * its root incomplete, and must still be detected.
	 */
	resetRecycleCounts(): void;
	/**
	 * Process all current tasks. This only applies to the fibers that are ready.
	 * Other tasks are left unchanged.
	 */
	flush(): void;
	processTasks(): void;
}
export interface TemplateSetConfig {
	dev?: boolean;
	translatableAttributes?: string[];
	translateFn?: (s: string, translationCtx: string) => string;
	templates?: string | Document | Record<string, string | TemplateFunction>;
	getTemplate?: (s: string) => Element | Function | string | void;
	customDirectives?: CustomDirectives;
	globalValues?: object;
}
export declare class TemplateSet {
	static registerTemplate(name: string, fn: TemplateFunction): void;
	dev: boolean;
	rawTemplates: typeof globalTemplates;
	templates: {
		[name: string]: Template;
	};
	getRawTemplate?: (s: string) => Element | Function | string | void;
	translateFn?: (s: string, translationCtx: string) => string;
	translatableAttributes?: string[];
	customDirectives: CustomDirectives;
	runtimeUtils: TemplateHelpers;
	hasGlobalValues: boolean;
	constructor(config?: TemplateSetConfig);
	addTemplate(name: string, template: string | Element | TemplateFunction): void;
	addTemplates(xml: string | Document): void;
	getTemplate(name: string): Template;
	private _compileTemplate;
	private _parseXML;
}
export declare const globalTemplates: {
	[key: string]: string | Element | TemplateFunction;
};
export declare function xml(...args: Parameters<typeof String.raw>): string;
export declare namespace xml {
	var nextId: number;
}
declare function validateTarget(target: HTMLElement | ShadowRoot): void;
export declare function whenReady(fn?: any): Promise<void>;
export type ComponentInstance<C extends ComponentConstructor> = C extends new (...args: any) => infer T ? T : never;
export interface RootConfig<P> {
	props?: P;
}
export interface AppConfig extends TemplateSetConfig {
	name?: string;
	plugins?: PluginConstructor[] | Resource<PluginConstructor>;
	config?: Record<string, any>;
	test?: boolean;
}
export interface Root<T extends ComponentConstructor> {
	promise: Promise<ComponentInstance<T>>;
	readonly prepared: boolean;
	readonly destroyed: boolean;
	prepare(): Promise<void>;
	mount(target: MountTarget, options?: MountOptions): Promise<ComponentInstance<T>>;
	destroy(): void;
}
export declare class App extends TemplateSet {
	static validateTarget: typeof validateTarget;
	static apps: Set<App>;
	static version: string;
	name: string;
	scheduler: Scheduler;
	roots: Set<Root<any>>;
	pluginManager: PluginManager;
	destroyed: boolean;
	constructor(config?: AppConfig);
	createRoot<T extends ComponentConstructor>(Root: T, config?: RootConfig<GetProps<ComponentInstance<T>>>): Root<T>;
	destroy(): void;
	_handleError(error: any): void;
}
declare function mount$1<T extends ComponentConstructor>(C: T, target: MountTarget, config?: AppConfig & RootConfig<GetProps<ComponentInstance<T>>> & MountOptions): Promise<ComponentInstance<T>>;
export declare class ErrorBoundary extends Component {
	static template: string;
	props: Props<{
		error: WritableReactiveValue<any, any>;
	}, {
		error?: WritableReactiveValue<any, any> | undefined;
	}>;
	setup(): void;
}
export declare class Portal extends Component {
	static template: string;
	props: Props<{
		slots: {
			default: any;
		};
		target: string | HTMLElement | ReactiveValue<HTMLElement, HTMLElement>;
		position?: number | undefined;
	}, {
		slots: {
			default: any;
		};
		target: string | HTMLElement | ReactiveValue<HTMLElement, HTMLElement>;
		position?: number | undefined;
	}>;
	setup(): void;
}
export declare class Suspense extends Component {
	static template: string;
	props: Props<{
		slots: {
			default: any;
			fallback: any;
		};
	}, {
		slots: {
			default: any;
			fallback: any;
		};
	}>;
	private prepared;
	private mounted;
	private subRootMounted;
	setup(): void;
}
export declare function useApp(): App;
/**
 * @deprecated will be removed in a future version. A prop that the component
 * must react to should be given as a signal (validated with `t.signal(...)`):
 * derive state from it with `computed`, or run code when it changes with
 * `useEffect` or `useOnChange`.
 */
export declare function onWillUpdateProps(fn: (nextProps: any, scope: ComponentNode) => Promise<void> | void | any): void;
export declare function onMounted(fn: (scope: ComponentNode) => void | any): void;
export declare function onWillPatch(fn: (scope: ComponentNode) => any | void): void;
export declare function onPatched(fn: (scope: ComponentNode) => void | any): void;
export declare function onWillUnmount(fn: (scope: ComponentNode) => void | any): void;
export type OnErrorCallback = (error: any) => void | any;
export declare function onError(callback: OnErrorCallback): void;
declare const types$1: typeof types & {
	component: () => Type<typeof Component>;
};
export declare function providePlugins(pluginConstructors: PluginConstructor[] | Resource<PluginConstructor>, config?: Record<string, any>): void;
export declare const blockDom: {
	config: {
		shouldNormalizeDom: boolean;
		mainEventHandler: (data: any, ev: Event, currentTarget?: EventTarget | null) => boolean;
	};
	mount: typeof mount;
	patch: typeof patch;
	remove: typeof remove;
	list: typeof list;
	multi: typeof multi;
	text: typeof text;
	toggler: typeof toggler;
	createBlock: typeof createBlock;
	html: typeof html;
};
export declare const __info__: Record<string, string>;

export {
	Plugin$1 as Plugin,
	mount$1 as mount,
	types$1 as t,
	types$1 as types,
};

export {};
