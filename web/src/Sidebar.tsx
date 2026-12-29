import { ImageIcon, MoreHorizontal, PanelLeft, Pencil, Search, Settings, SquarePen, Trash2 } from "lucide-react";
import { useDeferredValue, useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { api, thumbUrl, type Conversation, type Host } from "./api";
import { groupByDate } from "./format";
import { attempt, useConnected, useConversations, useHost } from "./state";
import { Confirm, IconButton, Popover } from "./ui";

export function hostLabel(host: Host | undefined, connected: boolean): [string, string] {
  if (!connected) return ["Not connected", "error"];
  if (!host) return ["Connecting", "idle"];
  switch (host.state) {
    case "busy": return ["Generating", "busy"];
    case "starting": return ["Starting the engine", "busy"];
    case "waiting_for_memory": return ["Waiting for memory", "warning"];
    case "paused": return ["Paused", "error"];
    default: return [host.engine === "ready" ? "Models loaded" : "Ready", "ok"];
  }
}

export function Sidebar(
  { current, hidden, onOpen, onSettings, onHide }:
  { current: string | null; hidden: boolean; onOpen: (id: string | null) => void;
    onSettings: () => void; onHide: () => void },
) {
  const [search, setSearch] = useState("");
  const { data = [], isPending } = useConversations(useDeferredValue(search.trim()));
  const { data: host } = useHost();
  const [label, tone] = hostLabel(host, useConnected());
  const searchBox = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const shortcut = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        // Shown at once, so nothing typed right after the shortcut is lost.
        if (hidden) flushSync(onHide);
        searchBox.current?.focus();
      }
    };
    addEventListener("keydown", shortcut);
    return () => removeEventListener("keydown", shortcut);
  }, [hidden, onHide]);

  return (
    <nav className="sidebar" aria-label="Conversations" inert={hidden}>
      <div className="brand"><img src="/icon.svg" alt="" width={24} height={24} />VEYRA
        <span className="spacer" />
        <IconButton label="Hide the sidebar" tip="bottom" onClick={onHide}><PanelLeft size={18} /></IconButton>
      </div>
      <button type="button" className="nav-button" onClick={() => onOpen(null)}>
        <SquarePen size={17} />New conversation<kbd>⇧⌘O</kbd>
      </button>
      <label className="search">
        <Search size={16} />
        <input ref={searchBox} type="search" placeholder="Search" aria-label="Search conversations"
          value={search} onChange={(e) => setSearch(e.target.value)} />
        <kbd>⌘K</kbd>
      </label>
      <div className="conversations">
        {groupByDate(data).map(([name, items]) => (
          <section key={name}>
            <h2>{name}</h2>
            <ul>
              {items.map((item) => (
                <Row key={item.id} item={item} current={item.id === current} onOpen={onOpen} />
              ))}
            </ul>
          </section>
        ))}
        {isPending && [70, 52, 62].map((w) => (
          <div key={w} className="skeleton"><i /><i style={{ width: `${w}%` }} /></div>
        ))}
        {!isPending && !data.length && (
          <p className="empty">{search ? "Nothing found" : "Your conversations will appear here"}</p>
        )}
      </div>
      <button type="button" className="nav-button" onClick={onSettings}>
        <Settings size={17} />Settings
        <span className="host-status"><i className={`dot ${tone}`} />{label}</span>
      </button>
    </nav>
  );
}

function Row(
  { item, current, onOpen }:
  { item: Conversation; current: boolean; onOpen: (id: string | null) => void },
) {
  const [title, setTitle] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);

  const rename = () => {
    const next = title?.trim();
    setTitle(null);
    if (next && next !== item.title)
      void attempt(() => api("PATCH", `/conversations/${item.id}`, { title: next }));
  };
  const remove = () => attempt(async () => {
    // Leave first, so the page does not ask for a conversation that is already gone.
    if (current) onOpen(null);
    await api("DELETE", `/conversations/${item.id}`).catch((error) => {
      if (current) onOpen(item.id);
      throw error;
    });
  });

  if (title !== null) {
    return (
      <li>
        <input className="rename" aria-label="Conversation title" autoFocus value={title}
          maxLength={120} onFocus={(e) => e.target.select()}
          onChange={(e) => setTitle(e.target.value)} onBlur={rename}
          onKeyDown={(e) => {
            if (e.key === "Enter") rename();
            if (e.key === "Escape") setTitle(null);
          }} />
      </li>
    );
  }
  return (
    <li className={`row ${current ? "current" : ""}`}>
      <a href={`/c/${item.id}`} aria-current={current ? "page" : undefined}
        onClick={(e) => {
          if (e.metaKey || e.ctrlKey || e.shiftKey) return;
          e.preventDefault();
          onOpen(item.id);
        }}>
        {item.active_image_id
          ? <img src={thumbUrl(item.active_image_id)} alt="" loading="lazy" />
          : <span className="no-thumb"><ImageIcon size={14} /></span>}
        <span className="row-title">{item.title}</span>
      </a>
      <Popover label={`Options for ${item.title}`} align="right"
        button={<MoreHorizontal size={16} />}>
        {(close) => (
          <div className="menu">
            <button type="button" onClick={() => setTitle(item.title)}>
              <Pencil size={15} />Rename
            </button>
            <button type="button" className="danger-text"
              onClick={() => { close(); setDeleting(true); }}>
              <Trash2 size={15} />Delete
            </button>
          </div>
        )}
      </Popover>
      {deleting && (
        <Confirm title="Delete this conversation?" action="Delete"
          text="Its photos and every version are removed from this Mac. This cannot be undone."
          onConfirm={remove} onClose={() => setDeleting(false)} />
      )}
    </li>
  );
}
