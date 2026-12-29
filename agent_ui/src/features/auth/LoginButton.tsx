"use client";

import { useState } from "react";

import { startLogin } from "./api";
import { createSessionKey } from "./sessionKey";

export function LoginButton() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function login() {
    setBusy(true);
    setError("");
    try {
      const publicKey = await createSessionKey();
      const url = new URL(await startLogin());
      // Added here, in the browser: the agent server never handles this key.
      url.searchParams.set("session_public_key", publicKey);
      window.location.assign(url);
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "Login could not start");
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col items-center gap-3">
      <button
        type="button"
        onClick={login}
        disabled={busy}
        className="rounded-full bg-foreground px-6 py-3 font-medium text-background disabled:opacity-50"
      >
        {busy ? "Opening Leash..." : "Login"}
      </button>
      {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
    </div>
  );
}
