# Settings and genres

Staff with the permission **Change settings and genres** edit these on the admin **Settings** page.
At the start only the admin role has it.

- Limits: recommendation numbers, the largest image and the longest comment. The list, the default
  and the allowed range of each are in `backend/stories/config.py`. The server checks the range.
- Genres: add, rename and delete. A genre used by stories cannot be deleted. A genre named in a
  rule cannot be renamed or deleted until the rule is changed.
- Every change is written to a log with who, what, the old value, the new value and the date.
- Long lists (stories, comments, notifications, following, admin users, stories and logs) are shown
  one page at a time. "Items shown on one page of a long list" sets the page size, 12 at the start.
  The server answers `{count, page, pages, results}` and takes `?page=2` or `?page=last`.
