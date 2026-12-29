import { ListOrdered, Menu, PanelLeft, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type DragEvent } from "react";
import { api, ApiError, uploadImage, type Conversation } from "./api";
import { Composer } from "./Composer";
import { Pair } from "./Pair";
import { Paused, Queue } from "./Queue";
import { Settings } from "./Settings";
import { Sidebar } from "./Sidebar";
import {
  attempt, client, dismissToast, notify, useConnected, useConversation, useHost, useLiveUpdates,
  useMe, useQueue, useRoute, useToast,
} from "./state";
import { Thread } from "./Thread";
import { IconButton } from "./ui";
import { Viewer } from "./Viewer";

const TYPES = ["image/png", "image/jpeg", "image/webp"];
const IDEAS: [string, string][] = [
  ["Replace clothing", "Replace the top with a white linen shirt."],
  ["Change the background", "Replace the background with a modern hotel lobby."],
  ["Improve the lighting", "Make the lighting softer and more even, and keep it natural."],
  ["Restore an old photo", "Repair scratches and fading in this old photograph."],
];

export function App() {
  const me = useMe();
  if (me.error instanceof ApiError && me.error.status === 401) return <Pair />;
  if (me.isPending) return <div className="loading" role="status"><span className="sr-only">Loading</span></div>;
  if (!me.data) {
    return (
      <main className="pair"><div>
        <h1>The Mac is not reachable</h1>
        <p className="muted">Start VEYRA on the Mac. This page connects again by itself.</p>
      </div></main>
    );
  }
  return <Main />;
}

