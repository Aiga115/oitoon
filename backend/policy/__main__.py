"""Try the rules by hand, without the website.

Run from the backend folder:  python -m policy --words 6000 --old-stories 0
"""
import argparse
import sys
from pathlib import Path

from . import RuleError, evaluate, load

parser = argparse.ArgumentParser(prog="python -m policy", description="Test rules on an imaginary story.")
parser.add_argument("file", nargs="?", default=Path(__file__).parent / "examples.rules", help="rule file")
parser.add_argument("--words", type=int, default=800, help="words in the story")
parser.add_argument("--genre", action="append", help="genre of the story (can be repeated)")
parser.add_argument("--old-stories", type=int, default=4, help="earlier public stories of the author")
parser.add_argument("--account-days", type=int, default=100, help="age of the account in days")
parser.add_argument("--rating", type=float, help="average rating of the author (leave out if none)")
parser.add_argument("--toxicity", type=float, help="AI score from 0 to 1 (leave out if not checked)")
args = parser.parse_args()

try:
    rules = load(Path(args.file).read_text(encoding="utf-8"))
except RuleError as error:
    sys.exit(f"Mistake in the rules: {error}")

facts = {
    "story.words": args.words,
    "story.genres": args.genre or ["Fantasy"],
    "author.story_count": args.old_stories,
    "author.account_age_days": args.account_days,
    "author.average_rating": args.rating,
    "ai.toxicity": args.toxicity,
}
decision = evaluate(rules, "story.publish", facts)

if decision.winner:
    print("Decision:", ", ".join(decision.actions))
    print("Decided by rule:", decision.winner)
    print("All true rules:", ", ".join(decision.matched))
else:
    print("Decision: publish as usual (no rule is true)")
