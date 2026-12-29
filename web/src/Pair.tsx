import { useEffect, useRef, useState, type FormEvent } from "react";
import { api } from "./api";
import { client } from "./state";

const deviceName = () => {
  const agent = navigator.userAgent;
  const kind = /iPhone/.test(agent) ? "iPhone" : /iPad/.test(agent) ? "iPad"
    : /Android/.test(agent) ? "Android phone" : /Mac/.test(agent) ? "Mac" : "Browser";
  const browser = /Edg\//.test(agent) ? "Edge" : /Chrome|CriOS/.test(agent) ? "Chrome"
    : /Firefox|FxiOS/.test(agent) ? "Firefox" : "Safari";
  return `${kind}, ${browser}`;
};

export function Pair() {
  const [code, setCode] = useState("");
  const [name, setName] = useState(deviceName);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const started = useRef(false);

  const pair = async (value: string) => {
    setBusy(true);
    setError("");
    try {
      await api("POST", "/pair", { code: value, name });
      await client.resetQueries();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  useEffect(() => {
    // "veyra open" and the QR code put the code after #, which browsers never send to a server.
    const given = location.hash.match(/^#pair=([A-Za-z0-9]{8})$/)?.[1];
    if (!given || started.current) return;
    started.current = true;
    history.replaceState(null, "", location.pathname);
    void pair(given);
  }, []);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    void pair(code);
  };

  return (
    <main className="pair">
      <form onSubmit={submit}>
        <img src="/icon.svg" alt="" width={40} height={40} />
        <h1>Pair this device</h1>
        <p className="muted">
          On the Mac, run <code>veyra open</code>, or enter a code from Settings on a device that is
          already paired.
        </p>
        <label>
          Pairing code
          <input value={code} onChange={(e) => setCode(e.target.value)} placeholder="ABCD-2345"
            autoComplete="one-time-code" autoCapitalize="characters" spellCheck={false}
            maxLength={12} required minLength={8} autoFocus />
        </label>
        <label>
          Device name
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={60} required />
        </label>
        {error && <p className="error-text" role="alert">{error}</p>}
        <button className="button primary" disabled={busy}>{busy ? "Pairing" : "Pair"}</button>
      </form>
    </main>
  );
}
