// register.js  — every message uses textContent, so nothing on screen can run as code.

const button = document.getElementById("register");
const status = document.getElementById("status");
const set = (msg) => { status.textContent = msg; };

// invite arrives as ...#token=abc — the part after # never leaves the browser
const token = new URLSearchParams(location.hash.slice(1)).get("token");

if (!token) {
  button.disabled = true;
  set("This link is incomplete. Ask your admin for a new invite.");
}

const post = (path, body) =>
  fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

button.addEventListener("click", async () => {
  button.disabled = true;
  try {
    set("Checking your invite…");
    const res = await post("/register/options", { token });
    if (!res.ok) { set(`Can't start (${res.status}).`); return; }
    const options = await res.json();

    // 1. make the pair — private key stays in the chip, we get the public key
    set("Create your passkey…");
    const created = await navigator.credentials.create({
      publicKey: PublicKeyCredential.parseCreationOptionsFromJSON(options),
    });

    // 2. sign the challenge with the new key — proves the private key works
    //    (needed because attestation:"none" gives no proof on its own)
    set("Confirm once more…");
    const proof = await navigator.credentials.get({
      publicKey: PublicKeyCredential.parseRequestOptionsFromJSON({
        challenge: options.challenge,
        rpId: options.rp.id,
        allowCredentials: [{ type: "public-key", id: created.id }],
        userVerification: "required",
      }),
    });

    // 3. send both: the public key, and the signature
    const done = await post("/register/verify", {
      token,
      registration: created.toJSON(), // public key
      proof: proof.toJSON(),          // signature
    });
    set(done.ok ? "Registered." : `Leash answered ${done.status}.`);
  } catch (e) {
    set(e.name === "NotAllowedError" ? "Passkey prompt cancelled." : `Failed: ${e.name}.`);
  } finally {
    button.disabled = false;
  }
});