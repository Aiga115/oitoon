// Turns what the rules saved (rule names, facts, actions) into plain words for admins.

export const ruleName = (name) => name.replaceAll("_", " ");

const FACTS = {
  "ai.toxicity": ["AI toxicity", (v) => (v === null ? "no score" : `${v} (0 is fine, 1 is very toxic)`)],
  "ai.spam": ["AI spam score", (v) => (v === null ? "no score" : `${v} (0 is fine, 1 is surely spam)`)],
  "ai.genres": ["Genres the AI sees", (v) => v.join(", ") || "none"],
  "ai.status": ["AI check", (v) => ({
    ok: "checked the whole text",
    partial: "checked only part of the text",
    unavailable: "could not run",
  }[v] ?? v)],
  "story.words": ["Words in the story", String],
  "comment.words": ["Words in the comment", String],
  "reports.count": ["Reports from readers", String],
  "story.copy_percent": ["Likeness to another author's story", (v) => `${v}%`],
  "story.genres": ["Genres", (v) => v.join(", ") || "none"],
  "author.story_count": ["Author's earlier stories", String],
  "author.account_age_days": ["Account age", (v) => (v === 0 ? "less than a day" : v === 1 ? "1 day" : `${v} days`)],
  "author.average_rating": ["Author's rating", (v) => (v === null ? "no ratings yet" : Number(v).toFixed(1))],
};

// [label, value] pairs, in the order above (the AI facts first).
export function factRows(facts) {
  const order = Object.keys(FACTS);
  return Object.keys(facts)
    .sort((a, b) => order.indexOf(a) - order.indexOf(b))
    .map((key) => {
      const [label, show] = FACTS[key] ?? [key, String];
      return [label, show(facts[key])];
    });
}

export const ACTIONS = { HOLD_FOR_REVIEW: "Held for review", HIDE: "Hidden" };

// The kinds of item a moderator sees: the label and what to do about it.
export const REASONS = {
  copy: { label: "Possible copy", check: "compare the two stories. Did this author copy the text of the other one?" },
  toxic: { label: "Toxic language", check: "is the text insulting, hateful or threatening?" },
  spam: { label: "Spam", check: "is it advertising, a scam or meaningless repetition?" },
  reported: { label: "Reported by readers", check: "why could readers have reported it? Does it break the rules of the site?" },
  no_ai: { label: "AI could not check", check: "the automatic check did not run, so read the text yourself." },
  rule: { label: "Caught by a site rule", check: "open the details to see which rule, then read the text." },
};

export const reasonsOf = (held) => (held?.reasons?.length ? held.reasons : ["rule"]);

// One line that says why. decision = { rule, facts, actions, byAi, reasons, source }
export function headline({ rule, facts, actions, byAi, reasons, source }) {
  const did = actions.includes("HIDE") ? "Hidden" : "Held";
  if (reasons?.[0] === "copy")
    return `${did} as a possible copy: ${facts["story.copy_percent"]}% like ${source ? `"${source}"` : "another story"}`;
  if (!byAi) return `${did} by the rule "${ruleName(rule)}"`;
  const toxicity = facts["ai.toxicity"];
  const spam = facts["ai.spam"];
  if (toxicity === null || toxicity === undefined) return "Flagged because the AI check could not run";
  return spam > toxicity
    ? `Flagged by AI: spam ${spam} out of 1`
    : `Flagged by AI: toxicity ${toxicity} out of 1`;
}
