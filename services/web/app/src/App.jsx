import React, { useEffect, useState } from "react";
import { Navigate, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { api } from "./api.js";
import { useAuth } from "./auth.jsx";
import { ROLE_NAMES, initials } from "./labels.js";
import Login from "./pages/Login.jsx";
import FirstPassword from "./pages/FirstPassword.jsx";
import Home from "./pages/Home.jsx";
import Upload from "./pages/Upload.jsx";
import Files from "./pages/Files.jsx";
import Users from "./pages/Users.jsx";
import Account from "./pages/Account.jsx";
import Review from "./pages/Review.jsx";
import Payments from "./pages/Payments.jsx";
import PaymentHistory from "./pages/PaymentHistory.jsx";
import AuditTrail from "./pages/AuditTrail.jsx";
import Exports from "./pages/Exports.jsx";
import Suppliers from "./pages/Suppliers.jsx";
import Settings from "./pages/Settings.jsx";
import Icon, { BrandMark } from "./ui/icons.jsx";
import Bell from "./ui/bell.jsx";

// Which pages each role sees, in menu order.
const PAGES = [
  { path: "/home", label: "Overview", icon: "home", roles: ["staff", "accountant", "owner", "admin"], element: <Home /> },
  { path: "/upload", label: "Upload", icon: "upload", roles: ["staff"], element: <Upload /> },
  { path: "/files", label: "Upload History", icon: "files", roles: ["staff", "accountant", "owner"], element: <Files /> },
  { path: "/review", label: "Review", icon: "search", roles: ["accountant", "owner"], element: <Review />, count: true },
  { path: "/payments", label: "Payment Runs", icon: "pay", roles: ["accountant", "owner"], element: <Payments /> },
  { path: "/payment-history", label: "Payment History", icon: "history", roles: ["accountant", "owner"], element: <PaymentHistory /> },
  { path: "/exports", label: "Accounting Exports", icon: "sheet", roles: ["accountant", "owner"], element: <Exports /> },
  { path: "/users", label: "Users", icon: "users", roles: ["admin"], element: <Users /> },
  { path: "/suppliers", label: "Suppliers", icon: "store", roles: ["accountant", "owner", "admin"], element: <Suppliers /> },
  { path: "/settings", label: "Payment Settings", icon: "settings", roles: ["accountant", "owner"], element: <Settings /> },
  { path: "/audit", label: "Audit Trail", icon: "audit", roles: ["owner", "admin"], element: <AuditTrail /> },
  { path: "/account", label: "My Account", icon: "account", roles: ["staff", "accountant", "owner", "admin"], element: <Account /> },
];

const shortDate = () => new Date().toLocaleDateString("en-GB", { timeZone: "Asia/Dubai", weekday: "short", day: "numeric", month: "short" });
const subtitle = (u) => (u.role === "staff" ? (u.outlet_name || u.outlet_id) : ROLE_NAMES[u.role]);

export default function App() {
  const { user, ready, logout } = useAuth();
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const [reviewCount, setReviewCount] = useState(null);

  // Documents waiting in Review, for the count in the menu (refreshed on every page change).
  useEffect(() => {
    setOpen(false);
    if (!user || user.must_change_password || !["accountant", "owner"].includes(user.role)) return;
    api("/review/documents?limit=500").then((r) => setReviewCount(r.length)).catch(() => {});
  }, [user, location.pathname]);

  if (!ready) return <div className="center muted">Loading…</div>;
  if (!user) return <Login />;
  if (user.must_change_password) return <FirstPassword />;

  const mine = PAGES.filter((p) => p.roles.includes(user.role));
  const current = mine.find((p) => location.pathname.startsWith(p.path)) || mine[0];
  return (
    <div className="shell">
      <aside className={`side ${open ? "open" : ""}`}>
        <div className="brand"><BrandMark /><div><b>Al Bahar</b><span>Accounts Payable</span></div></div>
        <div className="menu-label">MENU</div>
        <nav>
          {mine.map((p) => (
            <NavLink key={p.path} to={p.path} className={({ isActive }) => (isActive ? "active" : "")}>
              <Icon name={p.icon} size={19} />{p.label}
              {p.count && reviewCount > 0 && <span className="nav-count" aria-label={`${reviewCount} documents to review`}>{reviewCount}</span>}
            </NavLink>
          ))}
        </nav>
        <div className="role-card">
          <span>{ROLE_NAMES[user.role]}</span>
          <b>{shortDate()}</b>
          <small>{user.role === "staff" ? (user.outlet_name || user.outlet_id) : "All outlets"}</small>
        </div>
      </aside>
      <div className="main">
        <header className="topbar">
          <div className="row">
            <button className="menu-btn" aria-label="Menu" onClick={() => setOpen(!open)}><Icon name="menu" size={22} /></button>
            <h2>{current.label}</h2>
          </div>
          <div className="me">
            {user.role !== "staff" && <Bell />}
            <div className="avatar" aria-hidden="true">{initials(user.full_name)}</div>
            <div className="who">
              <b>{user.full_name}</b>
              <span>{subtitle(user)}</span>
            </div>
            <button className="icon-btn" title="Sign out" aria-label="Sign out" onClick={() => logout()}><Icon name="out" /></button>
          </div>
        </header>
        <main className="content">
          <Routes>
            {mine.map((p) => <Route key={p.path} path={p.path} element={p.element} />)}
            <Route path="*" element={<Navigate to="/home" replace />} />
          </Routes>
        </main>
      </div>
    </div>
  );
}
