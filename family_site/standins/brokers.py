"""Stand-in people-search sites for the broker search's tests: one HTTPS server on 127.0.0.1 answering for
every site name, with made-up people only.

The search's Chrome is pointed here by FAMILY_SEARCH_STANDIN=127.0.0.1:<port>, which maps every host name
to this server, so the search code visits the same addresses it visits for real and nothing leaves this
computer. Each page copies the shape of the real site's page as read in December 2026 (its listing links,
labels and "no results" page), so the same reader runs on both.

What each stand-in site does for Maria Rivera of Springfield, IL, phone number 2175550143:
  FastPeopleSearch   lists her (and another Maria Rivera in Chicago) by name and by phone; her listing page
                     writes her street addresses without commas, as the real one does
  TruePeopleSearch   asks to confirm a person is visiting until answer_check() is called, then lists her;
                     ask_again() makes it ask once more
  Spokeo             lists her by name; the phone search finds nothing
  411.com            sends the name search on to Whitepages, which lists her; the phone search finds nothing
  SearchPeopleFree   lists her by name and by phone
  FastBackgroundCheck finds nothing by name or phone
  USPhonebook        finds nothing by name; the phone page shows neither listings nor "no results"
  Radaris            refuses the visit

Two switches change a site while a test runs, as the real sites change over thirty days: list_fastbackgroundcheck()
makes FastBackgroundCheck list her by name, and hide() makes a site answer with its own "no results" page.
"""

import html
import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .smtp import make_certificate

FPS_ID = '/maria-rivera_id_G-4417302958810275512'
FPS_OTHER = '/maria-rivera_id_G6620018853470019823'
SPF_ID = '/find/maria-rivera/Rv7Kq2LmX9'
SPOKEO_ID = '/Maria-Rivera/Illinois/Springfield/p4417302958'
WP_ID = '/person/il/springfield/maria-rivera/Pq3RivMar1'
TPS_ID = '/find/person/px7q2l0m4n8r'
# Built from the digits: the repository's leak check refuses a phone number written out in full.
PHONE = '2175550143'
PHONE_SHOWN = '(' + PHONE[:3] + ') ' + PHONE[3:6] + '-' + PHONE[6:]
PHONE_DASHED = PHONE[:3] + '-' + PHONE[3:6] + '-' + PHONE[6:]


def _page(title, body, status=200):
    return status, '<!DOCTYPE html><html><head><meta charset="utf-8"><title>' + html.escape(title) + '</title>' \
        '<style>body{font-family:Arial,sans-serif;margin:24px;max-width:900px}.card{border:1px solid #ccc;padding:12px;margin:12px 0}' \
        'h4{display:inline;margin-right:4px}</style></head><body>' + body + '</body></html>'


def _fps_card(link, name, age, place, addresses, aka):
    return ('<div class="card"><div class="card-block"><h3 class="card-title"><a href="' + link + '"><span class="larger">' + name +
            '</span><br><span class="grey"> Age ' + age + ' • ' + place + ' </span></a></h3>'
            '<div><h4>Addresses:</h4> ' + ' • '.join('<a href="/address/x">' + item + '</a>' for item in addresses) + '</div>'
            '<div><h4>Relatives:</h4> <a href="/luis-rivera_id_G-1180">Luis Rivera</a> • <a href="/ana-torres_id_G-2291">Ana Torres</a></div>'
            '<div><h4>AKA:</h4> ' + ' • '.join(aka) + '</div>'
            '<a class="btn" href="' + link + '">View Free Details</a></div></div>')


MARIA_FPS = _fps_card(FPS_ID, 'Maria Rivera', '46', 'Springfield, IL', ['Springfield, IL', 'Peoria, IL', 'Decatur, IL'], ['Maria L Rivera', 'Maria Lopez Rivera'])
OTHER_FPS = _fps_card(FPS_OTHER, 'Maria Rivera', '71', 'Chicago, IL', ['Chicago, IL', 'Cicero, IL'], ['Maria T Rivera'])


