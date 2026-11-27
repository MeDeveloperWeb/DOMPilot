/* HelpHub help-center articles (fixture). */
window.HH_CATEGORIES = [
  { slug: 'getting-started', name: 'Getting started', blurb: 'New here? Start with the basics.' },
  { slug: 'account', name: 'Account', blurb: 'Passwords, email, security and your profile.' },
  { slug: 'billing', name: 'Billing', blurb: 'Plans, payments, invoices and refunds.' },
  { slug: 'integrations', name: 'Integrations', blurb: 'Slack, GitHub, Zapier and the API.' },
  { slug: 'troubleshooting', name: 'Troubleshooting', blurb: 'When something does not work.' },
];
(function () {
  // [slug, title, category, updated (day of Nov 2026), keywords for search/body]
  const rows = [
    ['welcome-to-helphub', 'Welcome to HelpHub', 'getting-started', 2, 'tour overview start'],
    ['create-your-first-project', 'Creating your first project', 'getting-started', 6, 'project new workspace'],
    ['invite-your-team', 'Inviting your team', 'getting-started', 9, 'team members invite seats'],
    ['keyboard-shortcuts', 'Keyboard shortcuts', 'getting-started', 3, 'keys shortcuts faster'],
    ['reset-your-password', 'Resetting your password', 'account', 25, 'password forgot reset login email link'],
    ['change-your-email', 'Changing your email address', 'account', 14, 'email address verify'],
    ['enable-two-factor', 'Turning on two-factor authentication', 'account', 21, 'security 2fa code authenticator password'],
    ['delete-your-account', 'Deleting your account', 'account', 11, 'delete close account data password'],
    ['update-profile-photo', 'Updating your profile photo', 'account', 5, 'avatar photo picture'],
    ['manage-notifications', 'Managing email notifications', 'account', 18, 'email notifications digest slack alerts'],
    ['request-a-refund', 'How do I request a refund?', 'billing', 27, 'refund money back charge payment'],
    ['change-your-plan', 'Changing your plan', 'billing', 19, 'plan upgrade downgrade pro team'],
    ['update-payment-method', 'Updating your payment method', 'billing', 16, 'card upi payment method'],
    ['download-invoices', 'Downloading invoices', 'billing', 23, 'invoice receipt pdf billing history'],
    ['cancel-subscription', 'Cancelling your subscription', 'billing', 12, 'cancel subscription refund end'],
    ['gst-invoices', 'Adding GST details to invoices', 'billing', 7, 'gst tax gstin invoice'],
    ['connect-slack', 'Connecting HelpHub to Slack', 'integrations', 24, 'slack channel notifications integration'],
    ['github-integration', 'Using the GitHub integration', 'integrations', 13, 'github issues pull requests integration'],
    ['zapier-recipes', 'Zapier recipes', 'integrations', 8, 'zapier automation zaps'],
    ['api-overview', 'API overview', 'integrations', 20, 'api token rest developers'],
    ['export-data-csv', 'Exporting your data to CSV', 'troubleshooting', 4, 'export csv download data spreadsheet'],
    ['page-not-loading', 'The app is not loading', 'troubleshooting', 26, 'blank page loading cache browser'],
    ['sync-issues', 'Fixing sync issues', 'troubleshooting', 17, 'sync offline conflict'],
    ['browser-support', 'Supported browsers', 'troubleshooting', 10, 'chrome firefox safari edge browser'],
  ];
  window.HH_ARTICLES = rows.map((r) => ({ slug: r[0], title: r[1], cat: r[2], updated: r[3], keywords: r[4] }));
  window.HH_FAQ = [
    ['Can I change my plan later?', 'Yes. You can upgrade or downgrade at any time from Billing; changes apply from the next billing date.'],
    ['Do you offer student discounts?', 'Students get 50% off the Pro plan with a valid college email address.'],
    ['Where can I find my invoices?', 'Every invoice is listed under Billing, then Invoice history, as a downloadable PDF.'],
    ['How do I contact a human?', 'Use the chat bubble at the bottom right; a person replies within one working day.'],
    ['Is my data backed up?', 'We take encrypted backups every six hours and keep them for 30 days.'],
    ['Can I use HelpHub offline?', 'The desktop app keeps working offline and syncs your changes when you reconnect.'],
  ];
})();
