# Family layer

`python3 family.py setup` sets up you, then each relative who asked you to act for them. Your mailbox can be at any provider.

| Provider | What setup asks |
| --- | --- |
| Gmail, Yahoo, iCloud | The address and an app password. The letters tool already knows their servers. |
| AOL | The address and an app password. The sending server is `smtp.aol.com`. |
| Outlook.com, Hotmail, Live | The address and the client ID of your own Microsoft app registration. Sign-in runs through `setup --mail graph`, so there is no app password. |
| Any other | The address, an app password and the sending server, with `--smtp-server`. |

## Whose mailbox sends

The mailbox of the member who adds a relative sends for them: yours when you add them here, a member's own when they add them on the website. A relative gets no mailbox of their own, and setup does not ask for one. Their letter stays their own first-person request, plus one sentence saying you send it for them with their signed permission and that replies go to your address. Setup asks for your app password again when it adds a relative, because each person's folder keeps its own saved copy. If you change your mailbox later, setup copies it to your relatives and saves it again, with the password you just entered, in the folder of each one whose letters were already set up, whether added here or on the website.

When you set yourself up, setup asks once whether your mailbox is new and used only for these requests (default no, or `--privacy-only` / `--no-privacy-only`). If it is, brokers are not given it to search by and letters say so. If not, brokers may find you by it.

Relatives share one inbox. A broker's reply that only matches by the broker's mail domain, without the request reference, is listed as needing a person under each relative who wrote to that broker. It is not assigned to anyone.

The people-search forms give the member's mailbox as each relative's email, so every confirmation comes to that mailbox and relatives do nothing.

## Same names

Two households may each hold someone with the same full legal name. Setup looks a name up only in your own household, so it never edits or takes over a person a member added on the website. When someone in another household has the same name, setup says so and gives their folder name, which a command that takes a name accepts instead.

The people-search pass runs the tool once for each person, from a folder of their own (`people-search/people/<folder name>/`), because the tool keys its records by first and last name only: Ana Cole and Ana B Cole, or two Ana Coles, would otherwise share one record. A folder set up before each person had one keeps a single record for everyone in `people-search/home/state.json`; the next pass, or a pass resend on the site, hands it out once to each person, by name, and where names match by the identity fingerprint the tool stamped on it. The shared file is then kept whole as `people-search/home/state.before-split.json`, which no pass reads, so the tool asks a site again for anyone whose record could not be placed for certain. Stop and delete on the family site removes the deleted people's folders and every record in that copy that may be theirs. It also removes what the tool's passes left in `people-search/home/` before the split, which no pass reads now: the encrypted config (`config.json.enc`) of everyone who could run; from each run journal (`logs/run-*.jsonl`) and its run summary (`logs/run-*.json`) every result that may be theirs; each opt-out audit report (`logs/audit-*.md`) that names them; the pre-submit page snapshots (`logs/snapshots`), which carry no person's name and so cannot be sorted, all of which go; the resume checkpoint (`state.json.checkpoint`); and the copy of the state kept before the tool's last save (`state.json.bak`), cut the same way as the set-aside copy. A journal line names only a first and last name, so a namesake's lines go too, and a journal or summary with no one's results left goes. Every pass, before the split and since, shares one browser folder, `people-search/home/browser`, where the tool keeps a Chromium profile for each person with the cookies and history of the people-search sites it visited for them. It names a profile `person-<number>-<hash>` after a hash of the name, ZIP, mailbox and phone the pass gave, not after the person's folder, so Stop and delete keeps only the profiles of the people who stay, under their details today. A deleted person's profiles go, and so does one left from before anyone's details changed, which no pass opens again.

## Forms you submit yourself

