"""The words a rule may use. To add a fact, an event or an action, add it here."""

NUMBER, TEXT, YES_NO = "number", "text", "yes/no"
TEXT_LIST, NUMBER_LIST = "list of texts", "list of numbers"

EVENTS = {"story.publish"}

FACTS = {
    "story.words": NUMBER,
    "story.genres": TEXT_LIST,
    "author.story_count": NUMBER,  # earlier public stories
    "author.account_age_days": NUMBER,
    "author.average_rating": NUMBER,  # missing while the author has no ratings
}

# A bigger number is stricter. It settles a tie between rules with the same priority.
ACTIONS = {"HOLD_FOR_REVIEW": 1, "HIDE": 2}
