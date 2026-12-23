"""Private preparation contract. No public routes or publication operations."""
import hashlib
import hmac
import json
import re
import unicodedata


def _text(value, maximum):
    if (type(value) is not str or not value.strip() or len(value) > maximum or
            any(c in '<>' or unicodedata.category(c).startswith('C') for c in value)):
        raise ValueError('invalid plain text')
    return value


def _number(value, minimum=1):
    if type(value) is not int or not minimum <= value <= 2**63-1:
        raise ValueError('invalid revision or article')
    return value


def _hex(value, size):
    if type(value) is not str or not re.fullmatch('[a-f0-9]{%s}' % size, value):
        raise ValueError('invalid identifier')
    return value


def digest(body):
    encoded = json.dumps(body, ensure_ascii=False, sort_keys=True,
                         separators=(',', ':'), allow_nan=False).encode()
    return hashlib.sha256(b'dawn-private-proposal-v1\0' + encoded).hexdigest()


def prepare(article_id, edition, media_revision, fields, rationale, provenance, key):
    """Client creates a proposal, with media revision zero meaning no existing cover."""
    if type(fields) is not dict or not fields or set(fields)-{'summary','title','cover'}:
        raise ValueError('unsupported draft fields')
    changes = {k: _text(fields[k], n) for k,n in [('summary',500),('title',180)] if k in fields}
    if 'cover' in fields:
        cover = fields['cover']
        if type(cover) is not dict or set(cover) != {'asset','sha256','alt','licence'}:
            raise ValueError('invalid private cover reference')
        changes['cover'] = dict(asset=_hex(cover['asset'],32),sha256=_hex(cover['sha256'],64),
                                alt=_text(cover['alt'],300),licence=_text(cover['licence'],300))
    kind = ('combined' if len(changes)>1 else 'cover') if 'cover' in fields else 'copy'
    body = dict(article_id=_number(article_id), edition=_number(edition),
                media_revision=_number(media_revision,0), fields=changes, kind=kind,
                rationale=_text(rationale,1000), provenance=_text(provenance,500))
    return dict(body=body, digest=digest(body), key=_hex(key,32))


def validate(envelope, *, current, private_cover):
    """Run after authentication. Both lookups are scoped to this principal by the caller."""
    if type(envelope) is not dict or set(envelope) != {'body','digest','key'}:
        raise ValueError('invalid draft envelope')
    body = envelope['body']
    if type(body) is not dict or set(body) != {'article_id','edition','media_revision',
                                              'fields','kind','rationale','provenance'}:
        raise ValueError('invalid draft fields')
    checked = prepare(**{k:v for k,v in body.items() if k != 'kind'}, key=envelope['key'])
    if checked['body'] != body or not hmac.compare_digest(
            checked['digest'],_hex(envelope['digest'],64)):
        raise ValueError('proposal changed')
    if current(body['article_id']) != (body['edition'],body['media_revision']):
        raise ValueError('stale source')
    cover = checked['body']['fields'].get('cover')
    if cover:
        # Metadata must come from the validated private media store, never the request.
        asset = private_cover(body['article_id'],cover['asset'])
        if (not asset or asset.get('validated') is not True or asset.get('mime') != 'image/webp'
                or asset.get('sha256') != cover['sha256']):
            raise ValueError('unverified private cover')
    return checked


def retry_decision(previous_digest, checked):
    """Repository must lock the principal/key pair in the insert transaction."""
    if previous_digest is None:
        return 'insert'
    if not hmac.compare_digest(_hex(previous_digest,64),checked['digest']):
        raise ValueError('idempotency conflict')
    return 'return-existing'


def prepare_summary(row, *, media_revision, rationale, provenance, key):
    """Adapt an available summary suggestion without issuing a publication request."""
    from drafts import propose
    suggestion = propose(row)
    if 'summary' not in suggestion['proposal']:
        raise ValueError('manual summary required')
    return prepare(suggestion['id'], suggestion['expected'], media_revision,
                   {'summary': suggestion['proposal']['summary']}, rationale, provenance, key)
