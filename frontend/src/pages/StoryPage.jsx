import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import "react-quill-new/dist/quill.snow.css"; // needed so the bigger/smaller sizes display
import api, { errorText } from "../api";
import { useAuth } from "../AuthContext";
import ChapterReader from "../components/ChapterReader";
import Comments from "../components/Comments";
import Cover from "../components/Cover";
import RatingStars from "../components/RatingStars";
import { formatDate, formatDay, ratingText } from "../utils";

export default function StoryPage() {
  const { id } = useParams();
  const { user, can } = useAuth();
  const navigate = useNavigate();
  const [story, setStory] = useState(null);
  const [error, setError] = useState("");
  const [answer, setAnswer] = useState("");
  const [resubmitError, setResubmitError] = useState("");

  useEffect(() => {
    api
      .get(`/stories/${id}/`)
      .then((res) => setStory(res.data))
      .catch(() => setError("Story not found."));
  }, [id]);

  // While the AI is still reading the story, look again every few seconds.
  useEffect(() => {
    if (!story?.analysing) return;
    const timer = setTimeout(() => {
      api.get(`/stories/${id}/`).then((res) => setStory(res.data)).catch(() => {});
    }, 3000);
    return () => clearTimeout(timer);
  }, [story, id]);

  async function answerSuggestion(genre, accept) {
    try {
      const res = await api.post(`/stories/${id}/suggestions/`, { genre, accept });
      setStory(res.data);
      setError("");
    } catch (err) {
      setError(errorText(err));
    }
  }

  async function rate(value) {
    try {
      const res = await api.put(`/stories/${id}/rating/`, { value });
      setStory(res.data); // the backend returns the story with the new average
      setError("");
    } catch (err) {
      setError(errorText(err));
    }
  }

  async function removeRating() {
    try {
      await api.delete(`/stories/${id}/rating/`);
      const res = await api.get(`/stories/${id}/`); // reload to get the new average
      setStory(res.data);
      setError("");
    } catch (err) {
      setError(errorText(err));
    }
  }

  async function resubmit() {
    try {
      const res = await api.post(`/stories/${id}/resubmit/`, { note: answer });
      setStory(res.data);
      setResubmitError("");
    } catch (err) {
      setResubmitError(errorText(err));
    }
  }

  async function deleteStory() {
    if (!window.confirm("Delete this story?")) return;
    try {
      await api.delete(`/stories/${id}/`);
      navigate("/");
    } catch (err) {
      setError(errorText(err));
    }
  }

  if (!story)
    return error ? <p className="error">{error}</p> : <p>Loading...</p>;

  const isOwner = user === story.author_username;

  return (
    <div>
      <h1>{story.title}</h1>

      {story.status === "draft" && (
        <p className="error">
          This story is a draft. Only you can see it. Edit it to publish.
        </p>
      )}
      {story.checking && (
        <p className="notice">
          This story is being checked. Only you can see it until that is done, usually a few seconds.
        </p>
      )}
      {isOwner && story.suggested_genres.length > 0 && (
        <div className="notice">
          The AI suggests these genres. Only you see this.
          {story.suggested_genres.map((genre) => (
            <p key={genre}>
              <strong>{genre}</strong>{" "}
              <button onClick={() => answerSuggestion(genre, true)}>Add</button>{" "}
              <button className="secondary" onClick={() => answerSuggestion(genre, false)}>No thanks</button>
            </p>
          ))}
        </div>
      )}
      {story.in_review && !story.checking && story.status !== "draft" && (
        <p className="error">
          This story is waiting for review. Only you can see it until an admin approves it.
        </p>
      )}
      {story.state === "hidden" && story.status !== "draft" && (
        <p className="error">This story is hidden. Other readers cannot see it.</p>
      )}
      {story.state === "rejected" && isOwner && (
        <div>
          <p className="error">
            This story was rejected: {story.moderation_note} Edit it, then send it back.
          </p>
          <input placeholder="What did you change?" maxLength="500" value={answer}
            onChange={(e) => setAnswer(e.target.value)} />{" "}
          <button onClick={resubmit}>Send back for review</button>
          {resubmitError && <p className="error">{resubmitError}</p>}
        </div>
      )}

      <div className="detail">
        <div className="detail-cover">
          <Cover story={story} large />
        </div>

        <div className="detail-side">
          <span>Story: {String(story.id).padStart(3, "0")}</span>
          <span>
            By{" "}
            <Link to={`/authors/${story.author_username}`}>
              {story.author_username}
            </Link>
          </span>
          <span>{formatDate(story.created_at)}</span>
          <span>{story.status_label}</span>
          {story.language_names.length > 0 && <span>Written in {story.language_names.join(", ")}</span>}
          {story.chapter_count > 1 && <span>{story.chapter_count} chapters</span>}
          {story.next_chapter_date && <span>Next chapter: {formatDay(story.next_chapter_date)}</span>}
          {story.genre_names.length > 0 && (
            <span>{story.genre_names.join(", ")}</span>
          )}
          <span>{ratingText(story)}</span>
          {error && <span className="error">{error}</span>}

          {!user && (
            <span>
              <Link to="/login">Log in</Link> to rate this story.
            </span>
          )}
          {user && isOwner && (
            <>
              <span>You cannot rate your own story.</span>
              <Link className="button" to={`/stories/${id}/edit`}>
                Edit
              </Link>
              <button className="secondary" onClick={deleteStory}>
                Delete
              </button>
            </>
          )}
          {can("story.rate") && !isOwner && (
            <>
              <span>Your rating</span>
              <RatingStars value={story.my_rating} onRate={rate} />
              {story.my_rating && (
                <button className="secondary" onClick={removeRating}>
                  Remove rating
                </button>
              )}
            </>
          )}
        </div>
      </div>

      <ChapterReader key={story.id} story={story} />

      {story.status !== "draft" && (
        <Comments storyId={id} canWrite={story.state === "public"} />
      )}
    </div>
  );
}