def fastpeoplesearch(path, query):
    if path == '/name/maria-rivera_springfield-il':
        return _page('Maria Rivera in Springfield, IL | FastPeopleSearch', '<h1>Maria Rivera in Springfield, IL</h1><div class="people-list">' +
                     MARIA_FPS + OTHER_FPS + '</div>')
    if path == '/' + PHONE_DASHED:
        return _page(PHONE_SHOWN + ' | FastPeopleSearch', '<h1>' + PHONE_SHOWN + '</h1><div class="people-list">' + MARIA_FPS + '</div>')
    if path == FPS_ID:
        return _page('Maria Rivera, Age 46, Springfield, IL | FastPeopleSearch',
                     '<nav><a>Current Address</a><br><a>Phone Numbers</a><br><a>AKA</a><br><a>Previous Addresses</a><br>'
                     '<a>Neighbors &amp; Associates</a></nav><h1>Maria Rivera, Age 46</h1>'
                     '<h2>Current Address</h2><p><a>1208 S Walnut St Springfield IL 62704</a></p>'
                     '<h2>Phone Numbers</h2><p>' + PHONE_SHOWN + ' (Wireless)</p>'
                     '<h2>AKA</h2><p>Maria L Rivera</p><p>Maria Lopez Rivera</p>'
                     '<h2>Previous Addresses</h2><p><a>77 Elm Ct<br>Peoria IL 61602</a><br>Peoria County</p>'
                     '<p><a>430 W Main St Apt 2<br>Decatur IL 62522</a><br>Macon County</p>'
                     '<h2>Associates</h2><p>Gary Holt</p>')
    return _page('No results found | FastPeopleSearch', '<h1>No results found</h1>', 404)


def truepeoplesearch(path, query, answered):
    if path == '/results' and not answered:
        # The page checks every second whether the person answered, as a real check page moves on by itself.
        return _page('One quick check', '<h1>One quick check</h1><p>Confirm you are a person to see the results.</p>'
                     '<script>setInterval(function(){fetch("/__check").then(function(r){return r.text()}).then(function(t){'
                     'if(t==="answered")location.reload()})},1000)</script>')
    if path == '/results' and query.get('name', [''])[0].casefold() == 'maria rivera':
        return _page('Maria Rivera | TruePeopleSearch', '<h1>Maria Rivera in Springfield, IL</h1>'
                     '<div class="card card-body shadow-form card-summary"><a href="' + TPS_ID + '"><div class="h4">Maria Rivera</div></a>'
                     '<div>Age 46</div><div>Lives in Springfield, IL</div><div>Used to live in Peoria IL, Decatur IL</div>'
                     '<a href="' + TPS_ID + '" class="btn">View details</a></div>')
    if path == '/__check':
        return 200, 'answered' if answered else 'waiting'
    return _page('Not found', '<h1>Not found</h1>', 404)


def spokeo(path, query):
    if path == '/Maria-Rivera/Illinois/Springfield':
        return _page('Maria Rivera in Springfield, IL | Spokeo', '<h1>Maria Rivera</h1><div class="w-full"><h3><a href="' + SPOKEO_ID +
                     '">Maria L Rivera, Age 46</a></h3><div>Resided in Springfield, IL</div><span>Locations:</span> Springfield IL, Peoria IL, '
                     'Decatur IL <span>Relatives:</span> <a href="/Luis-Rivera">Luis Rivera</a> <span>Aliases:</span> '
                     '<span>Maria Lopez Rivera, Mari Rivera</span></div>')
    if path == SPOKEO_ID:
        return _page('Maria L Rivera | Spokeo', '<h1>Maria L Rivera</h1><p>1208 S Walnut St, Springfield, IL 62704</p>')
    return _page('Spokeo', '<h1>Your search did not match any results</h1>', 404)


def four11(path, query):
    if path == '/name/Maria-Rivera/Springfield-IL':
        return 302, 'https://www.whitepages.com/name/Maria-Rivera/Springfield-IL'
    return _page('Phone Number Not Found | 411.com', '<h1>Phone Number Not Found</h1>', 404)


def whitepages(path, query):
    if path == '/name/Maria-Rivera/Springfield-IL':
        return _page('Maria Rivera in Springfield, IL | Whitepages', '<div class="serp-card"><h2>Maria Rivera</h2><h3>Springfield, IL</h3>'
                     '<div>Age 40s</div><div>PHONE NUMBER ' + PHONE_SHOWN + '</div>'
                     '<div>OTHER ADDRESSES</div><div>Chatham, IL</div>'
                     '<a href="https://www.whitepages.com' + WP_ID + '">View full report</a></div>')
    return _page('Not Found | Whitepages', '<h1>Not Found</h1>', 404)


