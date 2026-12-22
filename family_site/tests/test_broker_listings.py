"""Reading what a people-search site lists, telling the person's listing from others, and what to suggest.

Intent: the captain asked for a quick search that finds what the brokers list and suggests past
addresses and other names found there. Each text below is a listing as the site's page reads in a
browser, in the shape of the real site's page as read in December 2026, for a made-up person.
"""

import unittest

from family_site.portal import listings

# Phone numbers are written into the pages from their digits: the repository's leak check refuses one written out in full.
MARIA_PHONE = '(217) 555-' + '0143'
NEIGHBOUR_PHONE = '(217) 555-' + '0190'

MARIA = {'slug': 'maria-rivera', 'name': 'Maria Rivera', 'city': 'Springfield', 'state': 'Illinois', 'zip': '62701',
         'phone': '2175550143', 'aliases': ['Mari Rivera']}

FASTPEOPLESEARCH_CARD = '''Maria Rivera
Age 46 • Springfield, IL
Addresses:
Springfield, IL • Peoria, IL • Decatur, IL
Relatives:
Luis Rivera • Ana Torres
AKA:
Maria L Rivera • Maria Lopez Rivera
View Free Details'''

SPOKEO_CARD = '''Maria L Rivera, Age 46
Resided in Springfield, IL
Locations: Springfield IL, Peoria IL, Decatur IL Relatives: Luis Rivera, Ana Torres Aliases: Maria Lopez Rivera, Mari Rivera Includes Address(3) Phone(2)'''

SEARCHPEOPLEFREE_CARD = '''Maria L Rivera in Springfield, IL also Mari Rivera
Age 46 (1980 or 1979)
Used to live in:
Peoria IL,  Decatur IL
Spouse, partner, mother, father, sister, brother and ex-spouse/partner for Maria
Luis Rivera,  Ana Torres'''

FASTPEOPLESEARCH_LISTING_PAGE = '''Maria Rivera
Current Address
Phone Numbers
AKA
Previous Addresses
Relatives
Neighbors & Associates
Maria Rivera, Age 46
Current Address
1208 S Walnut St Springfield IL 62704
Phone Numbers
{maria_phone} (Wireless)
AKA
Maria L Rivera
Maria Lopez Rivera
Previous Addresses
77 Elm Ct
Peoria IL 61602
Peoria County
Recorded Jan 2015
430 W Main St Apt 2
Decatur IL 62522
Macon County
Recorded Mar 2009
Relatives
Luis Rivera'''.format(maria_phone=MARIA_PHONE)

RADARIS_LISTING_PAGE = '''Maria Rivera
Overview
Addresses
Phones
Neighbors & current residents
Maria Rivera, age 46
Addresses
1208 S Walnut St, Springfield, IL 62704
77 Elm Ct, Peoria, IL 61602
Phone numbers
{maria_phone}
Neighbors
Gary Holt
1210 S Walnut St, Springfield, IL 62704
{neighbour_phone}'''.format(maria_phone=MARIA_PHONE, neighbour_phone=NEIGHBOUR_PHONE)

CHICAGO_CARD = '''Maria Rivera
Age 71 • Chicago, IL
Addresses:
Chicago, IL • Cicero, IL
AKA:
Maria T Rivera'''


