# Family site

A small website for the family layer. People sign in with a 6-digit code mailed to any address, add relatives, approve once by e-signature, and read what was sent. It runs on this Mac at `127.0.0.1` only. Nothing is published to the internet.

Double-click **Family Removal** (`Family Removal.app`, in the folder with `family.py`). It installs the site software the first time (a few minutes; a notification says so), starts the site and opens the setup page in the browser, with no Terminal. Keep the app inside that folder. It does what `python3 family.py site open` does, and its log is `~/FamilyDataRemoval/logs/app.log`. The same steps by hand, which stay as the fallback:

```
python3 family.py site install     # once: Python 3.10+, installs the pinned packages into ~/FamilyDataRemoval/site-venv
python3 family.py site start       # launchd job; prints a one-time setup link
python3 family.py site status
python3 family.py site stop
python3 family.py site open        # install if needed, start, and open the page: what the app does
```

After `site install` and `site start`, nothing else needs Terminal: open the setup link, enter your details and mailbox app password, and the first letters go out with their progress shown. Then turn on the weekly run on the household list. Outlook.com, Hotmail and Live sign in through Microsoft and still use `python3 family.py setup --you`.

## How the pages read

Every page is in the Harbor look: a navy side menu that changes with the role (administrator, member or helper, relative who views), a sea-blue welcome band, white cards with coloured icon bubbles and an orange next-step box. Anonymous visitors get a public What this is page at `/about/`, Plans and prices at `/plans/`, Sign up at `/sign-up/` and Stop and delete at `/leave/`, each with a top bar. The home page says what the project is for, explains four steps (Find, Ask, Check, Stop) with this family's live counts, lists what needs you, and groups the family by household with a five-stage track (Signed, Letters, Search, Removing, Watching) and the weekly run line. A person's page opens with the one next step over five steps, the current one open. Dates read like November 16. The site stays script-free: every press is a `details` fold-out, a radio-and-label tab or filter read with `:has()`, or a link, and the styles stay inline in `templates/base.html`. `family_site/tests/test_guided_journey.py` walks it in headless Chrome.

## Who can do what

One access policy, `portal/policy.py`, decides every page. Each view is wrapped by `policy.guard('action')`, and a page that no action wraps (and is not marked `policy.public`) answers 404, so a new page is closed until someone opens it. A role outside a page's reach gets 404, never 403, so a page's existence is not revealed.

| | Administrator | Member | Helper | Viewer (a relative) |
| --- | --- | --- | --- | --- |
| Who they are | the one who ran setup, or a member the role was handed to | signed up on the site, or invited by the administrator; manages one household | a second manager of one member's household, approved by the administrator | invited by a manager to read one person's page |
| Progress and counts | every household | own household | own household | own page |
| Addresses, signed forms, saved pages, call log | own household, and a household only while it shares with the administrator or is on We handle it (read only) | own household | own household | own page (read only) |
| Add relatives, search, send letters and forms, record or mark forms, log unwanted contacts | own household only | yes | yes | no |
| Invite | new members | helpers (the administrator approves each before anyone is mailed), relatives who view | relatives who view | no |
| Take access away | any account but an administrator's | own helpers and viewers | own viewers | no |
| Weekly run, Monday pace, price, handing over the role | yes | no | no | no |
| Mailbox | own | own | no | no |
| Activity record | whole site | own household | own household | what concerns their own page |
| Withdraw permission | own | own | no | own |

The code and the household record call the administrator the operator or captain. Administrator visibility follows the progress-only answer. For a household that has not shared, the administrator sees the household as a first-letters-and-stage track with counts (letters, searches, listings, steps), with no names, places, addresses, signed forms, saved pages or call log; those pages answer 404. A member turns sharing on or off on People and access, and choosing the We handle it plan counts as sharing. The first time each day the administrator opens a sharing household's page, the activity record says so. For a household that does not share, the administrator's activity lines say only what kind of thing happened, and People and access lists a viewer without an address unless a household they view shares.

