"""A printable authorization form. The 7063 block is the regulation’s own wording.

Quoted from California Code of Regulations, title 11, section 7063, as amended
operative 29 March 2023 (Register 2023, No. 13). That section covers a request
to delete, correct or know. It does not itself grant an opt-out, so the opt-out
sentence below is this form’s own limit, not a quote.
"""

import html
from pathlib import Path

from . import household, paths

# Bumped when the permission's wording widens. 1 covered data brokers and people-search sites only;
# 2 also covers companies that market by phone, text or mail. The page prints this number. An electronic signature
# records it; a paper scan records 2 only when the person recording it says the scan shows it, so an old printout never counts.
SCOPE = 2

# Public regulation text, not a paraphrase. A broker asked for proof gets this page.
CCR_7063 = (
    '(a) When a consumer uses an authorized agent to submit a request to delete, request to correct, '
    'or a request to know, a business may require the authorized agent to provide proof that the consumer '
    'gave the agent signed permission to submit the request. The business may also require the consumer to '
    'do either of the following: (1) Verify their own identity directly with the business. (2) Directly confirm '
    'with the business that they provided the authorized agent permission to submit the request. '
    '(b) Subsection (a) does not apply when a consumer has provided the authorized agent with power of attorney '
    'pursuant to Probate Code sections 4121 to 4130. A business shall not require power of attorney in order '
    'for a consumer to use an authorized agent to act on their behalf. '
    '(c) An authorized agent shall implement and maintain reasonable security procedures and practices to protect '
    'the consumer’s information. '
    '(d) An authorized agent shall not use a consumer’s personal information, or any information collected from '
    'or about the consumer, for any purposes other than to fulfill the consumer’s requests, verification, or fraud prevention.'
)





def mailbox_text(person):
    mailbox = html.escape(person.get('mailbox', ''))
    owner = person.get('mailbox_owner')
    if owner:
        return ('Requests are sent by ' + html.escape(owner) + ' from ' + mailbox + ', and replies come to that mailbox. '
                'Do not add it to marketing or people-search records.')
    return 'Mailbox the requests are sent from, and where replies go: ' + mailbox + '. Do not add it to marketing or people-search records.'


def render(person, operator):
    e = html.escape
    agent = operator['name'] if operator and operator['slug'] != person['slug'] else ''
    if agent:
        agent_block = (
            '<p>Authorized agent: <strong>' + e(agent) + '</strong>. '
            'This person lets the agent request deletion and opt-out of their personal information '
            'from data brokers and people-search sites, and ask companies to stop marketing calls, texts and mail '
            'to them, including on do-not-call lists, for that purpose only.</p>'
        )
    else:
        agent_block = (
            '<p>This person runs the requests for themselves. No separate agent is appointed. '
            'The request is still limited to deletion and opt-out of their personal information '
            'from data brokers and people-search sites, and to asking companies to stop marketing calls, texts and mail, '
            'including on do-not-call lists, for that purpose only.</p>'
        )
    if person.get('child'):
        signature = (
            '<p>This person is under 18. A parent or guardian signs for them. The child does not sign.</p>'
            '<p>Parent or guardian: <strong>' + e(person.get('guardian') or '') + '</strong></p>'
            '<p class="sign">Parent or guardian signature</p>'
        )
    else:
        signature = '<p class="sign">Signature of ' + e(person['name']) + '</p>'
    emails = ', '.join(e(address) for address in person.get('emails') or [])
    return '''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Authorization form, ''' + e(person['name']) + '''</title>
<style>
  @page { size: letter; margin: 0.7in; }
  body { font-family: Georgia, "Times New Roman", serif; color: #111; line-height: 1.4; max-width: 40rem; margin: 2rem auto; }
  h1 { font-size: 1.4rem; margin-bottom: 0.2rem; }
  h2 { font-size: 1rem; margin-top: 1.4rem; }
  p, li { font-size: 0.95rem; }
  .quote { font-size: 0.82rem; border-left: 3px solid #444; padding-left: 0.8rem; }
  .sign { margin-top: 2rem; border-top: 1px solid #111; width: 18rem; padding-top: 0.3rem; }
  .meta { margin-top: 2rem; }
</style>
</head>
<body>
<h1>Authorization to request deletion and opt-out</h1>
<p>Data brokers, people-search sites, and companies that market by phone, text or mail. For that purpose only. One year. Revocable in writing.</p>
''' + agent_block + '''
<h2>Person</h2>
<p>Name: <strong>''' + e(person['name']) + '''</strong><br>
City and state: ''' + e(person.get('city', '')) + ''', ''' + e(person.get('state', '')) + '''<br>
Emails brokers may already know: ''' + (emails or '(none)') + '''<br>
''' + mailbox_text(person) + '''</p>
<h2>What this permission allows</h2>
<ul>
<li>The person lets the named agent, or themselves if no agent is named, request deletion and opt-out of their personal information from data brokers and people-search sites.</li>
<li>The person also lets them ask companies to stop marketing calls, texts and mail to the person, including by adding the person’s numbers and address to do-not-call and do-not-mail lists.</li>
<li>That is the only purpose. The information is not to be used for anything else.</li>
<li>This permission lasts one year from the date signed.</li>
<li>It can be withdrawn in writing at any time. Withdrawal stops new requests. It does not undo a request already sent.</li>
<li>This form is not a power of attorney.</li>
</ul>
<h2>California authorized agent, 11 CCR 7063</h2>
<p>This signed form is the signed permission described in title 11, California Code of Regulations, section 7063. The section’s wording follows.</p>
<blockquote class="quote"><p>''' + e(CCR_7063) + '''</p></blockquote>
<p>A business may still ask the person to verify their identity, or to confirm this permission, directly. Showing this form does not waive that.</p>
''' + signature + '''
<p class="meta">Date signed: ____________________ &nbsp;&nbsp; Printed name: ____________________</p>
<p>Permission wording number: ''' + str(SCOPE) + '''</p>
<p>This wording is the regulation text, not legal advice. Have a lawyer read it before anyone uses it outside the family.</p>
</body>
</html>
'''


def write(person, operator, folder=None):
    folder = Path(folder) if folder else paths.private_dir(paths.data_root() / 'forms')
    path = folder / (person['slug'] + '.html')
    paths.private_file(path, render(person, operator))
    return path


def write_all(data):
    operator = household.captain(data)
    folder = paths.private_dir(paths.data_root() / 'forms')
    written = [write(person, operator, folder) for person in data['people']]
    if not written:
        return []
    combined = folder / 'all.html'
    parts = ['<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Authorization forms</title>',
             '<style>@page { size: letter; margin: 0.7in; } .break { break-after: page; }</style></head><body>']
    for person in data['people']:
        body = render(person, operator)
        inner = body.split('<body>', 1)[1].rsplit('</body>', 1)[0]
        parts.append('<section class="break">' + inner + '</section>')
    parts.append('</body></html>')
    paths.private_file(combined, ''.join(parts))
    return written + [combined]
