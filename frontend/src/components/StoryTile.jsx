import { Link } from "react-router-dom";
import { formatDay, ratingText } from "../utils";
import Cover from "./Cover";

export default function StoryTile({ story }) {
  return (
    <div className="tile">
      <Cover story={story} />
      <span className="no">Story: {String(story.id).padStart(3, "0")}</span>
      <h3>
        <Link to={`/stories/${story.id}`}>{story.title}</Link>
      </h3>
      <span className="meta">
        {story.status_label}
        {story.genre_names.length > 0 && " · " + story.genre_names.join(", ")}
        {story.in_review && " · waiting for review"}
        {story.state === "rejected" && " · rejected"}
        {story.state === "hidden" && " · hidden"}
      </span>
      {(story.language_names.length > 0 || story.chapter_count > 1) && (
        <span className="meta">
          {[story.language_names.join(", "), story.chapter_count > 1 && `${story.chapter_count} chapters`]
            .filter(Boolean).join(" · ")}
        </span>
      )}
      {story.next_chapter_date && <span className="meta">Next chapter: {formatDay(story.next_chapter_date)}</span>}
      <p className="excerpt">{story.excerpt}</p>
      <span className="meta">{ratingText(story)}</span>
    </div>
  );
}
