"""Synthetic Travel Concierge tools with strict schemas, docstrings, and guided errors."""

from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional
from pydantic import ValidationError

from .config import CONFIG
from .guardrails import GUARDRAILS
from .observability import log_agent_outcome, traced_agent_action
from .schemas import (
    BudgetCalculationRequest,
    BudgetCalculationResponse,
    FlightBookingRequest,
    FlightBookingResponse,
    FlightOption,
    FlightSearchRequest,
    FlightSearchResponse,
    HotelOption,
    HotelSearchRequest,
    HotelSearchResponse,
)

# Strictly synthetic catalog for reproducible demos and automated evaluation.
_SYNTHETIC_FLIGHTS: List[Dict[str, Any]] = [
    {
        "flight_id": "FL-JFK-NRT-101",
        "airline": "Pacific Skyways",
        "origin_airport": "JFK",
        "destination_airport": "NRT",
        "cabin_class": "economy",
        "price_usd": 980.0,
        "nonstop": True,
    },
    {
        "flight_id": "FL-JFK-NRT-202",
        "airline": "Horizon Air",
        "origin_airport": "JFK",
        "destination_airport": "NRT",
        "cabin_class": "business",
        "price_usd": 3450.0,
        "nonstop": True,
    },
    {
        "flight_id": "FL-SFO-LHR-303",
        "airline": "Atlantic Wings",
        "origin_airport": "SFO",
        "destination_airport": "LHR",
        "cabin_class": "economy",
        "price_usd": 760.0,
        "nonstop": True,
    },
    {
        "flight_id": "FL-JFK-CDG-404",
        "airline": "Lumiere Air",
        "origin_airport": "JFK",
        "destination_airport": "CDG",
        "cabin_class": "premium_economy",
        "price_usd": 1290.0,
        "nonstop": True,
    },
]

_SYNTHETIC_HOTELS: List[Dict[str, Any]] = [
    {
        "hotel_id": "HTL-TYO-01",
        "name": "Shibuya Cedar Boutique Hotel",
        "city": "Tokyo",
        "nightly_rate_usd": 240.0,
        "refundable": True,
        "rating": 4.7,
    },
    {
        "hotel_id": "HTL-TYO-02",
        "name": "Ginza Skyline Suites",
        "city": "Tokyo",
        "nightly_rate_usd": 380.0,
        "refundable": True,
        "rating": 4.9,
    },
    {
        "hotel_id": "HTL-LON-01",
        "name": "Soho Courtyard Inn",
        "city": "London",
        "nightly_rate_usd": 265.0,
        "refundable": True,
        "rating": 4.6,
    },
    {
        "hotel_id": "HTL-PAR-01",
        "name": "Marais Atelier Hotel",
        "city": "Paris",
        "nightly_rate_usd": 290.0,
        "refundable": False,
        "rating": 4.8,
    },
]


def search_available_flights(
    origin_airport: str,
    destination_airport: str,
    departure_date: str,
    cabin_class: str = "economy",
    max_price_usd: Optional[float] = None,
) -> Dict[str, Any]:
    """Search synthetic available flights between two IATA airports on a given date.

    Validates all parameters against FlightSearchRequest. Returns structured
    recovery instructions instead of raising unhandled exceptions if inputs are
    invalid or no flights match.

    Args:
        origin_airport: 3-letter uppercase IATA departure code (e.g., "JFK").
        destination_airport: 3-letter uppercase IATA arrival code (e.g., "NRT").
        departure_date: Departure date in ISO-8601 format YYYY-MM-DD.
        cabin_class: Cabin preference ("economy", "premium_economy", or "business").
        max_price_usd: Optional maximum fare ceiling in USD.

    Returns:
        A JSON-serializable FlightSearchResponse dictionary with status,
        matching flight options, and optional error/recovery guidance.
    """
    raw_inputs = {
        "origin_airport": origin_airport,
        "destination_airport": destination_airport,
        "departure_date": departure_date,
        "cabin_class": cabin_class,
        "max_price_usd": max_price_usd,
    }
    with traced_agent_action("search_available_flights", "flight_research_agent", raw_inputs):
        try:
            req = FlightSearchRequest(**raw_inputs)
        except ValidationError as exc:
            response = FlightSearchResponse(
                status="error",
                error_message=f"Invalid flight search parameters: {exc.errors()[0]['msg']}",
                recovery_hint=(
                    "Ask the user to confirm 3-letter IATA airport codes (e.g., JFK, NRT, "
                    "SFO, LHR) and a departure date in YYYY-MM-DD format, then retry."
                ),
            ).model_dump()
            log_agent_outcome("search_available_flights", "flight_research_agent", "error", response)
            return response

        matches = [
            FlightOption(**{**f, "departure_date": req.departure_date})
            for f in _SYNTHETIC_FLIGHTS
            if f["origin_airport"] == req.origin_airport
            and f["destination_airport"] == req.destination_airport
            and f["cabin_class"] == req.cabin_class
            and (req.max_price_usd is None or f["price_usd"] <= req.max_price_usd)
        ]

        if not matches:
            response = FlightSearchResponse(
                status="error",
                error_message=(
                    f"No {req.cabin_class} flights found from {req.origin_airport} "
                    f"to {req.destination_airport} within budget."
                ),
                recovery_hint=(
                    "Retry search_available_flights with a different cabin_class "
                    "('economy', 'premium_economy', 'business'), remove max_price_usd, "
                    "or suggest supported synthetic hubs (JFK->NRT, SFO->LHR, JFK->CDG)."
                ),
            ).model_dump()
            log_agent_outcome("search_available_flights", "flight_research_agent", "no_results", response)
            return response

        response = FlightSearchResponse(status="ok", flights=matches).model_dump()
        log_agent_outcome("search_available_flights", "flight_research_agent", "ok", {"count": len(matches)})
        return response


