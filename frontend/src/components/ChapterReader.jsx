import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { formatDay } from "../utils";

const words = (html) => html.replace(/<[^>]*>/g, " ").split(/\s+/).filter(Boolean).length;

// The text of a story, one chapter at a time, with arrows and a bar of how much has been read.
export default function ChapterReader({ story }) {
  const { chapters } = story;
  const many = chapters.length > 1;
  const [params, setParams] = useSearchParams();
  const saved = `chapter_of_story_${story.id}`; // where this reader stopped, kept in the browser
  const wanted = Number(params.get("chapter") || localStorage.getItem(saved) || 1);
  const at = Math.min(Math.max(wanted || 1, 1), chapters.length) - 1;
  const [seen, setSeen] = useState(0); // 0 to 1: how far down the current chapter
  const text = useRef(null);

  useEffect(() => {
    if (many) localStorage.setItem(saved, at + 1);
    function measure() {
      const box = text.current.getBoundingClientRect();
      setSeen(Math.min(Math.max((window.innerHeight - box.top) / box.height, 0), 1));
    }
    measure();
    window.addEventListener("scroll", measure, { passive: true });
    return () => window.removeEventListener("scroll", measure);
  }, [at, many, saved]);

  const lengths = chapters.map((c) => words(c.content));
  const before = lengths.slice(0, at).reduce((sum, n) => sum + n, 0);
  const total = lengths.reduce((sum, n) => sum + n, 0);
  const percent = total ? Math.round(((before + lengths[at] * seen) / total) * 100) : 0;

  function go(index) {
    setParams({ chapter: index + 1 }, { replace: true });
    text.current.scrollIntoView();
  }

  const arrows = (
    <div className="chapter-nav">
      <button className="secondary" disabled={at === 0} onClick={() => go(at - 1)} aria-label="Previous chapter">
        ← Previous
      </button>
      <select aria-label="Chapter" value={at} onChange={(e) => go(Number(e.target.value))}>
        {chapters.map((c, i) => (
          <option key={i} value={i}>Chapter {i + 1} of {chapters.length}{c.title && `: ${c.title}`}</option>
        ))}
      </select>
      <button className="secondary" disabled={at === chapters.length - 1} onClick={() => go(at + 1)}
        aria-label="Next chapter">
        Next →
      </button>
    </div>
  );

  return (
    <div className="story-text" ref={text}>
      {many && (
        <div className="reading-progress">
          <progress max="100" value={percent} aria-label="How much you have read" />
          <span className="meta">{percent}% read</span>
        </div>
      )}
      {many && arrows}
      {many && chapters[at].title && <h2>{chapters[at].title}</h2>}
      <div className="ql-snow story-body">
        <div className="ql-editor" dangerouslySetInnerHTML={{ __html: chapters[at].content }} />
      </div>
      {many && arrows}
      {at === chapters.length - 1 && story.status === "coming_out" && (
        <p className="notice">
          {story.next_chapter_date
            ? `The next chapter is planned for ${formatDay(story.next_chapter_date)}.`
            : "More is coming. The author has not set a date yet."}
        </p>
      )}
    </div>
  );
}
