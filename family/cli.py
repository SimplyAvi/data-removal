"""Household commands. Family details and mailbox passwords are typed here, not stored in the project."""

import argparse
import getpass
import sys

from . import checklist, form, holds, household, job_logs, people_search, priority, ps_config, ps_install, report, schedule, site, upstream
from .errors import HouseholdError


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog='family.py',
        description='Run data-broker removal for yourself and each family member who has signed a form.',
        epilog='Records stay in ~/FamilyDataRemoval (mode 0700), not in this project. '
               'Set FAMILY_DATA_HOME to use another full path.')
    sub = parser.add_subparsers(dest='command')

    setup = sub.add_parser('setup', help='add or edit a person, then run the letters tool’s setup and optout-all once. '
                         'A relative’s first batch is only drafted until their signed form is recorded')
    setup.add_argument('--name', default='')
    setup.add_argument('--emails', default='', help='emails brokers may already know, separated by commas')
    setup.add_argument('--city', default='')
    setup.add_argument('--state', default='')
    setup.add_argument('--mailbox', default='', help='the mailbox the requests are sent from, at any provider. '
                       'A relative uses yours, so leave it out for them')
    setup.add_argument('--smtp-server', default='', help='sending server, such as smtp.example.com, for a provider the letters tool does not know')
    setup.add_argument('--graph-client-id', default='', help='client ID of your own Microsoft app registration, for Outlook.com, Hotmail and Live')
    # Two flags on one destination, not BooleanOptionalAction: that needs Python 3.9 and the project supports 3.8.
    setup.add_argument('--privacy-only', dest='privacy_only', action='store_true', default=None,
                       help='your mailbox is new and used only for these requests, so brokers are not given it to search by. '
                            'Asked when you set yourself up, default no')
    setup.add_argument('--no-privacy-only', dest='privacy_only', action='store_false', help='your mailbox may be used to find you')
    who = setup.add_mutually_exclusive_group()
    who.add_argument('--you', action='store_true', help='this person is you, the one running the tool')
    who.add_argument('--member', action='store_true', help='this person is a family member')
    setup.add_argument('--zip', default='', help='ZIP code (asked only once the people-search tool is installed)')
    setup.add_argument('--phone', default='', help='10-digit US phone (asked only once the people-search tool is installed)')
    setup.add_argument('--aliases', default='', help='other names used, separated by commas (people-search only)')
    setup.add_argument('--child', action='store_true', help='under 18; a parent or guardian signs')
    setup.add_argument('--guardian', default='')

    forms = sub.add_parser('form', help='write a printable authorization form')
    forms.add_argument('name', nargs='?', default='')
    forms.add_argument('--all', action='store_true')

    signed = sub.add_parser('signed', help='copy a signed scan into that person’s folder and record the date')
    signed.add_argument('name')
    signed.add_argument('file')
    signed.add_argument('--wider', action='store_true', help='the scan shows “Permission wording number: 2”, the one that covers marketing calls, texts and mail')

    sub.add_parser('status', help='list each person and whether their form is signed')
    sub.add_parser('run', help='letters-tool auto --send --inbox for you and each signed person only, '
                                 'after sending a first batch that waited for their signed form. '
                                 'New letters go once that person has answered the warning with send')

    sched = sub.add_parser('schedule', help='install, status, or uninstall the Monday 9 AM job')
    sched.add_argument('action', choices=['install', 'status', 'uninstall'])

    pace = sub.add_parser('pace', help='how many new letters each weekly run writes for each person: first-20 or first-50. '
                                       'The phone-and-mail companies come first at either pace; with no answer it shows the pace')
    pace.add_argument('answer', nargs='?', choices=sorted(priority.PACES))

    sub.add_parser('report', help='write this quarter’s local HTML report')

    check = sub.add_parser('checklist', help='the 17 free anti-scam steps, and the newer call, text and mail steps, for one person')
    check.add_argument('name')
    check.add_argument('--done', default='', help='mark a step done, by its id')
    check.add_argument('--undo', default='', help='clear a step')

    tel = sub.add_parser('telecom', help='the letters tool’s telecom, in one person’s folder: stop their phone company selling their data')
    tel.add_argument('name')
    tel.add_argument('carrier', nargs='?', default='', help='their carrier or brand; leave out to see them all')
    tel.add_argument('--phone', default=None, help='the phone number they have with it; asked if left out')
    tel.add_argument('--drop', action='store_true', help='it is not theirs: write nothing new to it')

    sent = sub.add_parser('sent', help='the letters tool’s sent, in one person’s folder: record a form you submitted for them, '
                                       'so its clock starts')
    sent.add_argument('name')
    sent.add_argument('refs', nargs='+', metavar='REF', help='the reference beside the form on their forms page')

    send = sub.add_parser('send', help='the letters tool’s send, in one person’s folder at a terminal: answer its warning about '
                                       'companies that may not hold them yet once, so each run sends the new letters it writes')
    send.add_argument('name')

    site_parser = sub.add_parser('site', help='the family website: install, start, stop, status, open (served on 127.0.0.1 only). open does install, start and opening the page in one, as the Family Removal app does')
    site_parser.add_argument('action', choices=['install', 'start', 'stop', 'status', 'open'])
    site_parser.add_argument('--python', default='', help='Python 3.10 or newer to build the site virtualenv with (install only)')

    ps_parser = people_search.add_parser(sub)

    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 2
    try:
        return {
            'setup': cmd_setup, 'form': cmd_form, 'signed': cmd_signed, 'status': cmd_status,
            'run': cmd_run, 'pace': cmd_pace, 'schedule': cmd_schedule, 'site': cmd_site, 'report': cmd_report, 'checklist': cmd_checklist, 'telecom': cmd_telecom,
            'sent': cmd_sent, 'send': cmd_send, 'people-search': lambda parsed: people_search.dispatch(parsed, ps_parser),
        }[args.command](args) or 0
    except HouseholdError as problem:
        print(problem, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print('\nStopped. Nothing further was sent.', file=sys.stderr)
        return 130


def cmd_setup(args):
    data, _file = household.load()
    name = args.name or _ask('Full legal name')
    if args.you:
        you = True
    elif args.member:
        you = False
    else:
        default = 'n' if household.captain(data) else 'y'
        you = _yes(_ask('Is this you, the person running the tool? (y/n)', default))
    existing = _in_operators_household(data, name, you)
    if existing and 'added_by' in existing:
        # The website records who adds each person and whose mailbox sends; setup here would hand them to the operator.
        raise HouseholdError(existing['name'] + ' was added on the website. Change their details there.')
    emails = args.emails or _ask('Emails brokers may already know, separated by commas')
    city = args.city or _ask('City')
    state = args.state or _ask('State')
    shared = not you
    operator = household.captain(data)
    if shared and args.mailbox:
        raise HouseholdError('A relative uses your mailbox, so leave --mailbox out for them.')
    if shared and not operator:
        raise HouseholdError('Set yourself up first, then add family members.')
    if shared:
        mailbox = operator['mailbox']
    else:
        mailbox = args.mailbox or _ask('Your mailbox address, at any provider')
    child = args.child or (not args.you and not args.member and not you and _yes(_ask('Is this person under 18? (y/n)', 'n')))
    guardian = args.guardian
    if child and not guardian:
        guardian = _ask('Parent or guardian’s full legal name')
    kind = upstream.provider(mailbox) if '@' in mailbox else 'known'
    smtp_server, client_id = args.smtp_server, args.graph_client_id
    if kind == 'other' and not shared and not smtp_server:
        smtp_server = _ask('Sending (SMTP) server for ' + mailbox + ', such as smtp.example.com')
    if kind == 'graph' and not shared and not client_id:
        client_id = _ask('Client ID of your own Microsoft app registration (Azure portal)')
    private = False
    if you:
        private = args.privacy_only
        if private is None:
            private = _yes(_ask('Is ' + mailbox + ' new, and used only for these requests? Brokers are then not given it to search by. (y/n)', 'n'))
    extra = _people_search_answers(args, data, name, you)
    password = ''
    if kind != 'graph':
        whose = 'the mailbox ' + mailbox + (' that sends for ' + ' '.join(name.split()) if shared else '')
        password = _secret('App password for ' + whose + ' (not shown): ')
        if not password:
            raise HouseholdError('No app password entered. Nothing was saved.')
    # Every question is answered by now, so the record is loaded again: anything the website saved meanwhile stays.
    with household.edit() as data:
        person = household.add_or_edit(
            data, name=name, emails=_split_emails(emails), city=city, state=state, mailbox=mailbox,
            you=you, child=child, guardian=guardian, smtp_server=smtp_server, graph_client_id=client_id, private=private, **extra)
        # Run's own rule: a relative's letters claim their signed permission, so none go before it is recorded.
        send = any(other['slug'] == person['slug'] for other in household.eligible(data))
        # Each relative's record copies the mailbox that sends for them, so a changed mailbox is copied again.
        # A new password alone also leaves their folders on the old one, so every relative is saved again below.
        stale_all = household.relatives_sent_by(data, person)
        for other in stale_all:
            other.update(mailbox=person['mailbox'], smtp_server=person.get('smtp_server', ''), graph_client_id=person.get('graph_client_id', ''))
        stale_all = [dict(other) for other in stale_all]
        namesakes = [other['slug'] for other in data['people'] if other is not person and household.same_name(other['name'], person['name'])]
    print('Saved ' + person['name'] + ' in ' + person['home'] + '.')
    if namesakes:
        # Commands that take a name need the folder name once two people share it.
        print('Someone in another household is also named ' + person['name'] + ' (' + ', '.join(namesakes) + '). This is a separate person. '
              'Where a command takes a name, give theirs as ' + person['slug'] + '.')
    if kind == 'graph':
        print('Outlook.com, Hotmail and Live use Microsoft sign-in, so no app password is saved. Follow the sign-in steps shown.')
    else:
        print('The app password is not written to the household file. The letters tool stores it in the Keychain.')
    upstream.setup_person(person, password, send=send)
    _hold_first_batch(person['slug'], not send)
    if send:
        print('Setup finished for ' + person['name'] + '. First opt-out batch was run once.')
        _forms_pointer(person, upstream.waiting(person)['forms'])
    else:
        slug = person['slug']
        print('Setup finished for ' + person['name'] + '. Their first opt-out batch is drafted. '
              'Nothing was sent, because each letter says it goes with their signed permission.')
        print('Print their form with python3 family.py form ' + slug + ', then record the signed copy with '
              'python3 family.py signed ' + slug + ' FILE. The next python3 family.py run sends the batch. '
              'Submit none of their forms before then.')
    for other in stale_all:
        if upstream.keeps_mailbox(other):
            upstream.save_mailbox(other, password)
            print('Saved the new mailbox password for ' + other['name'] + '.')
    return 0


def _hold_first_batch(slug, held):
    """Record whether this person's first batch waits for their signed form. Run sends a held one."""
    with household.edit() as data:
        for person in data['people']:
            if person['slug'] == slug:
                if held:
                    person['first_batch_held'] = household.today()
                else:
                    person.pop('first_batch_held', None)


def _in_operators_household(data, name, you):
    """The person setup would change: the operator for --you, else the operator's relative of that name.

    Setup adds to the operator's own household only, so a namesake in a member's household is never changed.
    """
    operator = household.captain(data)
    if you:
        return operator if operator and household.same_name(operator['name'], name) else None
    return household.in_household(data, operator['slug'], name) if operator else None


def _people_search_answers(args, data, name, you):
    """ZIP, phone and aliases are asked only once the people-search tool is installed."""
    if not ps_install.is_installed():
        return {}
    existing = _in_operators_household(data, name, you) or {}
    zip_code = args.zip or _ask('ZIP code', existing.get('zip', ''))
    phone = args.phone or _ask('Phone number (10 digits, blank if none)', existing.get('phone', ''))
    aliases = [part.strip() for part in args.aliases.split(',') if part.strip()] if args.aliases else None
    return {'zip_code': ps_config.clean_zip(zip_code), 'phone': ps_config.clean_phone(phone) if phone.strip() else '', 'aliases': aliases}


def cmd_form(args):
    data, _file = household.load()
    if not data['people']:
        raise HouseholdError('Set someone up first: python3 family.py setup')
    if args.all:
        written = form.write_all(data)
    elif args.name:
        written = [form.write(household.find(data, args.name), household.captain(data))]
    else:
        raise HouseholdError('Name the person, or use form --all.')
    if not written:
        raise HouseholdError('No forms written.')
    print('Open this file and print it:')
    for path in written:
        print(path)
    return 0


def cmd_signed(args):
    with household.edit() as data:
        person = household.find(data, args.name)
        target = household.record_signature(person, args.file, wording=form.SCOPE if args.wider else 1)
    print('Recorded the signed form for ' + person['name'] + ' on ' + person['signed_on'] + '.')
    print(target)
    if person['signed_scope'] < form.SCOPE:
        print('Recorded as the earlier, brokers-only permission. Steps that ask companies to stop marketing wait for a form that shows wording number ' + str(form.SCOPE) + '; record it with --wider.')
    if person.get('first_batch_held'):
        print('The next python3 family.py run sends their first opt-out batch, drafted at setup.')
    return 0


def cmd_status(args):
    data, _file = household.load()
    print('\n'.join(household.status_lines(data)))
    return 0


def cmd_pace(args):
    with household.edit() as data:
        if args.answer:
            data['pace'] = args.answer
        chosen = priority.pace_of(data)
    print('Pace: ' + chosen + ', ' + str(priority.PACES[chosen]) + ' new letters each weekly run for each person, phone-and-mail companies first.')
    return 0


def cmd_run(args):
    data, _file = household.load()
    chosen = household.eligible(data)
    if not chosen:
        raise HouseholdError('No one can run yet. Set yourself up, and record a signed form for each relative.')
    failed = 0
    ran = {person['slug'] for person in chosen}
    for planned in data['people']:
        if planned['slug'] in ran:
            continue
        # Named under the household's hold, as in a turn: Stop and delete takes the lines naming its people out of this
        # run's log once it holds the household, so a line printed from the record read above could land after that.
        with holds.Runs() as held:
            person, _data = held.current(planned['slug'])
            if person is not None:
                print(job_logs.SKIPPED + person['name'] + ': ' + household.skip_reason(person) + '.')
    for planned in chosen:
        # Each turn holds the person's household, so Stop and delete cannot remove it while the letters tool works for
        # them, and reads the record again: one stopped since the run began is gone and gets nothing.
        with holds.Runs() as held:
            person, data = held.current(planned['slug'])
            if person is None:
                print('Skipped one person who is no longer in the household record.')
                continue
            if not household.may_act(person):
                print(job_logs.SKIPPED + person['name'] + ': ' + household.skip_reason(person) + '.')
                continue
            failed += _run_for(person, data)
    return 1 if failed else 0


def _run_for(person, data):
    """One person's weekly turn. Returns how many of its steps failed."""
    failed = 0
    print(job_logs.TURN + person['name'] + '.')
    if person.get('first_batch_held'):
        try:
            _send_held_batch(person)
        except HouseholdError as problem:
            failed += 1
            print(problem, file=sys.stderr)
    try:
        upstream.auto(person, priority.pace_limit(data))
        waiting = upstream.waiting(person)
        _answer_pointer(person, waiting)
        _forms_pointer(person, waiting['forms'])
    except HouseholdError as problem:
        failed += 1
        print(problem, file=sys.stderr)
    return failed


def _send_held_batch(person):
    upstream.send_first_batch(person)
    _hold_first_batch(person['slug'], False)
    print('Ran the first opt-out batch for ' + person['name'] + ', held until their signed form was recorded.')


def cmd_schedule(args):
    if args.action == 'install':
        path = schedule.install()
        print('Installed the Monday 9:00 AM job.')
        print(path)
    elif args.action == 'uninstall':
        schedule.uninstall()
        print('Removed the Monday 9:00 AM job.')
    else:
        print('\n'.join(schedule.status_lines()))
    return 0


def cmd_site(args):
    if args.action == 'install':
        site.install(args.python or None)
        print('Installed the site software in ' + str(site.venv_dir()) + '. Start it with: python3 family.py site start')
    elif args.action == 'start':
        print('Started the site job.')
        print(site.start())
        link = site.setup_link()
        print('Open ' + (link or site.url()) + ' on this Mac. Nothing is published to the internet.')
        if link:
            print('That link sets you up in the browser. It works once.')
    elif args.action == 'open':
        site.open_setup()
    elif args.action == 'stop':
        site.stop()
        print('Stopped the site job.')
    else:
        print('\n'.join(site.status_lines()))
    return 0


def cmd_report(args):
    data, _file = household.load()
    path = report.write(data)
    print(path)
    return 0


def cmd_checklist(args):
    data, _file = household.load()
    person = household.find(data, args.name)
    if args.done and args.undo:
        raise HouseholdError('Use --done or --undo, not both.')
    if args.done or args.undo:
        with household.edit() as fresh:
            person = household.find(fresh, args.name)
            checklist.mark(person, args.done or args.undo, done=bool(args.done), today=household.today())
    extra = _more_lines(person)
    print('\n'.join(checklist.lines_for(person, extra)))
    return 0


def cmd_telecom(args):
    data, _file = household.load()
    person = household.find(data, args.name)
    argv = ['telecom'] + ([args.carrier] if args.carrier else [])
    if args.phone is not None:
        argv += ['--phone', args.phone]
    if args.drop:
        argv.append('--drop')
    upstream.at_terminal(person, argv)
    if args.carrier and not args.drop:
        # The tool's own closing line says to run its send, or its sent for a form-only carrier. Both would use the default folder.
        waiting = upstream.waiting(person)
        if waiting['letters']:
            print('\nFor ' + person['name'] + ', python3 family.py run sends what it wrote, not the letters tool’s own send.')
        _forms_pointer(person, waiting['forms'])
    return 0


def cmd_sent(args):
    data, _file = household.load()
    person = household.find(data, args.name)
    upstream.at_terminal(person, ['sent', *args.refs])
    return 0


def cmd_send(args):
    data, _file = household.load()
    person = household.find(data, args.name)
    if person['slug'] not in {other['slug'] for other in household.eligible(data)}:
        reason = household.skip_reason(person)
        if reason != 'no signed form':
            raise HouseholdError('Nothing is sent for ' + person['name'] + ': ' + reason + '.')
        raise HouseholdError('Nothing is sent for ' + person['name'] + ' until their signed form is recorded: '
                             'python3 family.py signed ' + person['slug'] + ' FILE')
    if person.get('first_batch_held'):
        # As in run: the tool's own send would mail the held batch as ordinary first letters, outside its optout-all.
        _send_held_batch(person)
    before = upstream.waiting(person)
    upstream.at_terminal(person, ['send', '--limit', str(priority.pace_limit(data))])
    after = upstream.waiting(person)
    if before['warning'] and not after['warning']:
        print('\nAnswered for ' + person['name'] + '. From now on python3 family.py run, typed or from the Monday job, '
              'sends the new letters it writes for them.')
    _answer_pointer(person, after)
    _forms_pointer(person, after['forms'])
    return 0


def _answer_pointer(person, waiting):
    """The tool's output says to run its own send once and answer its warning. That send would use the default folder.
    Where the family site is installed, the person's page there asks the same question, so no terminal is needed."""
    if not waiting['held_new']:
        return
    lead = ('\nFor ' + person['name'] + ', new letters wait until the letters tool’s warning about companies that may not hold them '
            'yet is answered once. ')
    if site.installed():
        print(lead + 'Answer it on the family site, not with the letters tool’s own send: open '
              + site.person_page(person['slug'], '#new-letters') + ' and press Write to them anyway.')
        return
    print(lead + 'Answer it with this, not the letters tool’s own send. At a terminal in the project folder, '
          'run: python3 family.py send ' + person['slug'])


def _forms_pointer(person, refs):
    """The tool's output and its forms page say to run its own sent, which would look in the default folder.
    Where the family site is installed, the person's forms page there records it, so no terminal is needed."""
    if not refs:
        return
    what = 'once that form is submitted' if len(refs) == 1 else 'once a form is submitted'
    lead = '\nFor ' + person['name'] + ', ' + what + ', record it '
    if site.installed():
        card = 'the card with reference ' + refs[0] if len(refs) == 1 else 'its card'
        print(lead + 'on the family site, not with the letters tool’s own sent: open ' + site.person_page(person['slug'], 'forms/')
              + ' and press I submitted it on ' + card + '.')
        return
    command = refs[0] if len(refs) == 1 else 'REF, with the reference beside it on the forms page'
    print(lead + 'with this, not the letters tool’s own sent. In the project folder, run: python3 family.py sent '
          + person['slug'] + ' ' + command)


def _more_lines(person):
    state_file = __import__('pathlib').Path(person['home']) / 'state.json'
    if not state_file.is_file():
        return []
    try:
        import json
        from fuck_data_brokers import errors, person as upstream_person
        state = json.loads(state_file.read_text(encoding='utf-8'))
        return upstream_person.more(state) if isinstance(state, dict) and state.get('profile') else []
    except (ValueError, OSError, KeyError, errors.Oops):
        return []


def _ask(label, default=''):
    suffix = ' [' + default + ']' if default else ''
    answer = input(label + suffix + ': ').strip()
    return answer or default


def _yes(answer):
    return answer.strip().casefold() in ('y', 'yes')


def _split_emails(text):
    return [part.strip() for part in text.split(',') if part.strip()]


def _secret(prompt):
    if sys.stdin.isatty():
        return getpass.getpass(prompt)
    # A pipe has no echo. A terminal prompt is the path that hides the password.
    return input()
