import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, setUnauthorizedHandler, tokenStore } from "./api.js";

const AuthContext = createContext(null);
export const useAuth = () => useContext(AuthContext);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [ready, setReady] = useState(false);

  const logout = useCallback(async (callServer = true) => {
    if (callServer && tokenStore.get()) {
      try { await api("/auth/logout", { method: "POST" }); } catch { /* signing out anyway */ }
    }
    tokenStore.clear();
    setUser(null);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => { tokenStore.clear(); setUser(null); });
    if (!tokenStore.get()) { setReady(true); return; }
    api("/auth/me").then(setUser).catch(() => tokenStore.clear()).finally(() => setReady(true));
  }, []);

  const login = async (email, password) => {
    const res = await api("/auth/login", { method: "POST", json: { email, password } });
    tokenStore.set(res.token);
    setUser(res.user);
    return res.user;
  };

  // After the first-sign-in password change, or a profile change.
  const refresh = (u) => setUser(u);

  return (
    <AuthContext.Provider value={{ user, ready, login, logout, refresh }}>
      {children}
    </AuthContext.Provider>
  );
}
