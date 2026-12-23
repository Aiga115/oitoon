# AI checks

The model is a third-party service (Groq). The workflow around it is ours: `backend/ai/` and
`backend/stories/jobs.py`.

## What the AI says, and the facts for the rules

| Fact | Meaning | How pieces of a long text are joined |
|---|---|---|
| `ai.toxicity` | insults, hate, threats, 0 to 1 | the highest |
| `ai.spam` | adverts, scams, repetition, 0 to 1 | the highest |
| `ai.genres` | genres that fit (stories only) | average, longer pieces count more |
| `ai.status` | `ok`, `partial` or `unavailable` | |

## Background jobs

Publishing does not wait for the AI. A job (`AiJob`: pending, running, done, failed) is saved, and
one thread of the web server does the jobs in order.

- If an active rule reads an `ai.` fact, the story or comment is hidden from others ("being
  checked") until the job is done. Then the rules run.
- Otherwise it is public at once, and the job only suggests genres.
- If the text changes during a check, it is checked again.
- A job that crashes is tried 3 times. Then the rules run with `ai.status` = `unavailable`.
- A job left over after a restart is done when the next one starts, when its author opens the
  story, or with `python manage.py run_jobs`.

## Genre suggestions

Only the author sees them, and nothing is added until they accept. Accepting runs the rules again.
Switch them off or change how sure the AI must be on the admin **Settings** page. While they are on,
published stories are sent to the AI service even if no rule needs it. Drafts are never sent.

## Reports

A report on a comment still asks the AI at once, and normally finds the saved score.
