import { Brush, Contrast, Eraser, Minus, Plus, Trash2, Undo2, X } from "lucide-react";
import { useEffect, useRef, useState, type PointerEvent } from "react";
import { fileUrl, type Image } from "./api";
import { notify } from "./state";
import { Dialog, IconButton } from "./ui";

export type MaskMode = "change" | "protect";
const MAX_SIDE = 2048;
const COLOR = "#10a37f";

/** Paint an area on an image. The result is a PNG: white may change, black is kept. */
export function MaskEditor(
  { image, name, onDone, onClose }:
  { image: Image; name: string; onDone: (mask: Blob, mode: MaskMode) => Promise<void>;
    onClose: () => void },
) {
  const scale = Math.min(1, MAX_SIDE / Math.max(image.width, image.height));
  const width = Math.round(image.width * scale);
  const height = Math.round(image.height * scale);

  const canvas = useRef<HTMLCanvasElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const cursor = useRef<HTMLElement>(null);
  const last = useRef<{ x: number; y: number } | null>(null);
  const history = useRef<ImageData[]>([]);
  const [tool, setTool] = useState<"brush" | "eraser">("brush");
  const [mode, setMode] = useState<MaskMode>("change");
  const [size, setSize] = useState(60);
  const [undos, setUndos] = useState(0);
  const [busy, setBusy] = useState(false);
  const [fit, setFit] = useState(0);
  const [view, setView] = useState({ zoom: 1, x: 0, y: 0 });

  useEffect(() => {
    const el = stage.current!;
    const observer = new ResizeObserver(() => setFit(
      Math.min((el.clientWidth - 32) / image.width, (el.clientHeight - 32) / image.height)));
    observer.observe(el);
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      setView((v) => e.ctrlKey || e.metaKey
        ? { ...v, zoom: Math.min(12, Math.max(1, v.zoom * Math.exp(-e.deltaY * 0.01))) }
        : { ...v, x: v.x - e.deltaX, y: v.y - e.deltaY });
    };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => { observer.disconnect(); el.removeEventListener("wheel", wheel); };
  }, [image]);

  const context = () => canvas.current!.getContext("2d", { willReadFrequently: true })!;
  const remember = () => {
    history.current.push(context().getImageData(0, 0, width, height));
    if (history.current.length > 10) history.current.shift();
    setUndos(history.current.length);
  };
  const undo = () => {
    const previous = history.current.pop();
    if (previous) context().putImageData(previous, 0, 0);
    setUndos(history.current.length);
  };
  const fill = (operation: GlobalCompositeOperation) => {
    remember();
    const c = context();
    c.globalCompositeOperation = operation;
    c.fillStyle = COLOR;
    c.fillRect(0, 0, width, height);
  };

  // The canvas box includes zoom and pan, so this holds at any scale. Brush size is in screen pixels.
  const point = (e: PointerEvent) => {
    const box = canvas.current!.getBoundingClientRect();
    return { x: (e.clientX - box.left) * (width / box.width),
      y: (e.clientY - box.top) * (height / box.height), line: size * (width / box.width) };
  };
  const stroke = (e: PointerEvent) => {
    const { x, y, line } = point(e);
    const from = last.current ?? { x, y };
    const c = context();
    c.globalCompositeOperation = tool === "brush" ? "source-over" : "destination-out";
    c.strokeStyle = COLOR;
    c.lineWidth = line;
    c.lineCap = c.lineJoin = "round";
    c.beginPath();
    c.moveTo(from.x, from.y);
    c.lineTo(x, y);
    c.stroke();
    last.current = { x, y };
  };
  const moveCursor = (e: PointerEvent) => {
    const box = stage.current!.getBoundingClientRect();
    cursor.current!.style.transform =
      `translate(${e.clientX - box.left - size / 2}px, ${e.clientY - box.top - size / 2}px)`;
  };

  const finish = async () => {
    const painted = context().getImageData(0, 0, width, height).data;
    if (!painted.some((v, i) => i % 4 === 3 && v > 127)) return notify("Paint an area first.");
    const output = document.createElement("canvas");
    output.width = width;
    output.height = height;
    const c = output.getContext("2d")!;
    // The painted shape in white or black, over the opposite colour.
    c.drawImage(canvas.current!, 0, 0);
    c.globalCompositeOperation = "source-in";
    c.fillStyle = mode === "change" ? "#fff" : "#000";
    c.fillRect(0, 0, width, height);
    c.globalCompositeOperation = "destination-over";
    c.fillStyle = mode === "change" ? "#000" : "#fff";
    c.fillRect(0, 0, width, height);
    setBusy(true);
    try {
      const blob = await new Promise<Blob | null>((done) => output.toBlob(done, "image/png"));
      if (!blob) throw new Error("The painted area could not be saved.");
      await onDone(blob, mode);
    } catch (error) {
      notify(error);
      setBusy(false);
    }
  };

  const shown = { width: image.width * fit, height: image.height * fit };
  const zoom = (by: number) => setView((v) => {
    const next = Math.min(12, Math.max(1, v.zoom * by));
    return next === 1 ? { zoom: 1, x: 0, y: 0 } : { ...v, zoom: next };
  });

  return (
    <Dialog title={`Paint an area on ${name}`} onClose={onClose} className="viewer" bare>
      <div className="viewer-keys" onKeyDown={(e) => {
        if ((e.metaKey || e.ctrlKey) && e.key === "z") { e.preventDefault(); undo(); return; }
        if (e.metaKey || e.ctrlKey) return;
        if (e.key === "b") setTool("brush");
        if (e.key === "e") setTool("eraser");
        if (e.key === "[") setSize((s) => Math.max(4, s - 8));
        if (e.key === "]") setSize((s) => Math.min(240, s + 8));
      }}>
        <header className="viewer-bar">
          <div className="segmented" role="group" aria-label="What the painted area means">
            <button type="button" aria-pressed={mode === "change"} onClick={() => setMode("change")}>
              Change this area</button>
            <button type="button" aria-pressed={mode === "protect"} onClick={() => setMode("protect")}>
              Protect this area</button>
          </div>
          <span className="muted">{mode === "change"
            ? "Everything else stays as it is" : "For example, paint over the face to keep it"}</span>
          <span className="spacer" />
          <button type="button" className="button primary" disabled={busy} onClick={finish}>
            Use this area</button>
          <IconButton label="Close" onClick={onClose}><X size={20} /></IconButton>
        </header>
        <div ref={stage} className="stage painting"
          onPointerDown={(e) => {
            if (e.button !== 0) return;
            e.currentTarget.setPointerCapture(e.pointerId);
            remember();
            last.current = null;
            stroke(e);
          }}
          onPointerMove={(e) => { moveCursor(e); if (last.current) stroke(e); }}
          onPointerUp={() => { last.current = null; }}
          onPointerCancel={() => { last.current = null; }}>
          <div className="canvas" style={{ ...shown,
            transform: `translate(${view.x}px, ${view.y}px) scale(${view.zoom})` }}>
            <img src={fileUrl(image.id)} alt={name} draggable={false} />
            <canvas ref={canvas} width={width} height={height} aria-label="Painted area" />
          </div>
          <i ref={cursor} className="brush-cursor" style={{ width: size, height: size }} />
        </div>
        <footer className="viewer-bar">
          <button type="button" className="tool" aria-pressed={tool === "brush"}
            onClick={() => setTool("brush")}><Brush size={16} />Brush</button>
          <button type="button" className="tool" aria-pressed={tool === "eraser"}
            onClick={() => setTool("eraser")}><Eraser size={16} />Eraser</button>
          <label className="brush-size">Size
            <input type="range" min={4} max={240} value={size}
              onChange={(e) => setSize(Number(e.target.value))} /></label>
          <span className="spacer" />
          <IconButton label="Undo" disabled={!undos} onClick={undo}><Undo2 size={17} /></IconButton>
          <IconButton label="Invert" onClick={() => fill("source-out")}><Contrast size={17} /></IconButton>
          <IconButton label="Clear" onClick={() => fill("destination-out")}><Trash2 size={17} /></IconButton>
          <IconButton label="Zoom out" onClick={() => zoom(1 / 1.4)}><Minus size={18} /></IconButton>
          <span className="zoom">{Math.round(view.zoom * 100)}%</span>
          <IconButton label="Zoom in" onClick={() => zoom(1.4)}><Plus size={18} /></IconButton>
        </footer>
      </div>
    </Dialog>
  );
}
