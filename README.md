# AI Risk Translator

An LLM-powered platform that translates trading risk metrics (DV01, cashflows) into plain-language explanations for non-technical stakeholders. All data is synthetic.

## Tech stack
- **Backend:** Python, FastAPI, Pydantic, SQLAlchemy, PostgreSQL + pgvector
- **LLM:** Claude (Haiku by default, routed per request), tool use, prompt caching, number verification
- **RAG:** LangChain, BM25 + vector hybrid search, cross-encoder reranking
- **Streaming:** Kafka (KRaft), idempotent consumer, dead-letter queue
- **Agents:** MCP server (15 read-only tools)
- **Frontend:** React, TypeScript, AG Grid; login with Amazon Cognito
- **Quality:** pytest (170+ tests), 67-case eval suite, LLM jury, DeepEval

## Run locally
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt     # app + tests + evals (the Docker image uses requirements.txt only)
docker compose up -d                      # PostgreSQL + Kafka
uvicorn app.main:app --reload
cd frontend && npm install && npm run dev # http://localhost:5173
```
Open http://127.0.0.1:8000/docs for the interactive API docs.

## Run everything in Docker (what AWS runs)
One backend image runs the API, the Kafka consumer, the trade simulator, the MCP server and the RAG ingest job;
the web image serves the React build with nginx and forwards `/api` to the API.
```bash
docker compose --profile app up -d --build     # first build takes a few minutes (models are baked in)
docker compose --profile app run --rm ingest   # once: embed the policies into pgvector
docker compose ps                              # api should be "healthy"
```
- App: http://localhost:3000   API docs: http://localhost:8000/docs   Kafka UI: http://localhost:8080
- Send 20 trades through Kafka: `docker compose --profile app run --rm simulator`
- Logs: `docker compose logs -f api consumer`
- Stop: `docker compose --profile app down` (add `-v` to wipe the database)

Before this, stop anything already using ports 8000 or 3000 (e.g. a local uvicorn).
For login in the containers, add the four `VITE_*` lines to `.env` too (compose passes them to the web build).

## Deploy to AWS (CDK)
Everything is defined in `infra/` (one stack): S3 + CloudFront for the site, Cognito for invite-only login,
ECS Fargate (ARM) for the API, consumer and MCP, RDS PostgreSQL + pgvector, Secrets Manager, CloudWatch.
Kafka is Amazon MSK (2 brokers, IAM auth over TLS, no passwords). MSK can't be stopped, so it lives in its own small
stack that EventBridge Scheduler creates at 8:00 on weekdays and deletes at 18:00 (~$0.90/day instead of ~$2.20).
The consumer finds the day's cluster by name. Locally, docker compose runs a single Kafka broker instead.
```bash
npm install -g aws-cdk                     # once
pip install -r infra/requirements.txt      # once
(cd infra && cdk bootstrap)                # once per AWS account/region
./scripts/aws/set_anthropic_key.sh         # once: key goes to Secrets Manager (typed hidden)
./scripts/aws/deploy.sh                    # build + deploy (first time ~20 min)
./scripts/aws/run_task.sh ingest           # once: embed the policies
./scripts/aws/invite_user.sh you@example.com
./scripts/aws/stop.sh  /  ./scripts/aws/start.sh   # stop paying for compute when not in use
./scripts/aws/msk.sh up|down|status       # Amazon MSK by hand (the scheduler creates it 8:00 weekdays, deletes 18:00)
(cd infra && cdk destroy)                  # remove everything
```

## Run tests
```bash
python -m pytest -v
```

## Endpoints
| Method | Path | Description |
|---|---|---|
| GET | `/health` | Health check |
| GET | `/trades` | List trades, filter by `book`, `limit` |
| GET | `/trades/{trade_id}` | Get one trade |
| POST | `/trades` | Add a trade (validated) |
| GET | `/risk/{book}` | DV01 total, largest trade, limit breach for a book |

## Roadmap
- [x] Synthetic risk data, FastAPI, tests
- [x] Claude explanations, streaming, structured output with number checks
- [x] React dashboard, PostgreSQL
- [x] Tool use, Kafka trade stream
- [x] RAG over risk policies (pgvector), agent, MCP server
- [x] Evaluation suite, routing, cost tracking, login
- [ ] AWS deployment (ECS Fargate, RDS, S3 + CloudFront, Bedrock, Cognito) - in progress
- [ ] Week 10-11: Docker, AWS deployment, observability