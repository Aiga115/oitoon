"""The AI toxicity check, in plain Python. A ready-made model rates the text; our code does the rest."""
from .chunks import split_text
from .providers import FakeProvider, GroqProvider, ProviderError, make_provider
from .scorer import score

__all__ = ["split_text", "score", "make_provider", "FakeProvider", "GroqProvider", "ProviderError"]
