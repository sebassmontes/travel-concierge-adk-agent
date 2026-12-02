"""Strict Pydantic v2 JSON schemas for validating tool inputs and outputs."""

from __future__ import annotations

import re
from typing import List, Literal, Optional
from pydantic import BaseModel, Field, field_validator


IATA_REGEX = re.compile(r"^[A-Z]{3}$")
ISO_DATE_REGEX = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class FlightSearchRequest(BaseModel):
    """Input schema for searching available synthetic flights."""

    origin_airport: str = Field(
        ...,
        description="3-letter uppercase IATA departure airport code (e.g., 'JFK').",
        examples=["JFK", "SFO"],
    )
    destination_airport: str = Field(
        ...,
        description="3-letter uppercase IATA arrival airport code (e.g., 'NRT').",
        examples=["NRT", "LHR"],
    )
    departure_date: str = Field(
        ...,
        description="Departure date in ISO-8601 format YYYY-MM-DD.",
        examples=["2027-04-15"],
    )
    cabin_class: Literal["economy", "premium_economy", "business"] = Field(
        default="economy",
        description="Preferred flight cabin class.",
    )
    max_price_usd: Optional[float] = Field(
        default=None,
        gt=0,
        description="Optional maximum fare ceiling in USD.",
    )

    @field_validator("origin_airport", "destination_airport")
    @classmethod
    def validate_iata(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if not IATA_REGEX.match(cleaned):
            raise ValueError(
                f"Invalid IATA airport code '{value}'. Must be 3 uppercase letters (e.g., JFK, NRT)."
            )
        return cleaned

    @field_validator("departure_date")
    @classmethod
    def validate_iso_date(cls, value: str) -> str:
        if not ISO_DATE_REGEX.match(value.strip()):
            raise ValueError(
                f"Invalid date '{value}'. Expected ISO-8601 format YYYY-MM-DD."
            )
        return value.strip()


class FlightOption(BaseModel):
    """Single flight itinerary returned by flight search."""

    flight_id: str = Field(..., description="Unique synthetic flight identifier.")
    airline: str = Field(..., description="Operating carrier name.")
    origin_airport: str = Field(..., description="3-letter IATA origin code.")
    destination_airport: str = Field(..., description="3-letter IATA destination code.")
    departure_date: str = Field(..., description="ISO-8601 departure date.")
    cabin_class: str = Field(..., description="Cabin class.")
    price_usd: float = Field(..., ge=0, description="Total fare in USD.")
    nonstop: bool = Field(..., description="Whether the flight is nonstop.")


class FlightSearchResponse(BaseModel):
    """Structured output schema for flight search."""

    status: Literal["ok", "error"]
    flights: List[FlightOption] = Field(default_factory=list)
    error_message: Optional[str] = None
    recovery_hint: Optional[str] = None


class HotelSearchRequest(BaseModel):
    """Input schema for searching boutique hotels in a destination city."""

    city: str = Field(..., min_length=2, description="Target city name (e.g., 'Tokyo').")
    nights: int = Field(..., ge=1, le=30, description="Number of nights (1 to 30).")
    max_nightly_rate_usd: Optional[float] = Field(
        default=None,
        gt=0,
        description="Optional maximum nightly hotel rate in USD.",
    )
    require_refundable: bool = Field(
        default=True,
        description="Whether to restrict results to free-cancellation properties.",
    )


class HotelOption(BaseModel):
    """Single hotel option returned by hotel search."""

    hotel_id: str = Field(..., description="Unique synthetic hotel identifier.")
    name: str = Field(..., description="Hotel property name.")
    city: str = Field(..., description="City name.")
    nightly_rate_usd: float = Field(..., ge=0, description="Nightly rate in USD.")
    total_cost_usd: float = Field(..., ge=0, description="Total stay cost in USD.")
    refundable: bool = Field(..., description="Whether booking is refundable.")
    rating: float = Field(..., ge=0, le=5, description="Guest rating out of 5.0.")


class HotelSearchResponse(BaseModel):
    """Structured output schema for hotel search."""

    status: Literal["ok", "error"]
    hotels: List[HotelOption] = Field(default_factory=list)
    error_message: Optional[str] = None
    recovery_hint: Optional[str] = None


class BudgetCalculationRequest(BaseModel):
    """Input schema for calculating a complete trip budget breakdown."""

    flight_cost_usd: float = Field(..., ge=0, description="Total flight cost in USD.")
    hotel_total_usd: float = Field(..., ge=0, description="Total lodging cost in USD.")
    daily_stipend_usd: float = Field(
        default=120.0,
        ge=0,
        description="Estimated daily meals & local transit budget in USD.",
    )
    days: int = Field(..., ge=1, le=30, description="Trip duration in days.")
    contingency_pct: float = Field(
        default=10.0,
        ge=0,
        le=50,
        description="Contingency buffer percentage (0-50).",
    )


class BudgetCalculationResponse(BaseModel):
    """Structured output schema for trip budget estimation."""

    status: Literal["ok", "error"]
    subtotal_usd: float = 0.0
    contingency_usd: float = 0.0
    grand_total_usd: float = 0.0
    within_policy_cap: bool = True
    error_message: Optional[str] = None
    recovery_hint: Optional[str] = None


class FlightBookingRequest(BaseModel):
    """Input schema for high-stakes flight booking (requires HITL confirmation)."""

    flight_id: str = Field(..., min_length=3, description="Flight ID from search results.")
    traveler_name: str = Field(..., min_length=2, description="Synthetic traveler name.")
    price_usd: float = Field(..., gt=0, description="Quoted flight price in USD.")
    human_confirmed: bool = Field(
        default=False,
        description="Must be explicitly set to True after human approval.",
    )
    confirmation_token: Optional[str] = Field(
        default=None,
        description="Explicit approval token issued by the user (e.g., 'APPROVED-<id>').",
    )


class FlightBookingResponse(BaseModel):
    """Structured output schema for flight reservation execution."""

    status: Literal["booked", "confirmation_required", "error"]
    confirmation_code: Optional[str] = None
    message: str
    recovery_hint: Optional[str] = None