Anyone can sign up (the join answer is open-signup), and an account can also exist because someone invited that address. Sign-in codes last 10 minutes, allow 3 tries, and are rate-limited. Administrator sign-ins last 12 hours and everyone else's 14 days. A fresh mailed code (10 minutes, 3 tries, mailed to the account's own address) is asked again before an invite, a helper decision, removing an account, sharing, turning the weekly run on or off, saving a mailbox, setting the price or handing over the administrator role, when the sign-in is more than 15 minutes old; reading a page never asks.

Removing an account deletes it and ends its sign-ins at once; removing a member removes their helpers too, but the member's household is kept and paused: its records stay, the weekly run, the recheck clock, searches and letters all skip it, signing again does not lift the pause, and the site has no way to resume it yet. The administrator's progress row and the household's own pages say it is paused. Handing over the administrator role makes a chosen member the administrator and the old administrator a member, in the household record too, so the site never has none. A person who withdraws their permission is skipped by every run until they sign again (`withdrawn` in the household record; a member or administrator can start again from their own page, and a relative presses Sign again on their own page to be mailed a fresh approval link, which they sign as before). The site's own mail goes from the administrator's mailbox using the letters tool's saved settings (the Keychain entry beside them) and names first names only.

## Names and past addresses

A person's Fix details page changes their full legal name, their other names, place and emails. A name change keeps the person's page address and folder. For someone who signed (a relative; a member or the administrator ask for themselves, so nobody signs for them), the change also records `renamed` in the household record, because a permission names the person it covers. The site mails them a new approval link worded for a name change, and nothing runs for them (the weekly run, searches, sending) until they sign again under the new name. Signing, or recording a signed paper form, lifts the hold. A name someone else in the same household already has is refused, and renaming a member keeps their relatives sent from that member's mailbox.

Two households may each hold a person with the same full legal name. Adding a relative, entering your own details and renaming someone look the name up only in your own household, so the answer never depends on another household. A person added on the site gets a folder name, and so a page address, with a random four-letter tail, such as `maria-rivera-k3x9`, so the address never shows whether the plain name was taken; people set up in the terminal keep plain folder names. A helper request checks only your own household (your own address, a current helper, a request you already made, the helper limit) and otherwise answers Asked; whether the address already has an account is the administrator's to see when approving.

Each person's saved past addresses (the Past addresses page) go into the lookup details of every letter: one `Past address:` line each, after the location. The letters tool is not edited: `family/launch.py` wraps its `templates.details` in its own process, from the `FAMILY_PAST_ADDRESSES` list `family/upstream.py` sets for each run. Letters to regional services that take no street address are not changed.

## Sign up, plans and stopping

`/sign-up/` takes a first name, an email and a plan (Do it yourself, free, or We handle it, a monthly price per household that the administrator sets on the Settings page), lists what the person agrees to, and sends nothing until its unticked box is ticked. It mails a 6-digit code (10 minutes, 3 tries, the same send limits as sign-in: 3 a minute and 10 an hour for one address, 20 a minute for one source) and holds the form as a `PendingSignup` row with only a digest of the code. No account and no household record exists until the code is typed; an address that already has an account is mailed a note instead and gets no second account. Sign-up is closed while the site has no administrator. The new account is a member on the chosen plan with no household record until they enter their own details; a household is sealed to its member like any other, so its pages answer 404 to everyone else, and the administrator sees progress only, unless the household chose We handle it, which counts as sharing and is written in the family's activity when they save their details.

Names and addresses that are held elsewhere, in Your details, Add a relative, Ask for a helper and a name change on Fix details, all get the same neutral refusal, so the words do not say why. A refusal still shows that the name or address is held somewhere on the site, so each account may be refused only five times a day (only a changed name on Fix details meets the limit, so saving other details is never locked), which slows probing but does not stop it; letting two households share a name is a separate task.

Choosing We handle it opens the checkout, a stand-in page that charges nothing, takes no card and opens no payment account, and says so. Nothing in the site reaches a payment service; it stays that way until the person who runs the site says it is ready.

