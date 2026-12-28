import { useEffect, useState } from "react";
import api, { errorText } from "../api";
import NameList from "../components/NameList";
import { formatDate } from "../utils";
import Pager from "../components/Pager";
import usePaged from "../usePaged";

export default function AdminSettingsPage() {
  const [settings, setSettings] = useState([]);
  const [values, setValues] = useState({}); // key -> what is in the box
  const log = usePaged("/admin/settings/log/");
  const changes = log.data?.results ?? [];
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  async function load() {
    const s = await api.get("/admin/settings/");
    setSettings(s.data);
    setValues(Object.fromEntries(s.data.map((x) => [x.key, x.value])));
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
      refresh();
      setMessage(done);
    } catch (err) {
      setError(errorText(err));
    }
  }

  const refresh = () => log.setPage(1); // the newest change is on the first page

  const save = (e) => {
    e.preventDefault();
    run(async () => {
      await api.put("/admin/settings/", values);
      return "Settings saved.";
    });
  };

  return (
    <div>
      <h1>Settings</h1>
      {(error || log.error) && <p className="error">{error || log.error}</p>}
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

      <NameList title="Genres" one="genre" url="/admin/genres/" onChange={refresh} />
      <NameList title="Languages" one="language" url="/admin/languages/" onChange={refresh} />

      <h2>Changes</h2>
      {log.data?.count === 0 && <p>Nothing has been changed yet.</p>}
      <ul className="meta">
        {changes.map((c) => (
          <li key={c.id}>
            {formatDate(c.created_at)}: {c.actor ?? "a deleted account"} changed {c.what} from{" "}
            {c.old || "nothing"} to {c.new || "nothing"}
          </li>
        ))}
      </ul>
      <Pager data={log.data} onPage={log.setPage} />
    </div>
  );
}
