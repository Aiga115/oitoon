import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import api from "../api";
import { useAuth } from "../AuthContext";

export default function Navbar() {
  const { user, admin, can, logoutUser, logoutAdmin } = useAuth();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [unread, setUnread] = useState(0);

  // Ask again on every new page, so the number stays fresh without a timer.
  useEffect(() => {
    if (user) api.get("/notifications/").then((res) => setUnread(res.data.unread)).catch(() => {});
  }, [user, pathname]);

  useEffect(() => {
    const clear = () => setUnread(0);
    window.addEventListener("notifications-read", clear);
    return () => window.removeEventListener("notifications-read", clear);
  }, []);

  return (
    <nav className="navbar">
      <Link to="/">Home</Link>
      {user && can("story.write") && <Link to="/write">Write</Link>}
      {user && <Link to="/my-stories">My stories</Link>}
      {user && <Link to="/recommended">Recommended</Link>}
      {user && <Link to="/following">Following</Link>}
      {user && <Link to="/notifications">Notifications{unread > 0 && ` (${unread})`}</Link>}
      {admin && can("user.manage") && <Link to="/admin/users">Users</Link>}
      {admin && can("story.manage") && <Link to="/admin/stories">Stories</Link>}
      {admin && can("review.decide") && <Link to="/admin/reviews">Moderation</Link>}
      {admin && can("policy.edit") && <Link to="/admin/rules">Rules</Link>}
      {admin && can("log.view") && <Link to="/admin/log">Rule log</Link>}
      {admin && can("role.manage") && <Link to="/admin/roles">Roles</Link>}
      {admin && can("settings.manage") && <Link to="/admin/settings">Settings</Link>}
      <span className="spacer" />
      {user && <Link to={`/authors/${user}`}>{user}</Link>}
      {user && (
        <button onClick={() => { logoutUser(); navigate("/"); }}>Log out</button>
      )}
      {admin && (
        <button onClick={() => { logoutAdmin(); navigate("/"); }}>Admin log out</button>
      )}
      {!user && !admin && (
        <>
          <Link to="/login">Log in</Link>
          <Link to="/register">Sign up</Link>
          <Link to="/admin/login">Admin</Link>
        </>
      )}
    </nav>
  );
}