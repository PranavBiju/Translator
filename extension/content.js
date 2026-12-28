// Plays the translated clips in time with the YouTube video.
(() => {
  const MAX_RATE = 1.25;   // the helper already fits clips; this only catches up small slips
  const EARLY = 0.4;       // a line that's a tight fit may start this much early
  const LATE_LIMIT = 6;    // skip a line rather than fall further behind than this

  let on = false, videoId = null, video = null;
  let clips = [], done = [], duration = 0, since = 0, error = null, state = "";
  let next = 0;                 // index of the next clip to play
  let current = null;           // { audio, clip }
  let sounds = new Map();       // clip id -> Promise<blob url>
  let holding = false;          // we paused the video to wait for the dub
  let userVolume = 1, setVolume = null;
  let session = 0, originalLevel = 0;
  let box, button, note;
  let language = "English";    // what we're dubbing into

  const send = (path, body) => chrome.runtime.sendMessage({ path, body })
    .catch(() => ({ status: 0, error: "The extension was updated. Reload this page." }));
  const player = () => document.querySelector("#movie_player");
  const inAd = () => !!player()?.classList.contains("ad-showing");
  const pageVideo = () => location.pathname === "/watch" ? new URLSearchParams(location.search).get("v") : null;
  const clamp = (x, a, b) => Math.min(b, Math.max(a, x));

  // ---- button on the player

  function mount() {
    const p = player();
    if (!p || !pageVideo()) { box?.remove(); return; }
    if (!box) {
      box = document.createElement("div");
      box.id = "ytdub";
      button = document.createElement("button");
      note = document.createElement("span");
      note.setAttribute("role", "status");
      box.append(button, note);
      button.addEventListener("click", (e) => { e.stopPropagation(); on ? turnOff() : turnOn(); });
      for (const type of ["dblclick", "mousedown", "keydown"]) box.addEventListener(type, (e) => e.stopPropagation());
    }
    if (box.parentElement !== p) p.append(box);
    const label = on ? `${language} dub: on` : `Dub in ${language}`;
    if (button.textContent !== label) button.textContent = label;
    box.classList.toggle("on", on);
  }

  function say(text) {
    if (!note) return;
    if (note.textContent !== text) note.textContent = text;
    box.classList.toggle("busy", !!text);
  }

  // ---- turning on and off

  function reset() {
    session++;
    stopClip();
    for (const s of sounds.values()) s.then((u) => u && URL.revokeObjectURL(u));
    sounds = new Map();
    clips = []; done = []; duration = 0; since = 0; next = 0; error = null; state = "";
  }

  async function turnOn() {
    reset();
    const mine = session;
    on = true;
    videoId = pageVideo();
    attach(document.querySelector("#movie_player video"));
    mount();
    say("Starting…");
    originalLevel = (await chrome.storage.local.get({ originalLevel: 0 })).originalLevel;
    const r = await send("/start", { videoId, pos: inAd() ? 0 : video?.currentTime || 0 });
    if (mine !== session) return;
    if (r.status !== 200) return fail(r.error);
    poll(mine);
  }

  function turnOff(message = "") {
    on = false;
    reset();
    restoreVolume();
    release();
    attach(null);
    mount();
    say(message);
    if (message) setTimeout(() => { if (!on) say(""); }, 10000);
  }

  const fail = (message) => turnOff(message || "Something went wrong.");

  function attach(v) {
    if (video === v) return;
    if (video) {
      video.removeEventListener("seeking", onSeek);
      video.removeEventListener("pause", onPause);
      video.removeEventListener("play", onPlay);
      video.removeEventListener("volumechange", onVolume);
    }
    video = v;
    if (video) {
      userVolume = video.volume;
      setVolume = null;
      video.addEventListener("seeking", onSeek);
      video.addEventListener("pause", onPause);
      video.addEventListener("play", onPlay);
      video.addEventListener("volumechange", onVolume);
    }
  }

  // ---- volume: keep the original quiet, follow the viewer's own volume changes

  function onVolume() {
    if (setVolume !== null && Math.abs(video.volume - setVolume) < 0.005) return;
    userVolume = video.volume;
    setVolume = null;
  }
  function duck() {
    const v = userVolume * originalLevel;
    if (setVolume === null || Math.abs(video.volume - v) > 0.005) { setVolume = v; video.volume = v; }
    if (current) current.audio.volume = video.muted ? 0 : userVolume;
  }
  function restoreVolume() {
    if (video && setVolume !== null) { setVolume = null; video.volume = userVolume; }
  }

  // ---- waiting for the dub to catch up

  function hold(text) {
    if (!holding && !video.paused) { holding = true; video.pause(); }
    say(text);
  }
  function release() {
    if (holding) { holding = false; video?.play().catch(() => {}); }
  }

  const readyUntil = (t) => done.find(([a, b]) => a <= t + 0.3 && b > t)?.[1] ?? t;

  // ---- fetching clips

  async function poll(mine) {
    while (on && mine === session) {
      const r = await send("/status", { videoId, since, pos: inAd() ? 0 : video?.currentTime || 0 });
      if (mine !== session) return;
      if (r.status === 404) {
        await send("/start", { videoId, pos: video?.currentTime || 0 }); // helper was restarted
        if (mine !== session) return;
        clips = []; sounds = new Map(); since = 0; next = 0;
      } else if (r.status !== 200) {
        return fail(r.error);
      } else {
        if (r.clips.length) {
          since = Math.max(...r.clips.map((c) => c.id)) + 1;
          const upcoming = clips[next]?.start ?? null;
          clips = clips.concat(r.clips).sort((a, b) => a.start - b.start);
          next = upcoming === null ? firstAfter(current ? current.clip.end : video.currentTime)
                                   : Math.min(clips.findIndex((c) => c.start === upcoming), firstAfter(video.currentTime));
          if (current) next = Math.max(next, clips.indexOf(current.clip) + 1);
        }
        ({ done, duration, state, error } = r);
      }
      await new Promise((ok) => setTimeout(ok, 700));
    }
  }

  const firstAfter = (t) => {
    const i = clips.findIndex((c) => c.end > t + 0.2);
    return i < 0 ? clips.length : i;
  };

  function sound(clip) {
    if (!sounds.has(clip.id)) {
      sounds.set(clip.id, send("/clip", { videoId, id: clip.id }).then((r) => {
        if (!r.wav) return null;
        const bytes = Uint8Array.from(atob(r.wav), (c) => c.charCodeAt(0));
        return URL.createObjectURL(new Blob([bytes], { type: "audio/wav" }));
      }));
    }
    return sounds.get(clip.id);
  }

  // ---- playing clips

  function stopClip() {
    if (current) { current.audio.pause(); current = null; }
  }

  async function play(clip) {
    const audio = new Audio();
    const me = (current = { audio, clip });
    audio.preservesPitch = true;
    audio.onended = audio.onerror = () => { if (current === me) { current = null; tick(); } };
    const url = await sound(clip);
    if (current !== me) return;
    if (!url) { current = null; return; }
    audio.src = url;
    const late = video.currentTime - clip.start;
    // Joined mid-line (after a seek): start part-way through it.
    const skip = me.seeked ? clamp(late / (clip.end - clip.start), 0, 0.9) * clip.dur : 0;
    if (skip) audio.currentTime = skip;
    const until = clips[clips.indexOf(clip) + 1]?.start ?? clip.end + 2;
    me.fit = clamp((clip.dur - skip) / Math.max(until - video.currentTime, 0.3), 1, MAX_RATE);
    audio.playbackRate = me.fit * video.playbackRate;
    duck();
    if (!video.paused && video.readyState >= 3) audio.play().catch(() => { if (current === me) current = null; });
  }

  let justSeeked = false;
  function onSeek() {
    if (!on || inAd()) return;
    stopClip();
    next = firstAfter(video.currentTime);
    justSeeked = true;
  }
  function onPause() { current?.audio.pause(); }
  function onPlay() { if (!holding && current?.audio.src) current.audio.play().catch(() => {}); }

  function tick() {
    mount();
    if (!on) return;
    if (pageVideo() !== videoId) {        // moved to another video: keep dubbing
      if (!pageVideo()) return turnOff();
      release(); restoreVolume();
      return void turnOn();
    }
    const v = document.querySelector("#movie_player video");
    if (v !== video) attach(v);
    if (!video) return;
    if (inAd()) { stopClip(); restoreVolume(); holding = false; return say(""); }

    duck();
    const t = video.currentTime;
    const ready = readyUntil(t) - t;
    const atEnd = duration && readyUntil(t) >= duration - 0.5;
    if (!atEnd) {
      if (error && ready < 0.5) return fail(error);
      if (ready < 0.5 || (holding && ready < 6)) return hold((state || "Getting ready") + "…");
    }
    release();
    say("");

    for (const c of clips.slice(next, next + 3)) sound(c); // fetch early
    if (video.paused) return;
    if (video.readyState < 3) return void current?.audio.pause(); // YouTube is buffering
    if (current) {
      const a = current.audio;
      if (a.src && a.paused && !a.ended) a.play().catch(() => {});
      if (rateChanged()) current.audio.playbackRate = (current.fit || 1) * video.playbackRate;
      return;
    }
    while (clips[next] && t - clips[next].start > LATE_LIMIT && !justSeeked) next++;
    const c = clips[next];
    const room = c ? (clips[next + 1]?.start ?? c.end + 2) - c.start : 0;
    const early = c ? clamp(c.dur - room + 0.1, 0.1, EARLY) * video.playbackRate : 0;
    if (c && t >= c.start - early) {
      next++;
      const seeked = justSeeked;
      play(c);
      if (current) current.seeked = seeked;
    }
    justSeeked = false;
  }
  const rateChanged = () => Math.abs(current.audio.playbackRate - (current.fit || 1) * video.playbackRate) > 0.01;

  // The language switch in the popup takes effect right away.
  const setPair = (pair) => { language = pair === "ml-ja" ? "Japanese" : "English"; };
  chrome.storage.local.get({ pair: "hi-en" }).then((s) => setPair(s.pair));
  chrome.storage.onChanged.addListener((changes) => {
    if (!changes.pair) return;
    setPair(changes.pair.newValue);
    if (on) { release(); restoreVolume(); turnOn(); }
  });

  setInterval(tick, 60);
})();
