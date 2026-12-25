"""The roles journey, walked in a real browser by made-up people.

Intent: the captain's brief for the roles-access piece. A member asks for a helper and nobody is mailed; the
administrator approves and the helper is invited; the administrator sees only progress for a household that has not
shared and its details once the member shares; the member removes the helper and the helper's open page is signed out
at once; a relative withdraws their own permission and the member can read it in the activity record.
"""

from family import household
from family_site.simulate import MAILBOX

from .journey import Journey

HELPER = 'casey.helper@example.com'
RELATIVE_VIEW = 'maria.rivera.view@example.com'


class RolesJourney(Journey):
    def test_invite_approve_share_remove_and_withdraw(self):
        sam = self.sign_in('sam.rivera@example.com')
        admin = self.sign_in(MAILBOX)

        # Invite: the member asks, and the address is not mailed or given an account.
        mails = len(self.sim.mail.messages)
        sam.goto(self.sim.base + '/team/')
        sam.fill('input[name=email]', HELPER)
        sam.click('button:has-text("Ask to add a helper")')
        self.assertIn(HELPER + ' is waiting for the administrator', sam.inner_text('body'))
        self.assertFalse(self.sim.mail.mail_to(HELPER, mails))

        # Approve: the administrator sees the request and approves it; now the helper is mailed and can sign in.
        admin.goto(self.sim.base + '/team/')
        self.assertIn(HELPER, admin.inner_text('body'))
        admin.click('button:has-text("Approve")')
        self.assertIn('Approved. The helper was invited.', admin.inner_text('body'))
        self.assertTrue(self.sim.mail.mail_to(HELPER, mails))
        helper = self.sign_in(HELPER)
        self.assertIn('Your household', helper.inner_text('body'))

        # Share: before it, the administrator reads progress only; after it, the household's details.
        admin.goto(self.sim.base + '/')
        self.assertNotIn('maria-rivera', admin.content())
        admin.click('.family details.fold > summary')  # the administrator's home folds the one-card-a-person list
        admin.click('a:has-text("MR · progress only")')
        self.assertIn('progress and counts only', admin.inner_text('body'))
        self.assertNotIn('Maria Rivera', admin.inner_text('body'))
        sam.goto(self.sim.base + '/team/')
        sam.check('input[name=share]')
        sam.click('button:has-text("Save")')
        self.assertIn('Saved.', sam.inner_text('body'))
        admin.goto(self.sim.base + self.path())
        self.assertIn('Maria Rivera', admin.inner_text('h1'))

        # Remove: the member removes the helper, and the helper's open browser is signed out on its next page.
        sam.goto(self.sim.base + '/team/')
        sam.locator('.card:has-text("%s") button:has-text("Remove")' % HELPER).click()
        self.assertIn('Their sign-ins ended at once.', sam.inner_text('body'))
        helper.goto(self.sim.base + '/')
        self.assertIn('/sign-in/', helper.url)

        # Withdraw: the relative takes their permission back and the household's activity says so.
        # The relative signs in at an address of their own that the household record lists for them.
        data, file = household.load()
        household.find(data, 'Maria Rivera')['emails'].append(RELATIVE_VIEW)
        household.save(data, file)
        relative = self.sign_in(RELATIVE_VIEW)
        relative.goto(self.sim.base + self.path())
        relative.click('button:has-text("Withdraw my permission")')
        self.assertIn('You withdrew your permission', relative.inner_text('body'))
        self.assertIsNone(self.person()['signed_on'])
        mails = len(self.sim.mail.messages)
        relative.click('button:has-text("Sign again")')
        self.assertIn('The approval link was mailed', relative.inner_text('body'))
        self.assertGreater(len(self.sim.mail.messages), mails)
        sam.goto(self.sim.base + '/')
        self.assertIn('withdrew on', sam.inner_text('body'))
        self.assertNotIn('waiting for approval', sam.inner_text('body'))
        sam.goto(self.sim.base + '/activity/')
        text = sam.inner_text('body')
        self.assertIn('withdrew their permission', text)
        self.assertIn('Approved a helper', text)
        self.assertIn('Removed access for ' + HELPER, text)
