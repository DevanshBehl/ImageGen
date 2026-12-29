import { ChevronDown, X } from "lucide-react";
import {
  createContext, useCallback, useContext, useEffect, useId, useRef, useState,
  type ButtonHTMLAttributes, type ReactNode, type SelectHTMLAttributes,
} from "react";

export const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Plays the closing animation (see .closing in style.css), then runs the callback. */
function useClosing(ms: number): [boolean, (then: () => void) => void] {
  const [closing, setClosing] = useState(false);
  const timer = useRef(0);
  useEffect(() => () => clearTimeout(timer.current), []);
  return [closing, useCallback((then) => {
    if (timer.current) return;
    setClosing(true);
    timer.current = window.setTimeout(() => {
      timer.current = 0;
      setClosing(false);
      then();
    }, calm() ? 0 : ms);
  }, [ms])];
}

export function IconButton(
  { label, tip = "top", children, className = "", ...rest }:
  { label: string; tip?: "top" | "bottom" | "left"; children: ReactNode }
  & ButtonHTMLAttributes<HTMLButtonElement>,
) {
  return (
    <button type="button" className={`icon-button ${className}`} aria-label={label}
      data-tip={label} data-side={tip} {...rest}>
      {children}
    </button>
  );
}

const DialogClose = createContext<(then?: () => void) => void>(() => {});
/** Closes the surrounding dialog with its animation; optionally does something afterwards. */
export const useDialogClose = () => useContext(DialogClose);

/** A native modal dialog: it traps focus, closes with Escape and gives focus back. */
export function Dialog(
  { title, onClose, children, className = "", bare = false }:
  { title: string; onClose: () => void; children: ReactNode; className?: string; bare?: boolean },
) {
  const ref = useRef<HTMLDialogElement>(null);
  const heading = useId();
  const [closing, leave] = useClosing(160);
  const close = useCallback((then?: () => void) =>
    leave(() => { onClose(); then?.(); }), [leave, onClose]);
  useEffect(() => {
    const dialog = ref.current!;
    if (!dialog.open) dialog.showModal();
  }, []);
  return (
    <dialog ref={ref} className={`dialog ${className} ${closing ? "closing" : ""}`}
      aria-labelledby={heading}
      onCancel={(e) => { e.preventDefault(); if (e.target === ref.current) close(); }}
      onMouseDown={(e) => { if (e.target === ref.current) close(); }}>
      <DialogClose.Provider value={close}>
        {bare ? <h2 id={heading} className="sr-only">{title}</h2> : (
          <header className="dialog-head">
            <h2 id={heading}>{title}</h2>
            <IconButton label="Close" tip="left" onClick={() => close()}><X size={18} /></IconButton>
          </header>
        )}
        {children}
      </DialogClose.Provider>
    </dialog>
  );
}

export function Confirm(
  { title, text, action, onConfirm, onClose }:
  { title: string; text: string; action: string; onConfirm: () => void; onClose: () => void },
) {
  return (
    <Dialog title={title} onClose={onClose} className="small">
      <ConfirmBody text={text} action={action} onConfirm={onConfirm} />
    </Dialog>
  );
}

function ConfirmBody(
  { text, action, onConfirm }: { text: string; action: string; onConfirm: () => void },
) {
  const close = useDialogClose();
  return (
    <>
      <p className="muted">{text}</p>
      <footer className="dialog-actions">
        <button type="button" className="button" onClick={() => close()}>Cancel</button>
        <button type="button" className="button danger" onClick={() => close(onConfirm)}>{action}</button>
      </footer>
    </>
  );
}

/** A button that opens a small panel, closed by a choice, an outside click or Escape. */
export function Popover(
  { button, label, children, align = "left", up = false, className = "" }:
  { button: ReactNode; label: string; children: (close: () => void) => ReactNode;
    align?: "left" | "right"; up?: boolean; className?: string },
) {
  const [open, setOpen] = useState(false);
  const [closing, leave] = useClosing(110);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const hide = useCallback(() => leave(() => setOpen(false)), [leave]);
  useEffect(() => {
    if (!open) return;
    const outside = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) hide();
    };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open, hide]);
  const close = () => {
    hide();
    trigger.current?.focus();
  };
  return (
    <div className={`popover-root ${className}`} ref={root}
      onKeyDown={(e) => { if (e.key === "Escape" && open) { e.stopPropagation(); close(); } }}>
      <button ref={trigger} type="button" className="popover-trigger"
        aria-expanded={open && !closing} aria-label={label}
        onClick={() => (open ? hide() : setOpen(true))}>{button}</button>
      {open && (
        <div className={`popover ${align} ${up ? "up" : ""} ${closing ? "closing" : ""}`}>
          {children(close)}
        </div>
      )}
    </div>
  );
}

export function Select(props: SelectHTMLAttributes<HTMLSelectElement>) {
  return <span className="select"><select {...props} /><ChevronDown size={15} /></span>;
}
