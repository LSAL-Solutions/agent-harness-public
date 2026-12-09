# App Store submission

What stands between the Axis Learning apps (iPhone, iPad, Mac) and the App Store, from a review against Apple's App
Review Guidelines (June 2026) on 2026-10-12. **The goal is every box below checked.** Each code item lands through a pull
request into `development` and ticks its box in the same PR; each item that needs the owner (an account, a key, a
decision, App Store Connect) says exactly what to do.

Legend: **code** = a change in this repository · **infra** = quantlay-infra or Cloudflare · **owner** = a decision,
an account or App Store Connect. A code item's box is checked when its pull request is merged; an owner item's box is
checked when its exact steps are written here (*handed over*): its numbered steps are what is left to do, in order.

## Would be rejected as it stands

- [x] **1. The apps can reach their server** (2.1). *owner, handed over.* Prod runs the new server since 2026-10-12, with
  its own Auth0 values (`[internal]`: audience `https://axis-learning.app`, the one *Axis Learning*
  application lab uses too); the apps default to `https://app.axis-learning.app` (`StudyApi.hostedOrigin`; the API audience stays `https://axis-learning.app`, an identifier). Left:
  1. Auth0 (`axis-learning.us.auth0.com`) → **Applications → APIs** → the API `https://axis-learning.app` →
     **Application Access** → **User Access**: authorize *Axis Learning* (today Auth0 answers "Client … is not
     authorized to access resource server"). In its **Settings**, turn on **Allow Offline Access**.
  2. Merge quantlay-infra #242 (it restarts the web app), then on spark2 turn on deleting sign-ins: create the
     Management application (docs/ACCOUNTS.md, "Deleting accounts", step 1), run
     `platform/axis-learning/credentials.sh auth0-management prod <its client id>` (the secret on stdin); in the Apple
     connection turn on fetching refresh tokens, then run
     `credentials.sh apple prod <team id> <key id> <services id> AuthKey_<key id>.p8`.
  3. Cloudflare Zero Trust → **Access → Applications** → the application on `axis-learning.app` → **Delete**. The
     apps can't sign in to Access, and nothing needs it there now: every `/api/` call needs an Auth0 sign-in, and the
     rest is the web app's files, the demo and the policy. Don't edit the reusable "Axis Learning: owner only" policy
     (lab shares it); lab stays behind Access. This also opens `/privacy/` and `/api/billing/` for items 3 and 7.
  4. If the app is public (item 6), open sign-up in prod: in quantlay-infra `apps/axis-web/overlays/prod/
     kustomization.yaml`, add one more env patch, `{ name: AXIS_OPEN_SIGNUP, value: "true" }` (without it only the
     first family on prod may start one).
  5. Build the store apps for that host (**The store build**, below).
- [x] **2. Account deletion in the app** (5.1.1(v)). *code.* **Delete account** in the grown-up's menu and on Family and
  devices (and **Delete my sign-in** on the setup screen of a grown-up without a family) asks once, saying what goes,
  then calls `DELETE /api/account`. The grown-up leaves the household; the last grown-up takes it with them (children,
  devices, guides, answers, reviews, photos, helper chats, stats) and every paired device stops at once; when the
  owner leaves, the grown-up who joined first owns it. The server then deletes the Auth0 user, revoking Sign in with
  Apple's token first, once it has the keys for that (docs/ACCOUNTS.md, "Deleting accounts"; the owner's part is in
  item 1); until then the family's data goes and the app says so.
