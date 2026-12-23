# The Oitoon rule language (version 1)

An admin writes rules as text. Oitoon checks them when a story is published.
The code is in `backend/policy/`, and `backend/policy/examples.rules` has correct examples.

```
RULE long_first_story PRIORITY 10 ON story.publish
WHEN author.story_count == 0 AND story.words > 5000
THEN HOLD_FOR_REVIEW
```

## In the website

Rules are saved in the database (table `PolicyRule`). `python manage.py load_rules` saves the example rules,
`python manage.py load_rules my.rules` saves your own file, and `python manage.py load_rules --clear` deletes all rules.

The rules run when a story is published, and again when its title, text or genres change. Drafts are not checked.

- `HOLD_FOR_REVIEW`: only the author and admins see the story, until an admin approves or rejects it.
- `HIDE`: the story is hidden.
- A rule never releases a story that is already held or hidden.

Every time a rule is true, the decision and the facts are saved in the log (table `PolicyDecision`).

An admin can also write, check, edit, delete and switch rules on or off on the **Rules** page, and read
why stories were held or hidden on the **Rule log** page (the latest 100 entries).

## Grammar

```
policy     := rule+
rule       := "RULE" NAME "PRIORITY" INTEGER "ON" EVENT "WHEN" either "THEN" action ("," action)*
either     := both ("OR" both)*
both       := negation ("AND" negation)*
negation   := "NOT" negation | comparison
comparison := value (("==" | "!=" | "<" | "<=" | ">" | ">=" | "IN" | "CONTAINS") value)?
value      := NUMBER | STRING | FACT | list | "(" either ")"
list       := "[" (NUMBER | STRING) ("," NUMBER | "," STRING)* "]"
action     := "HOLD_FOR_REVIEW" | "HIDE"
```

`NOT` is done first, then `AND`, then `OR`. A `#` starts a comment.

## Words a rule may use

| Fact | Type |
| --- | --- |
| `story.words` | number |
| `story.genres` | list of texts |
| `author.story_count` | number of earlier public stories |
| `author.account_age_days` | number |
| `author.average_rating` | number, missing while there are no ratings |

The only event is `story.publish`.

## Decisions

1. If no rule is true, the story is published as usual.
2. If several rules are true, the highest priority wins.
3. With equal priority, the stricter action wins (`HIDE` is stricter than `HOLD_FOR_REVIEW`).
4. A comparison with a missing fact is false. So `NOT author.average_rating < 2` is true for an author with no ratings.

## Limits

A rule text has at most 10,000 characters, and at most 20 brackets or `NOT`s inside each other.
The language has no loops and we do not use `eval`, so a rule cannot run code or run forever.

## Not checked yet

A misspelled genre name, such as `"Horor"`, is accepted. It can be checked when rules are connected to the database.

## The review process

The states and the allowed moves are in one place, `backend/policy/workflow.py`.

| From | Move | To | Who |
| --- | --- | --- | --- |
| public | hold | in review | rules |
| public | hide | hidden | rules, admin |
| in review | approve | public | admin |
| in review | reject (needs a reason) | rejected | admin |
| in review | hide | hidden | rules, admin |
| rejected | resubmit | in review | author |
| rejected | restore | public | admin |
| rejected | hide | hidden | rules |
| hidden | restore | public | admin |

Every move is saved with the person, the time and the note (table `ModerationEvent`).
Admins decide on the **Review** page. The author of a rejected story sees the reason on the story page.

## The AI toxicity check

A ready-made model rates a story from 0 (fine) to 1 (very toxic). Rules read two facts:

- `ai.toxicity`: the score of the worst part of the story. It is missing if no part could be rated.
- `ai.status`: `"ok"`, `"partial"` (only some parts rated) or `"unavailable"`.

Our code around the model (`backend/ai/`):

1. Nothing is sent for drafts, or when no active rule reads an `ai.` fact.
2. The title and paragraphs are turned into plain text and cut into pieces of at most 2000 characters.
3. Each score is saved (table `AiScore`), so the same text is never sent twice.
4. A busy or slow service is tried 3 times. The whole check stops after 10 seconds.
5. The highest score wins, so one bad paragraph cannot hide in a long story.
6. If the service is down, publishing still works. A rule can react to it:

```
RULE ai_down PRIORITY 1 ON story.publish
WHEN ai.status == "unavailable" AND author.story_count == 0
THEN HOLD_FOR_REVIEW
```

### Settings (`backend/.env`, or the hosting settings)

| Name | Meaning |
|---|---|
| `GROQ_API_KEY` | Key from https://console.groq.com/keys. With no key the check is off. |
| `AI_PROVIDER` | `fake` tries the website without a key (it only looks for the words idiot, stupid, moron). `off` turns the check off. |
| `AI_MODEL` | Default `openai/gpt-oss-20b`. |

Check a key by hand, from `backend`: `python -m ai "You are an idiot"`.

Limits: published text is sent to an outside company. The model can be wrong, so the example
rule holds a story for a person to review instead of hiding it.

## Comments

Readers comment on public stories (plain text, at most 2000 characters). The same language decides:

| Event | When | Facts besides `author.*` and `ai.*` |
|---|---|---|
| `story.publish` | a story is published or changed | `story.words`, `story.genres` |
| `comment.create` | a comment is written or changed | `comment.words` |
| `report.create` | a reader reports a comment | `comment.words`, `reports.count` |

The checker refuses a fact that the event does not have. A comment moves through the same state
machine as a story, without "send back": a rejected comment can only be deleted. Each reader can
report a comment once. After an admin approves it, only newer reports are counted.

Readers can also give a comment a thumbs up or down (one each, not on their own comment). The counts
are only shown; no rule reads them yet.

## Test run and history

**Test** on the Rules page tries the text in the box on the newest 500 published stories (or public
comments). It shows which would match and whether a stronger rule would decide instead. Nothing is
saved or changed, and nothing is sent to the AI service: only saved scores are used. The account age
and story count are as they were when the text was posted; the average rating is today's.

Every saved change of a rule's text is kept as a version with who and when. To go back, put an old
version in the box and save it. Deleting a rule deletes its history.

The AI also gives `ai.spam` and, for stories, `ai.genres`. See `docs/ai-checks.md`.

## Replies

Readers can reply to a comment. Replies are shown one level deep, under the comment. A reply is a
normal comment: the same rules, reports and review apply. The person answered is notified when the
reply becomes public. Deleting a comment also deletes its replies.
