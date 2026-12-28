# Copied story detection and the moderation dashboard

## What happens
When a story is published or edited, it is compared with the public stories that **other authors
wrote earlier**. The likeness, from 0 to 100, is the rule fact `story.copy_percent`. The rule
`copied_story` (added by a migration) holds a story for review at 60 or more. An administrator can
change that number, try it on published stories with **Test**, or switch the rule off.

## The method (`backend/similarity/`, our own code)
1. The text is cut into shingles: every run of 4 words.
2. A MinHash signature of 128 numbers is worked out from the shingles and saved (`Fingerprint`).
3. The share of equal numbers in two signatures estimates how many shingles the texts share.

Changing one word in twenty still leaves about 60 to 70 percent.

## Limits
- It finds copied wording, not a copied idea, and not a translation.
- Texts under 30 words are not compared.
- A short part copied into a much longer story gives a low number.
- Each check compares the story with every earlier one. That is fine for thousands of stories;
  a much larger site would need an index (LSH banding).

## Moderation dashboard
Each card says whether it is a story or a comment and why it is there: possible copy, toxic
language, spam, reported by readers, AI could not check, or another site rule. Buttons at the top
show one type at a time. For a possible copy, **Compare the two stories** shows both side by side
with the shared passages marked.
