from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from app.models import CandidateContext


@dataclass
class AgentRuntimeContext:
    session_id: str
    user_message: str
    candidate: CandidateContext | None = None
    memory: dict[str, Any] = field(default_factory=dict)


class BaseTool(ABC):
    name: str
    description: str
    parameters: dict[str, Any]

    def specification(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
        }

    @abstractmethod
    def execute(self, context: AgentRuntimeContext, **arguments: Any) -> dict[str, Any]:
        raise NotImplementedError
