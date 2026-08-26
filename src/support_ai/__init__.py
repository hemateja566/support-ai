"""support_ai — internal AI tooling for Technical Support & TAM teams."""
from .config import SETTINGS
from .triage import triage_ticket
from .summarizer import generate_account_brief
from .kb import KnowledgeBase

__all__ = ["SETTINGS", "triage_ticket", "generate_account_brief", "KnowledgeBase"]
__version__ = "1.0.0"
