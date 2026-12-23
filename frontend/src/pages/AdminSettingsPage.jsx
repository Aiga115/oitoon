import { useEffect, useState } from "react";
import api, { errorText } from "../api";
import { formatDate } from "../utils";

export default function AdminSettingsPage() {
  const [settings, setSettings] = useState([]);
  const [values, setValues] = useState({}); // key -> what is in the box
  const [genres, setGenres] = useState([]);
  const [names, setNames] = useState({}); // genre id -> the new name being typed
  const [newGenre, setNewGenre] = useState("");
  const [changes, setChanges] = useState([]);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  async function load() {
    const [s, g, log] = await Promise.all(
      ["/admin/settings/", "/admin/genres/", "/admin/settings/log/"].map((url) => api.get(url)));
    setSettings(s.data);
    setValues(Object.fromEntries(s.data.map((x) => [x.key, x.value])));
    setGenres(g.data);
    setNames({});
    setChanges(log.data);
  }

  useEffect(() => {
    load().catch((err) => setError(errorText(err)));
  }, []);

  // Runs one request, then shows either the success message or the mistake.
  async function run(action) {
    setMessage("");
    setError("");
    try {
      const done = await action();
      await load();
      setMessage(done);
    } catch (err) {
      setError(errorText(err));
    }
  }

  const save = (e) => {
    e.preventDefault();
    run(async () => {
      await api.put("/admin/settings/", values);
      return "Settings saved.";
    });
  };

  const addGenre = (e) => {
    e.preventDefault();
    run(async () => {
      await api.post("/admin/genres/", { name: newGenre });
      setNewGenre("");
      return "Genre added.";
    });
  };

  const rename = (g) =>
    run(async () => {
      await api.patch(`/admin/genres/${g.id}/`, { name: names[g.id] });
      return "Genre renamed.";
    });

  const remove = (g) => {
    if (!window.confirm(`Delete the genre ${g.name}?`)) return;
    run(async () => {
      await api.delete(`/admin/genres/${g.id}/`);
      return "Genre deleted.";
    });
  };

  return (
    <div>
      <h1>Settings</h1>
      {error && <p className="error">{error}</p>}
      {message && <p>{message}</p>}

      <h2>Limits</h2>
      <form noValidate onSubmit={save}>
        {settings.map((s) => (
          <label key={s.key}>
            {s.label} ({s.min} to {s.max})
            <input type="number" min={s.min} max={s.max} value={values[s.key] ?? ""}
              onChange={(e) => setValues({ ...values, [s.key]: e.target.value })} />
          </label>
        ))}
        <button type="submit">Save</button>
      </form>

      <h2>Genres</h2>
      <table>
        <tbody>
          {genres.map((g) => (
            <tr key={g.id}>
              <td>
                <input aria-label={`Name of ${g.name}`} maxLength="30" value={names[g.id] ?? g.name}
                  onChange={(e) => setNames({ ...names, [g.id]: e.target.value })} />
              </td>
              <td>{g.story_count} {g.story_count === 1 ? "story" : "stories"}</td>
              <td>
                <button disabled={!names[g.id] || names[g.id] === g.name} onClick={() => rename(g)}>Rename</button>{" "}
                <button className="secondary" onClick={() => remove(g)}>Delete</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <form onSubmit={addGenre}>
        <input placeholder="New genre" maxLength="30" value={newGenre}
          onChange={(e) => setNewGenre(e.target.value)} required />
        <button type="submit">Add genre</button>
      </form>

      <h2>Changes</h2>
      {changes.length === 0 && <p>Nothing has been changed yet.</p>}
      <ul className="meta">
        {changes.map((c) => (
          <li key={c.id}>
            {formatDate(c.created_at)}: {c.actor ?? "a deleted account"} changed {c.what} from{" "}
            {c.old || "nothing"} to {c.new || "nothing"}
          </li>
        ))}
      </ul>
    </div>
  );
}
