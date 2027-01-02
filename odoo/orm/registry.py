# Part of Odoo. See LICENSE file for full copyright and licensing details.

""" Models registries.

"""
from __future__ import annotations

import contextvars
import functools
import logging
import threading
import time
import typing
import warnings
from collections import defaultdict, deque
from collections.abc import Mapping
from contextlib import closing, ExitStack
from functools import partial
from operator import attrgetter

import psycopg2.sql

from odoo import sql_db
from odoo.exceptions import ConcurrencyError
from odoo.tools import (
    SQL,
    OrderedSet,
    config,
    gc,
    remove_accents,
    sql,
)
from odoo.tools.func import locked, reset_cached_properties
from odoo.tools.lru import LRU
from odoo.tools.misc import Collector
from odoo.tools.version_tag_reset import reset_classes_tp_versions_used

from .utils import SUPERUSER_ID, RegistrySetupError, setup_warning
from . import model_classes

if typing.TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterable, Iterator, MutableMapping
    from odoo.fields import Field
    from odoo.models import BaseModel
    from odoo.sql_db import Connection, Cursor
    from odoo.modules import module_graph


_logger = logging.getLogger('odoo.registry')
_schema = logging.getLogger('odoo.schema')


_REGISTRY_CACHES = {
    'default': 8192,
    'assets': 512,
    'stable': 1024,
    'routing': 1024,  # 2 entries per website
    'routing.rewrites': 8192,  # url_rewrite entries
    'templates': 1024,  # templates digest and the pages by url (website.page)
    'templates.code': 128,  # code by version of the template, see ir.qweb
    'groups': 64,  # see res.groups
}
# shared memory per cache, used by api.sharedcache (see odoo.tools.shared_memory):
# its default size in MB (overridden by --shared-memory, 0 disables it), and the
# expected average size of its values in bytes, which gives the size of its
# hashtable
# XXX if we have api.sharedcache, then we should have a setting for each cache as we decide by function
_REGISTRY_SHM_CACHES = {
    'default': (0, 1000),
    'assets': (16, 650),
    'stable': (16, 800),
    'templates': (64, 250),  # also the urls of the requests (404, variants)
    'templates.code': (256, 3500),  # compiled code
}

# cache invalidation dependencies, as follows:
# { 'cache_key': ('cache_container_1', 'cache_container_3', ...) }
_CACHES_BY_KEY = {
    'default': ('default',),
    'assets': ('assets',),
    'stable': ('stable', 'default'),
    'templates': ('templates',),
    'routing': ('routing', 'routing.rewrites'),
    'groups': ('groups', 'default', 'templates'),  # The processing of groups is saved in the view
}

_REPLICA_RETRY_TIME = 20 * 60  # 20 minutes


def _unaccent(x: SQL | str | psycopg2.sql.Composable) -> SQL | str | psycopg2.sql.Composed:
    if isinstance(x, SQL):
        return SQL("unaccent(%s)", x)
    if isinstance(x, psycopg2.sql.Composable):
        return psycopg2.sql.SQL('unaccent({})').format(x)
    return f'unaccent({x})'