function useNarrow() {
  const query = "(max-width: 820px)";
  const [narrow, setNarrow] = useState(() => matchMedia(query).matches);
  useEffect(() => {
    const media = matchMedia(query);
    const update = () => setNarrow(media.matches);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);
  return narrow;
}

function Main() {
  useLiveUpdates();
  const [current, open] = useRoute();
  const { data: conversation, error } = useConversation(current);
  const { data: host } = useHost();
  const { data: queue = [] } = useQueue();
  const connected = useConnected();
  const toast = useToast();
  const [panel, setPanel] = useState<"queue" | "settings" | null>(null);
  const [drawer, setDrawer] = useState(false);
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("sidebar") === "hidden");
  const narrow = useNarrow();
  const toggleSidebar = useCallback(() => {
    if (narrow) return setDrawer((d) => !d);
    setCollapsed((c) => {
      localStorage.setItem("sidebar", c ? "shown" : "hidden");
      return !c;
    });
  }, [narrow]);
  const [view, setView] = useState<{ id: string; compare: boolean } | null>(null);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [upload, setUpload] = useState<{ to: string; fraction: number } | null>(null);
  const [dragging, setDragging] = useState(false);
  const [references, setReferences] = useState<Record<string, string | null>>({});
  const pickKind = useRef<"original" | "reference">("original");
  const picker = useRef<HTMLInputElement>(null);
  const draftKey = current ?? "new";

  const go = (id: string | null) => {
    open(id);
    setDrawer(false);
    setView(null);
  };

  const addPhoto = async (files: Iterable<File>, kind: "original" | "reference" = "original") => {
    const [file, ...others] = files;
    if (!file || upload) return;
    if (others.length) return notify("Add one photo at a time.");
    if (!TYPES.includes(file.type)) return notify("Choose a PNG, JPEG or WebP image.");
    await attempt(async () => {
      let id = current;
      setUpload({ to: draftKey, fraction: 0 });
      let created: string | null = null;
      try {
        if (!id) {
          id = created = (await api<Conversation>("POST", "/conversations")).id;
        }
        const target = id;
        const image = await uploadImage(target, file, (fraction) =>
          setUpload((u) => u && { ...u, fraction }), kind);
        if (kind === "reference") setReferences((r) => ({ ...r, [target]: image.id }));
        await client.invalidateQueries({ queryKey: ["conversation", target] });
        if (created) {
          setDrafts((d) => ({ ...d, new: "", [target]: d.new ?? "" }));
          go(target);
        }
      } catch (e) {
        // Do not leave an empty conversation behind when the photo was refused.
        if (created) await api("DELETE", `/conversations/${created}`).catch(() => {});
        throw e;
      } finally {
        setUpload(null);
      }
    });
  };
  const goRef = useRef(go);
  goRef.current = go;
  useEffect(() => {
    const shortcut = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.shiftKey && e.key.toLowerCase() === "o") {
        e.preventDefault();
        goRef.current(null);
      }
    };
    addEventListener("keydown", shortcut);
    return () => removeEventListener("keydown", shortcut);
  }, []);
  const add = useRef(addPhoto);
  add.current = addPhoto;

  useEffect(() => {
    const paste = (e: ClipboardEvent) => {
      const files = [...(e.clipboardData?.files ?? [])];
      if (files.length) {
        e.preventDefault();
        void add.current(files);
      }
    };
    addEventListener("paste", paste);
    return () => removeEventListener("paste", paste);
  }, []);
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(dismissToast, 8000);
    return () => clearTimeout(timer);
  }, [toast]);
  useEffect(() => {
    document.title = conversation && current ? `${conversation.title} - VEYRA` : "VEYRA";
  }, [conversation, current]);

  const hasFiles = (e: DragEvent) => e.dataTransfer.types.includes("Files");
  const closeView = useCallback(() => setView(null), []);
  const composer = (
    <Composer key={draftKey} conversation={current ? conversation ?? null : null}
      upload={upload?.to === draftKey ? upload.fraction : null}
      draft={drafts[draftKey] ?? ""} reference={references[draftKey] ?? null}
      onReference={(id) => setReferences((r) => ({ ...r, [draftKey]: id }))}
      onPickImage={(kind) => { pickKind.current = kind; picker.current?.click(); }}
      onDraft={(text) => setDrafts((d) => ({ ...d, [draftKey]: text }))} />
  );

  return (
    <div className={`app ${drawer ? "drawer-open" : ""} ${collapsed ? "collapsed" : ""}`}
      onDragOver={(e) => { if (hasFiles(e)) { e.preventDefault(); setDragging(true); } }}
      onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setDragging(false); }}
      onDrop={(e) => {
        if (!hasFiles(e)) return;
        e.preventDefault();
        setDragging(false);
        void addPhoto(e.dataTransfer.files);
      }}>
      <Sidebar current={current} onOpen={go} hidden={narrow ? !drawer : collapsed}
        onHide={toggleSidebar}
        onSettings={() => { setPanel("settings"); setDrawer(false); }} />
      <button type="button" className="scrim" aria-label="Close the conversation list"
        tabIndex={drawer ? 0 : -1} onClick={() => setDrawer(false)} />
      <main className="workspace">
        <header className="topbar">
          <IconButton label="Conversations" className="menu-button" onClick={() => setDrawer(true)}>
            <Menu size={19} />
          </IconButton>
          {collapsed && !narrow && (
            <IconButton label="Show the sidebar" tip="bottom" onClick={toggleSidebar}>
              <PanelLeft size={18} /></IconButton>
          )}
          <h1 key={conversation?.title} className="swap">{current ? conversation?.title : ""}</h1>
          <button type="button" className="tool" onClick={() => setPanel("queue")}>
            <ListOrdered size={17} />Queue{queue.length > 0 && <span className="count">{queue.length}</span>}
          </button>
        </header>
        {!connected && <div className="banner" role="status">
          <div><strong>Not connected to the Mac</strong>
            <span className="muted">What you see may be out of date. Trying again.</span></div>
        </div>}
        {connected && host?.state === "paused" && <Paused problem={host.problem} />}
        {current ? (
          <>
            {conversation ? (
              <Thread key={conversation.id} conversation={conversation}
                onView={(id, compare = false) => setView({ id, compare })}
                onReuse={(text) => {
                  setDrafts((d) => ({ ...d, [draftKey]: text }));
                  document.querySelector<HTMLTextAreaElement>(".composer textarea")?.focus();
                }} />
            ) : (
              <div className="scroll-area">
                {error && <p className="empty">{error instanceof ApiError && error.status === 404
                  ? "This conversation no longer exists." : error.message}</p>}
              </div>
            )}
            {conversation && <div className="dock">{composer}</div>}
          </>
        ) : (
          <div className="welcome">
            <h2>What would you like to change?</h2>
            <p className="muted">Add a photo and describe the edit. Everything runs on this Mac.</p>
            {composer}
            <div className="ideas">
              {IDEAS.map(([label, text]) => (
                <button key={label} type="button" className="chip"
                  onClick={() => setDrafts((d) => ({ ...d, new: text }))}>{label}</button>
              ))}
            </div>
          </div>
        )}
      </main>
      <input ref={picker} type="file" accept={TYPES.join(",")} hidden onChange={(e) => {
        const files = [...(e.target.files ?? [])];
        e.target.value = "";
        void addPhoto(files, pickKind.current);
      }} />
      {dragging && <div className="drop">Drop a photo to add it</div>}
      {panel === "queue" && <Queue onOpen={go} onClose={() => setPanel(null)} />}
      {panel === "settings" && <Settings onClose={() => setPanel(null)} />}
      {view && conversation && (
        <Viewer conversation={conversation} imageId={view.id} compare={view.compare}
          onChange={(id, compare) => setView({ id, compare })} onClose={closeView} />
      )}
      {toast && (
        <div className="toast" role="alert" key={toast.id}>{toast.text}
          <IconButton label="Dismiss" onClick={dismissToast}><X size={16} /></IconButton>
        </div>
      )}
    </div>
  );
}
