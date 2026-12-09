---
name: marketing-skills
description: Directory and router for the marketing skills library. Use when you need to find the right marketing skill for a task, see what marketing capabilities exist, or get oriented in this library. 44 specialist skills across 8 pods (content, SEO + AEO, CRO, channels, growth, intelligence, sales enablement, ops), 59 stdlib Python tools. Routes to one skill — it does not execute marketing work itself.
license: MIT
metadata:
  source: https://github.com/alirezarezvani/claude-skills/tree/19392f7/marketing-skill/skills/marketing-skills
  author: Alireza Rezvani
  version: 2.10.3
  tags: marketing, router, index
---

# Marketing Skills — Directory + Router

This is the index skill for the marketing library. It does one job: route you to the right specialist skill, then get out of the way. For request-by-request routing logic, `/skills/marketing/marketing-ops/SKILL.md` is the canonical router — this file is the map.

**Counts (kept honest, upstream):** 44 specialist skills (plus this index and the deprecated `content-creator` redirect), 1 video skill (`video-content-strategist`), 59 stdlib-only Python tools. In this harness they all sit in `/skills/marketing/`, beside `market-research` and the harness's own campaign skills. No pip installs needed.

## Start Here

1. **First run ever?** Use `/skills/marketing/marketing-context/` to create `/memories/team/product-marketing-context.md`. Every other skill reads it for brand voice, personas, and competitive landscape.
2. **Know your task?** Find it in the route table below and load only that skill's `SKILL.md`.
3. **Ambiguous request?** Load `/skills/marketing/marketing-ops/` — its routing matrix maps phrasings to skills.

## Route Table

All paths are in the marketing library, `/skills/marketing/`.

### Foundation + Ops
| Task | Skill |
|---|---|
| Capture brand/product context (run first) | `/skills/marketing/marketing-context/` |
| Route a request, plan campaigns, pick channels | `/skills/marketing/marketing-ops/` |
| Demand gen programs, funnel + CRM ops | `/skills/marketing/marketing-demand-acquisition/` |
| Positioning, ICP, product marketing strategy | `/skills/marketing/marketing-strategy-pmm/` |
| Brand voice/visual consistency audits | `/skills/marketing/brand-guidelines/` |

### Content
| Task | Skill |
|---|---|
| Write blog posts, articles, guides | `/skills/marketing/content-production/` |
| Plan what content to create | `/skills/marketing/content-strategy/` |
| Edit copy (Seven Sweeps) | `/skills/marketing/copy-editing/` |
| Fix AI-sounding content | `/skills/marketing/content-humanizer/` |
| Landing/sales page copy | `/skills/marketing/copywriting/` |
| Headlines, hooks, idea generation | `/skills/marketing/marketing-ideas/` |
| Persuasion frameworks, mental models | `/skills/marketing/marketing-psychology/` |

### SEO + AEO
| Task | Skill |
|---|---|
| Traditional SEO audit | `/skills/marketing/seo-audit/` |
| AI search citations (ChatGPT, Perplexity, AI Overviews) | `/skills/marketing/aeo/` |
| Programmatic SEO at scale | `/skills/marketing/programmatic-seo/` |
| Structured data / schema.org | `/skills/marketing/schema-markup/` |
| Site structure, internal linking | `/skills/marketing/site-architecture/` |

### CRO (conversion)
| Task | Skill |
|---|---|
| Landing/marketing page conversion | `/skills/marketing/page-cro/` |
| Forms | `/skills/marketing/form-cro/` |
| Signup flow | `/skills/marketing/signup-flow-cro/` |
| Onboarding/activation | `/skills/marketing/onboarding-cro/` |
| Popups/modals | `/skills/marketing/popup-cro/` |
| Paywall/upgrade screens | `/skills/marketing/paywall-upgrade-cro/` |
| A/B test design + sample size | `/skills/marketing/ab-test-setup/` |

### Channels
| Task | Skill |
|---|---|
| Email sequences/drips | `/skills/marketing/email-sequence/` |
| Cold outbound email | `/skills/marketing/cold-email/` |
| Paid ads (Google/Meta/LinkedIn) | `/skills/marketing/paid-ads/` |
| Ad creative + copy | `/skills/marketing/ad-creative/` |
| Social calendar + management | `/skills/marketing/social-media-manager/` |
| Platform-native social posts | `/skills/marketing/social-content/` |
| X/Twitter growth | `/skills/marketing/x-twitter-growth/` |
| YouTube (data + strategy) | `/skills/marketing/youtube-full/` |
| Video content strategy | `/skills/marketing/video-content-strategist/` |
| Webinars (funnel math) | `/skills/marketing/webinar-marketing/` |
| App Store / Play Store (ASO) | `/skills/marketing/app-store-optimization/` |

### Growth
| Task | Skill |
|---|---|
| Launches (PH, HN, etc.) | `/skills/marketing/launch-strategy/` |
| Pricing + packaging | `/skills/marketing/pricing-strategy/` |
| Referral programs | `/skills/marketing/referral-program/` |
| Free tools as acquisition | `/skills/marketing/free-tool-strategy/` |
| Churn prevention | `/skills/marketing/churn-prevention/` |

### Intelligence + Sales Enablement
| Task | Skill |
|---|---|
| Campaign performance, attribution | `/skills/marketing/campaign-analytics/` |
| Tracking plans, UTM, GA4 key events | `/skills/marketing/analytics-tracking/` |
| Social account analysis | `/skills/marketing/social-media-analyzer/` |
| Competitor/alternatives pages | `/skills/marketing/competitor-alternatives/` |
| LLM prompt templates + governance for marketing teams | `/skills/marketing/prompt-engineer-toolkit/` |

## Python Tools

Each skill documents its own tools in its SKILL.md (a "Tools" or workflow section with exact CLI lines). Stage the skill (`stage_skill_resources`) and run its tools from the returned directory with `execute`:

```bash
python3 scripts/<tool>.py --help
```

All 59 scripts are stdlib-only; most run a demo with no args.

## Rules

- Load ONE specialist skill per task — never bulk-load.
- If `/memories/team/product-marketing-context.md` exists, read it before any marketing task.
- `content-creator` is deprecated — use `/skills/marketing/content-production/`.
- Don't pip-install anything for these tools.
