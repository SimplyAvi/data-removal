"""After a household's Stop and delete, the site's own log no longer names its people, walked in a real browser against
the live site.

Intent: this task's goal. The site runs as a launchd job whose output is appended to logs/site.log and logs/site.err in
the household folder, and the site's warnings there give page addresses, such as Not Found: /people/<folder name>/,
which carry a person's folder name. Stop and delete left those lines. The simulation's site writes to the same two files
as its launchd job. Made-up people only.
"""

from family import household, job_logs

from .journey import Journey

COLES = ('Dana Cole', 'Ben Cole', 'Ruth Cole')


class StopClearsTheSiteLog(Journey):
    def site_log(self):
        return {name: (job_logs.folder() / name).read_text() for name in job_logs.SITE}

    def names_a_cole(self, text):
        return [person['name'] for person in self.coles if person['name'] in text or person['slug'] in text]

    def test_after_a_stop_the_site_log_names_nobody_of_the_household_and_their_old_addresses_stay_out(self):
        data = household.load()[0]
        self.coles = [household.find(data, name) for name in COLES]
        ben, sam = self.coles[1], household.find(data, 'Sam Rivera')
        # A member of another household follows a link to Ben's page and to a page of his own that does not exist.
        rivera = self.sign_in('sam.rivera@example.com')
        self.assertEqual(rivera.goto(self.sim.base + '/people/' + ben['slug'] + '/').status, 404)
        self.assertEqual(rivera.goto(self.sim.base + '/people/' + sam['slug'] + '/no-such-page/').status, 404)
        self.assertEqual(self.names_a_cole(self.site_log()['site.err']), ['Ben Cole'])

        dana = self.sign_in('dana.cole@aol.example')
        dana.click('nav.side >> text=Stop and delete')
        dana.check('input[name=confirm]')
        dana.click('button:has-text("Stop and delete everything")')
        dana.wait_for_selector('text=Every request is stopped and your household\'s records are deleted.')

        logs = self.site_log()
        for name, text in logs.items():
            self.assertEqual(self.names_a_cole(text), [], name)
        self.assertIn('Not Found: /people/' + sam['slug'] + '/no-such-page/', logs['site.err'])

        # The link to Ben's page is followed again once he is gone.
        self.assertEqual(rivera.goto(self.sim.base + '/people/' + ben['slug'] + '/').status, 404)
        err = self.site_log()['site.err']
        self.assertEqual(self.names_a_cole(err), [])
        self.assertEqual(err.count('Not Found: /people/' + job_logs.UNLISTED + '/'), 1)
