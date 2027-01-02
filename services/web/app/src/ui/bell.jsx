import React, { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api.js";
import { formatTime } from "../labels.js";
import Icon from "./icons.jsx";
import { useToast } from "./toast.jsx";

// The bell: what happened that needs this person (from the audit trail, every 20 s). New items also pop up
// as a toast once. Opening the list marks everything as read.
export default function Bell() {
  const [data, setData] = useState({ unread: 0, items: [] });
  const [open, setOpen] = useState(false);
  const seen = useRef(null);
  const toast = useToast();
  const navigate = useNavigate();
  const box = useRef(null);

  useEffect(() => {
    let stop = false;
    const load = () => api("/notifications").then((d) => {
      if (stop) return;
      if (seen.current !== null) {
        d.items.filter((i) => i.unread && i.id > seen.current).slice(0, 3).forEach((i) => toast(i.text, "info", 8000));
      }
      seen.current = Math.max(seen.current || 0, ...d.items.map((i) => i.id), 0);
      setData(d);
    }).catch(() => {});
    load();
    const t = setInterval(load, 20000);
    return () => { stop = true; clearInterval(t); };
  }, [toast]);

  useEffect(() => {
    const close = (e) => { if (box.current && !box.current.contains(e.target)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  const toggle = () => {
    const next = !open;
    setOpen(next);
    if (next && data.unread > 0 && data.items.length) {
      api("/notifications/read", { method: "POST", json: { last_event_id: data.items[0].id } }).catch(() => {});
      setData({ ...data, unread: 0, items: data.items.map((i) => ({ ...i, unread: false })) });
    }
  };

  return (
    <div className="bell" ref={box}>
      <button className="icon-btn" aria-label={`Notifications${data.unread ? `, ${data.unread} new` : ""}`} onClick={toggle}>
        <Icon name="bell" />
        {data.unread > 0 && <span className="bell-dot">{data.unread > 9 ? "9+" : data.unread}</span>}
      </button>
      {open && (
        <div className="bell-panel">
          <div className="bell-head"><b>Notifications</b></div>
          {data.items.length === 0 && <p className="muted small pad">You are all caught up.</p>}
          <ul>
            {data.items.map((i) => (
              <li key={i.id} className={i.unread ? "unread" : ""}>
                <button onClick={() => { setOpen(false); navigate(i.link); }}>
                  <span>{i.text}</span><small>{formatTime(i.at)}</small>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