class Registry(Mapping[str, type["BaseModel"]]):
    """ Model registry for a particular database.

    The registry is essentially a mapping between model names and model classes.
    There is one registry instance per database.

    """
    _lock = threading.RLock()

    idle_timeout = 0
    registries = LRU[str, "Registry"](42)  # random default value
    """ A mapping from database names to registries. """

    def __new__(cls, db_name: str):
        """ Return the registry for the given database name."""
        assert db_name, "Missing database name"
        # set the database name for logging
        current_thread = threading.current_thread()
        current_thread.dbname = db_name
        with cls._lock:
            try:
                registry = cls.registries[db_name]
                registry.last_used = time.monotonic()
                return registry
            except KeyError:
                return cls.new(db_name)

    ready: bool  # whether everything is set up
    loaded: bool  # whether all modules are loaded
    models: dict[str, type[BaseModel]]

    @classmethod
    @locked
    def new(
        cls,
        db_name: str,
        *,
        update_module: bool = False,
        install_modules: Collection[str] = (),
        upgrade_modules: Collection[str] = (),
        reinit_modules: Collection[str] = (),
        new_db_demo: bool | None = None,
        new_db_test_data: bool | None = None,
        lock_wait: int = 15,
    ) -> Registry:
        """Create and return a new registry for the given database name.

        :param db_name: The name of the database to associate with the Registry instance.
        :param update_module: If ``True``, update modules while loading the registry. Defaults to ``False``.
        :param install_modules: Names of modules to install.

          * If a specified module is **not installed**, it and all of its direct and indirect
            dependencies will be installed.

          Defaults to an empty tuple.

        :param upgrade_modules: Names of modules to upgrade. Their direct or indirect dependent
          modules will also be upgraded. Defaults to an empty tuple.
        :param reinit_modules: Names of modules to reinitialize.

          * If a specified module is **already installed**, it and all of its installed direct and
            indirect dependents will be re-initialized. Re-initialization means the module will be
            upgraded without running upgrade scripts, but with data loaded in ``'init'`` mode.

        :param new_db_demo: Whether to install demo data for the new database. If set to ``None``, the value will be
          determined by the ``config['with_demo']``. Defaults to ``None``
        :param new_db_test_data: Whether to install test data for the new database. If set to ``None``, the value will be
                  determined by the ``config['with_test_data']``. Defaults to ``None``
        :param lock_wait: How long to wait to acquire the lock on the database (in seconds).
        """
        if (registry := cls.registries.get(db_name)) and not registry.ready:
            raise Exception('Registry for database %s can not be loaded recursively' % db_name)

        from odoo.modules import db  # noqa: PLC0415
        from odoo.modules.loading import MAX_REMOVED_MODULES, load_modules, reset_modules_state  # noqa: PLC0415
        from odoo.modules.module import Manifest  # noqa: PLC0415

        t0 = time.time()
        registry: Registry = object.__new__(cls)
        registry.init(db_name)
        first_registry = not cls.registries

        # Initializing a registry will call general code which will in
        # turn call Registry() to obtain the registry being initialized.
        # Make it available in the registries dictionary then remove it
        # if an exception is raised.
        cls.registries[db_name] = registry  # pylint: disable=unsupported-assignment-operation
        logger_level = logging.ERROR
        try:
            registry.setup_signaling()
            if upgrade_modules or install_modules or reinit_modules:
                update_module = True

            with ExitStack() as exit_stack:
                # The transaction 'cr' defines a critical section for multi-worker concurrency
                # control. It uses a shared lock to avoid registry updates while loading modules,
                # and an exclusive lock when updating the registry.
                cr = exit_stack.enter_context(registry.cursor())
                assert lock_wait >= 0
                cr.execute(f"SET SESSION lock_timeout = '{int(lock_wait)}s'")

                # acquire the exclusive or shared lock at the session level; this enables to guard
                # several transactions under the lock until the cursor is closed
                if not update_module:
                    logger_level = logging.WARNING
                    cr.execute("SELECT pg_advisory_lock_shared(hashtext('registry_loading'))", log_exceptions=False)
                    logger_level = logging.ERROR
                    if db.is_initialized(cr):
                        # check whether we have a partially upgraded database that needs updating;
                        # PostgreSQL will detect deadlocks if several processes have the shared
                        # lock and try to acquire the exclusive lock
                        cr.commit()  # commit after acquiring the lock to re-start the transaction
                        cr.execute("""
                            SELECT name, state
                            FROM ir_module_module
                            WHERE state IN ('to upgrade', 'to install', 'to remove')
                            ORDER BY state = 'to remove' DESC
                        """)
                        # modules that cannot be loaded (missing or not installable) stay
                        # in their transient state, an update would not change anything
                        if any(
                            state == 'to remove'
                            or (Manifest.for_addon(name, display_warning=False) or {}).get('installable')
                            for name, state in cr.fetchall()
                        ):
                            _logger.info("Force module updates, some modules must be installed/uninstalled/upgraded")
                            update_module = True
                if update_module:
                    try:
                        logger_level = logging.WARNING
                        cr.execute("SELECT pg_advisory_lock(hashtext('registry_loading'))", log_exceptions=False)
                        logger_level = logging.ERROR
                    except psycopg2.errors.DeadlockDetected:
                        # multiple workers were loading the database and try to upgrade it, only one will succeed
                        raise ConcurrencyError("Deadlock when waiting for lock to update the registry") from None
                    cr.commit()  # commit after acquiring the lock to re-start the transaction
                    retries = 5
                    if db.is_initialized(cr):
                        cr.execute("""
                            SELECT COUNT(*)
                            FROM ir_module_module
                            WHERE state = 'to remove'
                        """)
                        retries += cr.fetchone()[0] // MAX_REMOVED_MODULES
                else:
                    retries = 1

                # now load modules
                if new_db_demo is None:
                    new_db_demo = config['with_demo']
                if new_db_test_data is None:
                    new_db_test_data = config['with_test_data']

                if first_registry and not update_module:
                    exit_stack.enter_context(gc.disabling_gc())
                for _ in range(retries):
                    # load_modules multiple times in case there are modules to be uninstalled
                    # the load happens in a new context to be independent from things such as requests
                    try:
                        contextvars.Context().run(
                            load_modules,
                            registry,
                            cr=cr,
                            update_module=update_module,
                            upgrade_modules=upgrade_modules,
                            install_modules=install_modules,
                            reinit_modules=reinit_modules,
                            new_db_demo=new_db_demo,
                            new_db_test_data=new_db_test_data,
                        )
                        cr.commit()
                    except Exception:
                        cr.rollback()
                        reset_modules_state(cr)
                        cr.commit()
                        raise
                    if registry.loaded:
                        break
                    models_to_check = registry._models_to_check
                    registry = object.__new__(cls)
                    registry.init(db_name, models_to_check=models_to_check)
                    registry.setup_signaling()
                    cls.registries[db_name] = registry  # pylint: disable=unsupported-assignment-operation
                    cr.transaction.reset()  # rebind the transaction to the new registry
                    upgrade_modules = install_modules = reinit_modules = ()
                else:
                    raise Exception(f'Failed to load registry after {retries} attempts')  # noqa: TRY301
        except Exception:
            del cls.registries[db_name]
            _logger.log(logger_level, 'Failed to load registry')
            raise

        del registry.loaded_xmlids
        del registry._force_upgrade_scripts
        del registry._reinit_modules
        del registry._models_to_check

        # load_modules() above can replace the registry by calling
        # indirectly new() again (when modules have to be uninstalled).
        # Yeah, crazy.
        registry = cls.registries[db_name]  # pylint: disable=unsubscriptable-object

        reset_classes_tp_versions_used([*registry.values(), Registry], reset_above_ratio=0.3)  # cpython optimisation
        registry.ready = True
        registry.last_used = time.monotonic()

        _logger.info("Registry loaded in %.3fs", time.time() - t0)
        cls._drop_idle()
        return registry

    def init(self, db_name: str, models_to_check: OrderedSet[str] | None = None) -> None:
        self.loaded = False
        self.ready = False
        self.last_used = time.monotonic()

        self.models: dict[str, type[BaseModel]] = {}    # model name/model instance mapping
        self._sql_constraints = set()  # type: ignore
        self._database_translated_fields: dict[str, str] = {}  # names and translate function names of translated fields in database {"{model}.{field_name}": "translate_func"}
        self._database_company_dependent_fields: set[str] = set()  # names of company dependent fields in database
        if config['test_enable']:
            from odoo.tests.result import OdooTestResult  # noqa: PLC0415
            self._assertion_report: OdooTestResult | None = OdooTestResult()
        else:
            self._assertion_report = None
        self._ordinary_tables: set[str] | None = None  # cached names of regular tables
        self._constraint_queue: dict[typing.Any, Callable[[Cursor], None]] = {}  # queue of functions to call on finalization of constraints

        # update context during loading modules
        self.loaded_xmlids: set[str] = set()           # loaded xmlids for IrModelData._process_end()
        self._force_upgrade_scripts: set[str] = set()  # force the execution of the upgrade script for these modules
        self._reinit_modules: set[str] = set()  # modules to reinitialize
        self._models_to_check: OrderedSet[str] = models_to_check or OrderedSet()

        # modules fully loaded (maintained during init phase by `loading` module)
        self._init_modules: set[str] = set()         # modules have been initialized
        self.updated_modules: list[str] = []         # installed/updated modules
        self.uninstalling_modules: set[str] = set()  # modules being uninstalled

        self.db_name = db_name
        self._db: Connection = sql_db.db_connect(db_name, readonly=False)
        self._db_readonly: Connection | None = None
        self._db_readonly_failed_time: float | None = None
        if config.has_db_replica:
            self._db_readonly = sql_db.db_connect(db_name, readonly=True)

        # field dependencies
        self.field_depends: Collector[Field, str] = Collector()
        self.field_depends_context: Collector[Field, str] = Collector()

        # field inverses
        self.many2many_relations: defaultdict[tuple[str, str, str], OrderedSet[tuple[str, str]]] = defaultdict(OrderedSet)

        # field setup dependents: this enables to invalidate the setup of
        # related fields when some of their dependencies are invalidated
        # (for incremental model setup)
        self.field_setup_dependents: Collector[Field, Field] = Collector()

        # company dependent
        self.many2one_company_dependents: Collector[str, Field] = Collector()  # {model_name: (field1, field2, ...)}

        # constraint checks
        self.not_null_fields: set[Field] = set()

        # Inter-process signaling:
        # The `orm_signaling_...` sequence indicates that the corresponding
        # cache is invalid if the sequence is different. The 'registry' sequence
        # applies to the whole registry which must be rebuilt.
        self.registry_sequence: int = -1
        self.registry_caches__: dict[str, tuple[int, MutableMapping]] = {}
        self.registry_cache_lock = threading.RLock()

        from odoo.modules import db  # noqa: PLC0415
        with closing(self.cursor()) as cr:
            self.has_unaccent = db.has_unaccent(cr)
            self.has_trigram = db.has_trigram(cr)

        self.unaccent = _unaccent if self.has_unaccent else lambda x: x  # type: ignore
        self.unaccent_python = remove_accents if self.has_unaccent else lambda x: x

        self.new = self.init = self.registries = None  # type: ignore

    @classmethod
    @locked
    def delete(cls, db_name: str) -> None:
        """ Delete the registry linked to a given database. """
        if db_name in cls.registries:  # pylint: disable=unsupported-membership-test
            del cls.registries[db_name]  # pylint: disable=unsupported-delete-operation

    @classmethod
    @locked
    def delete_all(cls):
        """ Delete all the registries. """
        cls.registries.clear()

    @classmethod
    @locked
    def _drop_idle(cls) -> None:
        """ Drop registries that have not been used for a while. """
        if cls.idle_timeout <= 0:
            return
        now = time.monotonic()
        gc_list = []
        for db_name, registry in cls.registries.items():
            if now - registry.last_used > cls.idle_timeout:
                gc_list.append(db_name)
        for db_name in gc_list:
            _logger.info("Drop idle registry for %s", db_name)
            cls.delete(db_name)

    #
    # Mapping abstract methods implementation
    # => mixin provides methods keys, items, values, get, __eq__, and __ne__
    #
    def __len__(self):
        """ Return the size of the registry. """
        return len(self.models)

    def __iter__(self):
        """ Return an iterator over all model names. """
        return iter(self.models)

    def __getitem__(self, model_name: str) -> type[BaseModel]:
        """ Return the model with the given name or raise KeyError if it doesn't exist."""
        return self.models[model_name]

    def __setitem__(self, model_name: str, model: type[BaseModel]):
        """ Add or replace a model in the registry."""
        self.models[model_name] = model

    def __delitem__(self, model_name: str):
        """ Remove a (custom) model from the registry. """
        del self.models[model_name]
        # the custom model can inherit from mixins ('mail.thread', ...)
        for Model in self.models.values():
            Model._inherit_children.discard(model_name)

    def descendants(self, model_names: Iterable[str], *kinds: typing.Literal['_inherit', '_inherits']) -> OrderedSet[str]:
        """ Return the models corresponding to ``model_names`` and all those
        that inherit/inherits from them.
        """
        assert all(kind in ('_inherit', '_inherits') for kind in kinds)
        funcs = [attrgetter(kind + '_children') for kind in kinds]

        models: OrderedSet[str] = OrderedSet()
        queue = deque(model_names)
        while queue:
            model = self.get(queue.popleft())
            if model is None or model._name in models:
                continue
            models.add(model._name)
            for func in funcs:
                queue.extend(func(model))
        return models

    def load(self, module: module_graph.ModuleNode) -> list[str]:
        """ Load a given module in the registry, and return the names of the
        directly modified models.

        At the Python level, the modules are already loaded, but not yet on a
        per-registry level. This method populates a registry with the given
        modules, i.e. it instantiates all the classes of the given module
        and registers them in the registry.

        In order to determine all the impacted models, one should invoke method
        :meth:`descendants` with `'_inherit'` and `'_inherits'`.
        """
        from . import models  # noqa: PLC0415

        # clear cache to ensure consistency, but do not signal it
        assert not self.ready, "Cannot load() when registry is ready"
        for _seq, cache in self.registry_caches__.values():
            cache.clear()

        reset_cached_properties(self)

        # Instantiate registered classes (via the MetaModel automatic discovery
        # or via explicit constructor call), and add them to the pool.
        model_names = []
        for model_def in models.MetaModel._module_to_models__.get(module.name, []):
            # models register themselves in self.models
            model_cls = model_classes.add_to_registry(self, model_def)
            model_names.append(model_cls._name)

        return model_names

    def _get_models_to_init(self, module_name: str) -> OrderedSet[str]:
        """Return the models requiring database initialization for ``module_name``.

        Always include directly modified models. For each definition with
        ``_init_descendants=True``, also include its descendants, even if another
        definition sets ``_init_descendants=False``.
        """
        from . import models  # noqa: PLC0415

        model_defs = models.MetaModel._module_to_models__.get(module_name, ())
        models_to_init = OrderedSet(model_def._name for model_def in model_defs)
        models_to_expand = (
            model_def._name
            for model_def in model_defs
            if model_def._init_descendants
        )
        models_to_init.update(self.descendants(models_to_expand, '_inherit', '_inherits'))
        return models_to_init

    @locked
    def _setup_models__(self, cr: Cursor, model_names: Iterable[str] | None = None) -> None:  # noqa: PLW3201
        """ Perform the setup of models.
        This must be called after loading modules and before using the ORM.

        When given ``model_names``, it performs an incremental setup: only the
        models impacted by the given ``model_names`` and all the already-marked
        models will be set up. Otherwise, all models are set up.
        """
        from .environments import Environment  # noqa: PLC0415
        env = Environment(cr, SUPERUSER_ID, {})
        env.invalidate_all()
        transaction = env.transaction

        # Uninstall registry hooks. Because of the condition, this only happens
        # on a fully loaded registry, and not on a registry being loaded.
        if self.ready:
            transaction.will_change_registry()
            for model in env.values():
                model._unregister_hook()
            # clear cache to ensure consistency, we are in self.ready, so it
            # will signal the change anyways because the registry changes
            transaction.invalidate_ormcache('stable')
        else:
            # loading the registry, or running at_install tests
            # clear cache to ensure consistency, but do not signal it
            transaction.invalidate_ormcache('stable')
            for name, layer in transaction.ormcaches__.items():
                if layer.parent is None:
                    layer.parent = LRU(999999, [('invalidated_in_setup', True)])
                    layer.update_parent()
                    transaction._registry_caches__[name] = (transaction._registry_caches__[name][0], layer.parent)
            _logger.debug("skip signaling for previous invalidations")

        reset_cached_properties(self)

        # model classes on which to *not* recompute field_depends[_context]
        models_field_depends_done = set()

        if model_names is None:
            self.many2many_relations.clear()
            self.field_setup_dependents.clear()

            # mark all models for setup
            for model_cls in self.models.values():
                model_cls._setup_done__ = False

            self.field_depends.clear()
            self.field_depends_context.clear()

        else:
            # only mark impacted models for setup and invalidate related fields
            model_names_to_setup = self.descendants(model_names, '_inherit', '_inherits')
            for fields in self.many2many_relations.values():
                for pair in list(fields):
                    if pair[0] in model_names_to_setup:
                        fields.discard(pair)

            for model_name in model_names_to_setup:
                self[model_name]._setup_done__ = False

            # recursively mark fields to re-setup
            todo = []
            for model_cls in self.models.values():
                if model_cls._custom:
                    # custom models are going to be reloaded and set up below
                    model_cls._setup_done__ = False
                if model_cls._setup_done__:
                    models_field_depends_done.add(model_cls)
                elif not model_cls._abstract:
                    todo.extend(model_cls._fields.values())

            done = set()
            for field in todo:
                if field in done:
                    continue

                model_cls = self[field.model_name]
                if model_cls._setup_done__ and field._base_fields__:
                    # the field has been created by model_classes._setup() as
                    # Field(_base_fields__=...); restore it to force its setup
                    name = field.name
                    base_fields = field._base_fields__

                    field.__dict__.clear()
                    field.__init__(_base_fields__=base_fields)
                    field._shareable = False
                    field.__set_name__(model_cls, name)
                    field._setup_done = False

                    models_field_depends_done.discard(model_cls)

                elif model_cls._setup_done__ and field.related and (field.inherited or field.manual):
                    # Manual related fields (e.g. Studio) and generated _inherits fields
                    # have no _base_fields__ and cannot be partially reset. Mark the
                    # whole model for full re-setup so setup_model_classes() recreates
                    # those fields pointing to the updated target field.
                    model_cls._setup_done__ = False
                    models_field_depends_done.discard(model_cls)
                    todo.extend(model_cls._fields.values())

                # partial invalidation of field_depends[_context]
                self.field_depends.pop(field, None)
                self.field_depends_context.pop(field, None)

                done.add(field)
                todo.extend(self.field_setup_dependents.pop(field, ()))

        self.many2one_company_dependents.clear()

        model_classes.setup_model_classes(env)

        # determine field_depends and field_depends_context
        for model_cls in self.models.values():
            if model_cls._abstract:
                continue
            if model_cls in models_field_depends_done:
                continue
            model = model_cls(env, (), ())
            for field in model._fields.values():
                depends, depends_context = field.get_depends(model)
                self.field_depends[field] = tuple(depends)
                self.field_depends_context[field] = depends_context = tuple(depends_context)
                # check the context
                if field.store and not all(
                    (field.translate and c == 'lang')
                    or (field.company_dependent and c == 'company')
                    for c in depends_context
                ):
                    setup_warning(field, f'stored field should not depend on context {depends_context}')

        # clean the lazy_property again in case they are cached by another ongoing registry readonly request
        reset_cached_properties(self)

        # Reinstall registry hooks. Because of the condition, this only happens
        # on a fully loaded registry, and not on a registry being loaded.
        if self.ready:
            for model in env.values():
                model._register_hook()
            env.cr.flush()
            env.transaction.clear()
            self.check_null_constraints(env.cr)
        reset_classes_tp_versions_used([*self.values(), Registry])  # cpython optimisation

    @functools.cached_property
    def field_inverses(self) -> Collector[Field, Field]:
        result = Collector()
        for model_cls in self.models.values():
            for field in model_cls._fields.values():
                if field.relational and field._module not in self.uninstalling_modules:
                    field.setup_inverses(self, result)
        return result

    @functools.cached_property
    def many2one_references(self) -> tuple[Field, ...]:
        """ All the stored many2one_reference fields that may refer to records. """
        return tuple(
            field
            for Model in self.models.values()
            if not (Model._abstract or not Model._auto)
            for field in Model._fields.values()
            if field.type == 'many2one_reference'
            and field.store
            and field._module not in self.uninstalling_modules
        )

    @functools.cached_property
    def many2one_targeting(self) -> dict[str, tuple[Field, ...]]:
        """ Maps each model name to the stored many2one fields having that model
        as comodel. """
        result = defaultdict(list)
        for Model in self.models.values():
            if Model._abstract or not Model._auto:
                continue

            for field in Model._fields.values():
                if field.type == 'many2one' and field.store and field._module not in self.uninstalling_modules:
                    result[field.comodel_name].append(field)

        return {
            model_name: tuple(fields) for model_name, fields in result.items()
        }

    @functools.cached_property
    def many2many_targeting(self) -> dict[str, tuple[Field, ...]]:
        """ Maps each model name to the stored many2many fields having that model
        as comodel. """
        result = defaultdict(list)
        for Model in self.models.values():
            if Model._abstract or not Model._auto:
                continue

            for field in Model._fields.values():
                if field.type == 'many2many' and field.store and field._module not in self.uninstalling_modules:
                    result[field.comodel_name].append(field)

        return {
            model_name: tuple(fields) for model_name, fields in result.items()
        }

    @functools.cached_property
    def field_computed(self) -> dict[Field, list[Field]]:
        """ Return a dict mapping each field to the fields computed by the same method. """
        computed: dict[Field, list[Field]] = {}
        for model_name, Model in self.models.items():
            groups: defaultdict[Field, list[Field]] = defaultdict(list)
            for field in Model._fields.values():
                if field.compute:
                    computed[field] = group = groups[field.compute]
                    group.append(field)
            for fields in groups.values():
                if len(fields) < 2:
                    continue
                if len({field.compute_sudo for field in fields}) > 1:
                    fnames = ", ".join(field.name for field in fields)
                    setup_warning(
                        model_name,
                        f"inconsistent 'compute_sudo' for computed fields {fnames}. "
                        f"Either set 'compute_sudo' to the same value on all those fields, or "
                        f"use distinct compute methods for sudoed and non-sudoed fields.",
                    )
                if len({field.precompute for field in fields}) > 1:
                    fnames = ", ".join(field.name for field in fields)
                    setup_warning(
                        model_name,
                        f"inconsistent 'precompute' for computed fields {fnames}. "
                        f"Either set all fields as precompute=True (if possible), or "
                        f"use distinct compute methods for precomputed and non-precomputed fields.",
                    )
                if len({field.store for field in fields}) > 1:
                    fnames1 = ", ".join(field.name for field in fields if not field.store)
                    fnames2 = ", ".join(field.name for field in fields if field.store)
                    setup_warning(
                        model_name,
                        f"inconsistent 'store' for computed fields, "
                        f"accessing {fnames1} may recompute and update {fnames2}. "
                        f"Use distinct compute methods for stored and non-stored fields.",
                    )
        return computed

    def get_trigger_tree(self, fields: list[Field], select: Callable[[Field], bool] = bool) -> TriggerTree:
        """ Return the trigger tree to traverse when ``fields`` have been modified.
        The function ``select`` is called on every field to determine which fields
        should be kept in the tree nodes.  This enables to discard some unnecessary
        fields from the tree nodes.
        """
        trees = [
            self.get_field_trigger_tree(field)
            for field in fields
            if field in self._field_triggers
        ]
        return TriggerTree.merge(trees, select)

    def get_dependent_fields(self, field: Field) -> Iterator[Field]:
        """ Return an iterable on the fields that depend on ``field``. """
        if field not in self._field_triggers:
            return

        for tree in self.get_field_trigger_tree(field).depth_first():
            yield from tree.root

    def _discard_fields(self, fields: list[Field]) -> None:
        """ Discard the given fields from the registry's internal data structures. """
        for f in fields:
            # tests usually don't reload the registry, so when they create
            # custom fields those may not have the entire dependency setup, and
            # may be missing from these maps
            self.field_depends.pop(f, None)
            self.field_depends_context.pop(f, None)
            self.not_null_fields.discard(f)

        # discard fields from all cached properties
        reset_cached_properties(self)
        self.field_setup_dependents.discard_keys_and_values(fields)

    @functools.cached_property
    def _field_trigger_trees(self) -> dict[Field, TriggerTree]:
        return {}

    def get_field_trigger_tree(self, field: Field) -> TriggerTree:
        """ Return the trigger tree of a field by computing it from the transitive
        closure of field triggers.
        """
        try:
            return self._field_trigger_trees[field]
        except KeyError:
            pass

        triggers = self._field_triggers

        if field not in triggers:
            return TriggerTree()

        def transitive_triggers(field, prefix=(), seen=()):
            if field in seen or field not in triggers:
                return
            for path, targets in triggers[field].items():
                full_path = concat(prefix, path)
                yield full_path, targets
                for target in targets:
                    yield from transitive_triggers(target, full_path, seen + (field,))

        def concat(seq1, seq2):
            if seq1 and seq2:
                f1, f2 = seq1[-1], seq2[0]
                if (
                    f1.type == 'many2one' and f2.type == 'one2many'
                    and f1.name == f2.inverse_name
                    and f1.model_name == f2.comodel_name
                    and f1.comodel_name == f2.model_name
                ):
                    return concat(seq1[:-1], seq2[1:])
            return seq1 + seq2

        tree = TriggerTree()
        for path, targets in transitive_triggers(field):
            current = tree
            for label in path:
                current = current.increase(label)
            if current.root:
                assert isinstance(current.root, OrderedSet)
                current.root.update(targets)
            else:
                current.root = OrderedSet(targets)

        self._field_trigger_trees[field] = tree

        return tree

    @functools.cached_property
    def _field_triggers(self) -> defaultdict[Field, defaultdict[tuple[str, ...], OrderedSet[Field]]]:
        """ Return the field triggers, i.e., the inverse of field dependencies,
        as a dictionary like ``{field: {path: fields}}``, where ``field`` is a
        dependency, ``path`` is a sequence of fields to inverse and ``fields``
        is a collection of fields that depend on ``field``.
        """
        triggers: defaultdict[Field, defaultdict[tuple[str, ...], OrderedSet[Field]]] = defaultdict(lambda: defaultdict(OrderedSet))

        for Model in self.models.values():
            if Model._abstract:
                continue
            for field in Model._fields.values():
                try:
                    dependencies = list(field.resolve_depends(self))
                except Exception:
                    # dependencies of custom fields may not exist; ignore that case
                    if not field.base_field.manual:
                        raise
                else:
                    for dependency in dependencies:
                        *path, dep_field = dependency
                        triggers[dep_field][tuple(reversed(path))].add(field)

        return triggers

    @functools.cached_property
    def _is_modifying_relations(self) -> dict[Field, bool]:
        return {}

    def is_modifying_relations(self, field: Field) -> bool:
        """ Return whether ``field`` has dependent fields on some records, and
        that modifying ``field`` might change the dependent records.
        """
        try:
            return self._is_modifying_relations[field]
        except KeyError:
            result = field in self._field_triggers and bool(
                field.relational or self.field_inverses[field] or any(
                    dep.relational or self.field_inverses[dep]
                    for dep in self.get_dependent_fields(field)
                )
            )
            self._is_modifying_relations[field] = result
            return result

    def post_init(self, func: Callable, *args, **kwargs) -> None:
        """ Register a function to call at the end of :meth:`~.init_models`. """
        self._post_init_queue.append(partial(func, *args, **kwargs))

    def post_constraint(self, cr: Cursor, func: Callable[[Cursor], None], key) -> None:
        """ Call the given function, and delay it if it fails during an upgrade. """
        try:
            if key not in self._constraint_queue:
                # Module A may try to apply a constraint and fail but another module B inheriting
                # from Module A may try to reapply the same constraint and succeed, however the
                # constraint would already be in the _constraint_queue and would be executed again
                # at the end of the registry cycle, this would fail (already-existing constraint)
                # and generate an error, therefore a constraint should only be applied if it's
                # not already marked as "to be applied".
                with cr.savepoint(flush=False):
                    func(cr)
            else:
                self._constraint_queue[key] = func
        except Exception as e:  # noqa: BLE001
            if self._is_install:
                _schema.error("Constraint not added: %s", e)
            else:
                _schema.info("Constraint not added: %s", e)
                self._constraint_queue[key] = func

    def finalize_constraints(self, cr: Cursor) -> None:
        """ Call the delayed functions from above. """
        for func in self._constraint_queue.values():
            try:
                with cr.savepoint(flush=False):
                    func(cr)
            except Exception as e:  # noqa: BLE001
                # warn only, this is not a deployment showstopper, and
                # can sometimes be a transient error
                _schema.warning("Constraint not added during finalize: %s", e)
        self._constraint_queue.clear()

    def init_models(self, cr: Cursor, model_names: Iterable[str], context: dict[str, typing.Any], install: bool = True) -> list[str]:
        """Initialize the given models and update their dependent fields after model setup.

            Calls ``_auto_init`` and ``init`` on the given models and on models
            with dependent stored fields. Reflects all field metadata on those
            models and on models with dependent non-stored fields.

            Returns the names of all models whose field metadata was reflected.
            The loader uses them to reflect field groups after loading module data.

            The ``context`` may contain the following items:
             - ``module``: the name of the module being installed/updated, if any;
             - ``update_custom_fields``: whether custom fields should be updated.
        """
        # first determine the models requiring database initialization and field
        # reflection

        # models_to_init contains the given models and models with dependent stored
        # related fields. These may need schema changes, so they must run
        # _auto_init() and init() and have their model, constraint, and
        #  inheritance metadata reflected.
        models_to_init = OrderedSet(model_names)
        # models_to_reflect_fields contains all models in models_to_init, plus
        # models with dependent non-stored related fields. Their field
        # attributes may also have changed, even though they have no related
        # columns to update. This broader scope is used for field metadata,
        # selections, and groups.
        models_to_reflect_fields = OrderedSet(models_to_init)

        # only propagate attributes from fields defined or extended by this module
        module = context.get('module')
        fields_todo = deque(
            field
            for model_name in models_to_init
            for field in self[model_name]._fields.values()
            if module is None or module in field._modules
        )
        fields_seen = set(fields_todo)
        while fields_todo:
            field = fields_todo.popleft()
            for related_field in self.field_setup_dependents[field]:
                # model setup can replace generated _inherits fields
                related_field = self[related_field.model_name]._fields.get(related_field.name)
                if related_field is None or related_field in fields_seen:
                    continue
                fields_seen.add(related_field)
                fields_todo.append(related_field)
                models_to_reflect_fields.add(related_field.model_name)
                # Stored dependencies may need schema changes, such as text-to-jsonb conversion.
                if related_field.store:
                    models_to_init.add(related_field.model_name)

        if not (models_to_init or models_to_reflect_fields):
            return []

        if 'module' in context:
            _logger.info('module %s: creating or updating database tables', context['module'])
        elif context.get('models_to_check', False):
            _logger.info("verifying fields for every extended model")

        from .environments import Environment  # noqa: PLC0415
        env = Environment(cr, SUPERUSER_ID, context)
        models = [env[model_name] for model_name in models_to_init]
        env.transaction.will_change_registry()

        try:
            self._post_init_queue: deque[Callable] = deque()
            # (table1, column1) -> (table2, column2, ondelete, model, module)
            self._foreign_keys: dict[tuple[str, str], tuple[str, str, str, BaseModel, str]] = {}
            self._is_install: bool = install

            for model in models:
                model._auto_init()
                model.init()

            env['ir.model']._reflect_models(models_to_init)
            env['ir.model.fields']._reflect_fields(models_to_reflect_fields)
            env['ir.model.fields.selection']._reflect_selections(models_to_reflect_fields)
            env['ir.model.constraint']._reflect_constraints(models_to_init)
            env['ir.model.inherit']._reflect_inherits(models_to_init)

            self._ordinary_tables = None

            while self._post_init_queue:
                func = self._post_init_queue.popleft()
                func()

            self.check_indexes(cr, models_to_init)
            self.check_foreign_keys(cr)

            env.flush_all()

            # make sure all tables are present
            self.check_tables_exist(cr)

        finally:
            del self._post_init_queue
            del self._foreign_keys
            del self._is_install

        return list(models_to_reflect_fields)

    def check_null_constraints(self, cr: Cursor) -> None:
        """ Check that all not-null constraints are set. """
        cr.execute('''
            SELECT c.relname, a.attname
            FROM pg_attribute a
            JOIN pg_class c ON a.attrelid = c.oid
            WHERE c.relnamespace = current_schema::regnamespace
            AND a.attnotnull = true
            AND a.attnum > 0
            AND a.attname != 'id';
        ''')
        not_null_columns = set(cr.fetchall())

        self.not_null_fields.clear()
        for Model in self.models.values():
            if Model._auto and not Model._abstract:
                for field_name, field in Model._fields.items():
                    if field_name == 'id':
                        self.not_null_fields.add(field)
                    elif field.required and field.column_type:
                        if field.store:
                            if (Model._table, field_name) in not_null_columns:
                                self.not_null_fields.add(field)
                            elif sql.column_exists(cr, Model._table, field_name):
                                _schema.warning("Missing not-null constraint on %s", field)
                        elif field.compute_sql:
                            self.not_null_fields.add(field)

    def check_indexes(self, cr: Cursor, model_names: Iterable[str]) -> None:
        """ Create or drop column indexes for the given models. """

        expected = [
            (sql.make_index_name(Model._table, field.name), Model._table, field)
            for model_name in model_names
            for Model in [self.models[model_name]]
            if Model._auto and not Model._abstract
            for field in Model._fields.values()
            if field.column_type and field.store
        ]
        if not expected:
            return

        # retrieve existing indexes with their table and access method
        cr.execute("""
            SELECT idx.relname, tbl.relname, am.amname, ix.indpred IS NOT NULL
              FROM pg_index ix
              JOIN pg_class idx ON idx.oid = ix.indexrelid
              JOIN pg_class tbl ON tbl.oid = ix.indrelid
              JOIN pg_am am ON am.oid = idx.relam
             WHERE idx.relname IN %s
               AND idx.relnamespace = current_schema::regnamespace
        """, [tuple(row[0] for row in expected)])
        existing = {
            indexname: (tablename, method, partial)
            for indexname, tablename, method, partial in cr.fetchall()
        }

        for indexname, tablename, field in expected:
            index = field.index
            if index not in ('btree', 'btree_not_null', 'trigram', True, False, None):
                raise RegistrySetupError(f"{field}: invalid index={index!r}")

            if index and field.translate and index != 'trigram':
                setup_warning(field, "index attribute ignored, only trigram index is supported for translated fields")
                continue

            # whether the field should be backed by an index, and the access
            # method (gin for trigram, btree otherwise) it is expected to use
            will_index = bool(index) and (
                (not field.translate and index != 'trigram')
                or (index == 'trigram' and self.has_trigram)
            )
            if indexname in existing:
                # The index exists, check if it is stale.
                expected_method = 'gin' if index == 'trigram' else 'btree'
                stale = existing[indexname][1] != expected_method
                if expected_method == 'btree':
                    stale |= existing[indexname][2] != (index == 'btree_not_null')
                will_index &= stale  # create only when stale
            else:
                stale = False

            if will_index:
                column_expression = f'"{field.name}"'
                if index == 'trigram':
                    if field.translate:
                        column_expression = f'''(jsonb_path_query_array({column_expression}, '$.*')::text)'''
                    # add `unaccent` to the trigram index only because the
                    # trigram indexes are mainly used for (=)ilike search and
                    # unaccent is added only in these cases when searching
                    from odoo.modules.db import FunctionStatus  # noqa: PLC0415
                    if self.has_unaccent == FunctionStatus.INDEXABLE:
                        column_expression = self.unaccent(column_expression)
                    elif self.has_unaccent:
                        warnings.warn(
                            "PostgreSQL function 'unaccent' is present but not immutable, "
                            "therefore trigram indexes may not be effective.",
                            stacklevel=1,
                        )
                    expression = f'{column_expression} gin_trgm_ops'
                    method = 'gin'
                    where = ''
                elif index == 'btree_not_null' and field.company_dependent:
                    # company dependent condition will use extra
                    # `AND col IS NOT NULL` to use the index.
                    expression = f'({column_expression} IS NOT NULL)'
                    method = 'btree'
                    where = f'{column_expression} IS NOT NULL'
                else:  # index in ['btree', 'btree_not_null'， True]
                    expression = f'{column_expression}'
                    method = 'btree'
                    where = f'{column_expression} IS NOT NULL' if index == 'btree_not_null' else ''
                try:
                    with cr.savepoint(flush=False):
                        if stale:
                            sql.drop_index(cr, indexname, tablename)
                        sql.create_index(cr, indexname, tablename, [expression], method, where)
                except psycopg2.OperationalError:
                    _schema.error("Unable to add index %r for %s", indexname, self)

            elif not index and tablename == existing.get(indexname, (None, None, None))[0]:
                _schema.info("Keep unexpected index %s on table %s", indexname, tablename)

    def add_foreign_key(
        self, table1: str, column1: str, table2: str, column2: str,
        ondelete: str, model: BaseModel, module: str,
        force: bool = True,
    ) -> None:
        """ Specify an expected foreign key. """
        key = (table1, column1)
        val = (table2, column2, ondelete, model, module)
        if force:
            self._foreign_keys[key] = val
        else:
            self._foreign_keys.setdefault(key, val)

    def check_foreign_keys(self, cr: Cursor) -> None:
        """ Create or update the expected foreign keys. """
        if not self._foreign_keys:
            return

        # determine existing foreign keys on the tables
        query = """
            SELECT fk.conname, c1.relname, a1.attname, c2.relname, a2.attname, fk.confdeltype
            FROM pg_constraint AS fk
            JOIN pg_class AS c1 ON fk.conrelid = c1.oid
            JOIN pg_class AS c2 ON fk.confrelid = c2.oid
            JOIN pg_attribute AS a1 ON a1.attrelid = c1.oid AND fk.conkey[1] = a1.attnum
            JOIN pg_attribute AS a2 ON a2.attrelid = c2.oid AND fk.confkey[1] = a2.attnum
            WHERE fk.contype = 'f' AND c1.relname IN %s
            AND c1.relnamespace = current_schema::regnamespace
        """
        cr.execute(query, [tuple({table for table, column in self._foreign_keys})])
        existing = {
            (table1, column1): (name, table2, column2, deltype)
            for name, table1, column1, table2, column2, deltype in cr.fetchall()
        }

        # create or update foreign keys
        for key, val in self._foreign_keys.items():
            table1, column1 = key
            table2, column2, ondelete, model, module = val
            deltype = sql._CONFDELTYPES[ondelete.upper()]
            spec = existing.get(key)
            if spec is None:
                sql.add_foreign_key(cr, table1, column1, table2, column2, ondelete)
                conname = sql.get_foreign_keys(cr, table1, column1, table2, column2, ondelete)[0]
                model.env['ir.model.constraint']._reflect_constraint(model, conname, 'f', None, module)
            elif (spec[1], spec[2], spec[3]) != (table2, column2, deltype):
                sql.drop_constraint(cr, table1, spec[0])
                sql.add_foreign_key(cr, table1, column1, table2, column2, ondelete)
                conname = sql.get_foreign_keys(cr, table1, column1, table2, column2, ondelete)[0]
                model.env['ir.model.constraint']._reflect_constraint(model, conname, 'f', None, module)

    def check_tables_exist(self, cr: Cursor) -> None:
        """
        Verify that all tables are present and try to initialize those that are missing.
        """
        from .environments import Environment  # noqa: PLC0415
        from .models import BaseModel  # noqa: PLC0415
        env = Environment(cr, SUPERUSER_ID, {})
        table2model = {
            model._table: name
            for name, model in env.registry.items()
            if not model._abstract and model._table_sql is BaseModel._table_sql
        }
        missing_tables = set(table2model).difference(sql.existing_tables(cr, table2model))

        if missing_tables:
            missing = {table2model[table] for table in missing_tables}
            _logger.info("Models have no table: %s.", ", ".join(missing))
            # recreate missing tables
            for name in missing:
                _logger.info("Recreate table of model %s.", name)
                env[name].init()
            env.flush_all()
            # check again, and log errors if tables are still missing
            missing_tables = set(table2model).difference(sql.existing_tables(cr, table2model))
            for table in missing_tables:
                _logger.error("Model %s has no table.", table2model[table])

    def is_an_ordinary_table(self, model: BaseModel) -> bool:
        """ Return whether the given model has an ordinary table. """
        if self._ordinary_tables is None:
            cr = model.env.cr
            query = """
                SELECT c.relname
                  FROM pg_class c
                 WHERE c.relname IN %s
                   AND c.relkind = 'r'
                   AND c.relnamespace = current_schema::regnamespace
            """
            tables = tuple(m._table for m in self.models.values())
            cr.execute(query, [tables])
            self._ordinary_tables = {row[0] for row in cr.fetchall()}

        return model._table in self._ordinary_tables

    def setup_signaling(self) -> None:
        """ Setup the inter-process signaling on this registry. """
        assert self.registry_sequence < 0 and not self.registry_caches__, "Setup signaling already performed"
        with self.cursor() as cr:
            # The `orm_signaling_registry` sequence indicates when the registry
            # must be reloaded.
            # The `orm_signaling_...` sequences indicates when caches must
            # be invalidated (i.e. cleared).
            signaling_tables = tuple(f'orm_signaling_{cache_name}' for cache_name in ['registry', *_CACHES_BY_KEY])
            cr.execute("SELECT table_name FROM information_schema.tables"
                       " WHERE table_name IN %s AND table_schema = current_schema", [signaling_tables])

            existing_sig_tables = tuple(s[0] for s in cr.fetchall())  # could be a set but not efficient with such a little list
            # signaling was previously using sequence but this doesn't work with replication
            # https://www.postgresql.org/docs/current/logical-replication-restrictions.html
            # this is the reason why insert only tables are used.
            for table_name in signaling_tables:
                if table_name not in existing_sig_tables:
                    cr.execute(SQL(
                        "CREATE TABLE %s (id SERIAL PRIMARY KEY, date TIMESTAMP DEFAULT now())",
                        SQL.identifier(table_name),
                    ))
                    cr.execute(SQL("INSERT INTO %s DEFAULT VALUES", SQL.identifier(table_name)))

            db_registry_sequence, db_cache_sequences = self.get_sequences(cr)
            self.registry_sequence = db_registry_sequence
            self.registry_caches__ = {
                name: (db_cache_sequences.get(name) or 0, LRU(cache_size))
                for name, cache_size in _REGISTRY_CACHES.items()
            }

            _logger.debug("Multiprocess load registry signaling: [Registry: %s] %s",
                          db_registry_sequence, ' '.join('[Cache %s: %s]' % cs for cs in db_cache_sequences.items()))

    def get_sequences(self, cr: Cursor) -> tuple[int, dict[str, int]]:
        signaling_tables = tuple(f'orm_signaling_{cache_name}' for cache_name in ['registry', *_CACHES_BY_KEY])
        signaling_selects = SQL(', ').join([SQL('( SELECT max(id) FROM %s)', SQL.identifier(signaling_table)) for signaling_table in signaling_tables])
        cr.execute(SQL("SELECT (now() AT TIME ZONE 'UTC'), %s", signaling_selects))
        row = cr.fetchone()
        assert row is not None, "No result when reading signaling sequences"
        now, registry_sequence, *cache_sequences_values = row
        cache_sequences = dict(zip(_CACHES_BY_KEY, cache_sequences_values))
        if cr._now is None:
            cr._now = now
        return registry_sequence, cache_sequences

    def _signal_changes(self, cr: Cursor, names: Collection[str]) -> None:
        """ Notifies other processes if registry or cache has been invalidated. """
        if not names:
            return
        # Lock table to be the only one signaling and consuming the sequence
        # until the end of the transaction. This way `max(id)` is always the
        # latest update.
        cr.execute("LOCK TABLE orm_signaling_registry IN SHARE UPDATE EXCLUSIVE MODE")

        if 'registry' in names:
            _logger.info("Registry changed, signaling through the database")
            cr.execute("INSERT INTO orm_signaling_registry DEFAULT VALUES")
            # If another process concurrently updates the registry, the sequence
            # will actually be out-of-date, and the next call to
            # _check_signaling() will detect that and trigger a registry reload.
            # The sequences of the caches are part of the keys in the shared
            # memory, so increment all of them.
            names = sorted(_CACHES_BY_KEY)
        else:
            names = sorted(names)
            _logger.info("Caches invalidated, signaling through the database: %s", names)
        # If another process concurrently updates the cache, the sequences
        # will actually be out-of-date, and the next call to
        # _check_signaling() will detect use the new sequence.
        for cache_name in names:
            cr.execute(SQL("INSERT INTO %s DEFAULT VALUES", SQL.identifier(f'orm_signaling_{cache_name}')))

    def cursor(self, /, readonly: bool = False) -> Cursor:
        """ Return a new cursor for the database. The cursor itself may be used
            as a context manager to commit/rollback and close automatically.

            :param readonly: Attempt to acquire a read-only cursor on a
                replica database. Acquire a read-only cursor on the
                primary database in case no replica exists or the
                connection failed.
        """
        if readonly and self._db_readonly is not None:
            if (
                self._db_readonly_failed_time is None
                or time.monotonic() > self._db_readonly_failed_time + _REPLICA_RETRY_TIME
            ):
                try:
                    cr = self._db_readonly.cursor(readonly=True)
                    self._db_readonly_failed_time = None
                    return cr
                except psycopg2.OperationalError:
                    self._db_readonly_failed_time = time.monotonic()
                    _logger.warning("Failed to connect on the replica database, falling back on the primary database for %dmin %dsec", *divmod(_REPLICA_RETRY_TIME, 60))
        return self._db.cursor(readonly=readonly)


