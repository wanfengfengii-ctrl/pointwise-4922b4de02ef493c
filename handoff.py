"""Signed tokens and shared materials for the exit hand-off.

Both services are configured with the same per-exit material before opening.
The guide signs exit tickets, the exit station verifies them offline and signs
release proofs, and the guide verifies those proofs offline.  Nothing here
depends on the other service being reachable.
"""
import base64
import binascii
import hashlib
import hmac
import json
from pathlib import Path

from guide_contract import GuideError

TICKET_ROLE = 'exit_ticket'
PROOF_ROLE = 'exit_proof'
_DEFAULT_MASTER = b'science-museum-tactile-exit-handoff-v1'


def load_exit_secrets(path):
    """Load ``{exit_id: secret}`` from an optional JSON configuration file."""
    if path is None:
        return {}
    try:
        source = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise GuideError(400, 'invalid_json', field='exits') from error
    if not isinstance(source, dict):
        raise GuideError(400, 'invalid_object', field='exits')
    values = source.get('exits', source)
    if not isinstance(values, dict):
        raise GuideError(400, 'invalid_object', field='exits')
    secrets = {}
    for exit_id, value in values.items():
        if not isinstance(exit_id, str) or not exit_id.strip():
            raise GuideError(400, 'invalid_name', field='exit_id')
        if isinstance(value, dict):
            value = value.get('secret')
        if not isinstance(value, str) or not value:
            raise GuideError(400, 'invalid_name', field='exits')
        secrets[exit_id] = value
    return secrets


def exit_master(exit_id, exit_secrets=None):
    secret = None if not exit_secrets else exit_secrets.get(exit_id)
    if secret is None:
        return _DEFAULT_MASTER + b':' + exit_id.encode('utf-8')
    return secret.encode('utf-8')


def _key(master, role):
    return hmac.new(master, b'role:' + role.encode('utf-8'), hashlib.sha256).digest()


def _encode(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b'=').decode('ascii')


def _decode(text):
    return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))


def encode_token(exit_id, role, payload, exit_secrets=None):
    body = dict(payload)
    body['kind'] = role
    body['exit_id'] = exit_id
    raw = json.dumps(body, sort_keys=True, separators=(',', ':'),
                     ensure_ascii=False).encode('utf-8')
    signature = hmac.new(_key(exit_master(exit_id, exit_secrets), role), raw,
                         hashlib.sha256).digest()
    return _encode(raw) + '.' + _encode(signature)


def token_digest(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def peek_token(token):
    if not isinstance(token, str) or token.count('.') != 1:
        raise GuideError(422, 'invalid_token')
    head, _ = token.split('.', 1)
    try:
        value = json.loads(_decode(head).decode('utf-8'))
    except (binascii.Error, ValueError, UnicodeDecodeError, RecursionError):
        raise GuideError(422, 'invalid_token')
    if not isinstance(value, dict):
        raise GuideError(422, 'invalid_token')
    return value


def decode_token(token, role, exit_secrets=None):
    value = peek_token(token)
    exit_id = value.get('exit_id')
    if not isinstance(exit_id, str) or not exit_id.strip() or value.get('kind') != role:
        raise GuideError(422, 'invalid_token')
    head, signature = token.split('.', 1)
    try:
        supplied = _decode(signature)
        raw = _decode(head)
    except (binascii.Error, ValueError):
        raise GuideError(422, 'invalid_token')
    expected = hmac.new(_key(exit_master(exit_id, exit_secrets), role), raw,
                        hashlib.sha256).digest()
    if not hmac.compare_digest(supplied, expected):
        raise GuideError(422, 'invalid_token')
    return value