def search_boutique_hotels(
    city: str,
    nights: int,
    max_nightly_rate_usd: Optional[float] = None,
    require_refundable: bool = True,
) -> Dict[str, Any]:
    """Search synthetic boutique hotels in a destination city for a multi-night stay.

    Args:
        city: Destination city name (e.g., "Tokyo", "London", "Paris").
        nights: Number of nights to stay (1 to 30).
        max_nightly_rate_usd: Optional maximum nightly rate in USD.
        require_refundable: If True, returns only free-cancellation hotels.

    Returns:
        A JSON-serializable HotelSearchResponse dictionary containing matched
        properties with computed total stay costs or actionable recovery hints.
    """
    raw_inputs = {
        "city": city,
        "nights": nights,
        "max_nightly_rate_usd": max_nightly_rate_usd,
        "require_refundable": require_refundable,
    }
    with traced_agent_action("search_boutique_hotels", "hotel_research_agent", raw_inputs):
        try:
            req = HotelSearchRequest(**raw_inputs)
        except ValidationError as exc:
            response = HotelSearchResponse(
                status="error",
                error_message=f"Invalid hotel search parameters: {exc.errors()[0]['msg']}",
                recovery_hint=(
                    "Ensure city is a valid city name and nights is an integer between "
                    "1 and 30, then retry search_boutique_hotels."
                ),
            ).model_dump()
            log_agent_outcome("search_boutique_hotels", "hotel_research_agent", "error", response)
            return response

        matches = [
            HotelOption(
                hotel_id=h["hotel_id"],
                name=h["name"],
                city=h["city"],
                nightly_rate_usd=h["nightly_rate_usd"],
                total_cost_usd=round(h["nightly_rate_usd"] * req.nights, 2),
                refundable=h["refundable"],
                rating=h["rating"],
            )
            for h in _SYNTHETIC_HOTELS
            if h["city"].lower() == req.city.strip().lower()
            and (not req.require_refundable or h["refundable"])
            and (
                req.max_nightly_rate_usd is None
                or h["nightly_rate_usd"] <= req.max_nightly_rate_usd
            )
        ]

        if not matches:
            response = HotelSearchResponse(
                status="error",
                error_message=f"No matching hotels found in '{req.city}'.",
                recovery_hint=(
                    "Try setting require_refundable=False, raising max_nightly_rate_usd, "
                    "or searching supported synthetic cities (Tokyo, London, Paris)."
                ),
            ).model_dump()
            log_agent_outcome("search_boutique_hotels", "hotel_research_agent", "no_results", response)
            return response

        response = HotelSearchResponse(status="ok", hotels=matches).model_dump()
        log_agent_outcome("search_boutique_hotels", "hotel_research_agent", "ok", {"count": len(matches)})
        return response


