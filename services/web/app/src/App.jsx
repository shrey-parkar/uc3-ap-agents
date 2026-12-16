import React from "react";
import { Navigate, NavLink, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth.jsx";
import { ROLE_NAMES } from "./labels.js";
import Login from "./pages/Login.jsx";
import Upload from "./pages/Upload.jsx";
import Files from "./pages/Files.jsx";
import Users from "./pages/Users.jsx";
import Account from "./pages/Account.jsx";

// Which pages each role sees. Phases 7-9 add Review, Payment runs and Approvals here.
const PAGES = [
  { path: "/upload", label: "Upload", roles: ["staff", "admin"], element: <Upload /> },
  { path: "/files", label: "Uploaded files", roles: ["staff", "accountant", "owner", "admin"], element: <Files /> },
  { path: "/users", label: "Users", roles: ["admin"], element: <Users /> },
  { path: "/account", label: "My account", roles: ["staff", "accountant", "owner", "admin"], element: <Account /> },
];

export default function App() {
  const { user, ready, logout } = useAuth();
  if (!ready) return <div className="center muted">Loading…</div>;
  if (!user) return <Login />;

  const mine = PAGES.filter((p) => p.roles.includes(user.role));
  return (
    <div className="shell">
      <header className="top">
        <div className="brand">Al Bahar <span>Accounts Payable</span></div>
        <nav>
          {mine.map((p) => (
            <NavLink key={p.path} to={p.path} className={({ isActive }) => (isActive ? "active" : "")}>{p.label}</NavLink>
          ))}
        </nav>
        <div className="who">
          <span>{user.full_name}</span>
          <span className="muted">{ROLE_NAMES[user.role]}{user.outlet_id ? ` · ${user.outlet_id}` : ""}</span>
          <button className="link" onClick={() => logout()}>Sign out</button>
        </div>
      </header>
      <main>
        <Routes>
          {mine.map((p) => <Route key={p.path} path={p.path} element={p.element} />)}
          <Route path="*" element={<Navigate to={mine[0].path} replace />} />
        </Routes>
      </main>
    </div>
  );
}
