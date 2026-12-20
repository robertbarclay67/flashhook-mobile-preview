"""Conservative, offline OpenAPI request-schema validation.

Unsupported constraints fail discovery; nothing is silently ignored. This is a
deliberately small subset, not a general JSON Schema implementation.
"""
import copy
import hashlib
import json
import math


class Invalid(ValueError):
    pass


ANNOTATIONS = {'title', 'description', 'default', 'example', 'examples', 'deprecated'}
KEYS = ANNOTATIONS | {'type', 'properties', 'required', 'additionalProperties',
    'items', 'enum', 'const', 'minimum', 'maximum', 'exclusiveMinimum',
    'exclusiveMaximum', 'minLength', 'maxLength', 'minItems', 'maxItems',
    'minProperties', 'maxProperties', 'nullable', 'anyOf', 'oneOf', 'allOf'}


def resolve(doc, node, trail=()):
    if not isinstance(node, dict):
        raise Invalid('Schema must be an object; boolean schemas are unsupported.')
    if '$ref' not in node:
        return node
    ref = node['$ref']
    if not isinstance(ref, str) or not ref.startswith('#/components/'):
        raise Invalid('Only local component references are supported.')
    if ref in trail or len(trail) > 20:
        raise Invalid('Recursive or excessively deep schema is unsupported.')
    if set(node) - {'$ref'} - ANNOTATIONS:
        raise Invalid('Reference siblings with constraints are unsupported.')
    target = doc
    try:
        for part in ref[2:].split('/'):
            target = target[part.replace('~1', '/').replace('~0', '~')]
    except (KeyError, TypeError):
        raise Invalid('Unresolved schema reference.') from None
    return resolve(doc, target, trail + (ref,))


def compile_schema(doc, node, depth=0):
    if depth > 20:
        raise Invalid('Schema exceeds supported nesting depth.')
    node = resolve(doc, node)
    unknown = set(node) - KEYS
    if unknown:
        # Names are diagnostic data, never HTML.
        raise Invalid('Unsupported schema keyword(s): ' + ', '.join(sorted(unknown))[:200])
    out = copy.deepcopy(node)
    kind = out.get('type')
    if kind is not None and kind not in ('object', 'array', 'string', 'integer', 'number', 'boolean', 'null'):
        raise Invalid('Unsupported schema type.')
    if kind is None and not any(k in out for k in ('anyOf', 'oneOf', 'allOf')):
        raise Invalid('An explicit type or supported composition is required.')
    for key in ('anyOf', 'oneOf', 'allOf'):
        if key in out:
            if not isinstance(out[key], list) or not out[key] or len(out[key]) > 30:
                raise Invalid('Invalid schema composition.')
            out[key] = [compile_schema(doc, s, depth + 1) for s in out[key]]
    if 'nullable' in out and type(out['nullable']) is not bool:
        raise Invalid('nullable must be boolean.')
    if 'properties' in out and kind != 'object':
        raise Invalid('properties requires object type.')
    for key in ('required', 'additionalProperties'):
        if key in out and kind != 'object':
            raise Invalid(key + ' requires object type.')
    if kind == 'object':
        props = out.get('properties', {})
        required = out.get('required', [])
        if not isinstance(props, dict) or len(props) > 100:
            raise Invalid('Invalid or excessively large properties.')
        if not isinstance(required, list) or any(not isinstance(k, str) or k not in props for k in required):
            raise Invalid('Required fields must have declared properties.')
        out['properties'] = {k: compile_schema(doc, s, depth + 1) for k, s in props.items()}
        if type(out.get('additionalProperties', True)) is not bool:
            raise Invalid('Schema-valued additionalProperties is unsupported.')
    if 'items' in out and kind != 'array':
        raise Invalid('items requires array type.')
    if kind == 'array':
        if 'items' not in out:
            raise Invalid('Array item schema is required.')
        out['items'] = compile_schema(doc, out['items'], depth + 1)
    for key in ('minLength', 'maxLength', 'minItems', 'maxItems', 'minProperties', 'maxProperties'):
        if key in out:
            if type(out[key]) is not int or out[key] < 0:
                raise Invalid('Invalid size constraint.')
            expected = 'string' if 'Length' in key else 'array' if 'Items' in key else 'object'
            if kind != expected:
                raise Invalid('Size constraint has incompatible type.')
    for key in ('minimum', 'maximum', 'exclusiveMinimum', 'exclusiveMaximum'):
        if key in out:
            if kind not in ('integer', 'number') or type(out[key]) not in (int, float) or not math.isfinite(out[key]):
                raise Invalid('Unsupported numeric constraint (OpenAPI boolean exclusivity is unsupported).')
    if 'enum' in out and (not isinstance(out['enum'], list) or not out['enum']):
        raise Invalid('enum must be a nonempty list.')
    return out


