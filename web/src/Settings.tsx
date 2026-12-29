import { useState, type ReactNode } from "react";
import { api, type Device, type Settings as Values } from "./api";
import { PRESERVATION } from "./Composer";
import { bytes, dateTime, duration } from "./format";
import { attempt, client, useDevices, useHost, useMe, useSettings } from "./state";
import { Confirm, Dialog, Select } from "./ui";

export function Settings({ onClose }: { onClose: () => void }) {
  const { data: settings } = useSettings();
  const { data: host } = useHost();
  const { data: devices = [] } = useDevices();
  const { data: me } = useMe();
  const [code, setCode] = useState<string | null>(null);
  const [revoking, setRevoking] = useState<Device | null>(null);

  const save = (change: Partial<Values>) => attempt(async () => {
    client.setQueryData(["settings"], await api<Values>("PATCH", "/settings", change));
  });
  if (!settings || !host) return null;

  return (
    <Dialog title="Settings" onClose={onClose} className="panel">
      <section>
        <h3>New edits</h3>
        <Field name="Quality" help="Time is measured from your own edits once there are some.">
          <Select value={settings.default_profile}
            onChange={(e) => save({ default_profile: e.target.value as Values["default_profile"] })}>
            {host.profiles.map((p) => (
              <option key={p.id} value={p.id}>{p.label} ({duration(p.estimated_seconds)})</option>
            ))}
          </Select>
        </Field>
        <Field name="Preserve the rest" help={PRESERVATION[settings.default_preservation][1]}>
          <Select value={settings.default_preservation} onChange={(e) =>
            save({ default_preservation: e.target.value as Values["default_preservation"] })}>
            {Object.entries(PRESERVATION).map(([id, [label]]) => (
              <option key={id} value={id}>{label}</option>
            ))}
          </Select>
        </Field>
      </section>
      <section>
        <h3>Memory</h3>
        <Field name="Unload the models when idle"
          help="Frees about 10 GB. The next edit loads them again.">
          <Select value={settings.idle_unload_minutes}
            onChange={(e) => save({ idle_unload_minutes: Number(e.target.value) })}>
            {[...new Set([2, 5, 10, 30, 60, settings.idle_unload_minutes])].sort((a, b) => a - b)
              .map((m) => <option key={m} value={m}>After {m} minutes</option>)}
          </Select>
        </Field>
        <Field name="Memory needed to start"
          help={`${host.memory.available_gib} GB is available now. Below the limit, edits wait.`}>
          <Select value={settings.min_available_gib}
            onChange={(e) => save({ min_available_gib: Number(e.target.value) })}>
            {[...new Set([8, 10, 12, 14, 16, settings.min_available_gib])].sort((a, b) => a - b)
              .map((g) => <option key={g} value={g}>{g} GB</option>)}
          </Select>
        </Field>
      </section>
      <section>
        <h3>Storage</h3>
        <Field name="Images on this Mac" help="Delete a conversation to remove its files.">
          <span>{bytes(host.storage_bytes)}</span>
        </Field>
      </section>
      <section>
        <h3>Paired devices</h3>
        <ul className="devices">
          {devices.map((d) => (
            <li key={d.id}>
              <div>{d.name}{d.id === me?.id && " (this device)"}
                <span className="muted">Last used {dateTime(d.last_seen_at)}</span></div>
              <button type="button" className="button" onClick={() => setRevoking(d)}>Remove</button>
            </li>
          ))}
        </ul>
        {code ? (
          <p className="code" role="status"><strong>{code.slice(0, 4)}-{code.slice(4)}</strong>
            <span className="muted">Valid for 5 minutes, for one device</span></p>
        ) : (
          <button type="button" className="button" onClick={() => attempt(async () =>
            setCode((await api<{ code: string }>("POST", "/devices/code")).code))}>
            Create a pairing code
          </button>
        )}
        <p className="muted">Phone access is not set up yet. Only this Mac can reach VEYRA.</p>
      </section>
      {revoking && (
        <Confirm title={`Remove ${revoking.name}?`} action="Remove"
          text={revoking.id === me?.id
            ? "This is the device you are using. You will need a new code to come back."
            : "It loses access at once and will need a new code to come back."}
          onClose={() => setRevoking(null)}
          onConfirm={() => attempt(async () => {
            await api("DELETE", `/devices/${revoking.id}`);
            await client.invalidateQueries();
          })} />
      )}
    </Dialog>
  );
}

function Field({ name, help, children }: { name: string; help: string; children: ReactNode }) {
  return (
    <label className="field">
      <span>{name}<small className="muted">{help}</small></span>
      {children}
    </label>
  );
}