- [x] **3. Privacy policy** (5.1.1(i), 5.1.4). *code + owner.* The policy (`site/src/pages/privacy.astro`) says what is
  kept (a parent's name and Auth0 identifier; a child's first name, grade and devices; guides, photos, answers,
  feedback, helper chats and reports), how it is used and that it is processed on Axis Learning's own servers, who
  else handles it (Auth0, Apple or Google when chosen, Cloudflare), who sees it, retention (backups within 16 days),
  deletion in the app and the contact `[internal]`. The server sends it at `/privacy/` on every host,
  the app's own too, and the apps link `https://axis-learning.app/privacy/` from the first screen and the grown-up's
  menu. *Owner, before submitting:*
  1. Once item 1's step 3 takes Access off `axis-learning.app`, the policy is public. While Access stays: Cloudflare
     Zero Trust → Access → Applications → **Add an application** → Self-hosted, name *Axis Learning privacy*, with
     three public hostnames on `axis-learning.app`: paths `privacy`, `_astro` and `fonts` (the page and what it
     loads). Policy: action **Bypass**, include **Everyone**.
  2. Cloudflare → `axis-learning.app` → **Email** → **Email Routing**: turn it on (it adds its MX and TXT records), add
     the custom address `[internal]` and forward it to your own inbox (confirm the email it sends).
  3. Turn on deleting sign-ins (item 1's step 2) before the policy is public: it says the sign-in goes with the
     account.
- [x] **4. No Sample features in the store build** (2.1, 2.2). *code.* Everything that carries the Sample tag (child-side
  photo reading, the short lesson, flashcards, the practice quiz, homework by day, the Sample learning stats) has no way
  in when the build is for the store (`--dart-define=AXIS_STORE=true`, `lib/config/build.dart`; #38). CI runs
  `test/ui/store_build_test.dart` both ways.
- [x] **5. Mac app category** (Mac App Store upload). *code.* `LSApplicationCategoryType` =
  `public.app-category.education`.

## High risk

- [x] **6. Demo account and review notes** (2.1). *owner, handed over.*
  1. Auth0 → **Authentication → Database** → *Username-Password-Authentication* → **Applications**: turn it on for
     *Axis Learning* (App Review signs in with an email and a password, never your Apple Account). Then **User
     Management → Users → Create User** on that connection: `[internal]` (Email Routing forwards it,
     item 3) and a long random password.
  2. With item 1 done: sign in to prod as that user, start the family *Review family* with a student (grade 4), and
     give it this week's work (**Make one by hand**, or **Add from photos** once the pass is on sale, buying it with a
     sandbox account). On a second device paired as the student, turn one guide in, so **Review** has work waiting.
  3. Put the email and password in **Notes for App Review** below, and paste the notes into App Store Connect → the
     version → **App Review Information**, with your phone number and email.
  4. Public or unlisted: public needs item 1's step 4 (open sign-up). Unlisted: App Store Connect → **Pricing and
     Availability** → request **Unlisted App Distribution**, and families join by invite code.
- [x] **7. Payments** (3.1.1, 3.1.3(b)). *code + owner.* The Axis Learning pass, Quantlay's pattern: one payment for a
  school year (no renewal), bought for the household, so every grown-up's device has it. Guides written from photos
  come with it (`POST /api/guides/{id}/write` answers 402 with the offer); nothing is locked while no pass is on sale.
  On the web it is a Stripe Checkout payment and Stripe's signed webhook keeps it; in the apps it is an App Store
  non-renewing subscription bought with StoreKit 2 (`in_app_purchase`), the household's id as its appAccountToken,
  checked on the server against Apple's root and kept, then finished; App Store Server Notifications take a refund
  back. The apps show the App Store's price, have **Restore purchases**, sell only through the App Store and never
  mention the web; the pass lives in the grown-up's menu and appears where writing from photos waits for it.
  Deleting the family says the pass goes with it, unrefunded. *Owner, to put it on sale (in this order):*
  1. Decide the price and the school year's last day (say $29.99 until June 30, 2027).
  2. App Store Connect → the app → **In-App Purchases** → **+** → **Non-Renewing Subscription**: reference name *Axis
     Learning pass 2026–27*, product ID `axis.pass.2026` (a new one each school year), the price, a localization
     (display name *Axis Learning pass*, description *Guides written from photos of schoolwork, for the whole family,
     until June 30, 2027*), and a screenshot of the pass sheet for review. Submit it with the app version.
  3. App Store Connect → the app → **App Information** → **App Store Server Notifications**: Version 2, the same URL
     for Production and Sandbox: `https://<app host>/api/billing/app-store` (App Review buys in the sandbox against
     the production server).
  4. Stripe → **Product catalog** → **Add product** *Axis Learning pass*, a one-time price; its price ID is
     `price_…`. **Developers** → **Webhooks** → **Add endpoint** `https://<app host>/api/billing/stripe` for
     `checkout.session.completed`, `checkout.session.async_payment_succeeded` and `charge.refunded`; its signing
     secret is `whsec_…`.
  5. The server's settings (docs/ACCOUNTS.md, Settings), after quantlay-infra #242 is merged, on spark2:
     `platform/axis-learning/credentials.sh pass prod 2027-06-30 2999 <price_…> <bundle id> axis.pass.2026`, then
     Stripe's secret key and the webhook's signing secret when it asks (`-` for a way it isn't sold yet).
  6. Stripe and Apple can't sign in to Cloudflare Access: once item 1's step 3 takes Access off the app's host they
     reach `/api/billing/`; while Access stays, item 3's bypass also needs the path `api/billing`.

- [x] **8. Category and wording** (1.3, 5.1.4). *owner, handed over.*
  1. App Store Connect → the app → **App Information**: primary category **Education**, secondary **Productivity**.
     Leave **Made for Kids** off: the Kids Category needs a parental gate before the grown-ups' sign-in and no
     third-party sign-in or payments, and Axis Learning has Auth0 and the pass.
  2. **Age Rating → Edit**: no violence, sexual content, profanity, horror, gambling, contests, medical or wellness
     topics, unrestricted web access or messaging between people; in-app purchases: yes. Where it asks about
     generated content or a chatbot, answer for the study helper: its replies never give the answer, a student can
     report one, and grown-ups read every chat. Expect 4+.
  3. The listing never says "for kids" or "for children" (1.3 keeps those words for the Kids Category); "your child",
     "students" and "families" are fine. Subtitle: *Study guides from schoolwork photos*. Keywords: *study guide,
     homework, schoolwork, worksheet, review, family, tutor, school*.
- [x] **9. A way to report a helper reply** (4.7.1). *code.* The study helper never gives the answer, hands a worrying
  message to the grown-up and flags the chat, and the grown-up sees every chat. Under each of its replies the student
  can now **Report** it: the reply is marked, the grown-ups hear it at once (`helper.flagged`, `reported`), the review
  leads with it and the chat shows which reply (`POST /api/helper/<guide>/report`, docs/MODELS.md). The review notes
  below describe the safeguards.

## Medium and low

- [x] **10. Home network leftovers.** *code.* The `axis.home` exceptions and the "study server at home" wording are
  gone; plain http stays allowed on the local network only, for a server someone runs there.
- [x] **11. Study server setting in the store build.** *code.* The store build talks only to its own host: the server
  card shows the connection but can't be changed there. Every other build keeps Change, for people who run their own
  server. Its wording no longer names a family.
- [x] **12. Bundle ID** (`world.axis.axisStudy`). *owner, handed over.* It carries Axis's name, can be read by
  anyone who looks inside the app, and can't change once the app exists in App Store Connect.
  1. Decide before step 3: keep it, or choose a neutral one such as `app.axislearning.study`.
  2. To change it (or ask, and it lands as one pull request): replace `world.axis.axisStudy` in
     `ios/Runner.xcodeproj/project.pbxproj` (6 lines; tests keep the `.RunnerTests` suffix),
     `macos/Runner/Configs/AppInfo.xcconfig` and `macos/Runner.xcodeproj/project.pbxproj` (3 test lines); Android's
     `world.axis.axis_study` in `android/app/build.gradle.kts` if you like; the Auth0 application's Allowed Callback
     and Logout URLs (`<id>://axis-learning.us.auth0.com/ios/<id>/callback` and `…/macos/<id>/callback`);
     docs/ACCOUNTS.md and docs/NATIVE_APPS.md; and `AXIS_APP_STORE_BUNDLE_ID` (item 7).
  3. Apple Developer → **Certificates, Identifiers & Profiles → Identifiers → +** App ID with that ID (Sign in with
     Apple on; In-App Purchase is on by default), then App Store Connect → **Apps → + New App**: iOS and macOS, that
     bundle ID, SKU `axis-learning`.
- [x] **13. Export compliance.** *code.* `ITSAppUsesNonExemptEncryption` = false (the apps use only standard https).
- [x] **14. Privacy manifests.** *owner, handed over, at archive time on the Mac.*
  1. Archive: `flutter build ipa` (**The store build**, below), then open `build/ios/archive/Runner.xcarchive` in
     Xcode's Organizer; for the Mac, Xcode → Product → Archive on `macos/Runner.xcworkspace`.
  2. Organizer → the archive → right-click → **Generate Privacy Report**. Every framework that uses an API Apple asks a
     reason for must show its own manifest: Flutter, auth0_flutter (and the Auth0 pod), flutter_secure_storage,
     shared_preferences, image_picker, path_provider_foundation, flutter_tts, url_launcher, in_app_purchase_storekit.
  3. If one is missing, add `PrivacyInfo.xcprivacy` to the Runner target (Xcode → File → New → File → App Privacy)
     declaring the API categories the report names with Apple's reasons (UserDefaults `CA92.1`, file timestamps
     `C617.1`, system boot time `35F9.1`, disk space `E174.1`), `NSPrivacyTracking` false, and the collected data of
     the App Privacy table (item 15). The same in `macos/Runner/`.
  4. **Validate App** in the Organizer: a missing manifest shows as ITMS-91053.
- [x] **15. Device testing and App Store Connect.** *owner, handed over.*
  1. TestFlight: Organizer → **Distribute App → App Store Connect** for the iOS and macOS archives; add yourself as an
     internal tester.
  2. On an iPhone, an iPad and a Mac, the store build against prod, with a sandbox Apple Account for purchases
     (Settings → App Store → Sandbox Account): sign in with Apple, Google and email; start a family; pair the
     student's device with a code; **Add from photos** without the pass (the pass is offered) and with it; the student
     answers, asks the study helper, reports a reply and turns in; **Review** and send; buy the pass, **Restore
     purchases** on the second device; **Privacy policy** opens; **Delete account** on a throwaway family, then check
     that Settings → Apple Account → Sign in with Apple no longer lists Axis Learning.
  3. App Store Connect → the version: screenshots of the real app (6.9-inch iPhone, 13-inch iPad, Mac 2880×1800), the
     description and keywords (item 8), Privacy Policy URL `https://axis-learning.app/privacy/`, Support URL
     `https://axis-learning.app/privacy/` (it gives `[internal]`) or a `support@` address added the same
     way, the pass attached to the version (item 7), App Review Information (item 6). Export compliance is answered by
     the build (item 13).
  4. **App Privacy** (Data Types), all used for **App Functionality**, linked to the user, never used for tracking:

     | Data type | What it is |
     |---|---|
     | Contact Info: Email Address | a grown-up's sign-in (Auth0) |
     | Contact Info: Name | the names grown-ups type: theirs and a child's first name |
     | User Content: Photos or Videos | photos of schoolwork |
     | User Content: Other User Content | answers, feedback, study helper chats and reports |
     | Identifiers: User ID | the Auth0 account identifier |
     | Purchases: Purchase History | the pass |
     | Other Data | a child's grade |

     Not collected: location, health, financial info, contacts, browsing or search history, usage data, diagnostics.
  5. **Add for Review**, then **Submit**.

## The store build

```sh
flutter build ipa --release --dart-define=AXIS_STORE=true --dart-define=AXIS_API=https://<app host>
flutter build macos --release --dart-define=AXIS_STORE=true --dart-define=AXIS_API=https://<app host>
```

## Notes for App Review (to fill in before submitting)

- Sign in: choose **I'm a grown-up**, then sign in with `<demo email>` / `<demo password>` (or Sign in with Apple).
- The grown-ups' week planner opens with this week's guides. **Add from photos** writes a guide from a photo of
  schoolwork; **Family and devices → Pair a device** makes a code.
- To see the student side: on a second device, or after signing out, choose **I'm the student** and type the code.
- The study helper never gives the answer. A worrying message is handed to the grown-up and the chat is flagged;
  grown-ups can read every chat; a reply can be reported.
- Children have no accounts and no email: a child's device is paired with a short code from a grown-up's account.
- The Axis Learning pass (a non-renewing subscription, one school year) brings guides written from photos. Buy it with a
  sandbox account from the grown-up's menu (the person icon) or where **Add from photos** offers it; **Restore
  purchases** is in the same sheet. Everything else works without it.
- Account deletion: the grown-up's menu → **Delete account** (or Family and devices → **Delete my account**).
- Privacy policy: the first screen and the grown-up's menu → **Privacy policy**.
