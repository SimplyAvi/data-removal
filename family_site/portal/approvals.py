"""One approval: a mailed link, a code mailed to the same address, then a typed name and a tick."""

import hashlib
import hmac
import html
import os
import secrets
from datetime import datetime, timedelta, timezone as tz

from django.db import transaction
from django.utils import timezone

from family import form, household, paths, stop

from . import hh, notify
from .models import Approval

LINK_DAYS = 7
CODE_MINUTES = 10
MAX_ATTEMPTS = 3
MAX_CODES = 5
MAX_LINKS_PER_DAY = 3


class ApprovalError(Exception):
    pass


def _digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _code_digest(approval, code):
    return _digest(approval.token_digest + ':' + code)


def issue(person, requested_by):
    """Mail a new link. Returns the approval."""
    recent = Approval.objects.filter(person_slug=person['slug'], created__gte=timezone.now() - timedelta(days=1)).count()
    if recent >= MAX_LINKS_PER_DAY:
        raise ApprovalError('Three links were already sent for this person today. Use the latest one, or try again tomorrow.')
    if person.get('signed_on') and stop.permission_current(person):
        raise ApprovalError('This person has already signed.')
    address = person.get('approval_email') or ''
    if not address:
        raise ApprovalError('Add the email address that gets the link first.')
    token = secrets.token_urlsafe(32)
    with hh.session() as data:
        agent = hh.agent_for(data, person)
    guardian_first = hh.first_name(person['guardian']) if person.get('child') else ''
    # A link that was never mailed must not count toward the daily limit, so it is kept only once the mail went out.
    with transaction.atomic():
        approval = Approval.objects.create(
            person_slug=person['slug'], email=address, token_digest=_digest(token), requested_by=requested_by,
            expires=timezone.now() + timedelta(days=LINK_DAYS))
        notify.approval_link(address, agent['name'], person['name'], token, guardian_first, again=bool(person.get('signed_on')), renamed=bool(person.get('renamed')))
    return approval


def ask_again(people, requested_by):
    """Mail a new link to each relative who signed the earlier, narrower permission. Returns (names mailed, problems)."""
    mailed, problems = [], []
    for person in people:
        if not person.get('signed_on') or stop.permission_current(person):
            continue
        try:
            issue(person, requested_by)
        except Exception as problem:
            problems.append(person['name'] + ': ' + str(problem))
        else:
            mailed.append(person['name'])
    return mailed, problems


def lookup(token):
    approval = Approval.objects.filter(token_digest=_digest(token or '')).first()
    if not approval or approval.used_at or approval.expires < timezone.now():
        return None
    return approval


def code_is_live(approval):
    return bool(approval.code_digest and approval.code_sent_at and
                approval.code_sent_at + timedelta(minutes=CODE_MINUTES) > timezone.now() and approval.code_attempts < MAX_ATTEMPTS)


def send_code(approval, first):
    if approval.code_sends >= MAX_CODES:
        raise ApprovalError('Too many codes were sent for this link. Ask for a new link.')
    if approval.code_sent_at and approval.code_sent_at > timezone.now() - timedelta(seconds=30):
        raise ApprovalError('A code was just sent. Wait half a minute before asking again.')
    code = ''.join(secrets.choice('0123456789') for _ in range(6))
    kept = (approval.code_digest, approval.code_sent_at, approval.code_attempts, approval.code_sends)
    approval.code_digest = _code_digest(approval, code)
    approval.code_sent_at = timezone.now()
    approval.code_attempts = 0
    approval.code_sends += 1
    # The code is stored only if it was mailed: a refused message leaves the last code and the send count as they were.
    try:
        with transaction.atomic():
            approval.save(update_fields=['code_digest', 'code_sent_at', 'code_attempts', 'code_sends'])
            notify.approval_code(approval.email, code, first)
    except Exception:
        approval.code_digest, approval.code_sent_at, approval.code_attempts, approval.code_sends = kept
        raise


def check_code(approval, code):
    if not code_is_live(approval):
        raise ApprovalError('That code has expired or was tried too many times. Ask for a new one.')
    approval.code_attempts += 1
    approval.save(update_fields=['code_attempts'])
    if not hmac.compare_digest(approval.code_digest, _code_digest(approval, ''.join(code.split()))):
        left = MAX_ATTEMPTS - approval.code_attempts
        raise ApprovalError('That code is not right.' + (' ' + str(left) + ' tries left.' if left else ' Ask for a new code.'))


def expected_name(person):
    return person['guardian'] if person.get('child') else person['name']


def _same_name(typed, wanted):
    return ' '.join(typed.split()).casefold() == ' '.join(wanted.split()).casefold()


def sign(approval, code, typed_name, ticked, address):
    """Save the signed copy and set signed_on. Everything but the mailbox proof is checked again here."""
    if not ticked:
        raise ApprovalError('Tick the box to sign.')
    with hh.session() as data:
        person = hh.person_by_slug(data, approval.person_slug)
        if not person or (person.get('signed_on') and stop.permission_current(person)):
            raise ApprovalError('This approval is no longer open.')
        if not _same_name(typed_name, expected_name(person)):
            raise ApprovalError('Type the full name exactly as it is written above: ' + expected_name(person) + '.')
        check_code(approval, code)
        claimed = Approval.objects.filter(pk=approval.pk, used_at__isnull=True).update(used_at=timezone.now())
        if not claimed:
            raise ApprovalError('This link was already used.')
        now = datetime.now(tz.utc)
        local = now.astimezone()
        agent = hh.agent_for(data, person)
        copy = _signed_page(hh.form_body(data, person), person, typed_name, now, local, approval.email, address)
        draft = paths.private_dir(paths.data_root() / 'site') / ('signing-' + secrets.token_hex(6) + '.html')
        paths.private_file(draft, copy)
        try:
            household.record_signature(person, draft, when=local.date().isoformat(), wording=form.SCOPE)
        except Exception:
            Approval.objects.filter(pk=approval.pk).update(used_at=None)
            raise
        finally:
            draft.unlink()
        person['signed_name'] = ' '.join(typed_name.split())
        person['signed_at'] = local.isoformat(timespec='seconds')
        person['signed_email'] = approval.email
        stamp = person['signed_at']
        agent_name = agent['name']
        recipient = approval.email
        name = person['name']
    notify.signed(recipient, name, agent_name, stamp)
    return stamp


def _signed_page(body, person, typed_name, now, local, email, address):
    e = html.escape
    return ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Signed authorization, ' + e(person['name']) + '</title></head><body>'
            + body.replace('<p class="sign">', '<p class="sign signed-by">') +
            '<h2>Electronic signature</h2>'
            '<p>Signed electronically by <strong>' + e(' '.join(typed_name.split())) + '</strong>'
            + (' for <strong>' + e(person['name']) + '</strong>, a child, as parent or guardian' if person.get('child') else '') + '.</p>'
            '<p>Date and time: ' + e(local.isoformat(timespec='seconds')) + ' (' + e(now.isoformat(timespec='seconds')) + ' UTC)</p>'
            '<p>Link and 6-digit code were sent to and entered from: <strong>' + e(email) + '</strong></p>'
            '<p>Connection: ' + e(address or 'unknown') + '</p>'
            '<p>The signer ticked the box saying: I have read this permission, I intend to sign it electronically, and I understand '
            'an electronic signature counts as a signature on paper.</p></body></html>')
