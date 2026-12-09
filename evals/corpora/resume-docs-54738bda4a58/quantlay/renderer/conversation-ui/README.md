# Conversation Tool UI components

Copied from the official Tool UI registry on 18 September 2026. Registry receipts are in `provenance.json`. Component code is unchanged; local adapters resolve to the shadcn primitives in `components/ui`. The surrounding Quantlay bridge and CSS are separate.

Tool UI is MIT licensed: see `../tool-ui/LICENSE` (Agentbase AI). The button, separator, accordion, badge, dropdown-menu, table and tooltip primitives were copied from `https://ui.shadcn.com/r/styles/new-york/<component>.json`. shadcn/ui is MIT licensed; see `SHADCN-LICENSE`.

Build via `node scripts/build_explorer.mjs`. The React runtime is scoped to individual response tools, not a second application shell. This does not install or enable an assistant-ui agent runtime.

## assistant-ui elements (reference)

`components/assistant-ui/elements/mobile-composer.tsx` and `surfaces.tsx` were copied unchanged from the assistant-ui registry on 1 October 2026 (receipts in `provenance.json`). They are the official reference for the phone composer. Nothing imports them, so they are not in the bundle. The live composer is the Flutter port in `lib/widgets/conversation_composer.dart`, which has quick actions, the separate add / field / send, the mic through Whisper, return to send, and the grabber. Mounting the React element would also need `tw-shimmer`, which is not installed.
