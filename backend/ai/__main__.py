"""Rate one text by hand, to check that your key works.

Run from the backend folder:  python -m ai "You are an idiot"
"""
import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from . import make_provider, score, split_text

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
logging.basicConfig(format="%(message)s")  # shows why a check failed
provider = make_provider(os.getenv("AI_PROVIDER", ""), os.getenv("GROQ_API_KEY", ""),
                         os.getenv("AI_MODEL", "openai/gpt-oss-20b"))
if provider is None:
    sys.exit("The AI check is off. Put GROQ_API_KEY in backend/.env, or set AI_PROVIDER=fake.")
text = " ".join(sys.argv[1:]) or "You are an idiot"
scores, status = score(split_text(text), provider, {}, genres=["Fantasy", "Horror", "Drama"])
print(f"service: {provider.name}\nstatus: {status}")
for name, value in (scores or {}).items():
    print(f"{name}: {value}")
