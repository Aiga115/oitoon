# Story languages and chapters

## Languages
A story is tagged with one or more languages. English, Russian and Kyrgyz are there from the start;
an administrator can add, rename and delete languages on the Settings page (a language in use cannot
be deleted). The website asks for at least one before publishing. Stories written before this
feature have none until their author edits them. Readers can filter the home page by language.

## Chapters
- `Chapter(story, number, title, content)`. A story with no rows is one chapter: `Story.content`.
- `Story.content` always holds all chapters joined, titles included. So the rules, the word count,
  the AI check and the recommender read every chapter, and editing any chapter checks the story again.
- The writer form sends `chapters` as a JSON list. The most chapters allowed is a setting.
- The reader shows one chapter at a time, with Previous and Next, a chapter list and a progress bar.
  The browser remembers the last chapter opened.

## Next chapter date
For a story that is "coming out", the author may set the date of the next chapter. Readers see it on
the story, on its tile and after the last chapter. A finished story has no date. It is only an
announcement: nothing is published automatically on that day.