Stop and delete (`/leave/`, linked from the public bar, the footer and a member's side menu) shows what stopping does, then, for a member with a code mailed in the last 15 minutes and the box ticked, ends every request for the household and deletes its records: its people in `household.json` and their folders (signed forms, saved pages, mail settings and the Keychain password those point to), search pictures, printed forms, people-search results (the per-person counts in results.json and the scans and opt-outs the tool keeps in its own state.json), every database row about them (listings, removals, contacts, runs, approvals, phone links, helper requests, activity), the accounts of its helpers and of viewers who see nobody else, and the member's own account. A viewer who also sees another household keeps that access. The administrator's activity then says only that a household stopped and deleted its records. A request already mailed to a company is not called back. The combined printed forms and the quarterly reports cover every household, so every report is written again without the deleted people, including a report written before a rename. A household with a run still going cannot be stopped until it ends; a run left marked running for over an hour (cut short by a restart) is ignored. Only a member can stop: a helper, a relative who views and the administrator get 404.

## Approval

A member adds a relative (full name, city, state; ZIP, phone, other names optional) through `family/household.py`, so `household.json` stays the one record. The relative gets a mailed link, asks for a code to the same address, reads the `family/form.py` text naming the member as agent, types their full name and ticks the box. The site saves the signed copy with date, time and address, and sets `signed_on`. A paper scan can be uploaded instead, and a guardian signs for a child. Nothing runs for a relative until signed.

A member enters their own details and their own mailbox (Gmail, Yahoo, iCloud, AOL, or another provider with its sending server; not Outlook, Hotmail or Live yet; the app password goes into the Keychain through the letters tool). Their relatives' letters go from that mailbox, naming the member as the sender, and the member's own record asks for themselves, so nobody signs for them. The operator's mailbox sends only the operator's people and the site's own mail. The Your mailbox page lets a member or the operator save the app password again, which also refreshes the folders of their relatives whose letters have started. Dates use the Mac's own time zone.

## Forms to fill in

Some companies take requests only through their own form, and some answer a letter by asking for theirs. The household list and each person's page show how many forms wait in that person's letters folder, and the first letters page points to them too. The forms page lists each one with a link to their form, the details to give and the request text. Each card also says when the company has no email address, so no letter can go to it, or when it answered the person's letter by asking for this form. After submitting a form on the company's site, press I submitted it: the site runs the letters tool's `sent` in that person's own folder, through the family launcher, and shows the date their answer is due. A form that demands a photo of ID gets It demands ID instead, which runs the tool's `noid`, and one that fails, or whose confirmation link fails, gets It does not work, which runs its `formproblem REF broken`, both in the same folder. The site then says what follows: a refusal to complain about when the company has no email address or the person's letter to it bounced, a letter that waits to be sent, or a request on hold. A relative's forms show only once their signed form is recorded, because their requests go with that permission. The member or helper who manages the person, and the administrator for their own household, see the page; a viewer and the administrator for another household do not.

## The weekly run

`python3 family.py run` writes new letters and reminders for the operator, each member and each signed relative, sends them, and reads replies. Each Monday at 9:00 AM it starts by itself, but only once its launchd job is on. The operator's household list shows whether it is on, the next Monday it runs, when it last ran and the end of what it printed, which is hidden until every household shares because it names people. Turn on the weekly run writes and loads the same job as `python3 family.py schedule install`, for the household folder the site uses. Nothing turns it on by itself, because it mails for everyone in the household each week. If the Mac is asleep at 9:00 AM, it runs when it wakes. Turn off the weekly run unloads and removes the job, as `python3 family.py schedule uninstall` does; it shows whenever a job is saved, because launchd loads a saved job again at the next login. Members, helpers and viewers do not see either button. Where what it printed says new letters wait for an answer or forms wait to be recorded, it names the person's page or forms page on this site and the button to press, at the address the site is served on, not a Terminal command.

## New letters each week

Each weekly `python3 family.py run` writes up to 20 new letters for each person, to companies that may not hold their details yet. The letters tool sends these only after that person's warning about such companies has been answered once, in their own folder, and it asks that only in Terminal. The household list shows how many new letters wait for the answer, and the person's page asks it, with the companies listed. Write to them anyway saves the answer in that person's folder, then runs the letters tool's `send` there through the family launcher: up to 20 of the waiting letters go from the saved mailbox, with the progress shown. From then on each weekly run sends up to 20 letters for that person, oldest first. The member or helper who manages the person answers it (never for someone who withdrew or is paused), and the administrator for their own household; a viewer and the administrator for another household do not, and nothing is asked for a relative before their signed form is recorded. In Terminal, `python3 family.py send NAME` asks the same question.

## Phone-and-mail companies first

Each person's page links to the list of about 80 companies that feed calls, texts and mail, which each weekly run writes to before the rest. The page groups them, says for each whether the letters tool's list holds it and what its letter has done so far, and shows the pace: `first-20` (20 new letters a week, the default) or `first-50`. Only the operator can change the pace. Hiya and Eyecon, two caller-ID apps no other list reaches, are written to in the first weekly run.

## Stop calls, texts and mail

Each person's page links to a Stop calls, texts and mail page: their 17 older steps plus the steps that fit their state, carrier, phone and mail (state do-not-call list, carrier blocker and privacy switches, Truecaller, landline blocking, texts, and the prescreened-offer, catalog, phone-book, coupon and DMAchoice opt-outs, plus California DROP). Each step shows what it stops, its price, its official link and who does it: the site, the member on the web, the person on their phone, or, for two older steps, the operator with a command in Terminal. Done writes the date into the same `household.json` checklist that `python3 family.py checklist NAME` reads, so the older 17 dates stay.

Phone-only steps go to the person as one page, printed or mailed as a link that works for 30 days and shows only those steps. Either the person or the member may mark them.

The permission in `family/form.py` now also covers asking companies to stop marketing calls, texts and mail, including on do-not-call lists. A relative who signed the earlier, brokers-only form (no `signed_scope` in their record) has the company-facing steps shown as waiting. The home page offers to mail each of them a new approval link, and the steps open once they sign again. The operator and a member on their own mailbox never wait. The printed form carries “Permission wording number: 2”. A paper scan counts as the wider permission only when the uploader ticks that the scan shows that number (`family.py signed NAME FILE --wider` in Terminal); an unticked scan is recorded as the earlier, brokers-only permission.

## Unwanted calls, texts and letters

Each person's Stop page ends, after its steps, with Got an unwanted call, text or letter? The member who manages the person picks what came (call, text or letter), the date, the company's name, and optionally the company's number, email or postal address from the call, text or envelope. The site keeps each one and shows counts per month by kind, with the change from the month before, so the household sees whether calls and mail drop. What happens next depends on the contact, in this order:

1. **It looks like a scam** (a ticked box, or words in the name or note, for money, gift cards or crypto; a code, password or PIN; a threat; or a claimed government agency). Nothing is written. The page shows how to report it at ReportFraud.ftc.gov and donotcall.gov, and how to block the number.
2. **The company is on the letters tool's broker list for that person** (same name, ignoring Inc., LLC and punctuation; platforms such as retailers' apps are left out). That broker's first letter is written and sent now, through the letters tool in that person's folder, so the usual letter hook adds the relative's permission sentence. A broker already written to is not written to twice. A broker with only a web form gets its form sheet on the person's forms page. Nothing goes before the person's first letters have started.
3. **Anyone else** gets a stop request in the person's name: stop calling (a company-specific do-not-call request, which FCC rules give callers 10 business days to honor), stop texting, stop mailing, and stop selling, renting or sharing their name, number and address. It goes by email from the mailbox that sends for the person when an email address is given, with the sentence that the member sends it with the person's signed permission for a relative. With only a postal address, the site makes a printable letter instead (an 82 cent stamp). With neither, nothing is written and the page says what is needed.

