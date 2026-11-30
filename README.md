# 📡 Job Market Radar

**What tech jobs are asking for right now, and which ones fit you.**

Job Market Radar collects tech job postings every day, uses an LLM to extract what each job asks for
(skills, seniority, remote or onsite, salary), and matches a CV to the best-fitting jobs, showing which
of each job's skills you have and which you're missing.

Built in 7 days by a two-person team: an AI engineer (data, extraction, embeddings, matching, evaluation,
dashboard) and a cloud engineer (AWS infrastructure, Docker, CI/CD, monitoring).



---

## What it does

- **Collects** postings daily from [Remotive](https://remotive.com) and Hacker News "Who's Hiring".
- **Cleans** them: strips HTML, removes duplicates, parses the HN `Company | Role | Location` header.
- **Extracts** skills, seniority, remote/hybrid/onsite and salary with an LLM, validated against a schema.
- **Embeds** each posting as a 768-number vector, so it can find jobs that are similar *in meaning*.
- **Matches a CV**: upload a PDF, get the top 10 jobs with the skills you have and the ones you're missing.
- **Shows the market** in a dashboard: top skills, remote vs onsite, seniority, skills over time.

## Architecture

```mermaid
flowchart LR
    user([User]) -->|HTTP| alb[Application Load Balancer]

    subgraph vpc[VPC 10.0.0.0/16 · eu-north-1]
        subgraph public[Public subnets · 2 AZs]
            alb
            dash[Dashboard<br/>Streamlit · ECS Fargate]
            ai[AI service<br/>FastAPI · ECS Fargate]
            api[API<br/>FastAPI · ECS Fargate]
            fetcher[Fetcher<br/>daily ECS task]
        end
        subgraph private[Private subnets · 2 AZs]
            rds[(RDS Postgres<br/>+ pgvector)]
        end
    end

    alb -->|/ default| dash
    alb -->|/jobs, /stats, /match-cv| ai
    alb -->|/health, /docs| api
    dash -->|calls the API| alb
    ai --> rds
    fetcher --> rds
    sched[EventBridge Scheduler<br/>07:00 daily] --> fetcher
    fetcher -->|extraction, embeddings| gemini[Gemini API]
    ai -->|CV skills, embeddings| gemini
    secrets[Secrets Manager] -.-> ai
    secrets -.-> fetcher
```

```
Remotive API ─┐
              ├─> fetcher ─> raw_postings ─> clean ─> postings ─> LLM extraction ─> embeddings
HN "Hiring" ──┘   (daily ECS task, EventBridge)            (Gemini)            (pgvector, RDS)
                                                                                     │
           Streamlit dashboard <──── load balancer <──── AI service (FastAPI) <──────┘
```

- **Database:** PostgreSQL with pgvector. Tables: `raw_postings`, `postings`, `posting_embeddings`,
  `cv_matches` (see [`docs/contract.md`](docs/contract.md)).
- **API endpoints:** `GET /health`, `GET /jobs`, `GET /jobs/{id}/similar`, `GET /stats/skills`, `POST /match-cv`.
- **The dashboard only talks to the API, never to the database**, so the frontend can be swapped without
  touching anything else.

## The AI pipeline

### 1. Extraction

Each posting goes to `gemini-3.5-flash-lite` with a prompt (`ai/prompts/extract_v3.txt`) and a pydantic
schema, so the answer always has the same shape:

| Field | Values |
|---|---|
| skills | list of technical skills, normalized (`postgres` → `postgresql`, `react.js` → `react`) |
| seniority | intern, junior, mid, senior, lead, unknown |
| remote | remote, hybrid, onsite, unknown |
| salary | min, max, currency, period (hour, month, year) |

- **Retries:** a wrongly shaped answer or a server error is retried once; then the bigger model
  (`gemini-3.8-flash`) gets a try (**fallback routing**); then the posting is skipped and retried next run.
- **Safe to rerun:** only postings without an extraction are processed; database writes are upserts, so
  re-running never creates duplicates, and a changed description is re-extracted automatically.
- **Cost logging:** every run logs tokens used and what it would cost on the paid tier.

### 2. Embeddings and similar jobs

Postings are embedded with `gemini-embedding-001` (768 dimensions) and stored in pgvector with an HNSW
index. "Similar jobs" is a nearest-neighbour search by cosine similarity.

### 3. CV matching

1. Read the PDF's text (the CV is never stored, only the match results).
2. Extract the CV's skills with the LLM, and embed the CV.
3. Take the 50 postings closest in meaning, then re-rank them:

**score = 0.5 × meaning similarity + 0.5 × skill overlap**

Three fixes made this ranking work, each found by testing it:
- **Short skill lists counted unfairly:** a job listing 1 skill you have scored 100%. For ranking, every
  job now counts as having at least 3 skills.
- **The two halves weren't on the same scale:** meaning similarity only varied between ~0.63 and 0.69, so
  skills decided everything. Meaning scores are now stretched to 0–1 across the 50 candidates.
- **Jobs with no skills can't be explained**, so they're left out.

Tested on three CVs (AI, cloud, frontend): each got jobs from its own field at #1.

## Evaluation

Extraction was measured against hand-labeled postings ([labeling rules](ai/eval/LABELING_RULES.md),
[full results](ai/eval/RESULTS.md)).

**Prompt versions** (30 postings, `gemini-3.5-flash-lite`):

| Prompt | Seniority | Remote | Skills precision | Skills recall |
|---|---|---|---|---|
| v1 | 97% | 90% | 67% | 84% |
| v2 | 93% | 97% | 94% | 77% |
| **v3** | 97% | 93% | 89% | 93% |

**Final scores** (50 postings, prompt v3):

| Seniority | Remote | Salary min / max | Currency | Skills precision / recall |
|---|---|---|---|---|
| 98% | 92% | 98% / 96% | 100% | 83% / 90% |

**Model comparison** (the 18 postings both models answered):

| | flash-lite | 3.8-flash |
|---|---|---|
| Accuracy (all fields) | same | same |
| Skill precision | 95% | 90% |
| Output tokens per posting | 83 | 505 ("thinking") |
| Cost per 1,000 postings | **$0.52** | $2.71 |

**Decision:** `flash-lite` for every posting. The bigger model wasn't more accurate, cost 5× more, and ran
out of free-tier requests after about 18 postings a day. It's only used as a fallback.

## Cost

- **Extraction:** about **$0.0005 per posting**. A real re-extraction of 245 postings cost **$0.122**,
  matching the estimate from the test set within a cent.
- **AWS:** building and running the project in November used **$18.19** of AWS credits:

  | Service | Cost |
  |---|---|
  | ECS Fargate (API, AI service, dashboard, daily fetcher) | $5.15 |
  | RDS Postgres | $4.47 |
  | Load balancer | $4.41 |
  | Public IPv4 addresses | $3.75 |
  | Everything else (Secrets Manager, EC2 test, ECR, S3, SNS, CloudWatch) | $0.41 |

  About 95% is resources billed by the hour. S3, CloudWatch, SNS, ECR and the scheduler cost almost nothing at this size.

## Known limitations

- **Small test set** (50 postings): differences of a few points are within run-to-run noise.
  Postings 31–50 were labeled with AI help, then checked against the labeling rules.
- **General words listed as skills** (`ai`, `devops`, `sre`) are the main remaining extraction error.
- **HN titles:** posts that don't start with `Company | Role | Location` get no title, or a location as title.
- **Closed and junk posts** are still collected.
- **Skills over time** covers only a few weeks so far: most HN postings come from one monthly thread.
  The chart becomes meaningful as the radar keeps running.
- **Re-running extraction** slightly changes skill lists (LLMs aren't fully deterministic), which can shift rankings.

## Run it locally

Needs Docker Desktop, Python 3.12 and a Gemini API key in `.env` (see `.env.example`).

```powershell
docker compose up -d db              # Postgres with pgvector
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r ai/requirements.txt -r dashboard/requirements.txt

python ai/fetch.py                   # fetch postings
python ai/db.py                      # clean and load them
python ai/extract_all.py             # LLM extraction
python ai/embed.py                   # embeddings

cd ai; uvicorn service:app --port 8001          # terminal 1: the API
cd dashboard; streamlit run app.py              # terminal 2: the dashboard → http://localhost:8501
```

Tests: `cd ai; python -m pytest` (22 tests, no API key or database needed).

## Deployment

Everything runs on AWS in `eu-north-1`, defined in Terraform (`infra/`) and deployed by GitHub Actions.

**Infrastructure (Terraform modules)**

| Module | What it creates |
|---|---|
| `network` | VPC, 2 public + 2 private subnets in two availability zones, internet gateway, route tables |
| `data` | RDS Postgres (private subnets, encrypted, 7-day backups), raw-data S3 bucket, Secrets Manager |
| `registry` | ECR repositories for the 4 images (immutable tags, scan on push, keep last 10) |
| `ecs` | Fargate cluster, 3 services + the fetcher task, load balancer with path routing, IAM roles, security groups, daily schedule |
| `cicd` | GitHub OIDC provider and the plan/deploy roles |
| `monitoring` | SNS email alerts, CloudWatch alarms, CloudWatch dashboard |

Terraform state is stored in S3 with native locking; `infra/bootstrap/` creates that bucket.

**Security**

- The database is in private subnets with no route to the internet.
- Security groups are chained: internet → load balancer (80) → services (8000/8501) → database (5432). Nothing else is allowed in.
- Each ECS task has a least-privilege role: the services can read only their two secrets; the API can only read/write the raw-data bucket; the dashboard has no AWS permissions at all.
- Secrets (database password, Gemini key) live in Secrets Manager and are injected at task start, never stored in code or Terraform.
- GitHub Actions uses **OIDC**, so no AWS keys are stored in GitHub. PRs get a read-only role; only pushes to `main` get the deploy role.

**CI/CD (GitHub Actions)**

1. **Every PR:** lint (ruff), tests (pytest), Docker build. If `infra/` changed, `terraform plan` runs and is posted as a PR comment.
2. **Merge to `main`:** build the 4 images, tag them with the commit SHA, push to ECR, `terraform apply`, and wait until ECS reports the services stable. A failed deploy rolls back automatically (ECS circuit breaker).
3. **Daily at 07:00 (Istanbul):** EventBridge Scheduler runs the fetcher as an ECS task: fetch → clean → extract → embed.

**Monitoring**

- **Alerts by email (SNS):** 5xx errors from the services, 5xx errors from the load balancer, database CPU above 80%, and a failed daily run.
- **CloudWatch dashboard:** requests, errors, response time, CPU per service, database CPU and connections, and each daily run's results.
- **Logs:** each service writes to its own CloudWatch log group, kept for 7 days.
> (PR → plan, merge → build, push, deploy), OIDC, CloudWatch dashboard and alarms.

## Real numbers



| | |
|---|---|
| Postings processed | |
| Extraction accuracy | see Evaluation |
| Cost per daily run | |
| API latency (`/match-cv`, `/jobs`) | |
| Monthly AWS cost | |


## Team

- **AI engineer:** Jawad Konialee
- **Cloud engineer:** Hudhaifa
