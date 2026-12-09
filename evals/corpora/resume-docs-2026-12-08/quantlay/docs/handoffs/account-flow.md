# Sign-in and contribution flow

18 September 2026 · Implementation of the "Quantlay: sign-in and contribution flow" handoff, Version 1, fitted to the current theme and framework.

## What the audit found

| Concern | State in the repository |
| --- | --- |
| Account utility | The header carried an icon-only "User" button that opened a dialog saying sign-in was not connected. |
| Authentication provider | None. No credentials, session bootstrap, callback route or vendor SDK exists. |
| Session service | None. |
| Contribution service | None. The Guild keeps drafts on the device (`GuildController`, "Saved on this device. Nothing has been submitted.") and its page says "Read freely. Joining isn't open yet." |
| Payments | None. The Guild's support section reads "Donations aren't open yet." and its funding goals open as a public reading page with no guard. |
| Draft storage | Device-local, the Guild's own; it never leaves the browser. |

Nothing above changed. The work below is the presentation and the boundary a real service binds to, reporting the capability state as it is.

## What is implemented

**Header account entry.** The utility is now a person icon with the word *Sign in* where the header has room, an icon named "Sign in" where it does not. While a session is being checked the slot holds quietly with no flash of a signed-in state. Signed in, it is the person's initials, opening a short menu: *Account* and *Sign out*. No other destination is offered, because none exists. Settings stays where it was. (`AccountEntry`)

**One account presentation.** `showAccountEntry(context, intent:)` opens a compact dialog at most 460 wide on a wide screen and the same form full screen on a compact one. The form is the app's own type and surfaces: an eyebrow, a heading, a supporting line, the object and action the person came from, one labelled email field, one primary action. The heading and support follow the entry kind:

| Kind | Heading | Supporting line |
| --- | --- | --- |
| generic | Sign in to Quantlay | Continue to your account. |
| join | Join the Guild | Bring a question, an idea, or a way to help. |
| contribution | Sign in to contribute | We'll bring you back to your contribution. |
| signal | Sign in to add your voice | Review your selected signal after signing in. |
| expired | Sign in to continue | Your draft is still here. |

**Every state is the service's.** The form talks to an `AccountProvider`: request a code, verify a code, restore a session, sign out. It never claims an email was delivered before the provider accepts the request, never decides new-versus-returning itself, and re-enables *Send a new code* only when the provider's own retry time has passed. Wrong, expired and throttled codes are inline errors that keep the entered code and address; *Change email* keeps the address; *Close* keeps the page. The disclosure "New here? We'll create your account after you verify your email." appears only when the provider says it creates accounts.

**Intent, kept and returned.** `AccountIntent` records the kind, the object's title and the action, opaque object and draft references, and a return callback. The callback runs once the account is established. Nothing is submitted on the way: a contribution is returned to for review and an explicit step, as the Guild's own forms already require.

**Optional interests, identity first.** A generic Guild join offers a new member one optional step — *What would you like to bring?* with six chips, *Continue* and *Skip for now*. Returning members are not asked again and a contextual contribution never sees the step. Interests are stored on the device and shown in the account area, editable. They are interests, never permissions.

**The production provider.** The app carries `UnconnectedAccountProvider`. With it the entry opens, shows the contextual heading and the object, and says "Sign-in isn't connected yet." with "Your draft stays on this device; nothing has been submitted." when a draft is at stake. No email field is shown, so nothing can be sent.

**Preview.** The development toolbar's *Account flow preview* runs the whole flow against `PreviewAccountProvider` — in memory, one sample code, every entry kind, the header states — and says on its own page that no email, account, contribution or payment is sent. It is never the app's provider.

## What is not done, and why

- **Binding a real service** (slice 2). No provider is configured. Binding one is writing an `AccountProvider` against the chosen service; the form, the states and the header need no change. Callback routing, renewal and abuse controls belong to that service.
- **Gating Guild contributions** (slice 3). The Guild's drafts are device-local and its page says joining is not open, so requiring sign-in for a local draft would be false. When a contribution service exists, its actions call `showAccountEntry` with a contribution intent and resume the form on return.
- **Donations** (slice 5). There is no payment provider. The funding goals remain a public reading page reachable signed out, which is the independence the handoff asks for.
- **Tonal roles from the study** are not invented; the form uses the product's surfaces and colour roles.

## Verification

`test/account_flow_test.dart` covers the copy per kind; the unconnected state sending nothing; the email, code and return path with a scripted provider, including inline validation, a wrong code, the service-driven resend wait, sign-in, the header's initials and sign-out; the new-member interests step and its skip for a returning member; throttling and unavailability arriving from the service; change-email and close keeping their context; the compact full-screen presentation; and the header's checking state.
