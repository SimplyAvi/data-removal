"""python3 family.py people-search: install, run and schedule commands."""

from . import ps_install, ps_run, ps_schedule


def add_parser(sub):
    parser = sub.add_parser('people-search', help='the people-search form filler (auto-identity-remove), run from this Mac')
    actions = parser.add_subparsers(dest='ps_action')
    actions.add_parser('install', help='install the pinned release (2.2.0, MIT) into the household folder')
    run = actions.add_parser('run', help='fill the people-search and caller-ID forms for you and each signed person')
    run.add_argument('--first', action='store_true', help='the first pass, run by you at the terminal')
    schedule = actions.add_parser('schedule', help='install, status or uninstall the monthly job')
    schedule.add_argument('action', choices=['install', 'status', 'uninstall'])
    return parser


def dispatch(args, parser):
    action = args.ps_action
    if action == 'install':
        info = ps_install.install()
        print('Installed auto-identity-remove ' + info['version'] + ' in ' + str(ps_install.app_dir()) + '.')
        print('Its LICENSE is ' + str(ps_install.app_dir() / 'LICENSE') + '.')
    elif action == 'run':
        return ps_run.run(first=args.first)
    elif action == 'schedule':
        if args.action == 'install':
            print(ps_schedule.install())
        elif args.action == 'uninstall':
            ps_schedule.uninstall()
            print('Removed the people-search job.')
        else:
            print('\n'.join(ps_schedule.status_lines()))
    else:
        parser.print_help()
        return 2
    return 0
