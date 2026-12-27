"""Pinned Shapecast Core request compatibility; no generic security fallback."""
import copy
import hashlib
import json
from schema import Invalid, discover

JOB_HASH = '352986f7d61d81c20525b3d26e12f79b5a2c3f09b4a608e88ee6eaddebaa460f'


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def schema_digest(value):
    # JSON Schema numeric bounds have identical meaning as 4 and 4.0.
    # Preserve strings, booleans and every field/constraint; normalize numbers only.
    def canonical(node):
        if type(node) is float and node.is_integer():
            return int(node)
        if isinstance(node, dict):
            return {key: canonical(item) for key, item in node.items()}
        if isinstance(node, list):
            return [canonical(item) for item in node]
        return node
    return digest(canonical(value))


def discover_installed(doc, verify_auth):
    if doc.get('info', {}).get('title') != 'Shapecast Core' or doc.get('info', {}).get('version') not in ('0.3.31','0.3.33','0.3.37','0.3.39'):
        return discover(doc)
    path = doc.get('paths', {}).get('/v1/jobs', {})
    op = path.get('post', {})
    components = doc.get('components', {})
    # Explicit security declarations must be handled by the generic validator.
    if 'security' in doc or 'security' in op or components.get('securitySchemes'):
        return discover(doc)
    raw = components.get('schemas', {}).get('JobCreate')
    expected_body = {'required': True, 'content': {'application/json': {'schema': {'$ref': '#/components/schemas/JobCreate'}}}}
    if ('$ref' in path or '$ref' in op or doc.get('openapi') != '3.1.0' or schema_digest(raw) != JOB_HASH or
            op.get('requestBody') != expected_body or path.get('parameters') or
            op.get('parameters') or op.get('callbacks') or path.get('servers') or op.get('servers')):
        raise Invalid('Installed Shapecast contract differs from the reviewed 0.3.31 adapter.')
    if verify_auth is None or verify_auth() is not True:
        raise Invalid('Generation endpoint authentication challenge did not pass.')
    adapted = copy.deepcopy(doc)
    adapted['components']['securitySchemes'] = {'FlashHookVerifiedBearer': {'type': 'http', 'scheme': 'bearer'}}
    adapted['paths']['/v1/jobs']['post']['security'] = [{'FlashHookVerifiedBearer': []}]

    def finite_patterns(node):
        if isinstance(node, dict):
            if 'pattern' in node:
                # This conversion only runs after the complete schema fingerprint matches.
                pattern = node.pop('pattern')
                node['enum'] = pattern[2:-2].split('|')
            for value in node.values():
                finite_patterns(value)
        elif isinstance(node, list):
            for value in node:
                finite_patterns(value)

    finite_patterns(adapted['components']['schemas']['JobCreate'])
    compiled, _ = discover(adapted)
    return compiled, digest(doc)  # Approval remains tied to the ORIGINAL full document.