def equal(a, b):
    # JSON boolean equality must not treat true as 1.
    return json.dumps(a, sort_keys=True, allow_nan=False) == json.dumps(b, sort_keys=True, allow_nan=False)


def validate(schema, value, path='$'):
    kind = None if value is None and schema.get('nullable') else schema.get('type')
    matches = {'object': isinstance(value, dict), 'array': isinstance(value, list),
        'string': isinstance(value, str), 'integer': type(value) is int,
        'number': type(value) in (int, float) and math.isfinite(value),
        'boolean': type(value) is bool, 'null': value is None}
    if kind and not matches[kind]:
        raise Invalid(f'{path}: expected {kind}.')
    if 'enum' in schema and not any(equal(value, x) for x in schema['enum']):
        raise Invalid(f'{path}: value is outside enum.')
    if 'const' in schema and not equal(value, schema['const']):
        raise Invalid(f'{path}: value differs from const.')
    for key in ('anyOf', 'oneOf', 'allOf'):
        if key in schema:
            count = 0
            for sub in schema[key]:
                try:
                    validate(sub, value, path)
                    count += 1
                except Invalid:
                    pass
            if (key == 'anyOf' and not count) or (key == 'oneOf' and count != 1) or (key == 'allOf' and count != len(schema[key])):
                raise Invalid(f'{path}: {key} did not match.')
    if kind == 'object':
        if any(k not in value for k in schema.get('required', [])):
            raise Invalid(f'{path}: required fields missing.')
        props = schema.get('properties', {})
        # Narrower than additionalProperties:true on purpose: no undeclared input.
        if set(value) - set(props):
            raise Invalid(f'{path}: undeclared fields are disabled by bridge policy.')
        for k, v in value.items():
            validate(props[k], v, path + '.' + k)
    if kind == 'array':
        for i, item in enumerate(value):
            validate(schema['items'], item, f'{path}[{i}]')
    for low, high, size in (('minLength', 'maxLength', len(value) if kind == 'string' else None),
                           ('minItems', 'maxItems', len(value) if kind == 'array' else None),
                           ('minProperties', 'maxProperties', len(value) if kind == 'object' else None)):
        if size is not None and (size < schema.get(low, 0) or size > schema.get(high, float('inf'))):
            raise Invalid(f'{path}: size outside schema limits.')
    if kind in ('integer', 'number'):
        if value < schema.get('minimum', -math.inf) or value > schema.get('maximum', math.inf):
            raise Invalid(f'{path}: number outside schema limits.')
        if value <= schema.get('exclusiveMinimum', -math.inf) or value >= schema.get('exclusiveMaximum', math.inf):
            raise Invalid(f'{path}: number outside exclusive limits.')


def discover(doc):
    if not isinstance(doc, dict) or not str(doc.get('openapi', '')).startswith(('3.0.', '3.1.')):
        raise Invalid('Expected an OpenAPI 3.0 or 3.1 document.')
    try:
        path = doc['paths']['/v1/jobs']
        op = path['post']
        body = resolve(doc, op['requestBody'])
        raw = body['content']['application/json']['schema']
    except (KeyError, TypeError):
        raise Invalid('POST /v1/jobs with an application/json request schema was not found.') from None
    if path.get('parameters') or op.get('parameters') or op.get('callbacks'):
        raise Invalid('Generation parameters or callbacks require a reviewed adapter.')
    security = op.get('security', doc.get('security'))
    schemes = doc.get('components', {}).get('securitySchemes', {})
    if not isinstance(security, list) or not security:
        raise Invalid('Generation must declare HTTP bearer authentication.')
    for option in security:
        if not isinstance(option, dict) or len(option) != 1:
            raise Invalid('Optional or compound authentication is unsupported.')
        name, scopes = next(iter(option.items()))
        scheme = schemes.get(name, {})
        if scheme.get('type') != 'http' or str(scheme.get('scheme', '')).lower() != 'bearer' or scopes != []:
            raise Invalid('Generation must use HTTP bearer authentication only.')
    compiled = compile_schema(doc, raw)
    if compiled.get('type') != 'object':
        raise Invalid('Generation request must be a declared object.')
    digest = hashlib.sha256(json.dumps(doc, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
    return compiled, digest