class TriggerTree(dict['Field', 'TriggerTree']):
    """ The triggers of a field F is a tree that contains the fields that
    depend on F, together with the fields to inverse to find out which records
    to recompute.

    For instance, assume that G depends on F, H depends on X.F, I depends on
    W.X.F, and J depends on Y.F. The triggers of F will be the tree:

                                 [G]
                               X/   \\Y
                             [H]     [J]
                           W/
                         [I]

    This tree provides perfect support for the trigger mechanism:
    when F is # modified on records,
     - mark G to recompute on records,
     - mark H to recompute on inverse(X, records),
     - mark I to recompute on inverse(W, inverse(X, records)),
     - mark J to recompute on inverse(Y, records).
    """
    __slots__ = ['root']
    root: Collection[Field]

    # pylint: disable=keyword-arg-before-vararg
    def __init__(self, root: Collection[Field] = (), *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.root = root

    def __bool__(self) -> bool:
        return bool(self.root or len(self))

    def __repr__(self) -> str:
        return f"TriggerTree(root={self.root!r}, {super().__repr__()})"

    def increase(self, key: Field) -> TriggerTree:
        try:
            return self[key]
        except KeyError:
            subtree = self[key] = TriggerTree()
            return subtree

    def depth_first(self) -> Iterator[TriggerTree]:
        yield self
        for subtree in self.values():
            yield from subtree.depth_first()

    @classmethod
    def merge(cls, trees: list[TriggerTree], select: Callable[[Field], bool] = bool) -> TriggerTree:
        """ Merge trigger trees into a single tree. The function ``select`` is
        called on every field to determine which fields should be kept in the
        tree nodes. This enables to discard some fields from the tree nodes.
        """
        root_fields: OrderedSet[Field] = OrderedSet()              # fields in the root node
        subtrees_to_merge = defaultdict(list)   # subtrees to merge grouped by key

        for tree in trees:
            root_fields.update(tree.root)
            for label, subtree in tree.items():
                subtrees_to_merge[label].append(subtree)

        # the root node contains the collected fields for which select is true
        result = cls([field for field in root_fields if select(field)])
        for label, subtrees in subtrees_to_merge.items():
            subtree = cls.merge(subtrees, select)
            if subtree:
                result[label] = subtree

        return result
