"""Data models for NetBeez API responses and uptime endpoint."""
from typing import List, Optional
from pydantic import BaseModel, Field


class Destination(BaseModel):
    """Destination model for uptime response."""
    name: str
    address: str
    uptime: float = Field(ge=0.0, le=1.0)


class TargetUptime(BaseModel):
    """Target with destinations model for uptime response."""
    target_name: str
    destinations: List[Destination]


class TestTemplate(BaseModel):
    """Test template model from NetBeez API."""
    id: str  # IDs are strings in JSON:API format
    test_type_id: Optional[str] = None  # test_type relationship id ("1" for ping)
    name: Optional[str] = None  # attributes.label
    address: Optional[str] = None  # attributes.target


class Target(BaseModel):
    """Target model from NetBeez API."""
    name: str
    test_templates: List[TestTemplate] = Field(default_factory=list)


class PingResult(BaseModel):
    """Ping result model from NetBeez API."""
    test_template_id: str  # IDs are strings in JSON:API format
    ts: int
    value: Optional[float] = None
    error: Optional[str] = None


class NetBeezTargetsResponse(BaseModel):
    """Response model for NetBeez targets.json endpoint."""
    targets: List[Target] = Field(default_factory=list)


class NetBeezPingResultsResponse(BaseModel):
    """Response model for NetBeez ping results endpoint."""
    results: List[PingResult] = Field(default_factory=list)
    total: Optional[int] = None