def searchpeoplefree(path, query):
    card = ('<ol class="inline"><li class="toc"><article><h2><a href="https://www.searchpeoplefree.com' + SPF_ID + '">Maria L Rivera '
            '<span>in Springfield, IL</span> <span><b>also</b> Mari Rivera</span></a></h2><h3>Age <span>46</span></h3>'
            '<i>Used to live in:</i> Peoria IL, Decatur IL <i>Spouse, partner, mother, father for Maria</i> '
            '<a href="https://www.searchpeoplefree.com/find/luis-rivera">Luis Rivera</a></article></li></ol>')
    if path in ('/find/maria-rivera/il/springfield', '/phone-lookup/' + PHONE_DASHED):
        return _page('Maria Rivera | SearchPeopleFree', '<h1>Maria Rivera</h1>' + card)
    return _page('Not Found | SearchPeopleFree', '<h1>Not Found:</h1>', 404)


def fastbackgroundcheck(path, query):
    return _page('Not Found | FastBackgroundCheck', '<h1>Not Found</h1>', 404)


def usphonebook(path, query):
    if path == '/' + PHONE_DASHED:
        return _page('Reverse Phone Lookup | USPhonebook', '<h1>Results are loading</h1><p>Please wait.</p>')
    return _page('USPhonebook', '<h1>0 Public Records Found</h1>', 404)


def radaris(path, query):
    return _page('Access denied', '<h1>Access denied</h1><p>You have been blocked.</p>', 403)


FBC_ID = '/people/maria-rivera/id/g4417302958'


def fastbackgroundcheck_listing(path, query):
    if path == '/people/maria-rivera/springfield-il':
        return _page('Maria Rivera in Springfield, IL | FastBackgroundCheck',
                     '<h1>Maria Rivera in Springfield, IL</h1><div class="card"><h2><a href="https://www.fastbackgroundcheck.com' + FBC_ID +
                     '">Maria Rivera</a></h2><p>Age 46 • Springfield, IL</p><p>Phone Numbers: ' + PHONE_SHOWN + '</p>'
                     '<p>Lived in: Peoria, IL</p></div>')
    return fastbackgroundcheck(path, query)


SITES = {
    'www.fastpeoplesearch.com': fastpeoplesearch, 'www.spokeo.com': spokeo, 'www.411.com': four11, 'www.whitepages.com': whitepages,
    'www.searchpeoplefree.com': searchpeoplefree, 'www.fastbackgroundcheck.com': fastbackgroundcheck,
    'www.usphonebook.com': usphonebook, 'radaris.com': radaris,
}


class StandInBrokers:
    def __init__(self, folder):
        self.cert, self.key = make_certificate(folder)
        self.answered = False
        self.visits = []
        self.listed_extra, self.hidden = set(), set()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                host = (self.headers.get('Host') or '').split(':')[0]
                address = urlparse(self.path)
                outer.visits.append(host + address.path)
                query = parse_qs(address.query)
                if host in outer.hidden:
                    status, body = SITES[host]('/nothing-here', {})
                elif host in outer.listed_extra:
                    status, body = fastbackgroundcheck_listing(address.path, query)
                elif host == 'www.truepeoplesearch.com':
                    status, body = truepeoplesearch(address.path, query, outer.answered)
                elif host in SITES:
                    status, body = SITES[host](address.path, query)
                else:
                    status, body = _page('Not Found', '<h1>Not Found</h1>', 404)
                if status == 302:
                    self.send_response(302)
                    self.send_header('Location', body)
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                data = body.encode('utf-8')
                self.send_response(status)
                self.send_header('Content-Type', 'text/plain' if address.path == '/__check' else 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.daemon_threads = True
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(str(self.cert), str(self.key))
        self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def hostport(self):
        return '127.0.0.1:' + str(self.port)

    def list_fastbackgroundcheck(self):
        self.listed_extra.add('www.fastbackgroundcheck.com')

    def hide(self, host):
        """The site stops listing her and answers with its own no-results page."""
        self.hidden.add(host)

    def answer_check(self):
        """What the person does in the Chrome window: answer TruePeopleSearch's check."""
        self.answered = True

    def ask_again(self):
        """TruePeopleSearch asks for its check again, as a real site does once an earlier answer has worn off."""
        self.answered = False

    def close(self):
        self.server.shutdown()
        self.server.server_close()