Each request is recorded on the person's history page with a follow-up date 30 days on. Once the date passes, the Stop page lists it under Follow-ups with Stopped and Still coming buttons, which the managing member presses and the site records; a request answered Stopped leaves the list and is counted. A request sends only the person's name, phone number on file, and city, state and ZIP, never their other emails or names. The same company is not asked again within those 30 days, and a person gets at most five stop-request emails a day. For a relative the stop request follows the relatives answer: the member sends it once the relative has signed the wider permission, and until then the contact is logged and marked waiting. A broker's letter needs only the earlier brokers-only permission. Only the member or helper who manages the person can log, and the administrator for their own household; a viewer sees the counts.

State lists, carrier pages and prices were read or searched on 22 December 2026. Re-check a price before relying on it. Some sites (OptOutPrescreen, Mississippi, Massachusetts, Mint, Spectrum, California's privacy page) refuse automated reads, so those links were not opened by a program.

## Broker search

On a person's page, Search the brokers now looks the person up on the people-search sites that publish home addresses and phone numbers, the lists that marketing mail, sales calls and scam calls are drawn from. It runs for the operator, a member, and a relative once their signed form is recorded.

- It opens a Google Chrome window on this Mac (Chrome is free; the site drives it with Playwright, Apache-2.0, installed by `site install`). The window has its own profile in `~/FamilyDataRemoval/broker-search/browser`, apart from your everyday Chrome.
- It searches FastPeopleSearch, TruePeopleSearch, Spokeo, Whitepages (through 411.com), SearchPeopleFree, FastBackgroundCheck, USPhonebook and Radaris by name, city and state, and the six that look numbers up by phone number too. For each listing that looks like the person it opens the listing page as well, for the street addresses.
- When a site asks to confirm a person is visiting, the search never answers it: the job page and a notification say which site, and the search waits up to 2 minutes while you answer it in the Chrome window. A site that refuses the visit, or a check nobody answers, is marked "could not tell", never "not listed". In a test on the real sites in December 2026, with a made-up person, five of the eight asked for a check at least once, so expect to answer a few.
- Each site's answer is listed (their name with their city, phone number or ZIP code), same name but not them, not listed (the site's own "no results" page), or could not tell. Sites that refuse every automated visit (ThatsThem, Nuwber, CyberBackgroundChecks, SmartBackgroundChecks, PeopleFinders, AdvancedBackgroundChecks, PeopleSearchNow) are linked on the results page to open yourself.
- Every search is kept in `~/FamilyDataRemoval/broker-search/<person>/<date and time>/`: the address searched, the address the site ended on, the time, what each listing showed, and a picture and a copy (scripts removed) of every page. The Every broker search page lists them all as the history.
- The results page offers the other names and the addresses found in the person's own listings. Nothing is saved until you tick it; ticked names join their other names and addresses join their past addresses, which help tell their listings from others in later searches.