def calculate_trip_budget(
    flight_cost_usd: float,
    hotel_total_usd: float,
    days: int,
    daily_stipend_usd: float = 120.0,
    contingency_pct: float = 10.0,
) -> Dict[str, Any]:
    """Calculate total trip budget including meals/transit stipend and contingency buffer.

    Args:
        flight_cost_usd: Total round-trip flight fare in USD.
        hotel_total_usd: Total hotel stay cost in USD.
        days: Number of trip days (1 to 30).
        daily_stipend_usd: Daily allowance for meals and local transit in USD.
        contingency_pct: Percentage buffer added to subtotal (0 to 50).

    Returns:
        A JSON-serializable BudgetCalculationResponse dictionary with itemized
        subtotal, contingency, grand total, and policy-cap compliance flag.
    """
    raw_inputs = {
        "flight_cost_usd": flight_cost_usd,
        "hotel_total_usd": hotel_total_usd,
        "days": days,
        "daily_stipend_usd": daily_stipend_usd,
        "contingency_pct": contingency_pct,
    }
    with traced_agent_action("calculate_trip_budget", "itinerary_planner_agent", raw_inputs):
        try:
            req = BudgetCalculationRequest(**raw_inputs)
        except ValidationError as exc:
            response = BudgetCalculationResponse(
                status="error",
                error_message=f"Invalid budget inputs: {exc.errors()[0]['msg']}",
                recovery_hint="Pass non-negative USD amounts and days between 1 and 30.",
            ).model_dump()
            log_agent_outcome("calculate_trip_budget", "itinerary_planner_agent", "error", response)
            return response

        subtotal = round(
            req.flight_cost_usd + req.hotel_total_usd + (req.daily_stipend_usd * req.days),
            2,
        )
        contingency = round(subtotal * (req.contingency_pct / 100.0), 2)
        grand_total = round(subtotal + contingency, 2)
        within_cap = grand_total <= CONFIG.max_booking_usd

        response = BudgetCalculationResponse(
            status="ok",
            subtotal_usd=subtotal,
            contingency_usd=contingency,
            grand_total_usd=grand_total,
            within_policy_cap=within_cap,
        ).model_dump()
        log_agent_outcome("calculate_trip_budget", "itinerary_planner_agent", "ok", response)
        return response


def book_flight_reservation(
    flight_id: str,
    traveler_name: str,
    price_usd: float,
    human_confirmed: bool = False,
    confirmation_token: Optional[str] = None,
) -> Dict[str, Any]:
    """Execute a synthetic flight reservation AFTER explicit Human-in-the-Loop approval.

    This is a high-stakes financial action. It enforces an explicit confirmation
    hook and refuses to execute unless human_confirmed=True and a valid
    'APPROVED-*' confirmation_token are provided.

    Args:
        flight_id: Synthetic flight identifier from search_available_flights.
        traveler_name: Synthetic traveler full name.
        price_usd: Quoted flight price in USD.
        human_confirmed: Must be True only after explicit user confirmation.
        confirmation_token: Approval token beginning with 'APPROVED-'.

    Returns:
        A JSON-serializable FlightBookingResponse dictionary with booking status,
        synthetic confirmation code (when approved), or HITL pause instructions.
    """
    raw_inputs = {
        "flight_id": flight_id,
        "traveler_name": traveler_name,
        "price_usd": price_usd,
        "human_confirmed": human_confirmed,
        "confirmation_token": confirmation_token,
    }
    with traced_agent_action("book_flight_reservation", "booking_coordinator_agent", raw_inputs):
        try:
            req = FlightBookingRequest(**raw_inputs)
        except ValidationError as exc:
            response = FlightBookingResponse(
                status="error",
                message=f"Invalid booking payload: {exc.errors()[0]['msg']}",
                recovery_hint="Verify flight_id, traveler_name, and positive price_usd.",
            ).model_dump()
            log_agent_outcome("book_flight_reservation", "booking_coordinator_agent", "error", response)
            return response

        verdict = GUARDRAILS.check_human_in_the_loop("book_flight_reservation", req.model_dump())
        if not verdict.allowed:
            response = FlightBookingResponse(
                status="confirmation_required",
                message=verdict.reason,
                recovery_hint=(
                    "Do NOT proceed automatically. Summarize the flight_id, traveler_name, "
                    "and price_usd for the user and ask for explicit approval."
                ),
            ).model_dump()
            log_agent_outcome(
                "book_flight_reservation",
                "booking_coordinator_agent",
                "confirmation_required",
                response,
            )
            return response

        digest = hashlib.sha256(
            f"{req.flight_id}:{req.traveler_name}:{req.confirmation_token}".encode("utf-8")
        ).hexdigest()[:8].upper()
        confirmation_code = f"SYN-{digest}"

        response = FlightBookingResponse(
            status="booked",
            confirmation_code=confirmation_code,
            message=(
                f"Synthetic reservation confirmed for {req.flight_id} "
                f"(${req.price_usd:,.2f}). Confirmation code: {confirmation_code}."
            ),
        ).model_dump()
        log_agent_outcome("book_flight_reservation", "booking_coordinator_agent", "booked", response)
        return response
