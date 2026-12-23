"""Every mail the site sends. They name first names only, never a surname."""

from django.conf import settings
from django.core.mail import send_mail
from django.urls import reverse

from . import hh


def _url(name, *args):
    return settings.SITE_URL + reverse(name, args=args)


def _send(to, subject, body):
    send_mail(subject, body + '\n\nThis mail was sent from the family removal site. If you did not expect it, ignore it.\n', None, [to])


def invite_member(to, inviter_name, invitee_first):
    _send(to, 'You are invited to the family removal site',
          'Hi ' + invitee_first + ',\n\n' + hh.first_name(inviter_name) + ' invited you to help remove family details from data brokers.\n'
          'Sign in with this email address at ' + _url('account_login') + ' and you get a 6-digit code by mail. There is no password.\n')


def invite_viewer(to, inviter_name, person_name):
    _send(to, 'You can see your results on the family removal site',
          'Hi ' + hh.first_name(person_name) + ',\n\n' + hh.first_name(inviter_name) + ' gave you access to see your own results.\n'
          'Sign in with this email address at ' + _url('account_login') + ' and you get a 6-digit code by mail. There is no password.\n')


def approval_link(to, agent_name, person_name, token, guardian_first='', again=False, renamed=False):
    greeting = guardian_first or hh.first_name(person_name)
    who = ('your child ' + hh.first_name(person_name)) if guardian_first else 'you'
    if renamed:
        _send(to, 'Please sign the permission again: the name on it changed',
              'Hi ' + greeting + ',\n\n' + hh.first_name(agent_name) + ' changed the name on the permission you signed for ' + who + '. '
              'A permission names the person it covers, so the earlier one no longer counts.\n\n'
              'Open this link, ask for a code to this address, read the permission and sign it again:\n' + _url('approve', token) + '\n\n'
              'The link works for 7 days. Nothing is sent for ' + ('your child' if guardian_first else 'you') + ' until you sign.\n')
        return
    if again:
        _send(to, 'Please approve a wider permission',
              'Hi ' + greeting + ',\n\n' + hh.first_name(agent_name) + ' would like to do more for ' + who + ': ask companies to stop marketing calls, texts and mail, '
              'including by adding ' + ('your child’s' if guardian_first else 'your') + ' numbers and address to do-not-call and do-not-mail lists. '
              'Your earlier permission only covers data brokers and people-search sites.\n\n'
              'Open this link, ask for a code to this address, read the wider permission and sign it:\n' + _url('approve', token) + '\n\n'
              'The link works for 7 days. Until you sign, the new steps wait and the earlier permission stays as it was.\n')
        return
    _send(to, 'Please approve a removal request',
          'Hi ' + greeting + ',\n\n' + hh.first_name(agent_name) + ' wants to ask data brokers to remove the details of ' + who + ' from their lists, '
          'and needs ' + 'your' + ' signed permission first.\n\n'
          'Open this link, ask for a code to this address, read the permission and sign it:\n' + _url('approve', token) + '\n\n'
          'The link works for 7 days. Nothing is sent for ' + ('your child' if guardian_first else 'you') + ' until you sign.\n')


def approval_code(to, code, first):
    _send(to, 'Your approval code: ' + code,
          'Hi ' + first + ',\n\nYour 6-digit code is ' + code + '. It works for 10 minutes. Type it on the approval page.\n')


def signed(to, person_name, agent_name, when):
    _send(to, 'Permission recorded',
          'Hi ' + hh.first_name(person_name) + ',\n\nYour signed permission for ' + hh.first_name(agent_name) + ' was recorded on ' + when + '.\n'
          'You can withdraw it at any time by telling ' + hh.first_name(agent_name) + ' in writing.\n')


def phone_page(to, agent_name, person_name, token, titles):
    _send(to, 'Your phone steps to stop scam calls and texts',
          'Hi ' + hh.first_name(person_name) + ',\n\n' + hh.first_name(agent_name) + ' sent a short list of steps that only you can do on your own phone:\n\n'
          + '\n'.join('- ' + title for title in titles) + '\n\n'
          'Open this page on your phone to see how, and press Done on each one as you finish it:\n' + _url('phone_shared', token) + '\n\n'
          'The link works for 30 days and shows only these steps.\n')


def invite_helper(to, member_name):
    _send(to, 'You are invited to help on the family removal site',
          'Hi,\n\n' + hh.first_name(member_name) + ' asked you to help manage their household, and the administrator approved it.\n'
          'Sign in with this email address at ' + _url('account_login') + ' and you get a 6-digit code by mail. There is no password.\n')
