# Developer Dense interface

Keep permanent navigation, one view heading and status, contextual filters and Refresh. Give tables horizontal scrolling inside the view. Use an inspector beside the main content on wide screens and stack below on compact screens.

- Use base.css for components and themes.css for variables. Prefer 4, 8, 12, 16 and 20 px spacing. Use system fonts for prose and monospace for IDs, times and hashes.
- Use surface, border, text, muted, accent and semantic theme variables. Convey status in words as well as color. Use the Chai light and dark palettes (from `src/vlp/render/chai.py`) with the header sun/moon icon toggle; High Contrast applies automatically when the OS asks for more contrast or forced colours. Respect reduced motion.
- Show loading, unavailable, empty, stale and sample states separately. Never show successful example checks beside a real episode. Expose changes to assistive technology without announcing every playback tick.
- Use native controls with visible labels and focus. Avoid inaccessible hover-only actions. Preserve focus across filtering. Announce selected episode and stage. Give new-tab links explicit labels.
- Use a 16:9 contained video surface, native controls, metadata preload and no autoplay. Missing artwork must not block playback. Preserve authored content and escape dynamic labels.