The search needs the site to run on this Mac with someone at it, because checks are answered in the Chrome window. Its tests point Chrome at stand-in sites on this Mac (`family_site/standins/brokers.py`) with made-up people, so nothing is looked up for real.

## From found to gone

Each site the broker search finds a person listed on gets a removal and a proof of how it ended. The person's page shows them under Removing the listings, with four counts: found, removal sent, gone and still listed. A site where the search could not tell, or showed only other people with the same name, is not a listing.

Each listing shows its route:

- **A letter already sent.** The letters tool has sent that company a letter (the letters tool lists Whitepages as "Whitepages, Inc", TruePeopleSearch as "Free Data Services, LLC", and FastPeopleSearch, SearchPeopleFree, FastBackgroundCheck and USPhonebook as "Mississippi Tornado Alley, LLC", and a letter to the company counts for its sites). That letter is the removal, and its day starts the clock. A letter that bounced or turned into a form does not count.
- **The people-search pass's form.** The pass fills in Spokeo, Whitepages, FastPeopleSearch, TruePeopleSearch, USPhonebook and SearchPeopleFree. Until it has, the listing waits for the pass's next run, or a member can press Send it through the pass now, which runs the pass for that site. The pass's own record of a success starts the clock.
- **A form sheet**, for a site neither tool reaches (FastBackgroundCheck and Radaris, unless a letter to its company went out). It names the site's own opt-out link, the details to give and the listing. After filling the form in, a member presses I submitted it, as on the forms page, and the removal counts as sent that day. Its link, Radaris's own "Remove My Info" page, was opened and checked.

