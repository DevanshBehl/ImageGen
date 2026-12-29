import { ArrowDown, ArrowUp, X } from "lucide-react";
import { useEffect, useLayoutEffect, useRef } from "react";
import { api, thumbUrl } from "./api";
import { attempt, client, useHost, useQueue } from "./state";
import { cancelJob, Progress } from "./Thread";
import { calm, Dialog, IconButton, useDialogClose } from "./ui";

export function Queue({ onOpen, onClose }: { onOpen: (id: string) => void; onClose: () => void }) {
  return <Dialog title="Queue" onClose={onClose} className="sheet"><List onOpen={onOpen} /></Dialog>;
}

/** Rows slide to their new place when the order changes. */
function useSlide(order: string) {
  const list = useRef<HTMLOListElement>(null);
  const before = useRef(new Map<Element, number>());
  const measure = () => new Map([...list.current!.children]
    .map((el) => [el, (el as HTMLElement).offsetTop]));
  // The first positions exist only once the dialog is open, which is after the first render.
  useEffect(() => {
    const observer = new ResizeObserver(() => { before.current = measure(); });
    observer.observe(list.current!);
    return () => observer.disconnect();
  }, []);
  useLayoutEffect(() => {
    const now = measure();
    if (!calm()) now.forEach((top, el) => {
      const from = before.current.get(el);
      if (from !== undefined && from !== top)
        el.animate([{ transform: `translateY(${from - top}px)` }, { transform: "none" }],
          { duration: 260, easing: "cubic-bezier(.2, .8, .2, 1)" });
    });
    before.current = list.current!.offsetParent ? now : new Map();
  }, [order]);
  return list;
}

function List({ onOpen }: { onOpen: (id: string) => void }) {
  const close = useDialogClose();
  const { data: jobs = [] } = useQueue();
  const { data: host } = useHost();
  const waiting = jobs.filter((j) => j.status === "queued").map((j) => j.id);

  const list = useSlide(jobs.map((j) => j.id).join());

  const move = (index: number, by: number) => attempt(async () => {
    const order = [...waiting];
    [order[index], order[index + by]] = [order[index + by]!, order[index]!];
    await api("PUT", "/queue/order", { job_ids: order })
      .finally(() => client.invalidateQueries({ queryKey: ["queue"] }));
  });

  return (
    <>
      {host?.state === "paused" && <Paused problem={host.problem} />}
      {!jobs.length && <p className="empty">No edits are waiting. They run one at a time.</p>}
      <ol className="queue" ref={list}>
        {jobs.map((job) => {
          const index = waiting.indexOf(job.id);
          return (
            <li key={job.id}>
              <img src={thumbUrl(job.source_image_id)} alt="" />
              <div>
                <button type="button" className="link" aria-description="Open the conversation"
                  onClick={() => close(() => onOpen(job.conversation_id))}>{job.prompt}</button>
                <Progress job={job} />
              </div>
              {index >= 0 && (
                <>
                  <IconButton label="Move earlier" disabled={index === 0}
                    onClick={() => move(index, -1)}><ArrowUp size={16} /></IconButton>
                  <IconButton label="Move later" disabled={index === waiting.length - 1}
                    onClick={() => move(index, 1)}><ArrowDown size={16} /></IconButton>
                </>
              )}
              <IconButton label={index >= 0 ? "Cancel" : "Stop"} disabled={job.cancel_requested}
                onClick={() => cancelJob(job.id)}><X size={16} /></IconButton>
            </li>
          );
        })}
      </ol>
    </>
  );
}

export function Paused({ problem }: { problem: string | null }) {
  return (
    <div className="banner" role="alert">
      <div><strong>The queue is paused</strong><span className="muted">{problem}</span></div>
      <button type="button" className="button"
        onClick={() => attempt(() => api("POST", "/queue/resume"))}>Try again</button>
    </div>
  );
}
