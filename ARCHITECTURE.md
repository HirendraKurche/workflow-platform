# Architecture Document — Configurable Workflow Decision Platform

## Overview

This platform is a generic, rules-driven workflow engine that processes structured requests, evaluates configurable rules, manages state, and maintains a full audit trail. It is designed to support multiple business use cases (loan approval, employee onboarding, vendor approval) purely through configuration changes — no code rewrites required.

---

## System Components

```
Client / API Consumer
       │
       ▼
┌─────────────────────┐
│   FastAPI REST API  │  ← Input validation (Pydantic), Swagger docs auto-generated
└────────┬────────────┘
         │
         ▼
┌─────────────────────┐
│ Idempotency Service │  ← Checks request_id; returns cached result if duplicate
└────────┬────────────┘
         │ (new request only)
         ▼
┌─────────────────────┐
│ Workflow Executor   │  ← Loads config, orchestrates stages
└────────┬────────────┘
         │
         ├──────────────────────────┐
         ▼                          ▼
┌─────────────────┐     ┌───────────────────────┐
│  Rules Engine   │     │    State Manager       │
│  (evaluates     │     │    (transitions +      │
│   each rule)    │     │     audit logging)     │
└────────┬────────┘     └───────────┬────────────┘
         │                          │
         ▼                          ▼
┌─────────────────────────────────────────────────┐
│               PostgreSQL / SQLite               │
│  WorkflowConfig | WorkflowInstance | AuditLog  │
└─────────────────────────────────────────────────┘
         │
         ▼
┌─────────────────────┐
│   Mock External     │  ← Simulates KYC / credit bureau APIs
│   Dependency        │    with tenacity retry (3 attempts, exp backoff)
└─────────────────────┘
         │
         ▼
┌─────────────────────┐
│   LLM Service       │  ← Gemini API: converts audit trail → plain-English explanation
│   (Explainability)  │
└─────────────────────┘
```

---

## Data Flow

1. **Request arrives** at `POST /api/v1/workflows/execute` with a `request_id`, `workflow_id`, and `payload`.
2. **Idempotency check**: if `request_id` already exists with a terminal status, return the cached result immediately.
3. **Config load**: the `WorkflowConfig` record for the given `workflow_id` is fetched from the DB. Its `config` JSON field contains all rules for this workflow.
4. **Instance created**: a `WorkflowInstance` row is inserted with `status = SUBMITTED`.
5. **Rules evaluation**: the `RulesEngine` iterates through each rule in the config, evaluating `threshold_check`, `mandatory_field`, `enum_check`, `conditional_branch`, or `external_api_check` rules against the payload.
6. **Each rule result is logged** to `AuditLog` with `event_type = RULE_EVALUATED`.
7. **Decision made**: if any rule with `on_fail: reject` fails, the decision is `REJECTED`. If a rule with `on_fail: manual_review` fails, the decision is `MANUAL_REVIEW`. Otherwise, `APPROVED`.
8. **State transitioned**: `WorkflowInstance.status` is updated to the final state. The transition is logged to `AuditLog`.
9. **Response returned** with full rule trace.

---

## Database Schema

### `workflow_configs`
| Column | Type | Notes |
|---|---|---|
| id | String PK | e.g. `loan_approval` |
| name | String | Human-readable name |
| version | String | Config version for traceability |
| config | JSON/JSONB | Full workflow definition including rules |
| created_at | DateTime | |
| updated_at | DateTime | |

### `workflow_instances`
| Column | Type | Notes |
|---|---|---|
| id | String PK | The `request_id` from the client — ensures idempotency |
| workflow_config_id | String FK | Which workflow was run |
| status | String | `SUBMITTED` → `PROCESSING` → `APPROVED`/`REJECTED`/`MANUAL_REVIEW`/`FAILED` |
| payload | JSON | Original input data |
| result | JSON | Final decision + rule trace |
| created_at | DateTime | |
| updated_at | DateTime | |

