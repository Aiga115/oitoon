import { useEffect, useState } from "react";
import api, { errorText } from "../api";
import { useAuth } from "../AuthContext";

export default function AdminRolesPage() {
  const { can } = useAuth();
  const [roles, setRoles] = useState([]);
  const [permissions, setPermissions] = useState([]);
  const [name, setName] = useState("");
  const [staff, setStaff] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const load = () => api.get("/admin/roles/").then((res) => setRoles(res.data));

  useEffect(() => {
    load().catch((err) => setError(errorText(err)));
    api.get("/admin/permissions/").then((res) => setPermissions(res.data)).catch(() => {});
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

  // A tick or an untick is saved at once.
  const toggle = (role, code) =>
    run(async () => {
      const next = role.permissions.includes(code)
        ? role.permissions.filter((p) => p !== code)
        : [...role.permissions, code];
      await api.patch(`/admin/roles/${role.id}/`, { permissions: next });
      return `Saved ${role.name}.`;
    });

  const add = (e) => {
    e.preventDefault();
    run(async () => {
      await api.post("/admin/roles/", { name, staff });
      setName("");
      return `Created ${name}. Now tick what it may do.`;
    });
  };

  const remove = (role) => {
    if (!window.confirm(`Delete the role ${role.name}?`)) return;
    run(async () => {
      await api.delete(`/admin/roles/${role.id}/`);
      return `Deleted ${role.name}.`;
    });
  };

  // One table for readers' accounts and one for staff accounts.
  function matrix(forStaff, title) {
    const columns = roles.filter((r) => r.staff === forStaff);
    return (
      <>
        <h2>{title}</h2>
        <table className="matrix">
          <thead>
            <tr>
              <th>Permission</th>
              {columns.map((r) => (
                <th key={r.id}>
                  {r.name}{" "}
                  {!r.builtin && <button className="secondary" onClick={() => remove(r)}>Delete</button>}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {permissions.filter((p) => p.staff === forStaff).map((p) => (
              <tr key={p.code}>
                <td>{p.label}</td>
                {columns.map((r) => (
                  <td key={r.id}>
                    <input type="checkbox" aria-label={`${r.name}: ${p.label}`}
                      checked={r.permissions.includes(p.code)}
                      disabled={r.locked || (forStaff && !can(p.code))}
                      onChange={() => toggle(r, p.code)} />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </>
    );
  }

  return (
    <div>
      <h1>Roles</h1>
      {error && <p className="error">{error}</p>}
      {message && <p>{message}</p>}
      {matrix(false, "Readers' accounts")}
      {matrix(true, "Staff accounts (admin log in)")}
      <h2>New role</h2>
      <form className="new-role" onSubmit={add}>
        <input placeholder="Name" maxLength="30" value={name} onChange={(e) => setName(e.target.value)} required />
        <label><input type="checkbox" checked={staff} onChange={(e) => setStaff(e.target.checked)} /> Staff role</label>
        <button type="submit">Create</button>
      </form>
    </div>
  );
}
