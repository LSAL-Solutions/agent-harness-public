# Axis Learning: calls and mounts

Axis Learning calls the agent server with its platform key (platform `axis-learning`) and names the household as the run's visitor, so every run acts for `axis-learning/<household>`. Each request carries the app's own instructions and the exact reply it needs; the platform's overlay (`platforms/axis-learning/AGENTS.md`) adds the rest, including that the students are children.

| Call | Agent | What |
| --- | --- | --- |
| no call | `axis-omni` | the study helper's chat, copying a photo out, researching what the photos are |
| `guide` | `axis-omni` | writing the guide from the copied pages, graded against the guide rubric |
| `check` | `axis-lightning` | an answer check, read from Lightning's typed head and never decoded |

## The household's data

| Mount | What |
| --- | --- |
| `/axis/README.md` | the household's guides, one line each |
| `/axis/guides/<id>.json` | a guide as the app has it, a draft being written from photos included |

Axis keeps the household's data sealed with its own keys; the harness reads it through Axis's server (`backend.axis`), which unseals one household at a time. The mount is read-only: the app changes guides. A run for anyone but an Axis household reads nothing. A page's photo is never read back: Axis sends it in the request's own message, as an image block, the moment it is uploaded.

## The study helper

Help her learn, and never hand over the answer to her own work.