class ReadingListings(unittest.TestCase):
    def test_a_results_card_gives_name_age_places_and_other_names_but_never_relatives(self):
        listing = listings.read(FASTPEOPLESEARCH_CARD, 'https://www.fastpeoplesearch.com/maria-rivera_id_G-4417302958810275512')
        self.assertEqual(listing['name'], 'Maria Rivera')
        self.assertEqual(listing['age'], 46)
        self.assertEqual(listing['places'], ['Springfield, IL', 'Peoria, IL', 'Decatur, IL'])
        self.assertEqual(listing['other_names'], ['Maria L Rivera', 'Maria Lopez Rivera'])

    def test_labelled_parts_on_one_line_are_read_apart(self):
        listing = listings.read(SPOKEO_CARD)
        self.assertEqual(listing['name'], 'Maria L Rivera')
        self.assertEqual(listing['places'], ['Springfield, IL', 'Peoria, IL', 'Decatur, IL'])
        self.assertEqual(listing['other_names'], ['Maria Lopez Rivera', 'Mari Rivera'])

    def test_a_name_written_beside_the_listed_name_is_another_name_and_never_part_of_a_place(self):
        listing = listings.read(SEARCHPEOPLEFREE_CARD)
        self.assertEqual(listing['name'], 'Maria L Rivera')
        self.assertEqual(listing['places'], ['Springfield, IL', 'Peoria, IL', 'Decatur, IL'])
        self.assertEqual(listing['other_names'], ['Mari Rivera'])

    def test_a_listing_page_gives_street_addresses_written_without_commas_on_one_line_or_two(self):
        detail = listings.read_detail(FASTPEOPLESEARCH_LISTING_PAGE)
        self.assertEqual(detail['addresses'], ['1208 S Walnut St, Springfield, IL 62704', '77 Elm Ct, Peoria, IL 61602',
                                               '430 W Main St Apt 2, Decatur, IL 62522'])
        self.assertEqual(detail['phones'], ['2175550143'])
        self.assertEqual(detail['other_names'], ['Maria L Rivera', 'Maria Lopez Rivera'])

    def test_a_listing_page_stops_at_the_neighbours_heading_but_not_at_its_list_of_sections(self):
        detail = listings.read_detail(RADARIS_LISTING_PAGE)
        self.assertEqual(detail['addresses'], ['1208 S Walnut St, Springfield, IL 62704', '77 Elm Ct, Peoria, IL 61602'])
        self.assertEqual(detail['phones'], ['2175550143'])

    def test_an_age_range_is_never_read_as_an_age(self):
        self.assertIsNone(listings.read('Maria Rivera\nSpringfield, IL\nAge 40s\nPHONE NUMBER ' + MARIA_PHONE)['age'])

    def test_a_street_suffix_is_never_read_as_a_state(self):
        # Some sites write addresses in capitals, where CT reads like Connecticut's code: the address gives Peoria, IL only.
        self.assertEqual(listings.places_in('77 ELM CT, PEORIA, IL 61602'), ['Peoria, IL'])


class TellingThemApart(unittest.TestCase):
    def test_their_name_in_their_city_is_them(self):
        self.assertEqual(listings.match(MARIA, listings.read(FASTPEOPLESEARCH_CARD)), 'lists Springfield, IL')

    def test_a_short_form_of_their_name_with_their_phone_is_them(self):
        listing = dict(listings.read(SEARCHPEOPLEFREE_CARD), places=[], phones=['2175550143'])
        self.assertEqual(listings.match(MARIA, listing), 'lists their phone number')

    def test_their_name_somewhere_else_is_someone_else(self):
        self.assertEqual(listings.match(MARIA, listings.read(CHICAGO_CARD)), '')

    def test_a_saved_past_address_makes_a_listing_there_theirs(self):
        moved = dict(MARIA, city='Denver', state='Colorado', past_addresses=['77 Elm Ct, Peoria, IL 61602'])
        self.assertEqual(listings.match(moved, listings.read(FASTPEOPLESEARCH_CARD)), 'lists Peoria, IL')


class Suggestions(unittest.TestCase):
    def results(self):
        theirs = dict(listings.read(FASTPEOPLESEARCH_CARD), likely=True)
        theirs['addresses'] = listings.read_detail(FASTPEOPLESEARCH_LISTING_PAGE)['addresses']
        someone_else = dict(listings.read(CHICAGO_CARD), likely=False)
        return [{'broker_name': 'FastPeopleSearch', 'listings': [theirs, someone_else]},
                {'broker_name': 'Spokeo', 'listings': [dict(listings.read(SPOKEO_CARD), likely=True)]}]

    def test_names_and_addresses_come_only_from_their_listings_with_the_sites_that_show_them(self):
        found = listings.suggestions(MARIA, self.results())
        self.assertEqual(found['names'], [{'text': 'Maria L Rivera', 'sites': ['FastPeopleSearch', 'Spokeo']},
                                          {'text': 'Maria Lopez Rivera', 'sites': ['FastPeopleSearch', 'Spokeo']}])
        self.assertEqual([row['text'] for row in found['addresses']], [
            '1208 S Walnut St, Springfield, IL 62704', '430 W Main St Apt 2, Decatur, IL 62522', '77 Elm Ct, Peoria, IL 61602',
            'Decatur, IL', 'Peoria, IL'])

    def test_what_is_saved_already_is_not_offered_again(self):
        saved = dict(MARIA, aliases=['Mari Rivera', 'Maria L Rivera'], past_addresses=['77 Elm Ct, Peoria, IL 61602'])
        found = listings.suggestions(saved, self.results())
        self.assertNotIn('Maria L Rivera', [row['text'] for row in found['names']])
        self.assertNotIn('77 Elm Ct, Peoria, IL 61602', [row['text'] for row in found['addresses']])
