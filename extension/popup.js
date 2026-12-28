const PAIRS = {
  "hi-en": {
    setting: "voice",
    keyNote: "Without it, this computer does the translating, which is slower and less accurate.",
    voices: {
      af_heart: "Heart (US, female)", af_bella: "Bella (US, female)",
      am_michael: "Michael (US, male)", am_fenrir: "Fenrir (US, male)",
      bf_emma: "Emma (UK, female)", bm_george: "George (UK, male)",
    },
  },
  "ml-ja": {
    setting: "voiceJa",
    keyNote: "Malayalam → Japanese needs it.",
    voices: {
      jf_alpha: "Alpha (female)", jf_gongitsune: "Gongitsune (female)",
      jf_nezumi: "Nezumi (female)", jf_tebukuro: "Tebukuro (female)", jm_kumo: "Kumo (male)",
    },
  },
};
const $ = (id) => document.getElementById(id);
const save = (key, value) => chrome.storage.local.set({ [key]: value });

chrome.storage.local.get({ groqKey: "", pair: "hi-en", voice: "af_heart", voiceJa: "jf_alpha", originalLevel: 0 }).then((s) => {
  function showPair() {
    const pair = PAIRS[s.pair];
    $("keyNote").textContent = pair.keyNote;
    $("voice").replaceChildren(...Object.entries(pair.voices).map(([id, name]) => new Option(name, id)));
    $("voice").value = s[pair.setting];
  }
  for (const radio of document.getElementsByName("pair")) {
    radio.checked = radio.value === s.pair;
    radio.addEventListener("change", () => { s.pair = radio.value; save("pair", s.pair); showPair(); });
  }
  showPair();
  $("voice").addEventListener("change", () => {
    const { setting } = PAIRS[s.pair];
    s[setting] = $("voice").value;
    save(setting, s[setting]);
  });
  $("groqKey").value = s.groqKey;
  $("groqKey").addEventListener("input", () => save("groqKey", $("groqKey").value.trim()));
  $("originalLevel").value = s.originalLevel;
  $("originalLevel").addEventListener("input", () => save("originalLevel", Number($("originalLevel").value)));
});
chrome.runtime.sendMessage({ path: "/ping" }).then((r) => {
  $("helper").textContent = r.status === 200 ? "✓ The helper is running." : "✗ The helper isn't running. Open it first.";
});
