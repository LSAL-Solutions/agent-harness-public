# Tool UI weather runtime

Vendored unchanged from https://www.tool-ui.com/r/weather-widget.json on 2026-09-18. See LICENSE (MIT, AgentbaseAI Inc.).

The production entry is weather-widget/runtime.ts. Quantlay's bridge, validator and stylesheet live one directory above. `utils.ts` supplies the small class-name helper the registry expects. The generated shader/runtime file is upstream code; rebuild the Quantlay bundle with `npm run build:explorer`, not by editing that file.

No weather examples are included in production assets. The browser test mounts a clearly labeled illustrative fixture to verify the atmospheric renderer and the Flutter integration boundary.
