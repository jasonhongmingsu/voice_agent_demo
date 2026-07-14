from __future__ import annotations

from dataclasses import dataclass

from voice_agent.restaurant_backend import RestaurantMockBackend
from voice_agent.telemetry import EventLog


@dataclass(slots=True)
class AppContext:
    backend: RestaurantMockBackend
    event_log: EventLog
