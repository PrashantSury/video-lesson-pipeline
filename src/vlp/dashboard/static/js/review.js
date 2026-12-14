import { saved, save } from "./navigation.js";

export function setupReview(container, select, speed) {
  const layout = container.querySelector(".approval-view");
  const wide = container.querySelector("#wide");
  const width = container.querySelector("#inspector-size");
  function setWide(value) {
    layout.classList.toggle("wide", value);
    wide.setAttribute("aria-pressed", String(value));
    wide.textContent = value ? "Split view" : "Wide view";
    save("wide", value);
  }
  wide.onclick = () => setWide(!layout.classList.contains("wide"));
  setWide(saved("wide") === "true");
  width.value = saved("inspector", "35");
  width.oninput = () => {
    layout.style.setProperty("--inspector-width", width.value + "%");
    width.setAttribute("aria-valuetext", width.value + " percent");
    save("inspector", width.value);
  };
  width.oninput();
  for (const n of [0.5, 0.75, 1, 1.25, 1.5, 1.75, 2]) speed.add(new Option(n + "×", n));
  speed.value = saved("speed", "1");
  if (speed.selectedIndex < 0) speed.value = "1";
  speed.onchange = () => {
    save("speed", speed.value);
    const video = container.querySelector("video");
    if (video) video.playbackRate = Number(speed.value);
  };
  const prev = container.querySelector("#prev-episode");
  const next = container.querySelector("#next-episode");
  function step(delta) {
    select.selectedIndex += delta;
    select.dispatchEvent(new Event("change"));
    if (document.activeElement === document.body) select.focus();
  }
  prev.onclick = () => step(-1);
  next.onclick = () => step(1);
  return () => {
    prev.disabled = select.selectedIndex <= 0 || !select.options[select.selectedIndex - 1].value;
    next.disabled = select.selectedIndex >= select.options.length - 1;
    speed.disabled = !select.value;
  };
}

export async function timeline(container, key, video, clockTime) {
  const row = container.querySelector("#timeline");
  row.textContent = "Reading slide times…";
  try {
    const response = await fetch("/api/chunks/" + key);
    if (!response.ok) throw new Error();
    const data = await response.json();
    if (!video.isConnected) return;
    if (!data.slides.length || data.slides.some(s => !Number.isFinite(s.start))) {
      row.textContent = data.message || "Slide times unavailable.";
      return;
    }
    row.replaceChildren();
    let active = -1;
    const buttons = data.slides.map((slide, i) => {
      const button = document.createElement("button");
      button.className = "btn timeline-step";
      button.textContent = (i + 1) + ". " + (slide.title || slide.id);
      const stamp = document.createElement("small");
      stamp.textContent = clockTime(slide.start) + " · " + slide.status;
      button.append(stamp);
      button.disabled = !video.readyState;
      button.onclick = () => { video.currentTime = slide.start; };
      row.append(button);
      return button;
    });
    function mark() {
      const index = data.slides.findLastIndex(s => s.start <= video.currentTime);
      if (index === active) return;
      if (active >= 0) buttons[active].removeAttribute("aria-current");
      if (index >= 0) buttons[index].setAttribute("aria-current", "step");
      active = index;
    }
    video.addEventListener("loadedmetadata", () => buttons.forEach(button => button.disabled = false));
    video.addEventListener("timeupdate", mark);
    mark();
  } catch {
    if (video.isConnected) row.textContent = "Could not load the slide timeline. Refresh to retry.";
  }
}
