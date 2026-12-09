# Sign-in and account pages

`/sign-in` and `/account` are utility destinations inside the persistent app shell. The shared header, team bar, research controller and retained destination pages stay mounted. The account entry in the header opens Sign in when signed out; the signed-in menu opens Account. A safe internal return URL restores the originating section and its query. Account sections are in the URL and browser Back/Forward remains supported. Contextual Guild sign-in still uses the existing intent-preserving form.

The supplied reference owns the layout: the sign-in panel has two benefit columns, adjacent authentication actions and a privacy note; the contributor hub has an identity/sidebar, selected content and a neighboring preferences panel. On narrow screens the sidebar becomes the shared horizontally scrolling secondary tab bar and preferences follow the content. Site theme tokens own all type, colours, spacing, paper/frame shading, corners, focus states and controls. `AccountFrame`, `AccountPanel`, `AccountDetailRow`, `EvidenceCard`, `SectionTabs` and `QuantlayReaderTheme.accountRailWidth` avoid page-specific visual overrides.

## Real capabilities

- The form reuses `AccountController`, `AccountProvider` and the existing email-code/password flow. A verified provider response establishes the account. Validation, failures, code expiry, throttling and resend timing retain their existing behavior. No new identity or production authentication service is invented.
- The default build has no configured sign-in provider. Email and GitHub actions clearly show their unavailable state. Password-enabled builds keep their existing same-origin password provider; they do not promise magic links or GitHub OAuth.
- Identity and the sign-in method come from the account controller. The page does not invent a Pro plan, contributor role, data-access grant, API key, contribution count or compute allocation.
- Research-build counts and names come from the current owner’s existing local build store. The account page explicitly states that these are browser-local and do not sync across devices.
- Interests remain the existing local choices and are described as interests, not permissions or public credit. Sign-out failure leaves the account visibly signed in with a retry message.
- Support routes to the existing public funding page. Account deletion, notifications, automatic guild sharing, private data grants and personal API keys are unavailable and say so. Nothing is sent or deleted by a disabled action.

## Preferences

`ReaderPreferences` persists odds-equivalent and reduced-motion preferences under `quantlay.reader-preferences.v1`, separately from saved research and identity. A storage failure applies the preference for the current visit and states that it could not be retained. Odds equivalents are optional translations beside eligible game/player probabilities, labeled as not a price. The original probability/count stays visible. `ReaderMotion` feeds the existing MediaQuery consumers and always respects a system reduced-motion request.

Appearance uses the existing shared `QuantlayThemeMode` (including return to system). The default Mechanics view uses `ExplorerRepository.mechanicalView`; it affects newly opened Mechanics panels. The path-count slider is explicitly fixed to the actual saved drawing sample; it does not imply that a display sample controls the full-population denominator. A future adjustable rendering budget needs consistent sample/count behavior across the actual plots before that control can be enabled.

## Communication audit

| Card or control | Reader takeaway | Available action |
| --- | --- | --- |
| Sign-in benefits | What an identity keeps and what remains free. | Continue reading or enter a connected sign-in flow. |
| Sign-in methods | Which authentication services actually exist. | Verify through the provider; unavailable methods remain disabled. |
| Local storage note | The session, local research and backup are different things. | Inspect Account & preferences or return to reading. |
| Identity | Which real account owns the current local work. | Inspect profile, sign-in method or sign out. |
| Account sections | One selected area of the contributor hub. | Switch sections and use browser history. |
| Access & data | States are actual connections, not promises. | Sign in or use the existing password control where available. |
| Contribution | Interests are a starting point; published work earns credit. | Choose interests or read open Guild questions. |
| Compute & runs | Local builds are saved work; they are not a purchased compute balance. | Open What if with the current research intact. |
| Preferences | Presentation changes without altering scientific results. | Set odds equivalents, motion, appearance and default Mechanics view. |
| Privacy | Sign out, local data removal and server account deletion are different operations. | Sign out; deletion has no misleading active control. |

Four-step page reading guides reuse the site’s dimming, live targets, stable-scroll highlighting, inherited shape treatment and reduced-motion handling.
