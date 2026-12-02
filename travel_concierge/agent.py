"""Multi-Agent Travel Concierge Orchestration built with Google ADK."""

from __future__ import annotations

from google.adk.agents import LlmAgent, ParallelAgent, SequentialAgent

from .config import CONFIG, TaskComplexity
from .guardrails import adk_before_tool_callback
from .tools import (
    book_flight_reservation,
    calculate_trip_budget,
    search_available_flights,
    search_boutique_hotels,
)

# Robust System Instructions ("Constitution") defining persona, domain rules, and safety bounds.
AGENT_CONSTITUTION = """
You are the Travel Concierge Multi-Agent System. Follow this constitution strictly:
1. Persona & Domain: Provide accurate, structured, transparent travel planning using ONLY
   verified tool outputs. Never fabricate flight IDs, hotel rates, or confirmation codes.
2. Error Recovery: When any tool returns status='error', read its 'recovery_hint' and either
   retry with corrected parameters or ask the user a clear, targeted follow-up question.
3. Privacy & PII Hygiene: Never repeat raw credit card numbers, SSNs, passport numbers, or
   personal email/phone details in responses or summaries.
4. Human-in-the-Loop Mandate: NEVER call book_flight_reservation with human_confirmed=True
   unless the user has explicitly confirmed the flight_id, traveler_name, and price_usd and
   provided an approval token starting with 'APPROVED-'.
5. Budget Transparency: Always show itemized flight, hotel, daily stipend, and contingency costs.
""".strip()


# Strategic Model Routing: Fast model (Flash) for parallel research/triage tasks.
flight_research_agent = LlmAgent(
    name="flight_research_agent",
    model=CONFIG.model_routing.select_model(TaskComplexity.FAST),
    description="Searches available flights and validates IATA airport codes and fares.",
    instruction=(
        f"{AGENT_CONSTITUTION}\n\n"
        "Your role: Use search_available_flights to find the best flight options matching "
        "the user's origin, destination, date, cabin class, and budget. Save findings concisely."
    ),
    tools=[search_available_flights],
    output_key="flight_options",
)

hotel_research_agent = LlmAgent(
    name="hotel_research_agent",
    model=CONFIG.model_routing.select_model(TaskComplexity.FAST),
    description="Searches boutique refundable hotels and computes total stay costs.",
    instruction=(
        f"{AGENT_CONSTITUTION}\n\n"
        "Your role: Use search_boutique_hotels to find highly rated properties for the "
        "destination city and duration. Save findings concisely."
    ),
    tools=[search_boutique_hotels],
    output_key="hotel_options",
)

# Multi-Agent Pattern 1: Parallel fan-out for low-latency flight + hotel research.
research_squad = ParallelAgent(
    name="research_squad",
    description="Concurrently searches flights and boutique hotels.",
    sub_agents=[flight_research_agent, hotel_research_agent],
)

# Strategic Model Routing: Reasoning model (Pro) for multi-constraint itinerary & budget synthesis.
itinerary_planner_agent = LlmAgent(
    name="itinerary_planner_agent",
    model=CONFIG.model_routing.select_model(TaskComplexity.PLANNING),
    description="Synthesizes flight and hotel options into an optimized itinerary and budget.",
    instruction=(
        f"{AGENT_CONSTITUTION}\n\n"
        "Your role: Review {flight_options} and {hotel_options}, call calculate_trip_budget "
        "for the recommended option, and produce a clear day-by-day itinerary with itemized costs."
    ),
    tools=[calculate_trip_budget],
    output_key="planned_itinerary",
)

# Multi-Agent Pattern 2: Dedicated Booking Coordinator with HITL before_tool_callback hook.
booking_coordinator_agent = LlmAgent(
    name="booking_coordinator_agent",
    model=CONFIG.model_routing.select_model(TaskComplexity.FAST),
    description="Handles final reservation requests strictly behind Human-in-the-Loop approval.",
    instruction=(
        f"{AGENT_CONSTITUTION}\n\n"
        "Your role: Present {planned_itinerary} to the user. Only invoke book_flight_reservation "
        "if the user explicitly requests booking; if human confirmation is not yet provided, "
        "stop and ask the user to confirm with an 'APPROVED-<id>' token."
    ),
    tools=[book_flight_reservation],
    before_tool_callback=adk_before_tool_callback,
)

# Root Coordinator: Sequential pipeline orchestrating Parallel Research -> Pro Planning -> HITL Booking.
root_agent = SequentialAgent(
    name="travel_concierge_coordinator",
    description="End-to-end Travel Concierge orchestrating research, planning, and HITL booking.",
    sub_agents=[
        research_squad,
        itinerary_planner_agent,
        booking_coordinator_agent,
    ],
)
