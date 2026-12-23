# Which brokers can I contact together?

Run `python fuck_data_brokers.py optout-all --preview` to see eligible names, email destinations and sources for your location. Omit `--preview` to approve one batch. Use the [broker source table](batch-sources.csv) to look up a specific provider or registration. The [second review of 24 brokers](market-review.md) explains the new routes and their limits.

**Coverage describes a market.** It does not establish that a company knows you, that a particular county is covered or that a deletion will succeed. The figures below are upper bounds before skips, pending requests and past results. Distinct companies sometimes share a privacy inbox. The table counts each company separately even then.

## How a broker qualifies

* The [California](https://cppa.ca.gov/data_broker_registry/), [Oregon](https://dfr.oregon.gov/business/licensing/data-broker-registry/Pages/index.aspx) and [Texas](https://texas-sos.appianportalsgov.com/data-broker-registry) lists establish a state-specific route. The bundled California file dated 30 October 2026 was checked against the public CSV on 21 December 2026. The Oregon and Texas imports date from 26 and 19 November 2026 respectively. A registration is evidence for that state only. A second registration can add a second state to the same broker.
* The [published market list](../src/fuck_data_brokers/data/batch_markets.json) links providers to particular countries, territories or states using local directories, product coverage or reviewed provider information. For example, [Lusha](https://www.lusha.com/data/) and [MoltSets](https://moltsets.com/our-data/global-coverage/) publish contact or profile counts. Some local listings come from the project's [previously reviewed reports](../src/fuck_data_brokers/data/more_brokers.json). Pages and registrations can change. Some pages could not be reopened during this update. The batch uses the shipped evidence and does not query a broker about you.
* [Mainland China, Hong Kong, Macao and Taiwan](regional-coverage.md) retain their own source and destination checks. Account platforms, phone carriers, custom addresses, excluded entries and unverified markets stay out of the batch.
* Missing geographic restrictions never qualify a broker. An EEA-wide preview without a country requires evidence across all 30 countries. The US-wide list requires nationwide coverage. Choosing a state or country adds local entries. **Anywhere else** requires a recognised country or territory. It never means every broker.
* The source table uses two-letter market codes, plus `US-XX` for a US state or DC and `CA-QC` for Quebec. `CA` means Canada. US nationwide entries apply to states. DC needs its own listing. Market codes, registration IDs and provider names can repeat when the evidence differs.

The review includes **964 distinct service records** across all locations, including 942 available outside the original four markets. A provider can have several routes. The counts below overlap and should not be added together.

## Setup locations

| Location | Emails | Forms | Browser or phone |
| --- | ---: | ---: | ---: |
| California | 617 | 29 | 0 |
| Colorado | 9 | 16 | 0 |
| Connecticut | 9 | 15 | 0 |
| Delaware | 7 | 14 | 0 |
| Indiana | 8 | 17 | 0 |
| Iowa | 8 | 16 | 0 |
| Kentucky | 8 | 15 | 0 |
| Maryland | 8 | 15 | 0 |
| Minnesota | 8 | 17 | 0 |
| Montana | 8 | 15 | 0 |
| Nebraska | 8 | 15 | 0 |
| New Hampshire | 8 | 16 | 0 |
| New Jersey | 8 | 18 | 0 |
| Oregon | 380 | 26 | 0 |
| Rhode Island | 7 | 14 | 0 |
| Tennessee | 8 | 15 | 0 |
| Texas | 428 | 25 | 0 |
| Utah | 9 | 15 | 0 |
| Virginia | 9 | 17 | 0 |
| Another US state (without further detail) | 7 | 14 | 0 |
| Quebec | 7 | 4 | 0 |
| Canada, outside Quebec | 7 | 4 | 0 |
| European Union, Norway, Iceland or Liechtenstein (without further detail) | 0 | 1 | 0 |
| Spain | 26 | 5 | 0 |
| Austria | 6 | 2 | 0 |
| United Kingdom | 47 | 8 | 0 |
| Brazil | 7 | 5 | 0 |
| Australia | 11 | 8 | 0 |
| New Zealand | 6 | 3 | 0 |
| Switzerland | 10 | 3 | 0 |
| Mexico | 4 | 3 | 0 |
| South Africa | 4 | 3 | 0 |
| Japan | 4 | 3 | 0 |
| Chile | 3 | 1 | 0 |
| Argentina | 5 | 3 | 0 |
| Colombia | 3 | 2 | 0 |
| Ecuador | 2 | 1 | 0 |
| Peru | 3 | 1 | 0 |
| Uruguay | 2 | 2 | 0 |
| Israel | 2 | 3 | 0 |
| India | 7 | 6 | 0 |
| Nepal | 2 | 2 | 0 |
| Bhutan | 3 | 2 | 0 |
| Türkiye | 3 | 2 | 0 |
| South Korea | 3 | 3 | 0 |
| Singapore | 4 | 4 | 0 |
| Hong Kong | 4 | 7 | 1 |
| Taiwan | 5 | 6 | 2 |
| Thailand | 8 | 3 | 0 |
| Albania | 2 | 2 | 0 |
| Bosnia and Herzegovina | 1 | 1 | 0 |
| Kosovo | 1 | 2 | 0 |
| Montenegro | 2 | 2 | 0 |
| North Macedonia | 1 | 2 | 0 |
| Serbia | 3 | 2 | 0 |
| Ukraine | 3 | 2 | 0 |
| Moldova | 2 | 1 | 0 |
| Costa Rica | 2 | 2 | 0 |
| El Salvador | 1 | 2 | 0 |
| Nicaragua | 1 | 2 | 0 |
| Panama | 1 | 2 | 0 |
| Dominican Republic | 1 | 3 | 0 |
| Jamaica | 1 | 2 | 0 |
| Barbados | 1 | 2 | 0 |
| The Bahamas | 1 | 2 | 0 |
| Belize | 1 | 2 | 0 |
| Guatemala | 1 | 3 | 0 |
| Honduras | 2 | 2 | 0 |
| Trinidad and Tobago | 1 | 2 | 0 |
| Guyana | 1 | 2 | 0 |
| Suriname | 1 | 2 | 0 |
| Paraguay | 1 | 2 | 0 |
| Philippines | 2 | 3 | 0 |
| Mainland China | 12 | 10 | 1 |
| Macao | 3 | 4 | 1 |
| Anywhere else | Depends on country | Depends on country | 0 |

## Other US states and DC

Use a full state name or a code such as `US-OH`.

| Location | Emails | Forms | Browser or phone |
| --- | ---: | ---: | ---: |
| Alabama | 8 | 17 | 0 |
| Alaska | 7 | 14 | 0 |
| Arizona | 8 | 17 | 0 |
| Arkansas | 8 | 16 | 0 |
| Florida | 8 | 19 | 0 |
| Georgia | 8 | 17 | 0 |
| Hawaii | 8 | 14 | 0 |
| Idaho | 8 | 15 | 0 |
| Illinois | 8 | 17 | 0 |
| Kansas | 8 | 15 | 0 |
| Louisiana | 7 | 15 | 0 |
| Maine | 8 | 15 | 0 |
| Massachusetts | 7 | 17 | 0 |
| Michigan | 8 | 17 | 0 |
| Mississippi | 8 | 16 | 0 |
| Missouri | 8 | 15 | 0 |
| Nevada | 8 | 16 | 0 |
| New Mexico | 8 | 16 | 0 |
| New York | 8 | 17 | 0 |
| North Carolina | 8 | 18 | 0 |
| North Dakota | 8 | 15 | 0 |
| Ohio | 8 | 18 | 0 |
| Oklahoma | 8 | 16 | 0 |
| Pennsylvania | 8 | 17 | 0 |
| South Carolina | 8 | 16 | 0 |
| South Dakota | 8 | 14 | 0 |
| Vermont | 8 | 14 | 0 |
| Washington | 8 | 15 | 0 |
| West Virginia | 8 | 15 | 0 |
| Wisconsin | 8 | 15 | 0 |
| Wyoming | 8 | 15 | 0 |
| District Of Columbia | 3 | 9 | 0 |

## EEA countries

| Country | Emails | Forms | Browser or phone |
| --- | ---: | ---: | ---: |
| Austria | 6 | 2 | 0 |
| Belgium | 5 | 4 | 0 |
| Bulgaria | 3 | 3 | 0 |
| Croatia | 3 | 2 | 0 |
| Cyprus | 2 | 2 | 0 |
| Czechia | 4 | 3 | 0 |
| Denmark | 5 | 5 | 0 |
| Estonia | 2 | 1 | 0 |
| Finland | 5 | 5 | 0 |
| France | 25 | 6 | 0 |
| Germany | 21 | 6 | 0 |
| Greece | 3 | 3 | 0 |
| Hungary | 3 | 3 | 0 |
| Iceland | 4 | 1 | 0 |
| Ireland | 3 | 3 | 0 |
| Italy | 13 | 5 | 0 |
| Latvia | 3 | 2 | 0 |
| Liechtenstein | 1 | 1 | 0 |
| Lithuania | 2 | 1 | 0 |
| Luxembourg | 3 | 2 | 0 |
| Malta | 2 | 1 | 0 |
| Netherlands | 5 | 3 | 0 |
| Norway | 9 | 4 | 0 |
| Poland | 5 | 3 | 0 |
| Portugal | 6 | 3 | 0 |
| Romania | 3 | 3 | 0 |
| Slovakia | 2 | 2 | 0 |
| Slovenia | 4 | 1 | 0 |
| Spain | 26 | 5 | 0 |
| Sweden | 10 | 7 | 0 |

## Still outside the batch

These records are excluded until both coverage and a request route are established.

* **arre.st** — The contact route lists narrow removal conditions. State coverage and a routine opt-out route could not both be verified.
* **Classmates.com** — The policy describes US users and state privacy rights. A current general removal destination could not be independently confirmed for those markets.
* **Clodura.AI** — Previously indexed contact directories now return 404. A global contact count does not identify current markets.
* **Fastbase** — Country counts were indexed, but the directories now redirect to a different product and the cited contact policy failed to load.
* **National Cellular Directory** — The service notes gaps by state. The listed opt-out page failed a certificate check during review.
* **PropertyIQ** — The removal form works, but the service advertises millions of US properties without specifying coverage by state or all 50 states.
* **Wyty** — The removal page returned a certificate error. State coverage also remains unconfirmed.
* **zeotap GmbH** — The old CDP contact stays separate. Use the verified Zeotap Data GmbH route only for its five audience markets.

To update the table after reviewing sources, run `python docs/build_batch_coverage.py`. Use `--check` to compare without writing.
