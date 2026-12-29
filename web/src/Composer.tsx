import { ArrowUp, Brush, Check, ChevronDown, ImagePlus, Images, X } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  api, requestKey, thumbUrl, uploadMask, type ConversationDetail, type Preservation, type ProfileId,
} from "./api";
import { duration, imageNames } from "./format";
import { MaskEditor, type MaskMode } from "./MaskEditor";
import { attempt, client, useHost, useSettings } from "./state";
import { IconButton, Popover } from "./ui";

export const PRESERVATION: Record<Preservation, [string, string]> = {
  standard: ["Standard", "Keep whatever the instruction does not mention"],
  strong: ["Strong", "Also name the face, hair, hands, pose and background"],
  off: ["Off", "Send only your own words"],
};

export function Composer(
  { conversation, upload, draft, reference, onDraft, onReference, onPickImage }:
  { conversation: ConversationDetail | null; upload: number | null; draft: string;
    reference: string | null; onDraft: (text: string) => void;
    onReference: (id: string | null) => void;
    onPickImage: (kind: "original" | "reference") => void },
) {
  const { data: host } = useHost();
  const { data: settings } = useSettings();
  const [chosenProfile, setProfile] = useState<ProfileId | null>(null);
  const [chosenPreservation, setPreservation] = useState<Preservation | null>(null);
  const [sending, setSending] = useState(false);
  const canSend = !!draft.trim();
  const [painting, setPainting] = useState(false);
  const [area, setArea] = useState<{ id: string; mode: MaskMode; source: string } | null>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  // Kept until the host confirms, so sending again after a lost reply cannot start a second edit.
  const key = useRef(requestKey());

  const profile = chosenProfile ?? settings?.default_profile;
  const preservation = chosenPreservation ?? settings?.default_preservation;
  const images = conversation?.images.filter((i) => !i.deleted_at && i.kind !== "reference") ?? [];
  const names = imageNames(conversation?.images ?? []);
  const source = images.find((i) => i.id === conversation?.active_image_id);
  const active = host?.profiles.find((p) => p.id === profile);
  // A painted area belongs to one image, so it is dropped when another is chosen.
  const mask = area && area.source === source?.id ? area : null;
  const extra = conversation?.images.find((i) => i.id === reference && !i.deleted_at);
  const ready = !!source && canSend && !sending && upload === null;

  useLayoutEffect(() => {
    const el = box.current!;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 220)}px`;
  }, [draft]);
  useEffect(() => { box.current?.focus(); }, [conversation?.id]);

  const send = async () => {
    if (!ready || !conversation) return;
    setSending(true);
    const done = await attempt(() => api("POST", `/conversations/${conversation.id}/jobs`, {
      client_key: key.current, source_image_id: source.id, prompt: draft, profile, preservation,
      mask_id: mask?.id ?? null, reference_ids: extra ? [extra.id] : [],
    }));
    setSending(false);
    if (done === undefined) return;
    key.current = requestKey();
    onDraft("");
    onReference(null);
    setArea(null);
    void client.invalidateQueries({ queryKey: ["conversation", conversation.id] });
  };

  const useImage = (id: string) => attempt(async () => {
    await api("PATCH", `/conversations/${conversation!.id}`, { active_image_id: id });
    await client.invalidateQueries({ queryKey: ["conversation", conversation!.id] });
  });

  return (
    <div className="composer">
      {(source || upload !== null) && (
        <div className="composer-source">
          {upload !== null ? (
            <span className="uploading">
              Adding photo
              <progress max={1} value={upload} aria-label="Upload progress" />
            </span>
          ) : source && (
            <Popover up label="Choose which version to edit" button={(
              <span className="source-chip">
                <img src={thumbUrl(source.id)} alt="" />
                <span>Editing <strong>{names.get(source.id)}</strong></span>
                <ChevronDown size={14} />
              </span>
            )}>
              {(close) => (
                <div className="version-grid" role="listbox" aria-label="Versions">
                  {images.map((image) => (
                    <button key={image.id} type="button" role="option"
                      aria-selected={image.id === source.id}
                      onClick={() => { close(); void useImage(image.id); }}>
                      <img src={thumbUrl(image.id)} alt="" />
                      {names.get(image.id)}
                    </button>
                  ))}
                </div>
              )}
            </Popover>
          )}
          {extra && (
            <span className="source-chip added">
              <img src={thumbUrl(extra.id)} alt="" />Reference
              <IconButton label="Remove the reference" onClick={() => onReference(null)}><X size={14} /></IconButton>
            </span>
          )}
          {mask && (
            <span className="source-chip added">
              <Brush size={15} />{mask.mode === "change" ? "Only the painted area" : "Painted area protected"}
              <IconButton label="Remove the painted area" onClick={() => setArea(null)}><X size={14} /></IconButton>
            </span>
          )}
        </div>
      )}
      <textarea ref={box} rows={1} value={draft} maxLength={4000} aria-label="Instruction"
        placeholder={source || upload !== null ? "Describe the change" : "Add a photo, then describe the change"}
        onChange={(e) => onDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            void send();
          }
        }} />
      <div className="composer-bar">
        <button type="button" className="tool" aria-label="Add photo" data-tip="Add a photo to edit" data-side="top"
          onClick={() => onPickImage("original")} disabled={upload !== null}>
          <ImagePlus size={17} />{!source && "Add photo"}
        </button>
        {source && (
          <>
            <button type="button" className="tool" aria-label="Add a reference" disabled={upload !== null}
              data-tip="Copy from another photo" data-side="top"
              onClick={() => onPickImage("reference")}><Images size={17} /><span className="wide">Reference</span></button>
            <button type="button" className="tool" aria-label="Paint an area" disabled={upload !== null}
              data-tip="Limit or protect an area" data-side="top" onClick={() => setPainting(true)}>
              <Brush size={17} /><span className="wide">Area</span></button>
          </>
        )}
        <span className="spacer" />
        {active && preservation && (
          <Popover up align="right" label="Quality and preservation" button={(
            <span className="tool">
              {active.label}<span className="muted">{duration(active.estimated_seconds)}</span>
              <ChevronDown size={14} />
            </span>
          )}>
            {(close) => (
              <div className="menu options">
                <h3>Quality</h3>
                {host!.profiles.map((p) => (
                  <button key={p.id} type="button" aria-pressed={p.id === profile}
                    onClick={() => { setProfile(p.id); close(); }}>
                    <span><b>{p.label}</b>
                      <small>{p.steps} steps, about {p.resolution} px, {duration(p.estimated_seconds)}</small>
                    </span>
                    {p.id === profile && <Check size={16} />}
                  </button>
                ))}
                <h3>Preserve the rest</h3>
                {(["standard", "strong", "off"] as const).map((id) => (
                  <button key={id} type="button" aria-pressed={id === preservation}
                    onClick={() => { setPreservation(id); close(); }}>
                    <span><b>{PRESERVATION[id][0]}</b><small>{PRESERVATION[id][1]}</small></span>
                    {id === preservation && <Check size={16} />}
                  </button>
                ))}
              </div>
            )}
          </Popover>
        )}
        <button type="button" className="send" aria-label="Send"
          disabled={!ready} onClick={send}>{sending ? <i className="spinner" /> : <ArrowUp size={18} />}</button>
      </div>
      {painting && source && (
        <MaskEditor image={source} name={names.get(source.id)!} onClose={() => setPainting(false)}
          onDone={async (blob, mode) => {
            const id = await uploadMask(conversation!.id, source.id, blob);
            setArea({ id, mode, source: source.id });
            setPainting(false);
          }} />
      )}
    </div>
  );
}
