"""Pinned Shapecast Core request compatibility; no generic security fallback."""
import copy
import hashlib
import json
import re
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


def api_version(doc):
    info = doc.get('info')
    value = info.get('version') if isinstance(info, dict) else None
    if isinstance(value, str) and re.fullmatch(r'v?[0-9]+(?:[.][0-9]+){1,3}(?:[-+][a-zA-Z0-9.+-]+)?', value) and len(value) <= 48:
        return value
    return None


def discover_installed(doc, verify_auth):
    # A release number is display metadata, never evidence of compatibility.
    if doc.get('info', {}).get('title') != 'Shapecast Core':
        return discover(doc)
    path = doc.get('paths', {}).get('/v1/jobs', {})
    op = path.get('post', {})
    components = doc.get('components', {})
    explicit = 'security' in doc or 'security' in op or 'securitySchemes' in components
    raw = components.get('schemas', {}).get('JobCreate')
    expected_body = {'required': True, 'content': {'application/json': {'schema': {'$ref': '#/components/schemas/JobCreate'}}}}
    if ('$ref' in path or '$ref' in op or path.get('servers') or op.get('servers')):
        raise Invalid('Generation route changed. Review the installed API before submitting.')
    if (doc.get('openapi') != '3.1.0' or schema_digest(raw) != JOB_HASH or
            op.get('requestBody') != expected_body or path.get('parameters') or
            op.get('parameters') or op.get('callbacks')):
        if explicit:
            return discover(doc)
        raise Invalid('Generation contract changed without declared authentication. Adapter review required.')
    adapted = copy.deepcopy(doc)
    if not explicit:
        if not api_version(doc):
            raise Invalid('Missing or invalid Shapecast API version.')
        if verify_auth is None or verify_auth() is not True:
            raise Invalid('Generation endpoint authentication challenge did not pass.')
        adapted['components']['securitySchemes'] = {'FlashHookVerifiedBearer': {'type': 'http', 'scheme': 'bearer'}}
        adapted['paths']['/v1/jobs']['post']['security'] = [{'FlashHookVerifiedBearer': []}]
    # Explicit security is always validated as supplied, including an empty override.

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
