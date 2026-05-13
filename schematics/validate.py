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


def _deep_merge_errors(existing_errors, new_errors):
    """Merge new_errors into existing_errors, combining errors for shared keys
    instead of overwriting them.

    When a key exists in both dicts, the values are merged as follows:
    - If both values are dicts, they are recursively merged.
    - Otherwise, the values are combined into a list.
    """
    merged = dict(existing_errors)
    for key, value in new_errors.items():
        if key in merged:
            if isinstance(merged[key], dict) and isinstance(value, dict):
                merged[key] = _deep_merge_errors(merged[key], value)
            else:
                existing = merged[key]
                if isinstance(existing, list):
                    new_list = list(existing)
                else:
                    new_list = [existing]
                if isinstance(value, list):
                    new_list.extend(value)
                else:
                    new_list.append(value)
                merged[key] = new_list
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

    model_errors = _validate_model(schema, mutable, data, context)
    if model_errors:
        errors = _deep_merge_errors(errors, model_errors)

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
