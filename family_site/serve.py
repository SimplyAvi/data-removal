"""Run the site with waitress, on 127.0.0.1 only.

    python -m family_site.serve            serve
    python -m family_site.serve --prepare  create or update the database and the operator's account, then exit
"""

import logging
import os
import sys

HOST = '127.0.0.1'


def prepare():
    import django
    from django.core.management import call_command
    django.setup()
    call_command('migrate', interactive=False, verbosity=0)
    from family_site.portal import accounts, setup
    setup.token()
    return accounts.ensure_operator()


def log_to_standard_error():
    """Set up the handler waitress's serve() would, with logging.basicConfig, and give it the filter that keeps a
    deleted person's folder name out. serve()'s own basicConfig then adds nothing, as the root logger has a handler.
    Under launchd standard error is logs/site.err (family/site.job)."""
    from family import job_logs
    logging.basicConfig()
    for handler in logging.getLogger().handlers:
        handler.addFilter(job_logs.UnlistedFolders())


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'family_site.settings')
    chosen = os.environ.get('FAMILY_SITE_HOST', HOST)
    if chosen != HOST:
        print('The family site is served on 127.0.0.1 only. Refusing to bind ' + chosen + '.', file=sys.stderr)
        return 2
    from family import site
    site.refresh_running_venv(lambda text: print(text, file=sys.stderr))
    made = prepare()
    if '--prepare' in argv:
        print('Site ready.' + (' Operator account: ' + ', '.join(made) if made else ' No operator is set up yet; run family.py setup --you first.'))
        return 0
    from waitress import serve
    from family_site.wsgi import application
    from family_site.portal import removals
    from django.conf import settings
    log_to_standard_error()
    removals.start_loop()
    serve(application, host=HOST, port=settings.PORT, threads=4, ident='family-site')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
