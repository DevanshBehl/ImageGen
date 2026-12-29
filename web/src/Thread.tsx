import {
  ArrowDown, Brush, Check, Columns2, Copy, CornerDownLeft, CornerUpLeft, Download, MoreHorizontal,
  RefreshCw, Shuffle, Trash2,
} from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  api, downloadUrl, fileUrl, requestKey, thumbUrl, type ConversationDetail, type Image, type Job,
} from "./api";
import { PRESERVATION } from "./Composer";
import { bytes, dateTime, duration, imageNames, secondsLeft, timeLeft } from "./format";
import { attempt, client, useHost, useHostClock, useQueue } from "./state";
import { calm, Confirm, IconButton, Popover } from "./ui";

const STAGES: Record<string, string> = {
  preparing: "Loading the models", reading: "Reading the photo and instruction",
  generating: "Generating", finishing: "Saving the result",
};
type View = (id: string, compare?: boolean) => void;

export function Progress({ job }: { job: Job }) {
  const { data: host } = useHost();
  const { data: queue = [] } = useQueue();
  const now = useHostClock(job.status === "running");
  if (job.status === "queued") {
    const ahead = queue.findIndex((j) => j.id === job.id);
    const waiting = ahead <= 0 && host?.state === "waiting_for_memory";
    return (
      <div className="status">
        <strong role="status">{waiting ? "Waiting for memory" : "Queued"}</strong>
        <span className="muted">
          {waiting ? host.problem : ahead > 0 ? `${ahead} ahead of this one` : "Next to start"}
        </span>
      </div>
    );
  }
  const estimate = host?.profiles.find((p) => p.id === job.profile)?.estimated_seconds ?? 0;
  const left = secondsLeft(job, now, estimate);
  const counted = job.stage === "generating" && job.step !== null && job.total_steps !== null;
  const label = job.cancel_requested
    ? "Stopping after the current step" : STAGES[job.stage ?? "preparing"]!;
  return (
    <div className="status">
      <strong role="status"><span key={label} className="swap">{label}</span></strong>
      {counted && (
        <span className="bar" role="progressbar" aria-label="Steps completed" aria-valuemin={0}
          aria-valuemax={job.total_steps!} aria-valuenow={job.step!}>
          <i style={{ transform: `scaleX(${job.step! / job.total_steps!})` }} />
        </span>
      )}
      {!job.cancel_requested && (
        <span className="muted">
          {counted && `Step ${job.step} of ${job.total_steps}. `}
          {left > 0 ? timeLeft(left) : "Almost done"}
        </span>
      )}
    </div>
  );
}

export function cancelJob(id: string) {
  return attempt(() => api("POST", `/jobs/${id}/cancel`));
}

