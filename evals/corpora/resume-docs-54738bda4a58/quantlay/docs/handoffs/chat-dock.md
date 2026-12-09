# Shared chat dock

`lib/widgets/conversation_dock.dart` owns the presentation on every main destination. Theme colors come from `QuantlayChatTheme`.

The appearance reference is the live **20260924012146** build, verified against its release source on 24 September 2026. It supersedes the older Roman Clay and leaning-toolbar experiment: the conversation uses the neutral surface ladder, the composer has rounded 28px corners, and the conversation lightly dims the page. The deployed 10% scrim is now owned by `QuantlayChatTheme`. See [the restoration evidence](../evidence/chat-restoration.md).

- **Rest:** one rounded scope + Ask control on desktop. The 24 September Ask-pill board supersedes the deployed collapsed fill and elevation: `QuantlayChatTheme.pill` is one fixed tone below every site surface, with a 1px `pillEdge`, zero elevation, no blur and no collapsed scrim. The scope stays quiet and uses “LA at DEN”; Ask keeps the site navigation accent. Compact navigation owns its Ask tab, so pages do not add a duplicate dock.
- **Controls:** New conversation, Builds, Saved, expand and close sit in the open desktop header. Compact headers collect utility actions in the Conversation tools menu.
- **Focused:** grows upward into suggestions and the shared `ConversationComposer`. The page keeps its scroll position.
- **Working:** the answer scrolls above the pinned composer. Desktop height is capped at half the viewport; compact uses 60% for a fresh question and 90% for a thread. Expand gives it the page body's full height with a back control; keyboard, short viewports and enlarged text get that same usable space.
- **Collapsed:** Ask reopens the retained thread. Only pending work shows a working chip, and it completes normally. Explicit Stop remains in the composer.

Escape, outside pointer interaction, deliberate outside wheel scrolling, Back and destination changes collapse the view. Focus leaving the input alone does not. All controls use the current theme and reduced-motion setting. Compact headers put utility actions in a menu to preserve scope and 48px targets.

## Ownership and placement

The week and Games share the root `WorkspaceAnalyst`. The Guild can continue that explicitly named saved-game conversation. `WorkspaceChatDock` supplies those page adapters; `GameChatSheet` supplies the game adapter. The review page owns a separate analyst tied to the selected review game, so inspecting historical games does not mutate the featured game's forecast.

What if uses the same dock with its existing `WhatIfController`. Typed result charts and comparison modules remain in the page. “View in page” collapses the dock and reveals that result; “Ask about this result” brings its reference into the composer. This keeps the result and its data source together.

The existing response components, admitted saved-result references, storage boundaries and scenario capabilities remain authoritative. This treatment adds no model service or arbitrary response-layout protocol.

A partial saved game retains the same dock and editable draft, with a named availability state and disabled send. It does not create an answer or promote a partial population to a complete one. Saved history remains accessible; Builds explains that a complete saved game is required.

## Verification

`chat_treatment_test.dart` verifies the panel’s deployed neutral roles, recessed pill contrast against the full surface ladder, shadow-free pill geometry, header controls, phone tools menu and keyboard clearance in both themes. `chat_partial_context_test.dart` verifies the partial-context draft and submission boundary. `conversation_dock_test.dart` covers pending-work collapse, reopening through Ask, retained drafts, route dismissal, blur, Escape, full-height navigation clearance, and 320px / 200% text with keyboard insets. Workspace and adaptation tests cover independent reading, suggestions, source context, actions and responsive layouts. `tests/chat-dock.spec.mjs` exercises all five main destinations, both themes, desktop/tablet/phone sizes and draft continuity in the browser.
