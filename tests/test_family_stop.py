"""The steps that stop calls, texts and mail, beside the 17 old ones.

Intent: the stop-page brief. The new steps share the record `family.py checklist` reads, so the 17 old ids
keep their dates; each step names what it stops, its price, an official link and who does it; a state list,
a carrier and California show only where they apply; a relative's company-facing steps wait until they sign
the wider permission in family/form.py.
"""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import tests.test_family_support as support
from family import checklist, form, household, stop
from family.cli import main
from family.errors import HouseholdError

OLD_IDS = ['do-not-call', 'carrier-spam', 'screen-unknown', 'caller-id', 'scam-texts', 'carrier-data', 'password-leak',
           'breach-alerts', 'report-phishing', 'aliases', 'freeze-credit', 'prescreen', 'irs-pin', 'google-results',
           'identity-plan', 'code-word', 'hang-up']
NAAG_STATES = {'Colorado': 'CO', 'Florida': 'FL', 'Indiana': 'IN', 'Louisiana': 'LA', 'Massachusetts': 'MA', 'Mississippi': 'MS',
               'Missouri': 'MO', 'Oklahoma': 'OK', 'Pennsylvania': 'PA', 'Tennessee': 'TN', 'Texas': 'TX', 'Wyoming': 'WY'}


def person(state='New York', **extra):
    base = {'slug': 'blair-example', 'name': 'Blair Example', 'state': state, 'role': 'member', 'signed_on': '2026-12-01',
            'signed_scope': form.SCOPE, 'checklist': {}}
    base.update(extra)
    return base


def ids(who):
    return [row['id'] for row in stop.steps_for(who)]


class StepListTests(unittest.TestCase):
    def test_the_seventeen_old_ids_are_unchanged_and_come_first(self):
        self.assertEqual([item['id'] for item in checklist.STEPS], OLD_IDS)
        self.assertEqual(ids(person())[:17], OLD_IDS)

    def test_every_step_names_what_it_stops_its_price_a_link_and_who_does_it(self):
        for row in stop.steps_for(person('California', carrier='tmobile', landline=True, mail_for='deceased')):
            self.assertTrue(row['stops'] and row['price'] and row['url'].startswith('https://'), row['id'])
            self.assertIn(row['who'], ('site', 'member', 'person'), row['id'])

    def test_a_californian_on_t_mobile_with_an_iphone_and_a_landline_gets_the_old_17_and_16_new(self):
        # New: report-calls, carrier-blocker, iphone-screen, truecaller, privacy-tmobile, landline x3, iphone-filter,
        # reply-stop, optoutprescreen, catalog-choice, yellow-pages, valpak, dmachoice, california-drop.
        rows = stop.steps_for(person('California', carrier='tmobile', landline=True, phone_os='iphone'))
        self.assertEqual(len(rows), 17 + 16)

    def test_each_naag_state_gets_its_own_list_and_other_states_do_not(self):
        for name, code in NAAG_STATES.items():
            self.assertIn('state-dnc', ids(person(name)), name)
            title = next(r['title'] for r in stop.steps_for(person(name)) if r['id'] == 'state-dnc')
            self.assertEqual(title, 'State list: ' + stop.STATE_LISTS[code][0])
        self.assertNotIn('state-dnc', ids(person('New York')))

    def test_california_drop_only_for_california(self):
        self.assertIn('california-drop', ids(person('California')))
        self.assertNotIn('california-drop', ids(person('Oregon')))

    def test_the_carrier_blocker_is_named_for_the_carrier(self):
        title = lambda carrier: next(r['title'] for r in stop.steps_for(person(carrier=carrier)) if r['id'] == 'carrier-blocker')
        self.assertIn('T-Mobile Scam Shield', title('tmobile'))
        self.assertIn('Verizon Call Filter', title('verizon'))
        self.assertIn('AT&T ActiveArmor', title('att'))
        self.assertIn('own app', title('mint'))

    def test_carrier_privacy_switch_only_for_that_carrier(self):
        for carrier in ('tmobile', 'metro', 'mint', 'xfinity', 'spectrum'):
            wanted = 'privacy-' + carrier
            self.assertIn(wanted, ids(person(carrier=carrier)))
            self.assertEqual([i for i in ids(person(carrier=carrier)) if i.startswith('privacy-')], [wanted])
        self.assertEqual([i for i in ids(person(carrier='verizon')) if i.startswith('privacy-')], [])

    def test_landline_and_phone_choices_and_mail_lists_show_only_where_they_apply(self):
        self.assertNotIn('landline-star77', ids(person()))
        self.assertEqual({'landline-star77', 'landline-blocking', 'blocker-box'} - set(ids(person(landline=True))), set())
        self.assertIn('iphone-screen', ids(person(phone_os='iphone')))
        self.assertNotIn('android-screen', ids(person(phone_os='iphone')))
        self.assertIn('iphone-screen', ids(person()))
        self.assertIn('android-screen', ids(person()))
        self.assertIn('dmachoice-deceased', ids(person(mail_for='deceased')))
        self.assertIn('dmachoice-caregiver', ids(person(mail_for='caregiver')))
        self.assertNotIn('dmachoice-deceased', ids(person()))

    def test_prices_the_brief_gives(self):
        price = {r['id']: r['price'] for r in stop.steps_for(person('California', landline=True, mail_for='deceased'))}
        self.assertEqual(price['dmachoice'], '$8 online or $9 by mail, for 10 years')
        self.assertEqual(price['blocker-box'], 'About $80 to $100, once')
        self.assertEqual(price['dmachoice-deceased'], '$6')

    def test_phone_steps_are_the_ones_the_person_does_on_their_phone(self):
        for row in stop.phone_steps(person('California', landline=True)):
            self.assertEqual(row['who'], 'person')
        self.assertIn('truecaller', [r['id'] for r in stop.phone_steps(person())])


