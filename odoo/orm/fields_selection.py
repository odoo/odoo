from __future__ import annotations

import typing
from collections import defaultdict

from odoo.tools.misc import SENTINEL, Sentinel, merge_sequences

from .fields import Field, _resolve_field_method, resolve_mro
from .utils import RegistrySetupError, setup_warning

if typing.TYPE_CHECKING:
    from collections.abc import Callable

    from .types import BaseModel

    SelectValue = tuple[str, str]  # (value, string)
    OnDeletePolicy = str | Callable[[BaseModel], None]


class Selection(Field[str | typing.Literal[False], str]):
    """ Encapsulates an exclusive choice between different values.

    :param selection: specifies the possible values for this field.
        It is given as either a list of pairs ``(value, label)``, or a model
        method, or a method name.
    :type selection: list(tuple(str,str)) or callable or str

    :param selection_add: provides an extension of the selection in the case
        of an overridden field. It is a list of pairs ``(value, label)`` or
        singletons ``(value,)``, where singleton values must appear in the
        overridden selection. The new values are inserted in an order that is
        consistent with the overridden selection and this list::

            selection = [('a', 'A'), ('b', 'B')]
            selection_add = [('c', 'C'), ('b',)]
            > result = [('a', 'A'), ('c', 'C'), ('b', 'B')]
    :type selection_add: list(tuple(str,str))

    :param ondelete: provides a fallback mechanism for any overridden
        field with a selection_add. It is a dict that maps every option
        from the selection_add to a fallback action.

        This fallback action will be applied to all records whose
        selection_add option maps to it.

        The actions can be any of the following:
            - 'set null' -- the default, all records with this option
              will have their selection value set to False.
            - 'cascade' -- all records with this option will be
              deleted along with the option itself.
            - 'set default' -- all records with this option will be
              set to the default of the field definition
            - 'set VALUE' -- all records with this option will be
              set to the given value
            - <callable> -- a callable whose first and only argument will be
              the set of records containing the specified Selection option,
              for custom processing

    The attribute ``selection`` is mandatory except in the case of
    ``related`` or extended fields.
    """
    type = 'selection'
    _column_type = ('varchar', 'varchar')

    selection: list[SelectValue] | str | Callable[[BaseModel], list[SelectValue]] | None = None  # [(value, string), ...], function or method name
    order_by_key: bool = False  # whether to order by the selection order
    validate: bool = True       # whether validating upon write
    ondelete: dict[str, OnDeletePolicy] | None = None  # {value: policy} (what to do when value is deleted)

    _selection: dict[str, str] | None = None

    def __init__(self, selection=SENTINEL, string: str | Sentinel = SENTINEL, **kwargs):
        if isinstance(selection, list):
            selection = tuple(selection)
        super().__init__(selection=selection, string=string, **kwargs)

    def _setup(self, model):
        super()._setup(model)
        if not self.related:
            if self.selection is None:
                raise RegistrySetupError(f"{self}.selection is missing")
        else:
            # selection must be computed on related field
            field = self.related_field
            self.selection = lambda model: field._description_selection(model.env)
            self._selection = None

    # None when selection is a list of pairs
    determine__selection = _resolve_field_method('selection', values_allowed=True)

    def _get_attrs(self, model_class, name):
        attrs = super()._get_attrs(model_class, name)
        # arguments 'selection' and 'selection_add' are processed in _setup_attrs__ below
        attrs.pop('selection_add', None)
        attrs.pop('selection', None)
        # Selection fields have an optional default implementation of a group_expand function
        if attrs.get('group_expand') is True:
            attrs['group_expand'] = self._default_group_expand
        return attrs

    def _setup_attrs__(self, model_class, name):
        super()._setup_attrs__(model_class, name)

        # determine selection (applying 'selection_add' extensions) as a dict
        values = None

        for field in (*self._base_fields__, self):
            # We cannot use field.selection or field.selection_add here
            # because those attributes are overridden by ``_setup_attrs__``.
            if 'selection' in field._args__:
                if self.related:
                    setup_warning(self, "selection attribute will be ignored as the field is related")
                    continue
                selection = field._args__['selection']
                if isinstance(selection, (list, tuple)):
                    if values is not None and list(values) != [kv[0] for kv in selection]:
                        setup_warning(self, f"selection={selection!r} overrides existing selection; use selection_add instead")
                    values = dict(selection)
                    self.ondelete = {}
                elif callable(selection) or isinstance(selection, str):
                    self.ondelete = None
                    self.selection = selection
                    values = None
                else:
                    raise RegistrySetupError(f"{self}: selection={selection!r} should be a list, a callable or a method name")

            if self._base_fields__ and 'selection_add' in field._args__:
                if self.related:
                    setup_warning(self, "selection_add attribute will be ignored as the field is related")
                    continue
                selection_add = field._args__['selection_add']
                if not isinstance(selection_add, (list, tuple)):
                    raise RegistrySetupError(f"{self}: selection_add={selection_add!r} must be a list or tuple")
                if values is None:
                    raise RegistrySetupError(f"{self}: selection_add={selection_add!r} on non-list selection {self.selection}")

                values_add = {kv[0]: (kv[1] if len(kv) > 1 else values[kv[0]]) for kv in selection_add}
                ondelete = field._args__.get('ondelete') or {}
                new_values = [key for key in values_add if key not in values]
                for key in new_values:
                    ondelete.setdefault(key, 'set null')
                if self.required and new_values and 'set null' in ondelete.values():
                    raise RegistrySetupError(
                        "%r: required selection fields must define an ondelete policy that "
                        "implements the proper cleanup of the corresponding records upon "
                        "module uninstallation. Please use one or more of the following "
                        "policies: 'set default' (if the field has a default defined), 'cascade', "
                        "or a single-argument callable where the argument is the recordset "
                        "containing the specified option." % self
                    )

                # check ondelete values
                for key, val in ondelete.items():
                    if callable(val) or val in ('set null', 'cascade'):
                        continue
                    if val == 'set default':
                        if self.default is not None:
                            continue
                        raise RegistrySetupError(
                            "%r: ondelete policy of type 'set default' is invalid for this field "
                            "as it does not define a default! Either define one in the base "
                            "field, or change the chosen ondelete policy" % self
                        )
                    if val.startswith('set '):
                        if val[4:] in values:
                            continue
                        raise RegistrySetupError((
                            "%s: ondelete policy of type 'set %%' must be either 'set null', "
                            "'set default', or 'set value' where value is a valid selection value."
                        ) % self)
                    else:
                        raise RegistrySetupError(
                            "%r: ondelete policy %r for selection value %r is not a valid ondelete"
                            " policy, please choose one of 'set null', 'set default', "
                            "'set [value]', 'cascade' or a callable" % (self, val, key)
                        )

                values = {
                    key: values_add[key] if key in values_add else values[key]
                    for key in merge_sequences(values, values_add)
                }
                self.ondelete.update(ondelete)

        if values is not None:
            self.selection = tuple(values.items())
            if not all(isinstance(key, str) and isinstance(val, str) for key, val in values.items()):
                raise RegistrySetupError(f"{self} with non-str key or value in selection")

        self._selection = values

    def _selection_modules(self, model):
        """ Return a mapping from selection values to modules defining each value. """
        if not isinstance(self.selection, tuple):
            return {}
        value_modules = defaultdict(set)
        for field in reversed(resolve_mro(model, self.name, type(self).__instancecheck__)):
            module = field._module
            if not module:
                continue
            if 'selection' in field._args__:
                value_modules.clear()
                if isinstance(field._args__['selection'], tuple):
                    for value, _label in field._args__['selection']:
                        value_modules[value].add(module)
            if 'selection_add' in field._args__:
                for value_label in field._args__['selection_add']:
                    if len(value_label) > 1:
                        value_modules[value_label[0]].add(module)
        return value_modules

    def _description_selection(self, env):
        """ return the selection list (pairs (value, label)); labels are
            translated according to context language
        """
        if self.determine__selection:
            selection = self.determine__selection(env[self.model_name])
            return tuple((str(key), str(label)) for key, label in selection)

        translations = dict(env['ir.model.fields'].get_field_selection(self.model_name, self.name))
        return tuple((key, translations.get(key, label)) for key, label in self.selection)

    def _default_group_expand(self, records, groups, domain):
        # return a group per selection option, in definition order
        return self.get_values(records.env)

    def get_values(self, env):
        """Return a list of the possible values."""
        if self.determine__selection:
            selection = self.determine__selection(env[self.model_name].with_context(lang=None))
        else:
            selection = self.selection
        return [str(value) for value, _ in selection]

    def convert_to_column(self, value, record, values=None, validate=True) -> str | None:
        return self.convert_to_cache(value, record, validate=validate)

    def convert_to_cache(self, value, records, validate=True):
        if value is False or value is None:
            return None
        if self.validate and validate and self._selection is not None and str(value) not in self._selection:
            raise ValueError("Wrong value for %s: %r" % (self, value))
        return str(value)

    def convert_to_export(self, value, record):
        for item in self._description_selection(record.env):
            if item[0] == value:
                return item[1]
        return value or ''

    def convert_to_write(self, value, record) -> str | typing.Literal[False]:
        return self.convert_to_cache(value, record, validate=False) or False
