// Talks to the helper on this computer. The page can't do this itself.
const HELPER = "http://127.0.0.1:8765";

chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
  call(msg).then(reply);
  return true; // reply comes later
});

async function call({ path, body = {} }) {
  if (path === "/start") {
    const s = await chrome.storage.local.get({ groqKey: "", pair: "hi-en", voice: "", voiceJa: "" });
    body = { ...body, groqKey: s.groqKey, pair: s.pair, voice: s.pair === "ml-ja" ? s.voiceJa : s.voice };
  }
  try {
    const r = await fetch(HELPER + path, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Dub": "1" },
      body: JSON.stringify(body),
    });
    return { status: r.status, ...(await r.json()) };
  } catch {
    return { status: 0, error: "The helper isn't running. Open it, then try again." };
  }
}
