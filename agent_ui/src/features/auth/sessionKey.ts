// The browser's key pair for one login.

const DB_NAME = "auth";
const STORE = "keys";
const KEY_ID = "session";

// Makes a new pair, stores it in IndexedDB and returns the public key as JSON (a JWK).
export async function createSessionKey(): Promise<string> {
  const pair = await crypto.subtle.generateKey(
    { name: "ECDSA", namedCurve: "P-256" },
    false, // extractable: the private key can never be exported
    ["sign", "verify"],
  );

  await save(pair);

  // A public key can always be exported, even with `false` above.
  const publicKey = await crypto.subtle.exportKey("jwk", pair.publicKey);
  return JSON.stringify(publicKey);
}

// IndexedDB stores the key object itself (the handle), so no key bytes pass through our code.
// Its API uses events, so it is wrapped in a Promise that we can `await`.
function save(pair: CryptoKeyPair): Promise<void> {
  return new Promise((resolve, reject) => {
    const open = indexedDB.open(DB_NAME, 1); // 1 = version of the database layout
    // Runs only the first time: create the "table".
    open.onupgradeneeded = () => open.result.createObjectStore(STORE);
    open.onerror = () => reject(open.error);
    open.onsuccess = () => {
      const db = open.result;
      const write = db.transaction(STORE, "readwrite");
      write.objectStore(STORE).put(pair, KEY_ID); // a new login replaces the old pair
      write.oncomplete = () => {
        db.close();
        resolve();
      };
      write.onabort = () => {
        db.close();
        reject(write.error);
      };
    };
  });
}