class PermissionTests(unittest.TestCase):
    def test_a_relative_who_signed_the_narrow_form_waits_on_company_steps_only(self):
        old = person('California', signed_scope=None)
        waiting = {r['id'] for r in stop.steps_for(old) if r['waiting']}
        self.assertIn('catalog-choice', waiting)
        self.assertIn('california-drop', waiting)
        self.assertNotIn('truecaller', waiting)
        self.assertNotIn('freeze-credit', waiting)

    def test_signing_the_current_form_clears_the_wait_and_a_member_on_their_own_never_waits(self):
        self.assertFalse(any(r['waiting'] for r in stop.steps_for(person('California'))))
        self.assertFalse(any(r['waiting'] for r in stop.steps_for(person('California', signed_on=None, signed_scope=None, self=True))))

    def test_marking_a_waiting_step_is_refused_and_the_old_mark_is_kept(self):
        old = person(signed_scope=None, checklist={'freeze-credit': '2026-11-02'})
        with self.assertRaises(HouseholdError):
            checklist.mark(old, 'catalog-choice', True, '2026-12-22')
        self.assertEqual(old['checklist'], {'freeze-credit': '2026-11-02'})

    def test_the_form_asks_for_the_wider_permission_and_a_signature_records_which(self):
        text = form.render(person(), None)
        self.assertIn('stop marketing calls, texts and mail', text)
        self.assertIn('do-not-call', text)
        self.assertEqual(form.SCOPE, 2)


class RecordTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        patch = mock.patch.dict(os.environ, {'FAMILY_DATA_HOME': str(root / 'home')})
        patch.start()
        self.addCleanup(patch.stop)
        self.root = root
        data, file = household.load()
        household.add_or_edit(data, name='Avery Example', emails=['avery@example.com'], city='Sampleville', state='California',
                              mailbox='avery.privacy' + support.GMAIL, you=True, child=False, guardian='')
        household.save(data, file)

    def test_a_new_step_is_marked_from_the_terminal_in_the_record_the_old_steps_use(self):
        with household.edit() as data:
            data['people'][0]['checklist']['freeze-credit'] = '2026-10-05'
        self.assertEqual(main(['checklist', 'Avery Example', '--done', 'catalog-choice']), 0)
        record = household.find(household.load()[0], 'Avery Example')['checklist']
        self.assertEqual(record['freeze-credit'], '2026-10-05')
        self.assertEqual(record['catalog-choice'], household.today())

    def test_a_signature_records_the_wording_it_was_given_under(self):
        scan = self.root / 'scan.pdf'
        scan.write_bytes(b'%PDF-made-up')
        data = household.load()[0]
        who = data['people'][0]
        who['home'] = str(self.root / 'home' / 'people' / 'avery')
        household.record_signature(who, scan, when='2026-12-22')
        self.assertEqual(who['signed_scope'], form.SCOPE)

    def test_an_unknown_step_is_refused(self):
        with self.assertRaises(HouseholdError):
            checklist.mark(person(), 'no-such-step', True, '2026-12-22')


if __name__ == '__main__':
    unittest.main()