### `audit_logs`
| Column | Type | Notes |
|---|---|---|
| id | UUID PK | |
| request_id | String (indexed) | Links to `workflow_instances.id` |
| event_type | String | `STATE_CHANGED`, `RULE_EVALUATED`, `RETRY`, `ERROR` |
| old_status | String | Previous status (nullable) |
| new_status | String | New status (nullable) |
| rule_name | String | Which rule was evaluated (nullable) |
| rule_result | String | `PASS`, `FAIL`, `SKIP` |
| details | JSON | Any extra context |
| timestamp | DateTime | Append-only — never updated |

---

## Configuration Model

A workflow is defined as a JSON document with a list of rules. Each rule has a `type`, field references, and an `on_fail` action. **Changing the JSON changes the workflow — no code change needed.**

### Supported rule types

| Type | What it does |
|---|---|
| `mandatory_field` | Fails if a field is missing or empty |
| `threshold_check` | Fails if a numeric value is outside `min`/`max` bounds |
| `enum_check` | Fails if a value is not in `allowed_values` |
| `conditional_branch` | Evaluates a sub-rule only if a condition is met |
| `external_api_check` | Calls a (mock) external API with retry |

### Adding a new rule type
Add one method to `RulesEngine._evaluate_single()` dispatcher. No other file changes.

---

## Failure Handling

| Scenario | Handling |
|---|---|
| Duplicate request | Idempotency check on `request_id` — returns cached result |
| External dependency down | `tenacity` retries 3× with exponential backoff (0.5s, 1s, 2s) |
| Partial DB failure | SQLAlchemy session rollback on exception |
| Unknown workflow_id | 400 Bad Request with clear error message |
| Unknown rule type | Rule is `SKIP`ped and logged — workflow continues |

---

## Trade-off Decisions

### PostgreSQL over SQLite (production)
- **Why**: JSONB column enables indexed queries on config fields. ACID compliance ensures no partial writes to audit trail. Connection pooling supports concurrent requests.
- **Trade-off**: Heavier setup. SQLite used for local dev and tests for zero-infrastructure simplicity.

### JSON/JSONB config over hardcoded Python rules
- **Why**: Rules can be changed via API or database update with zero downtime. Non-technical users can modify thresholds. Version-controlled via the `version` field.
- **Trade-off**: Less compile-time safety than typed Python. Mitigated by Pydantic validation at execution time.

### `tenacity` over Celery for retries
- **Why**: Celery requires Redis/RabbitMQ infrastructure. `tenacity` provides equivalent retry behaviour (exponential backoff, max attempts) with zero extra dependencies. Correct choice for a hackathon prototype.
- **Trade-off**: Retries are synchronous (block the HTTP thread). Production would use Celery for async background retries.

### Gemini API for explainability
- **Why**: Raw JSON audit trails are not human-readable. LLM translation into plain English makes the system useful for non-technical compliance officers. Falls back to a rule-based summary if API key is absent.
- **Trade-off**: Adds external API dependency. Fallback ensures system works without it.

---

## Scaling Considerations

### Current Architecture (Hackathon / Demo)

The current setup uses **SQLite** + single-process **uvicorn** — perfect for development and demo purposes. Below is how this system would scale to handle **thousands of requests per second** in a production ScoreMe environment.

### Production Deployment Architecture

```
                        ┌─────────────────┐
                        │   AWS ALB /      │
       Clients ────────▶│   Nginx LB       │
                        └────────┬─────────┘
                                 │
              ┌──────────────────┼──────────────────┐
              ▼                  ▼                  ▼
     ┌────────────────┐ ┌────────────────┐ ┌────────────────┐
     │ FastAPI Pod 1  │ │ FastAPI Pod 2  │ │ FastAPI Pod N  │
     │ (gunicorn +    │ │ (gunicorn +    │ │ (gunicorn +    │
     │  uvicorn       │ │  uvicorn       │ │  uvicorn       │
     │  workers)      │ │  workers)      │ │  workers)      │
     └───────┬────────┘ └───────┬────────┘ └───────┬────────┘
             │                  │                  │
             └──────────────────┼──────────────────┘
                                │
                    ┌───────────┴───────────┐
                    ▼                       ▼
          ┌──────────────────┐    ┌──────────────────┐
          │   PgBouncer      │    │   Redis Cluster   │
          │   (Connection    │    │   (Config cache + │
          │    Pooling)      │    │    Celery broker) │
          └────────┬─────────┘    └──────────────────┘
                   ▼
          ┌──────────────────┐
          │  AWS RDS for     │
          │  PostgreSQL      │
          │  (Multi-AZ,      │
          │   Read Replicas) │
          └──────────────────┘
```

