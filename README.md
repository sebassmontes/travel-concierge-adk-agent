# Travel Concierge Multi-Agent System (Google ADK)

## Problem & Solution
Planning multi-leg trips requires coordinating flights, refundable lodging, daily stipends, and policy/budget constraints while avoiding accidental bookings or leaking sensitive traveler PII.

This **synthetic Concierge Agent** built with the **Google Agent Development Kit (ADK)** orchestrates specialized agents in parallel and sequence to research options, synthesize budgets, enforce Human-in-the-Loop (HITL) booking confirmation, and maintain full observability and automated regression testing.

> **Synthetic Demo Notice:** All flight catalogs, hotel inventories, and booking confirmation codes are 100% synthetic. No production credentials or real user data are included.

---

## Architecture

```text
User Request
   │
   ▼
[PolicyGuardrailPlugin: Prompt-Injection Filter & PII Redaction]
   │
   ▼
travel_concierge_coordinator (ADK SequentialAgent)
   ├── 1. research_squad (ADK ParallelAgent)
   │      ├── flight_research_agent  (gemini-2.5-flash) -> search_available_flights
   │      └── hotel_research_agent   (gemini-2.5-flash) -> search_boutique_hotels
   ├── 2. itinerary_planner_agent    (gemini-2.5-pro)   -> calculate_trip_budget
   └── 3. booking_coordinator_agent  (gemini-2.5-flash) -> book_flight_reservation
          └── [ADK before_tool_callback: Human-in-the-Loop Confirmation Gate]
   │
   ▼
[AsyncMemoryManager: Sliding-Window History Compaction -> Firestore / SQLite]
[Observability: Structured JSON Logs + Intent/Outcome + OpenTelemetry + Cloud DLP]
```

---

## Quick Start (ADK CLI)

```bash
# 1. Create virtual environment and install dependencies
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 2. Configure environment (never commit .env)
cp .env.example .env

# 3. Run interactively via ADK CLI
adk web
# or
adk run travel_concierge

# 4. Run the automated golden-dataset evaluation suite
pytest -v eval/test_agent_eval.py
```

---

## Infrastructure as Code (Terraform)

Provision required GCP APIs, least-privilege IAM, Secret Manager, Firestore, and Cloud Run:

```bash
cd infra
terraform init
terraform plan -var="project_id=YOUR_GCP_PROJECT_ID"
terraform apply -var="project_id=YOUR_GCP_PROJECT_ID"
```

---

## AgentOps Rubric Coverage

| Category | Capability | Implementation |
| --- | --- | --- |
| **1. Tool & Interface Design** | Docstrings, Descriptive Naming, Explicit JSON Schemas, Guided Error Handling | `travel_concierge/tools.py`, `travel_concierge/schemas.py` |
| **2. Context & Memory** | System Constitution, History Compaction, Persistent Session State (Firestore/SQLite), Async Memory Consolidation | `travel_concierge/agent.py`, `travel_concierge/memory.py` |
| **3. Orchestration & Logic** | ADK Parallel + Sequential Multi-Agent, Flash/Pro Model Routing, Policy/Self-Eval Guardrails, HITL Confirmation Hooks | `travel_concierge/agent.py`, `travel_concierge/config.py`, `travel_concierge/guardrails.py` |
| **4. Observability & Tracing** | Structured JSON Logs, Intent vs. Outcome Capture, OpenTelemetry Tracing, Cloud DLP + Regex PII Redaction | `travel_concierge/observability.py` |
| **5. Infrastructure & CI/CD** | Golden Dataset `pytest` Eval Suite, Terraform IaC, Secret Manager Integration, GitHub Actions CI | `eval/`, `infra/`, `travel_concierge/config.py`, `.github/workflows/ci.yml` |
