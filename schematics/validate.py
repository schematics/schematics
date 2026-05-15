# -*- coding: utf-8 -*-

from __future__ import unicode_literals, absolute_import

import inspect
import functools

from .common import *
from .datastructures import Context
from .exceptions import FieldError, DataError
from .transforms import import_loop, validation_converter
from .undefined import Undefined
from .iteration import atoms

__all__ = []


def _deep_merge_errors(base, override):
    """Deep merge two error dictionaries, combining rather than replacing.

    When both base and override have errors for the same key, the errors
    are combined instead of the override replacing the base. This prevents
    child field validation errors from being lost when parent model
    validation errors exist for the same key.

    When both values are dicts, they are recursively merged.
    When both values are lists, they are concatenated.
    When one is a dict and the other is a list, both are preserved
    under the same key by converting the entry into a dict that contains
    both the nested field errors and the parent-level errors.
    """
    merged = dict(base)
    for key, value in override.items():
        if key in merged:
            if isinstance(merged[key], dict) and isinstance(value, dict):
                merged[key] = _deep_merge_errors(merged[key], value)
            elif isinstance(merged[key], list) and isinstance(value, list):
                merged[key] = merged[key] + value
            elif isinstance(merged[key], dict) and isinstance(value, list):
                new_dict = dict(merged[key])
                new_dict["_parent"] = value
                merged[key] = new_dict
            elif isinstance(merged[key], list) and isinstance(value, dict):
                new_dict = dict(value)
                new_dict["_parent"] = merged[key]
                merged[key] = new_dict
            else:
                merged[key] = value
        else:
            merged[key] = value
    return merged


def validate(schema, mutable, raw_data=None, trusted_data=None,
             partial=False, strict=False, convert=True, context=None, **kwargs):
    if raw_data is None:
        raw_data = mutable

    context = context or get_validation_context(partial=partial, strict=strict,
        convert=convert)

    errors = {}
    try:
        data = import_loop(schema, mutable, raw_data, trusted_data=trusted_data,
            context=context, **kwargs)
    except DataError as exc:
        errors = dict(exc.errors)
        data = exc.partial_data

    validation_errors = _validate_model(schema, mutable, data, context)
    if validation_errors:
        errors = _deep_merge_errors(errors, validation_errors)

    if errors:
        raise DataError(errors, data)

    return data


def _validate_model(schema, mutable, data, context):
    errors = {}
    invalid_fields = []

    has_validator = lambda atom: (
        atom.value is not Undefined and
        atom.name in schema._validator_functions
    )
    for field_name, field, value in atoms(schema, data, filter=has_validator):
        try:
            schema._validator_functions[field_name](mutable, data, value, context)
        except (FieldError, DataError) as exc:
            serialized_field_name = field.serialized_name or field_name
            errors[serialized_field_name] = exc.errors
            invalid_fields.append(field_name)

    for field_name in invalid_fields:
        data.pop(field_name)

    return errors


def get_validation_context(**options):
    validation_options = {
        'field_converter': validation_converter,
        'partial': False,
        'strict': False,
        'convert': True,
        'validate': True,
        'new': False,
    }
    validation_options.update(options)
    return Context(**validation_options)


def prepare_validator(func, argcount):
    if isinstance(func, classmethod):
        func = func.__get__(object).__func__
    try:
        func_args = inspect.getfullargspec(func).args  # PY3
    except AttributeError:
        func_args = inspect.getargspec(func).args  # PY2
    if len(func_args) < argcount:
        @functools.wraps(func)
        def newfunc(*args, **kwargs):
            if not kwargs or kwargs.pop('context', 0) == 0:
                args = args[:-1]
            return func(*args, **kwargs)
        return newfunc
    return func
