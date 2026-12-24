"""One approval: a mailed link to the relative, which opens the permission form; a typed name and a tick sign it."""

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
MAX_LINKS_PER_DAY = 3


class ApprovalError(Exception):
    pass


def _digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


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


def expected_name(person):
    return person['guardian'] if person.get('child') else person['name']


def _same_name(typed, wanted):
    return ' '.join(typed.split()).casefold() == ' '.join(wanted.split()).casefold()


def sign(approval, typed_name, ticked, address):
    """Save the signed copy and set signed_on. The link, still unused and unexpired, is the proof the signer holds the mailbox; the rest is checked again here."""
    if not ticked:
        raise ApprovalError('Tick the box to sign.')
    with hh.session() as data:
        person = hh.person_by_slug(data, approval.person_slug)
        if not person or (person.get('signed_on') and stop.permission_current(person)):
            raise ApprovalError('This approval is no longer open.')
        if not _same_name(typed_name, expected_name(person)):
            raise ApprovalError('Type the full name exactly as it is written above: ' + expected_name(person) + '.')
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
            '<p>The link was mailed to <strong>' + e(email) + '</strong> and opened from the connection below.</p>'
            '<p>Connection: ' + e(address or 'unknown') + '</p>'
            '<p>The signer ticked the box saying: I have read this permission, I intend to sign it electronically, and I understand '
            'an electronic signature counts as a signature on paper.</p></body></html>')
