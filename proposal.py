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


def _article(value):
    # Match the existing private draft assistant. IDs 0–10 are reserved.
    if _number(value,11) > 999999999:
        raise ValueError('invalid article')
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
    body = dict(article_id=_article(article_id), edition=_number(edition),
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


def comparison(envelope, *, source, private_cover):
    """HTML fragment for an authenticated reviewer. Caller supplies a trusted snapshot."""
    from html import escape
    if type(source) is not dict or source.get('live') is not True:
        raise ValueError('missing current edition')
    article = _article(source.get('id'))
    data = source.get('data')
    if type(data) is not dict:
        raise ValueError('missing article data')
    version = _number(source.get('version'))
    media = _number(data.get('cover_version', 0), 0)
    checked = validate(envelope, current=lambda i: (version, media) if i == article else None,
                       private_cover=private_cover)
    body = checked['body']
    rows = []
    for field in ('title', 'summary', 'cover'):
        if field not in body['fields']:
            continue
        before = data.get(field, '')
        if type(before) is not str:
            raise ValueError('invalid current field')
        after = body['fields'][field]
        if field == 'cover':
            # Avoid embedding private object names, signed URLs or untrusted image sources.
            before = 'Cover revision ' + str(media) if media else 'No cover'
            after = 'Verified WebP · Alternative text — ' + after['alt'] + ' · Licence — ' + after['licence']
        elif before == after:
            continue
        rows.append('<tr><th scope="row">' + field.title() + '</th><td>' +
                    escape(before or 'None provided') + '</td><td>' + escape(after) + '</td></tr>')
    if not rows:
        raise ValueError('no changes')
    return (f'<table><caption>Draft for article {article} · Edition {version}</caption>'
            '<thead><tr><th scope="col">Field</th><th scope="col">Current</th>'
            '<th scope="col">Proposed</th></tr></thead><tbody>' + ''.join(rows) +
            '</tbody></table><p>Reason — ' + escape(body['rationale']) +
            '</p><p>Source — ' + escape(body['provenance']) + '</p>')


def decision(request, *, session, reviewer_identity, article_owner, pending, current, private_cover, now):
    """Build a decision for a locked pending row. No persistence or publication.

    The caller owns the protected session and transaction. reviewer_identity
    must reject all non-human principals and return an opaque reviewer ID.
    article_owner must resolve the locked article's current owner from trusted
    assignment data, never from the request or the pending author's claims.
    Hold this assignment and the pending row through the state transition.
    Store the returned metadata exactly once; this helper does not publish.
    """
    from datetime import datetime, timezone
    reviewer = reviewer_identity(session)
    if type(reviewer) is not str or not re.fullmatch('[a-z0-9_-]{1,64}',reviewer):
        raise PermissionError('reviewer required')
    if type(request) is not dict or set(request) != {'draft','version','digest','action'}:
        raise ValueError('invalid review request')
    if type(now) is not datetime or now.tzinfo != timezone.utc:
        raise ValueError('UTC clock required')
    draft = _hex(request['draft'],32)
    version = _number(request['version'])
    if (pending['state'] != 'pending_review' or pending['draft'] != draft
            or _number(pending['version']) != version or request['action'] not in ('approve','reject')):
        raise ValueError('review unavailable')
    # The pending row is selected by the caller, but human identity alone is
    # not ownership. Reject an unassigned article or another human before any
    # source or private media lookup.
    envelope = pending['envelope']
    if type(envelope) is not dict or type(envelope.get('body')) is not dict:
        raise ValueError('invalid pending envelope')
    article = _article(envelope['body'].get('article_id'))
    owner = article_owner(article)
    if (type(owner) is not str or not re.fullmatch('[a-z0-9_-]{1,64}', owner)
            or not hmac.compare_digest(reviewer, owner)):
        raise PermissionError('article owner required')
    checked = validate(envelope,current=current,private_cover=private_cover)
    if not hmac.compare_digest(_hex(request['digest'],64),checked['digest']):
        raise ValueError('reviewed revision changed')
    body = checked['body']
    return dict(draft=draft,version=version,digest=checked['digest'],reviewer=reviewer,
                decided_at=now.isoformat(),state='approved' if request['action']=='approve' else 'rejected',
                article_id=body['article_id'],edition=body['edition'],media_revision=body['media_revision'])
