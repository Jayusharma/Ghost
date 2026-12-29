// Calls to the agent server. Same origin: next.config.ts forwards them,
// so the browser stores the cookie from the reply by itself.

export async function startLogin(): Promise<string> {
  const reply = await fetch("/api/login/start", { method: "POST" });
  if (!reply.ok) {
    throw new Error(`Login could not start (${reply.status})`);
  }
  const body: { authorize_url: string } = await reply.json();
  return body.authorize_url;
}
