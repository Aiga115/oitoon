import Hero from "../components/Hero";
import StoryTile from "../components/StoryTile";
import Pager from "../components/Pager";
import usePaged from "../usePaged";

export default function MyStoriesPage() {
  const { data, error, setPage } = usePaged("/stories/", { mine: 1 });

  if (!data) return error ? <p className="error">{error}</p> : <p>Loading...</p>;
  const stories = data.results;

  return (
    <div>
      <Hero title="My stories" subtitle="Drafts and published stories" />
      {stories.length === 0 && <p>You have not written anything yet.</p>}
      <div className="grid">
        {stories.map((s) => (
          <StoryTile key={s.id} story={s} />
        ))}
      </div>
      <Pager data={data} onPage={setPage} />
    </div>
  );
}
