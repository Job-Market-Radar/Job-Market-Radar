# Extraction results

**Test set:** 30 hand-labeled postings (5 Remotive + 25 Hacker News, picked at random with seed 42).
Labels follow `LABELING_RULES.md`.
**Model:** `gemini-3.5-flash-lite` (free tier), structured output with a pydantic schema.

## Scores per prompt version

| Prompt | Seniority | Remote | Sal. min | Sal. max | Currency | Period | Skills P | Skills R |
|---|---|---|---|---|---|---|---|---|
| v1 | 97% | 90% | 97% | 93% | 97% | 93% | 67% | 84% |
| v1 + skill names | 97% | 90% | 97% | 93% | 97% | 93% | 74% | 92% |
| v2 | 93% | 97% | 100% | 93% | 100% | 100% | 94% | 77% |
| v3 | 97% | 93% | 100% | 100% | 100% | 100% | 89% | 93% |

P = precision (of the skills the AI listed, how many were right).
R = recall (of the real skills, how many the AI found).

## What changed between versions

- **v1:** simple prompt, with the main rule for each field.
- **v1 + skill names:** no new AI calls. Added a skill-name alias map (`ai/skills.py`), so
  "Apache Airflow" and "airflow" count as the same skill. Most of v1's "missed" skills were just spelling.
- **v2:** added rules for the traps found in v1's mistakes: other roles' skills, the company's
  product vs. the role, not-a-job-ad posts, general areas, URLs, salary edge cases.
  Precision jumped, but the AI became too strict and dropped real skills, so recall fell.
- **v3:** said what DOES count as a skill (nice-to-haves, the team's stack, hardware), softened the
  strict line, and fixed "$80k + equity" being read as "80k+". The best balance.

## Notes

- **One label was wrong** (posting 50370710 said "Remote"). It was found in error analysis and
  fixed before comparing versions. All rows above use the corrected labels.
- **Small test set:** each posting is worth about 3%, so differences of 3–4% are one posting.
- **Remaining errors are mostly ambiguous:** "remote-first hybrid", vendor names (Claude, OpenAI),
  "Senior/Staff" titles. Several are arguably not AI errors.
- **Risk of overfitting:** the prompts were tuned on these same 30 postings. The planned
  50-posting set will show whether v3 holds up on new ones.
- **Reliability:** the free tier returned HTTP 503 on roughly 1 in 3 requests; the retry and
  resume logic handled it, but it's a risk for the scheduled daily run.


  ## Day 5: model comparison, cost and routing

**Setup:** prompt v3. Models: `gemini-3.5-flash-lite` (cheap) and `gemini-3.8-flash` (bigger), both on the
Gemini API free tier. Costs are calculated at **paid-tier** prices, checked 2026-11-26:
flash-lite $0.30 / $2.50 per 1M tokens (in / out); 3.8-flash $0.75 / $3.75 until 2026-12-31, then $1.50 / $7.50.

### Comparison on the 18 postings both models answered

| | flash-lite | 3.8-flash |
|---|---|---|
| Seniority, remote, salary fields | 100% | 100% |
| Skill precision / recall | 95% / 95% | 90% / 95% |
| Avg time per posting | 2.5 s | 119 s (inflated, see caveats) |
| Avg tokens in / out | 1,033 / 83 | 1,090 / 505 |
| Cost per 1,000 postings | **$0.52** | $2.71 (≈ $5.40 from 2027) |

The bigger model was **not more accurate**. It costs 5× more, mostly because of its "thinking"
tokens (≈ 420 extra output tokens per posting), which bought nothing on this task.

### flash-lite on all 50 labeled postings

| Field | Score |
|---|---|
| seniority | 98% |
| remote | 92% |
| salary_min / salary_max | 98% / 96% |
| currency | 100% |
| salary_period | 98% |
| skills | precision 83%, recall 90% |
| Avg time / cost | 3.8 s per posting, $0.51 per 1,000 postings |

### Decision
- **flash-lite for every posting.** The bigger model wasn't more accurate on my test set, cost 5× more,
  and ran out of free-tier requests after about 18 postings per day.
- **Fallback routing instead of length-based routing:** the bigger model is only called when flash-lite
  fails twice (wrong answer shape or server errors). Sending long postings to it by default would add cost
  with no measured gain.
- **Safety check in code:** a salary range written backwards ("$180k – 160k") is put in order automatically.

### What a daily run costs
About **$0.0005 per posting**. Re-extracting all 262 postings costs about **$0.13**; a normal day's new
postings cost a few cents. (Embedding costs are not included here.)

### Caveats
- **Small samples.** On the same 30 postings, two flash-lite runs scored 82% and 90% skill precision,
  so differences of a few points are noise.
- **3.8-flash timing is inflated:** its servers were overloaded (many 503 errors) during the runs.
- **Postings 31–50 were labeled with AI help**, then checked against `LABELING_RULES.md`
  (7 labels corrected to follow the rules).

### Main remaining errors
- **General words listed as skills** (`ai`, `devops`, `sre`, `analytics`, `automation`): most of the
  precision gap.
- **Multi-role posts:** the model sometimes mixes roles instead of taking the first one.
- **Salaries written with "+"** ("$135-240K+") are sometimes missed.

Fixes for these should be tested on **new** labeled postings, not these 50, to avoid overfitting.


### What a daily run costs
About **$0.0005 per posting**. The estimate was checked against a real run: re-extracting 245 Hacker News
postings on 2026-11-29 cost **$0.122** (235,816 tokens in, 20,524 out), matching the estimate within a cent.
That run took 0.8 s per posting, much faster than the evaluation runs (2.5–3.8 s): speed depends heavily on
how busy the servers are. A normal day's new postings cost a few cents. (Embedding costs are not included here.)