Thirty days after a removal goes out, the site searches that site again. The served site looks once an hour and tries a site once a day, opening the same Chrome window as the broker search, so someone has to be at the Mac to answer a site's check; a member can also press Search again on the person's page. The recheck is a normal search of only the sites that are due, so its pictures and page copies sit in Every broker search, marked Recheck. Any finished search also counts as a recheck for the sites it covers once their thirty days are up.

- A listing no longer shown is **gone**, with the day and a link to the search that proved it and its saved page. A site that shows only other people with the same name counts as not showing them. A site that could not be read is never marked gone and is tried again.
- A listing still shown is **still listed**, and its removal goes out again: a letter route writes the company again, naming the first day and the listing; a pass route runs the pass for that site; a form route waits for the member to fill the form in again. That happens at most twice. The next recheck after the second resend marks it **needs a person**, and nothing more is sent.
- A letter route with no email address for the company needs a person at once. A removal that could not go out (a wrong mailbox password, a pass that stopped) is not counted as sent, and is tried again at the next recheck.
- A listing found again after it was gone starts over.

A pass resend runs that site for that one person, from their own people-search folder. Set `FAMILY_RECHECK_EVERY=0` to turn the hourly look off.

## Tests

```
python3 -m unittest                                                       # the repository gate
~/FamilyDataRemoval/site-venv/bin/python -m unittest discover -s family_site/tests -t .   # the site's tests
~/FamilyDataRemoval/site-venv/bin/python -m family_site.simulate --out <folder>           # made-up households, stand-in mail
```

The simulation drives the real server over HTTP with a stand-in mail server (TLS, with the certificate checked) and a stand-in letters tool that sends nothing for the first letters. Its Monday run is saved in the simulation's own folder and launchctl is stood in, so the demo never reads, turns off or replaces this Mac's own Monday run; `family_site/tests/test_simulation_monday_job.py` runs the command from a plain shell and presses both buttons in Chrome to check that. The stop-sender step also runs the real letters tool in two people's folders, and its broker letter and stop requests are mailed to the stand-in server. The broker search journey test (`family_site/tests/test_broker_search_journey.py`) starts the same simulation, then uses the site in a headless Chrome as a person would, against the stand-in people-search sites; it is skipped where Google Chrome or the site's packages are missing. The narrated walkthrough is recorded from the same site by `python -m family_site.tests.walkthrough --out <folder> --video <file.mp4>`, which reads each line with Kokoro-82M (voice af_heart, from the Hugging Face cache; `mlx-audio`, `misaki`, `phonemizer` and `soundfile` in the same environment, and `ffmpeg`) and muxes one H.264 video with one AAC track. `family_site/tests/test_walkthrough_journey.py` walks the same scenes silently, so a page change fails there first. The removal journey (`family_site/tests/test_removal_journey.py`) walks found to gone and still listed to needs a person the same way; set `FAMILY_JOURNEY_VIDEO` to a folder to record it.

## Where to host it (prices checked December 2026)

| Option | Cost | Good | Gives up |
| --- | --- | --- | --- |
| This Mac, 127.0.0.1 only (now) | $0 | Nothing leaves the Mac; mailbox password and household stay put | Only people on this Mac can open it |
| This Mac plus Tailscale Funnel on the free Personal plan | $0 | Relatives reach it from anywhere; data stays on the Mac | Offline while the Mac sleeps; Funnel's free availability should be confirmed on Tailscale's pricing page before relying on it |
| Oracle Cloud Always Free (Arm, now about 2 cores and 12 GB) | $0 with a card on file | Always on | Oracle halved this allowance in 2026 and deletes instances over the limit; the household and mailbox password would live in the cloud, so it needs its own sync step |
| Hetzner Cloud CAX11 | about 6 euros a month, roughly 70 to 80 dollars a year | Always on, simple | Same cloud-data trade-off; prices rose twice in 2026 |

Recommendation: keep it on the Mac at $0, and add Tailscale Funnel when relatives need to reach it from their own phones. Move to a rented server only if the Mac sleeping becomes the problem, and then to the Hetzner plan, not the free Oracle tier, because Oracle's free allowance has already been cut once.
