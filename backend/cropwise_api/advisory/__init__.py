"""Decision engine for the results page: knowledge base + rules + optional guarded translation."""
from .engine import build_advisory
from .kb import KnowledgeError, load as load_knowledge
from .reliability import Reliability, load as load_reliability

__all__ = ["build_advisory", "load_knowledge", "KnowledgeError", "Reliability", "load_reliability"]
