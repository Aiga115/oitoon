import { useMemo, useRef, useState } from "react";
import ReactQuill from "react-quill-new";
import "react-quill-new/dist/quill.snow.css";
import useGenres from "../useGenres";
import useLanguages from "../useLanguages";
import useSettings from "../useSettings";

const modules = {
  toolbar: [
    [{ size: ["small", false, "large", "huge"] }],
    ["bold", "italic", "underline"],
  ],
};
const formats = ["size", "bold", "italic", "underline"];

export default function StoryForm({
  heading,
  initialTitle = "",
  initialChapters = [{ title: "", content: "" }],
  initialCover = null,
  initialStatus = null,
  initialGenres = [],
  initialLanguages = [],
  initialNextDate = "",
  showStatus = false,
  submitLabel = "Save",
  onSubmit,
  error,
  extra,
}) {
  const genreList = useGenres();
  const maxMb = useSettings()["upload.max_image_mb"];
  const [title, setTitle] = useState(initialTitle);
  // "key" keeps each text editor with its own chapter when one is removed.
  const [chapters, setChapters] = useState(() => initialChapters.map((c, key) => ({ ...c, key })));
  const nextKey = useRef(initialChapters.length);
  const languageList = useLanguages();
  const [languages, setLanguages] = useState(initialLanguages); // ids
  const [nextDate, setNextDate] = useState(initialNextDate || "");
  const [languageError, setLanguageError] = useState("");
  const [genres, setGenres] = useState(initialGenres); // slugs
  const [publishStatus, setPublishStatus] = useState(
    initialStatus === "coming_out" ? "coming_out" : "done",
  );
  const [cover, setCover] = useState(null);
  const [removeCover, setRemoveCover] = useState(false);
  const [fileError, setFileError] = useState("");
  const fileInput = useRef(null);

  const isPublic = initialStatus === "done" || initialStatus === "coming_out";
  const newPreview = useMemo(
    () => (cover ? URL.createObjectURL(cover) : null),
    [cover],
  );
  const shown = newPreview || (removeCover ? null : initialCover);

  function chooseFile(e) {
    const file = e.target.files[0];
    if (file && file.size > maxMb * 1024 * 1024) {
      setFileError(`The image must be ${maxMb} MB or smaller.`);
      e.target.value = "";
      return;
    }
    setFileError("");
    setCover(file || null);
    setRemoveCover(false);
  }

  function clearCover() {
    setCover(null);
    setRemoveCover(true);
    fileInput.current.value = "";
  }

  function toggleGenre(slug) {
    setGenres(
      genres.includes(slug)
        ? genres.filter((g) => g !== slug)
        : [...genres, slug],
    );
  }

  const changeChapter = (key, change) =>
    setChapters((all) => all.map((c) => (c.key === key ? { ...c, ...change } : c)));

  const addChapter = () =>
    setChapters((all) => [...all, { title: "", content: "", key: nextKey.current++ }]);

  function removeChapter(key) {
    if (window.confirm("Remove this chapter and its text?"))
      setChapters((all) => all.filter((c) => c.key !== key));
  }

  function toggleLanguage(id) {
    setLanguageError("");
    setLanguages(languages.includes(id) ? languages.filter((l) => l !== id) : [...languages, id]);
  }

  function handleSubmit(e) {
    e.preventDefault();
    // Two submit buttons: the one that was pressed tells us "publish" or "draft".
    const asDraft = e.nativeEvent.submitter?.value === "draft";
    const status = showStatus ? (asDraft ? "draft" : publishStatus) : undefined;
    if (status !== "draft" && languageList.length > 0 && languages.length === 0) {
      setLanguageError("Choose the language of your story before you publish it.");
      return;
    }
    onSubmit({
      title, cover, removeCover, status, genres, languages, chapters,
      next_chapter_date: showStatus ? nextDate : undefined,
    });
  }

  return (
    <form onSubmit={handleSubmit}>
      <h1>{heading}</h1>
      <input
        placeholder="Title"
        value={title}
        onChange={(e) => setTitle(e.target.value)}
        maxLength={200}
        required
      />

      <fieldset>
        <legend>Genres (choose any)</legend>
        <div className="genre-options">
          {genreList.map((g) => (
            <label key={g.slug}>
              <input
                type="checkbox"
                checked={genres.includes(g.slug)}
                onChange={() => toggleGenre(g.slug)}
              />{" "}
              {g.name}
            </label>
          ))}
        </div>
      </fieldset>

      <fieldset>
        <legend>Written in (choose one or more)</legend>
        <div className="genre-options">
          {languageList.map((l) => (
            <label key={l.id}>
              <input type="checkbox" checked={languages.includes(l.id)} onChange={() => toggleLanguage(l.id)} />{" "}
              {l.name}
            </label>
          ))}
        </div>
      </fieldset>

      <label>
        Cover image (optional: JPEG, PNG or WEBP, up to {maxMb} MB)
        <input
          ref={fileInput}
          type="file"
          accept="image/jpeg,image/png,image/webp"
          onChange={chooseFile}
        />
      </label>
      {fileError && <p className="error">{fileError}</p>}
      {shown && (
        <>
          <img className="cover-preview" src={shown} alt="Cover preview" />
          <button type="button" className="secondary" onClick={clearCover}>
            Remove cover
          </button>
        </>
      )}

      {chapters.map((chapter, i) => (
        <div className="chapter-edit" key={chapter.key}>
          {chapters.length > 1 && (
            <div className="chapter-head">
              <strong>Chapter {i + 1}</strong>
              <input placeholder="Chapter title (optional)" maxLength="100" value={chapter.title}
                onChange={(e) => changeChapter(chapter.key, { title: e.target.value })} />
              <button type="button" className="secondary" onClick={() => removeChapter(chapter.key)}>
                Remove
              </button>
            </div>
          )}
          <ReactQuill
            theme="snow"
            value={chapter.content}
            onChange={(content) => changeChapter(chapter.key, { content })}
            modules={modules}
            formats={formats}
          />
        </div>
      ))}
      <button type="button" className="secondary" onClick={addChapter}>
        Add chapter
      </button>
      {extra}
      {languageError && <p className="error">{languageError}</p>}
      {error && <p className="error">{error}</p>}

      {showStatus ? (
        <>
          <label>
            Publish as
            <select
              value={publishStatus}
              onChange={(e) => setPublishStatus(e.target.value)}
            >
              <option value="done">Done (a complete story)</option>
              <option value="coming_out">
                Coming out (still being written)
              </option>
            </select>
          </label>
          {publishStatus === "coming_out" && (
            <label>
              Date of the next chapter (optional)
              <input type="date" value={nextDate} onChange={(e) => setNextDate(e.target.value)} />
            </label>
          )}
          <button type="submit" value="publish">
            {isPublic ? "Save changes" : "Publish"}
          </button>
          <button type="submit" value="draft" className="secondary">
            {isPublic ? "Move to drafts" : "Save as draft"}
          </button>
        </>
      ) : (
        <button type="submit" value="publish">
          {submitLabel}
        </button>
      )}
    </form>
  );
}