export function Thread(
  { conversation, onView, onReuse }:
  { conversation: ConversationDetail; onView: View; onReuse: (text: string) => void },
) {
  const names = imageNames(conversation.images);
  const byId = new Map(conversation.images.map((i) => [i.id, i]));
  const results = new Map(conversation.images.filter((i) => i.job_id).map((i) => [i.job_id!, i]));
  const entries = [
    ...conversation.images.filter((i) => i.kind === "original")
      .map((image) => ({ id: image.id, at: image.created_at, image, job: null })),
    ...conversation.jobs.map((job) => ({ id: job.id, at: job.created_at, image: null, job })),
  ].sort((a, b) => a.at - b.at);

  // Only turns that arrive while the conversation is open are animated in.
  const [present] = useState(() => new Set(entries.map((e) => e.id)));
  const turn = (id: string) => `turn ${present.has(id) ? "" : "enter"}`;

  const scroller = useRef<HTMLDivElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const near = useRef(true);
  const [away, setAway] = useState(false);
  const count = useRef(0);

  useEffect(() => {
    const observer = new IntersectionObserver(([entry]) => {
      near.current = entry!.isIntersecting;
      setAway(!entry!.isIntersecting);
    }, { root: scroller.current, rootMargin: "0px 0px 160px" });
    observer.observe(end.current!);
    return () => observer.disconnect();
  }, []);

  const toEnd = (smooth: boolean) => {
    const el = scroller.current!;
    el.scrollTo({ top: el.scrollHeight, behavior: smooth && !calm() ? "smooth" : "instant" });
  };
  const state = `${results.size}/${conversation.jobs.map((j) => j.status).join()}`;
  useLayoutEffect(() => {
    const added = entries.length > count.current;
    const opening = count.current === 0;
    count.current = entries.length;
    // Follow new turns and results, but never pull the page away from someone reading above.
    if (opening) toEnd(false);
    else if (added || near.current) toEnd(true);
  }, [entries.length, state]);

  return (
    <div className="scroll-area">
      <div className="scroll" ref={scroller}>
        <div className="thread">
          {entries.map(({ id, image, job }) => image ? (
            <article key={id} className={`${turn(id)} upload`}>
              <Picture image={image} name={names.get(id)!} onView={() => onView(id)} />
              <p className="caption">{names.get(id)}, {image.width} × {image.height}</p>
            </article>
          ) : (
            <article key={id} className={turn(id)}>
              <div className="instruction">
                <SourceTag image={byId.get(job!.source_image_id)}
                  name={names.get(job!.source_image_id)} onView={onView} />
                {job!.reference_ids?.map((ref) => (
                  <SourceTag key={ref} image={byId.get(ref)} name={names.get(ref)} onView={onView}
                    word="With" />
                ))}
                {job!.mask_id && (
                  <span className="source-tag"><Brush size={14} />Limited to a painted area</span>
                )}
                <p>{job!.prompt}</p>
                <div className="instruction-tools">
                  <CopyButton text={job!.prompt} />
                  <IconButton label="Use again" onClick={() => onReuse(job!.prompt)}>
                    <CornerDownLeft size={15} /></IconButton>
                </div>
              </div>
              <Outcome job={job!} image={results.get(id)} source={byId.get(job!.source_image_id)}
                names={names} conversation={conversation} onView={onView} />
            </article>
          ))}
          <div ref={end} />
        </div>
      </div>
      <button type="button" className={`to-end ${away ? "shown" : ""}`} aria-label="Go to the latest"
        tabIndex={away ? 0 : -1} aria-hidden={!away} onClick={() => toEnd(true)}>
        <ArrowDown size={17} />
      </button>
    </div>
  );
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(false), 1600);
    return () => clearTimeout(timer);
  }, [copied]);
  return (
    <IconButton label={copied ? "Copied" : "Copy"} className={copied ? "done" : ""}
      onClick={() => attempt(async () => {
        await navigator.clipboard.writeText(text);
        setCopied(true);
      })}>
      <span key={String(copied)} className="pop">{copied ? <Check size={15} /> : <Copy size={15} />}</span>
    </IconButton>
  );
}

function SourceTag(
  { image, name, onView, word = "From" }:
  { image: Image | undefined; name: string | undefined; onView: View; word?: string },
) {
  if (!image) return null;
  if (image.deleted_at) return <span className="source-tag">{word} {name} (deleted)</span>;
  return (
    <button type="button" className="source-tag" onClick={() => onView(image.id)}>
      <img src={thumbUrl(image.id)} alt="" />{word} {name}
    </button>
  );
}

/** Sized before anything loads, so the page does not jump and scrolling lands in the right place. */
function frame(width: number, height: number, tallest: string) {
  const ratio = width / height;
  return { aspectRatio: ratio, width: `min(100%, ${Math.round(width)}px, calc(${tallest} * ${ratio}))` };
}
const RESULT = "min(62vh, 640px)";

/** Shows the small preview at once and fades the full image in over it. */
function Picture({ image, name, onView }: { image: Image; name: string; onView: () => void }) {
  const [loaded, setLoaded] = useState(false);
  if (image.deleted_at) return <div className="deleted">{name} was deleted</div>;
  const result = image.kind === "generated";
  return (
    <button type="button" className="picture" aria-label={`Open ${name}`} onClick={onView}
      style={frame(image.width, image.height, result ? RESULT : "260px")}>
      {result && <img className="preview" src={thumbUrl(image.id)} alt="" aria-hidden />}
      <img className={`full ${loaded ? "loaded" : ""}`} alt={name} decoding="async"
        src={result ? fileUrl(image.id) : thumbUrl(image.id)}
        ref={(el) => { if (el?.complete && el.naturalWidth) setLoaded(true); }}
        onLoad={() => setLoaded(true)} />
    </button>
  );
}

/** Holds the result's place while it is made. The light sweep runs once per finished step: it
    shows real progress, and it leaves the GPU to the model in between. */
function making(job: Job, source: Image) {
  const root = Math.sqrt(source.width / source.height);
  const { resolution } = job.settings;
  return frame(resolution * root, resolution / root, RESULT);
}

function Canvas({ job, source }: { job: Job; source: Image | undefined }) {
  if (!source || source.deleted_at) return null;
  return (
    <div className="making" style={making(job, source)} aria-hidden>
      <img src={thumbUrl(source.id)} alt="" />
      <i key={`${job.stage}/${job.step}`} />
    </div>
  );
}

