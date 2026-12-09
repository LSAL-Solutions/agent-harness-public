# Durable entry conventions

Each entry has a subject, value, source reference, confirmation/observation time, scope/audience, status and review/expiry condition. Useful statuses are confirmed preference, verified observation, bounded lesson, proposal and superseded. These are content conventions; the runtime does not automatically validate every Markdown entry or run retention jobs.

Examples:

- A reader confirms a compact game display: save it in that person's Quantlay-domain file.
- A team completes an observed campaign comparison: store the denominator, window and limitation in that campaign's team file, with a short index entry.
- A family event is proposed: retain proposed status until the calendar owner returns a confirmation.
- An engineer verifies a recurring test failure resolution: store a source/version-limited lesson in agent memory.

Transient facts such as current scores, service health and appointment availability should be read from their owner. A stored reference may outlast the observation; its freshness claim may not. Consolidation is optional application work and needs its own scope, cadence and validation.