### 1. Horizontal Scaling — Stateless API Layer

The FastAPI application is **fully stateless** — all state lives in the database. This means:

- Deploy **N container replicas** behind an **AWS Application Load Balancer** (ALB) or Nginx reverse proxy.
- Use **Kubernetes (EKS)** or **AWS ECS** with auto-scaling policies based on CPU/request count.
- Each container runs **gunicorn** with multiple **uvicorn workers** (e.g., `gunicorn -w 4 -k uvicorn.workers.UvicornWorker`) for multi-core utilisation.
- **Target**: 4 pods × 4 workers = 16 concurrent request handlers → ~1,000+ req/sec for rule evaluation workloads.

### 2. Database — Managed PostgreSQL (AWS RDS)

| Concern | Solution |
|---|---|
| **High availability** | AWS RDS Multi-AZ deployment with automatic failover |
| **Read scaling** | Read replicas for `GET /workflows/{id}`, `GET /audit`, `GET /configs` endpoints |
| **JSONB indexing** | GIN indexes on `config` and `result` JSONB columns for fast query filtering |
| **Backup & recovery** | Automated daily snapshots with point-in-time recovery |

### 3. Connection Pooling — PgBouncer

Direct connections from multiple FastAPI workers would exhaust PostgreSQL's connection limit. **PgBouncer** sits between the app and the database:

- **Transaction-mode pooling**: each query borrows a connection only for the duration of the transaction.
- Supports **hundreds of application connections** mapped to a small pool of ~20-50 actual PostgreSQL connections.
- Eliminates connection storm issues during auto-scaling events.

### 4. Async Task Queue — Celery + Redis

Currently, rule evaluation and external API checks are **synchronous** (blocking the HTTP thread). At scale:

- Move `WorkflowExecutor.execute()` into a **Celery task** with Redis as the message broker.
- The `POST /execute` endpoint returns immediately with `status: SUBMITTED` and a `request_id`.
- Clients poll `GET /workflows/{request_id}` or receive a **webhook callback** when processing completes.
- Celery workers can be scaled independently from the API pods.
- **External API retries** (tenacity) happen in the background without holding HTTP connections open.

### 5. Caching — Redis

| What to Cache | Strategy | TTL |
|---|---|---|
| `WorkflowConfig` records | Cache on first read, invalidate on `POST /configs` | 5 minutes |
| Idempotency results | Cache completed `request_id` → `result` | 24 hours |
| LLM explanations | Cache Gemini responses per `request_id` | 1 hour |

This eliminates repeated database reads for config lookups (which happen on every single `execute` call) and avoids redundant LLM API costs.

### 6. Audit Log Partitioning

The `audit_logs` table is **append-only** and grows rapidly at scale. PostgreSQL table partitioning by `timestamp` ensures:

- Queries for recent audit data remain fast (only scan the current partition).
- Old partitions can be archived to cold storage (S3) or dropped after retention period.
- Example: monthly partitions — `audit_logs_2026_03`, `audit_logs_2026_04`, etc.

### 7. Observability (Production Monitoring)

- **Structured logging**: JSON logs with `request_id` correlation for distributed tracing.
- **Metrics**: Prometheus + Grafana dashboards for request latency, error rates, rule evaluation times.
- **Alerting**: PagerDuty/Slack alerts on external dependency failures, high error rates, or DB connection saturation.

### Summary — Scaling Path

| Load Level | Architecture | Expected Throughput |
|---|---|---|
| Demo / Hackathon | SQLite + single uvicorn | ~50 req/sec |
| Small production | PostgreSQL + 2 pods + PgBouncer | ~500 req/sec |
| Medium production | RDS Multi-AZ + 4 pods + Redis cache + Celery | ~2,000 req/sec |
| Large production | RDS + Read Replicas + 10+ pods + partitioned audit logs | ~10,000+ req/sec |
