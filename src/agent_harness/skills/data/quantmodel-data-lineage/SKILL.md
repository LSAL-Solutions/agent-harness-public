---
name: quantmodel-data-lineage
description: Trace a Quantmodel data artifact from provider observations through transformations and admission, including information clocks and consuming runs.
metadata:
  repositories: lcoleman0422/quantmodel
---

Read `/memories/project/context.md`. Locate the artifact through an authorized catalog, then inspect its manifest and relevant receipt before interpreting bytes.

Trace provider/asset and schema versions, publication/acquisition/as-of clocks, parent identities, content digests, transformation revision, admission status and consumers. Show missing receipts or ambiguous clocks explicitly. Do not use a digest as proof that a provider has no newer correction.

Return a bounded lineage table and any repair/admission proposal. Keep raw, canonical, derived, experiment and cache roles distinct. Use Quantmodel's validators and admitted write paths for a repair; do not promote or alter scientific authority through memory. Read only the necessary schema or rows and keep full datasets external.
