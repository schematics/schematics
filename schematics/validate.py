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


def _merge_errors(errors, new_errors):
    """Merge new validation errors into existing errors without replacing.

    Unlike dict.update(), this function properly merges errors when both
    dicts have the same key, preserving all error messages. This fixes the
    bug where child model field-level errors were lost when a parent model
    validator also raised an error for the same key.

    Handles the following cases:
    - Both values are dicts: recursively merge
    - Both values are lists: extend the existing list
    - Existing is a dict, new is a list: merge list items into the dict
    - Existing is a list, new is a dict: convert to dict and merge
    """
    for key, value in new_errors.items():
        if key not in errors:
            errors[key] = value
        elif isinstance(errors[key], dict) and isinstance(value, dict):
            _merge_errors(errors[key], value)
        elif isinstance(errors[key], list) and isinstance(value, list):
            for v in value:
                if v not in errors[key]:
                    errors[key].append(v)
        elif isinstance(errors[key], dict) and isinstance(value, list):
            for err in value:
                if err not in errors[key].get(key, []):
                    errors[key].setdefault(key, []).append(err)
        elif isinstance(errors[key], list) and isinstance(value, dict):
            for err in errors[key]:
                if err not in value.get(key, []):
                    value.setdefault(key, []).append(err)
            errors[key] = value
    return errors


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

    _merge_errors(errors, _validate_model(schema, mutable, data, context))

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