function Outcome(
  { job, image, source, names, conversation, onView }:
  { job: Job; image: Image | undefined; source: Image | undefined; names: Map<string, string>;
    conversation: ConversationDetail; onView: View },
) {
  const [deleting, setDeleting] = useState(false);
  const refresh = () => client.invalidateQueries({ queryKey: ["conversation", conversation.id] });
  const again = (new_seed: boolean) => attempt(async () => {
    await api("POST", `/jobs/${job.id}/retry`, { client_key: requestKey(), new_seed });
    await refresh();
  });

  // A completed job can arrive a moment before its image; keep the place until it does.
  if (job.status === "running" || (job.status === "completed" && !image)) {
    return (
      <div className="outcome">
        <Canvas job={job} source={source} />
        <div className="making-status" style={source && { width: making(job, source).width }}>
          <Progress job={job} />
          <button type="button" className="button"
            disabled={job.cancel_requested || job.status !== "running"}
            onClick={() => cancelJob(job.id)}>Stop</button>
        </div>
      </div>
    );
  }
  if (job.status === "queued") {
    return (
      <div className="outcome pending">
        <Progress job={job} />
        <button type="button" className="button" onClick={() => cancelJob(job.id)}>Cancel</button>
      </div>
    );
  }
  if (!image) {
    const text = { cancelled: "Cancelled", interrupted: "Interrupted" }[job.status as string]
      ?? "This edit failed";
    return (
      <div className={`outcome pending ${job.status === "cancelled" ? "" : "problem"}`}>
        <div className="status"><strong>{text}</strong>
          {job.error && <span className="muted">{job.error}</span>}
        </div>
        <button type="button" className="button" onClick={() => again(false)}>
          <RefreshCw size={15} />Try again
        </button>
      </div>
    );
  }

  const name = names.get(image.id)!;
  const active = conversation.active_image_id === image.id;
  if (image.deleted_at)
    return <div className="outcome"><Picture image={image} name={name} onView={() => {}} /></div>;
  return (
    <div className="outcome">
      <Picture image={image} name={name} onView={() => onView(image.id)} />
      <div className="actions" style={{ width: frame(image.width, image.height, RESULT).width }}>
        <span className="version">{name}</span>
        {active ? <span className="current-tag swap">Editing this version</span> : (
          <button type="button" className="tool" onClick={() => attempt(async () => {
            await api("PATCH", `/conversations/${conversation.id}`, { active_image_id: image.id });
            await refresh();
          })}><CornerUpLeft size={16} />Edit from here</button>
        )}
        <span className="spacer" />
        {source && !source.deleted_at && (
          <IconButton label={`Compare with ${names.get(source.id)}`}
            onClick={() => onView(image.id, true)}><Columns2 size={17} /></IconButton>
        )}
        <a className="icon-button" href={downloadUrl(image.id)} download
          aria-label={`Download ${name}`} data-tip="Download" data-side="top"><Download size={17} /></a>
        <Popover align="right" up label={`More for ${name}`} button={<MoreHorizontal size={17} />}>
          {(close) => (
            <div className="menu">
              <button type="button" onClick={() => { close(); void again(true); }}>
                <Shuffle size={15} />Create a variation
              </button>
              <button type="button" className="danger-text"
                onClick={() => { close(); setDeleting(true); }}>
                <Trash2 size={15} />Delete this version
              </button>
            </div>
          )}
        </Popover>
      </div>
      <details>
        <summary>Details</summary>
        <dl>
          <dt>Size</dt><dd>{image.width} × {image.height}, {bytes(image.bytes)}</dd>
          <dt>Quality</dt><dd>{job.settings.steps} steps, about {job.settings.resolution} px</dd>
          <dt>Preservation</dt><dd>{PRESERVATION[job.preservation][0]}</dd>
          <dt>Time taken</dt><dd>{duration((job.finished_at! - job.started_at!) / 1000)}</dd>
          <dt>Finished</dt><dd>{dateTime(job.finished_at!)}</dd>
          <dt>Seed</dt><dd>{job.seed}</dd>
        </dl>
      </details>
      {deleting && (
        <Confirm title={`Delete ${name}?`} action="Delete"
          text="The image file is removed from this Mac. Other versions are kept."
          onClose={() => setDeleting(false)}
          onConfirm={() => attempt(async () => {
            await api("DELETE", `/images/${image.id}`);
            await refresh();
          })} />
      )}
    </div>
  );
}
