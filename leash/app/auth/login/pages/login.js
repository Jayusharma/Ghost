// login.js  — sign the challenge with the passkey, send it, go back to the app.

const button = document.getElementById("login");
const status = document.getElementById("status");
const set = (msg) => { status.textContent = msg; };

// Leash wrote these two into the page: data-login-id and data-options
const { loginId, options } = document.querySelector("main").dataset;

button.addEventListener("click", async () => {
  button.disabled = true;
  try {
    // 1. sign the challenge — the device asks for fingerprint, face or PIN
    set("Confirm with your passkey…");
    const credential = await navigator.credentials.get({
      publicKey: PublicKeyCredential.parseRequestOptionsFromJSON(JSON.parse(options)),
    });

    // 2. send which credential signed, the signature, and the two things it signed
    const { id, response } = credential.toJSON();
    set("Checking…");
    const res = await fetch("/authorize/verify", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        pending_login_id: loginId,
        credential_id: id,
        signature: response.signature,
        authenticator_data: response.authenticatorData,
        client_data: response.clientDataJSON,
      }),
    });
    // the challenge is used up now, so the button stays off
    if (!res.ok) { set("Login failed. Go back to the app and press Login again."); return; }

    // 3. go back to the agent app, with code and state in the URL
    const { redirect_to } = await res.json();
    window.location.assign(redirect_to);
  } catch (e) {
    set(e.name === "NotAllowedError" ? "Passke  y prompt cancelled." : `Failed: ${e.name}.`);
    button.disabled = false; // nothing was sent, so trying again is fine
  }
});
