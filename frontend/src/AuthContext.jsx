import { createContext, useContext, useEffect, useState } from "react";
import api, { getTokens, saveTokens, clearTokens } from "./api";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  // Start from localStorage so a page refresh keeps you logged in.
  const [user, setUser] = useState(getTokens("user")?.username || null);
  const [admin, setAdmin] = useState(getTokens("admin")?.username || null);

  // What each login is allowed to do. The server checks it too; this only hides buttons.
  const [userCan, setUserCan] = useState([]);
  const [adminCan, setAdminCan] = useState([]);

  useEffect(() => {
    if (user) api.get("/me/").then((res) => setUserCan(res.data.permissions)).catch(() => {});
    else setUserCan([]);
  }, [user]);

  useEffect(() => {
    if (admin) api.get("/admin/me/").then((res) => setAdminCan(res.data.permissions)).catch(() => {});
    else setAdminCan([]);
  }, [admin]);

  const can = (code) => userCan.includes(code) || adminCan.includes(code);

  async function loginUser(username, password) {
    const res = await api.post("/auth/token/", { username, password });
    saveTokens("user", res.data);   // access, refresh, username
    setUser(res.data.username);
  }

  async function register(username, password) {
    await api.post("/auth/register/", { username, password });
    await loginUser(username, password);
  }

  function logoutUser() {
    clearTokens("user");   // logout = forget the tokens in this browser
    setUser(null);
  }

  async function loginAdmin(username, password) {
    const res = await api.post("/admin/auth/token/", { username, password });
    saveTokens("admin", res.data);
    const me = await api.get("/admin/me/");
    setAdmin(res.data.username);
    return me.data.permissions;
  }

  function logoutAdmin() {
    clearTokens("admin");
    setAdmin(null);
  }

  return (
    <AuthContext.Provider value={{ user, admin, can, loginUser, register, logoutUser, loginAdmin, logoutAdmin }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}