Some brokers and phone companies, such as Verizon and AT&T, take requests only through their own form, and some companies answer a letter by asking for theirs. On the family site, a person's page and the household list show how many forms wait for them, and their forms page lists each one with an I submitted it button that records it in that person's own folder, so its reply clock starts. Its It demands ID and It does not work buttons do what the letters tool's `noid` and `formproblem REF broken` do, in that same folder; they have no `family.py` command. From Terminal, record it from the project folder instead: `python3 family.py sent blair-example REF`, with the person's name or folder name and the reference beside the form. The letters tool's own `sent`, which its output and forms page name, looks in its default folder and finds nothing. Setup, `run` and `telecom` say where to record it whenever forms wait, except that a relative's setup leaves it to the first run after their signed form. With the family site installed, they name the person's forms page there and its I submitted it button; without it, they print this command with the person's name filled in.

## A relative's first letters

Your own first opt-out batch goes out when you set yourself up. A relative's is only drafted, because each letter says it is sent with their signed permission. Print their form with `python3 family.py form NAME`, and once they sign it, record the scan with `python3 family.py signed NAME FILE`. Add `--wider` only when the scan shows “Permission wording number: 2”, the form that also covers asking companies to stop marketing calls, texts and mail; without it the scan counts as the earlier, brokers-only permission and those steps keep waiting. The next `python3 family.py run`, typed or from the Monday job, sends the drafted batch, names any of their forms that wait, and then carries on as for everyone else. Submit none of their forms before then.

## New letters each week

Each `python3 family.py run` writes up to 20 new letters for each person, to companies that may not hold their details yet. The letters tool sends these only after that person's warning about such companies has been answered once, in their own folder. Until then, `run` says where to answer it. With the family site installed, it names the person's page there, which asks the question with a Write to them anyway button. Without the site, it prints the command that asks it, with the person's name filled in. Type it at a terminal in the project folder: `python3 family.py send blair-example`. It shows the warning, and once you answer y it sends the letters that wait, up to 20 new ones. From then on every run, typed or from the Monday job, sends the new letters it writes for that person. The letters tool's own `send`, which its output names, uses its default folder. For a relative, `send` sends nothing until their signed form is recorded.

## Phone-and-mail companies first

Each run's new letters go first to a list of about 80 companies that feed calls, texts and mail (`family/priority.py`): marketing list sellers such as Acxiom, Epsilon and Data Axle, lead generators, caller-ID and reverse-phone sites, home and car data sellers such as ATTOM and Cox Automotive, and political data firms such as i360 and Catalist. The list is matched by name against the letters tool's broker list, and the tool's own order takes over once every company on it that the tool reaches has a letter. A name the tool's lists do not hold is shown as not on the tool's list and nothing is written to it. Hiya (its data protection officer's address) and Eyecon (the address in Eyecon's privacy policy) are caller-ID apps that neither the letters list nor the people-search forms reach. The first run adds them to each person's folder and writes to them first, from the same mailbox and with the same permission sentence as every other letter, so they appear in each person's history and are followed up like the rest.

`python3 family.py pace` shows how many new letters each run writes for each person, and `python3 family.py pace first-50` raises it from `first-20` (20 a week, the default) to 50 a week. The operator can also set it on the site. The new-letters warning is answered once per person with `family.py send`, as above, and that send keeps up with the pace.

## Every Monday

`python3 family.py schedule install` saves a launchd job that runs `python3 family.py run` every Monday at 9:00 AM, so new letters, reminders and reply reading need nobody at the keyboard. If the Mac is asleep then, it runs when it wakes. `schedule status` says whether it is on, and `schedule uninstall` removes it. On the family site, the operator turns the same job on or off from the household list.

Neither this run nor the monthly people-search pass acts for a household while Stop and delete on the family site removes it. One that reaches the household then waits for the stop to end, reads the household record again and skips the household, so nothing is written back for the deleted people. The other way round, a household cannot be stopped while the Monday run works for one of its people, or once the pass has started on it until the pass saves its results.

## The website

`python3 family.py site install`, then `site start` (or just double-click `Family Removal.app`, or run `site open`, which does both and opens the page), runs the family site on this Mac at 127.0.0.1 only, so setup, relatives, approvals, first letters and recording or marking forms happen in the browser. The site also searches the people-search sites for a person, shows what each lists, and keeps a picture of every page as proof. It then sends a removal for each listing found, searches that site again thirty days later, and marks the listing gone or sends the removal again, at most twice. See `family_site/README.md`.
