// YouTube-style playback speed shared by every dashboard video player.
// Speed only changes how the browser plays the finished MP4: the muxed video and audio
// tracks stay locked to one media clock, and the rendered file itself never changes.
import { save, saved } from "./navigation.js";

export const PLAYBACK_SPEEDS = [
  [0.25, "0.25x"],
  [0.5, "0.5x"],
  [0.75, "0.75x"],
  [1, "Normal (1x)"],
  [1.25, "1.25x"],
  [1.5, "1.5x"],
  [1.75, "1.75x"],
  [2, "2x"],
];

const KEY = "speed";
const controls = new Set();
const bound = new WeakSet();

function listed(value) {
  const n = Number(value);
  return PLAYBACK_SPEEDS.some(([rate]) => rate === n) ? n : null;
}

export function chosenSpeed() {
  return listed(saved(KEY, "1")) ?? 1;
}

function keepPitch(media) {
  // Keep Marathi narration at its natural pitch when slowed down or sped up.
  for (const name of ["preservesPitch", "mozPreservesPitch", "webkitPreservesPitch"]) {
    try { media[name] = true; } catch { /* Older engines ignore unknown pitch flags. */ }
  }
}

export function applyPlaybackSpeed(media, rate = chosenSpeed()) {
  if (!media) return;
  keepPitch(media);
  // defaultPlaybackRate first: loading a new source resets playbackRate to defaultPlaybackRate.
  if (media.defaultPlaybackRate !== rate) media.defaultPlaybackRate = rate;
  if (media.playbackRate !== rate) media.playbackRate = rate;
}

function syncControls() {
  const value = String(chosenSpeed());
  for (const select of controls) {
    if (!select.isConnected) { controls.delete(select); continue; }
    if (select.value !== value) select.value = value;
  }
}

export function setPlaybackSpeed(value, media = null) {
  const rate = listed(value) ?? 1;
  save(KEY, String(rate));
  if (media) applyPlaybackSpeed(media, rate);
  syncControls();
  return rate;
}

export function fillSpeedSelect(select) {
  select.replaceChildren();
  for (const [rate, label] of PLAYBACK_SPEEDS) select.add(new Option(label, String(rate)));
  select.value = String(chosenSpeed());
  controls.add(select);
}

// Re-apply the saved speed whenever the browser may have reset it (new source, metadata, play).
export function bindPlaybackSpeed(media) {
  if (!media || bound.has(media)) return;
  bound.add(media);
  const reapply = () => { if (media.isConnected) applyPlaybackSpeed(media); };
  let loading = true;
  media.addEventListener("loadstart", () => { loading = true; reapply(); });
  for (const name of ["loadedmetadata", "loadeddata", "canplay", "play", "playing"]) {
    media.addEventListener(name, () => { loading = false; reapply(); });
  }
  media.addEventListener("ratechange", () => {
    if (!media.isConnected) return;
    const wanted = chosenSpeed();
    if (media.playbackRate === wanted) { keepPitch(media); return; }
    // Allow deliberate changes from the native <video> speed menu (1.25x, 1.5x, etc.) once loaded;
    // only snap back when a new source reload resets playbackRate.
    const picked = listed(media.playbackRate);
    if (!loading && media.readyState >= 1 && picked != null) {
      keepPitch(media);
      save(KEY, String(picked));
      syncControls();
      return;
    }
    applyPlaybackSpeed(media, wanted);
  });
  applyPlaybackSpeed(media);
}

// Build a labelled "Playback speed" selector bound to one <video>.
export function playbackSpeedControl(getMedia) {
  const label = document.createElement("label");
  label.className = "playback-speed";
  label.append("Playback speed ");
  const select = document.createElement("select");
  select.className = "select playback-speed-select";
  select.setAttribute("aria-label", "Playback speed");
  fillSpeedSelect(select);
  select.addEventListener("change", () => setPlaybackSpeed(select.value, getMedia()));
  label.append(select);
  return { label, select };
}
