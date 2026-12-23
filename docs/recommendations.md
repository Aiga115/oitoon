# Recommendations

A reader who has rated enough stories gets a mix of two scores (`backend/stories/recommender.py`):

1. **Ratings score:** stories that the same readers liked together (Release 1).
2. **Text score:** stories whose words and genres are like the ones the reader liked. The
   comparison is our own TF-IDF and cosine similarity (`backend/stories/textsim.py`). No AI
   service and no extra library is used, and no word list: from 20 stories on, words found in more than half are
   ignored.

For each story, `weight = ratings / (ratings + half)`, where `half` is a setting (5 at the start).
The result is `weight × ratings score + (1 − weight) × text score`, after both are put on the same
scale. So a new story with no ratings is judged by its text only, and ratings take over as they
arrive. This solves the "cold start" problem of Release 1.

The planned embeddings were not used: the AI service we use does not offer them.
