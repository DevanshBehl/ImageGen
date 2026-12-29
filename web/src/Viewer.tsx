import { ChevronLeft, ChevronRight, Columns2, Download, Maximize, Minus, Plus, X } from "lucide-react";
import { useEffect, useRef, useState, type PointerEvent } from "react";
import { downloadUrl, fileUrl, thumbUrl, type ConversationDetail } from "./api";
import { imageNames } from "./format";
import { Dialog, IconButton, useDialogClose } from "./ui";

const clamp = (n: number, low: number, high: number) => Math.min(high, Math.max(low, n));

interface Props {
  conversation: ConversationDetail;
  imageId: string;
  compare: boolean;
  onChange: (id: string, compare: boolean) => void;
  onClose: () => void;
}

export function Viewer(props: Props) {
  const name = imageNames(props.conversation.images).get(props.imageId) ?? "Image";
  return <Dialog title={name} onClose={props.onClose} className="viewer" bare><Body {...props} /></Dialog>;
}

function Body({ conversation, imageId, compare, onChange, onClose }: Props) {
  const close = useDialogClose();
  // A reference opens on its own; it is not a step in the version history.
  const images = conversation.images.filter((i) =>
    !i.deleted_at && (i.kind !== "reference" || i.id === imageId));
  const names = imageNames(conversation.images);
  const index = images.findIndex((i) => i.id === imageId);
  const image = images[index];
  const parent = images.find((i) => i.id === image?.parent_id);
  const comparing = compare && !!parent;

  const stage = useRef<HTMLDivElement>(null);
  const [area, setArea] = useState({ width: 0, height: 0 });
  // zoom is relative to the fitted size; null-like reset is zoom 1 at the centre.
  const [view, setView] = useState({ zoom: 1, x: 0, y: 0 });
  const [split, setSplit] = useState(50);
  // Buttons glide; the wheel and dragging follow the hand directly.
  const [glide, setGlide] = useState(false);
  const canvas = useRef<HTMLDivElement>(null);
  const drag = useRef<{ x: number; y: number } | null>(null);

  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setArea(entry!.contentRect));
    observer.observe(stage.current!);
    return () => observer.disconnect();
  }, []);
  useEffect(() => { setGlide(false); setView({ zoom: 1, x: 0, y: 0 }); setSplit(50); }, [imageId, compare]);
  useEffect(() => { if (!image) onClose(); }, [image, onClose]);

  const fit = image && area.width
    ? Math.min(area.width / image.width, area.height / image.height, 1) : 0;
  const width = (image?.width ?? 0) * fit;
  const height = (image?.height ?? 0) * fit;
  // Actual size means one image pixel per CSS pixel.
  const actual = fit ? 1 / fit : 1;
  const most = Math.max(actual * 4, 4);

  const zoomTo = (next: number, px = 0, py = 0) => setView((v) => {
    const zoom = clamp(next, 1, most);
    const ratio = zoom / v.zoom;
    return limit({ zoom, x: px - (px - v.x) * ratio, y: py - (py - v.y) * ratio });
  });
  const glideTo = (zoom: number) => {
    setGlide(true);
    if (zoom <= 1) setView({ zoom: 1, x: 0, y: 0 });
    else zoomTo(zoom);
  };
  const limit = (v: typeof view) => {
    const x = Math.max(0, (width * v.zoom - area.width) / 2);
    const y = Math.max(0, (height * v.zoom - area.height) / 2);
    return { zoom: v.zoom, x: clamp(v.x, -x, x), y: clamp(v.y, -y, y) };
  };

  const zoomRef = useRef(zoomTo);
  zoomRef.current = zoomTo;
  const zoomNow = useRef(view.zoom);
  zoomNow.current = view.zoom;
  useEffect(() => {
    // React's wheel listener is passive and could not stop the page from scrolling.
    const el = stage.current!;
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      setGlide(false);
      const box = el.getBoundingClientRect();
      zoomRef.current(zoomNow.current * Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.002)),
        e.clientX - box.left - box.width / 2, e.clientY - box.top - box.height / 2);
    };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => el.removeEventListener("wheel", wheel);
  }, []);

  if (!image) return null;
  const go = (offset: number) => {
    const next = images[index + offset];
    if (next) onChange(next.id, compare);
  };
  const pan = {
    onPointerDown(e: PointerEvent<HTMLDivElement>) {
      if (e.button !== 0) return;
      e.currentTarget.setPointerCapture(e.pointerId);
      setGlide(false);
      drag.current = { x: e.clientX - view.x, y: e.clientY - view.y };
    },
    onPointerMove(e: PointerEvent<HTMLDivElement>) {
      const start = drag.current;
      if (start) setView((v) => limit({ ...v, x: e.clientX - start.x, y: e.clientY - start.y }));
    },
    onPointerUp() { drag.current = null; },
    onPointerCancel() { drag.current = null; },
  };

  return (
      <div className="viewer-keys" onKeyDown={(e) => {
        if ((e.target as HTMLElement).tagName === "INPUT") return;
        if (e.key === "ArrowLeft") go(-1);
        if (e.key === "ArrowRight") go(1);
        if (e.key === "+" || e.key === "=") glideTo(view.zoom * 1.4);
        if (e.key === "-") glideTo(view.zoom / 1.4);
        if (e.key === "0") glideTo(1);
      }}>
        <header className="viewer-bar">
          <strong>{names.get(image.id)}</strong>
          <span className="muted">{image.width} × {image.height}</span>
          <span className="spacer" />
          {parent && (
            <button type="button" className="tool" aria-pressed={comparing}
              onClick={() => onChange(image.id, !comparing)}>
              <Columns2 size={16} />Compare with {names.get(parent.id)}
            </button>
          )}
          <a className="icon-button" href={downloadUrl(image.id)} download aria-label="Download"
            data-tip="Download" data-side="bottom"><Download size={18} /></a>
          <IconButton label="Close" tip="left" onClick={() => close()}><X size={20} /></IconButton>
        </header>
        <div ref={stage} className={`stage ${view.zoom > 1 ? "zoomed" : ""}`} {...pan}
          onDoubleClick={() => glideTo(view.zoom > 1 ? 1 : Math.max(actual, 2))}>
          <div ref={canvas} key={image.id} className={`canvas ${glide ? "glide" : ""}`} style={{
            width, height, transform: `translate(${view.x}px, ${view.y}px) scale(${view.zoom})`,
          }}>
            <img src={thumbUrl(image.id)} alt="" aria-hidden draggable={false} />
            <img src={fileUrl(image.id)} alt={names.get(image.id)} draggable={false} />
            {comparing && (
              <>
                <img src={fileUrl(parent.id)} alt={names.get(parent.id)} draggable={false}
                  style={{ clipPath: `inset(0 ${100 - split}% 0 0)` }} />
                <div className="split" style={{ left: `${split}%`, transform: `translateX(-50%) scaleX(${1 / view.zoom})` }}
                  onDoubleClick={(e) => e.stopPropagation()}
                  onPointerDown={(e) => {
                    e.stopPropagation();
                    e.currentTarget.setPointerCapture(e.pointerId);
                  }}
                  onPointerMove={(e) => {
                    if (!e.currentTarget.hasPointerCapture(e.pointerId)) return;
                    const box = canvas.current!.getBoundingClientRect();
                    setSplit(clamp(((e.clientX - box.left) / box.width) * 100, 0, 100));
                  }}>
                  <span style={{ transform: `translate(-50%, -50%) scaleY(${1 / view.zoom})` }}>
                    <ChevronLeft size={14} /><ChevronRight size={14} /></span>
                </div>
              </>
            )}
          </div>
          {index > 0 && (
            <IconButton label="Previous version" className="step left" onClick={() => go(-1)}
              onPointerDown={(e) => e.stopPropagation()}><ChevronLeft size={22} /></IconButton>
          )}
          {index < images.length - 1 && (
            <IconButton label="Next version" className="step right" onClick={() => go(1)}
              onPointerDown={(e) => e.stopPropagation()}><ChevronRight size={22} /></IconButton>
          )}
        </div>
        <footer className="viewer-bar">
          {comparing && (
            <label className="split-control">
              {names.get(parent.id)}
              <input type="range" min={0} max={100} step={0.5} value={split}
                aria-label="Comparison position" onChange={(e) => setSplit(Number(e.target.value))} />
              {names.get(image.id)}
            </label>
          )}
          <span className="spacer" />
          <IconButton label="Zoom out" onClick={() => glideTo(view.zoom / 1.4)}><Minus size={18} /></IconButton>
          <span className="zoom">{Math.round(view.zoom * fit * 100)}%</span>
          <IconButton label="Zoom in" onClick={() => glideTo(view.zoom * 1.4)}><Plus size={18} /></IconButton>
          <button type="button" className="tool" onClick={() => glideTo(actual)}>Actual size</button>
          <IconButton label="Fit to screen" onClick={() => glideTo(1)}>
            <Maximize size={17} />
          </IconButton>
        </footer>
      </div>
  );
}
