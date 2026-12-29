import { save, saved } from "./navigation.js";

const memory = new Map();
function read(key) {
  try { return JSON.parse(saved(key, "null")) ?? memory.get(key); }
  catch { return memory.get(key); }
}
function write(key, value) {
  memory.set(key, value);
  save(key, JSON.stringify(value));
}

export const sizes = [5, 10, 25, 50, 100];

export function listState(key, sorts) {
  const value = read(key) || {};
  return {
    page: Number.isInteger(value.page) && value.page >= 0 && value.page < 1e9 ? value.page : 0,
    size: sizes.includes(value.size) ? value.size : 10,
    search: typeof value.search === "string" ? value.search.slice(0, 200) : "",
    status: typeof value.status === "string" ? value.status.slice(0, 100) : "",
    sort: Object.hasOwn(sorts, value.sort) ? value.sort : Object.keys(sorts)[0],
    direction: value.direction === "desc" ? "desc" : "asc",
  };
}

export function selectionMap(key, eligible) {
  const stored = read(key);
  const ids = new Set(Array.isArray(stored) ? stored : []);
  const selected = new Map(eligible.filter(id => ids.has(id)).map(id => [id, true]));
  function persist() { write(key, [...selected.keys()]); }
  if (ids.size !== selected.size) persist();
  return {
    selected,
    toggle(id, checked) {
      if (checked) selected.set(id, true);
      else selected.delete(id);
      persist();
    },
    clear() { selected.clear(); persist(); },
  };
}

export function distinctMessages(messages) {
  return [...new Set(messages.filter(item => typeof item === "string").map(item => item.trim()).filter(Boolean))];
}

export function listControls({key, state, sorts, statuses, result, onChange,
  filters = [], placeholder = "Topic or lesson ID", pageSizes = sizes}) {
  state = {...state, page: result.page ?? 0};
  write(key, state);
  const form = document.createElement("form");
  form.className = "list-controls";
  form.setAttribute("role", "search");
  function field(title, input, name) {
    const label = document.createElement("label");
    label.append(title, input);
    input.name = name;
    input.value = state[name] ?? "";
    form.append(label);
  }
  function button(text, action, disabled = false) {
    const node = document.createElement("button");
    node.type = action ? "button" : "submit";
    node.className = "btn";
    node.textContent = text;
    node.disabled = disabled;
    if (action) node.addEventListener("click", action);
    form.append(node);
  }
  function choice(title, name, options) {
    const select = document.createElement("select");
    select.className = "select";
    for (const [value, text] of options) select.append(new Option(text, value));
    field(title, select, name);
    select.addEventListener("change", () => apply(0));
    return select;
  }
  const search = document.createElement("input");
  search.type = "search";
  search.maxLength = 200;
  search.placeholder = placeholder;
  field("Search", search, "search");
  button("Search");
  const status = choice("Status", "status", [["", "All statuses"],
    ...[...new Set([...statuses, state.status])].filter(Boolean).sort().map(s => [s, s])]);
  const extra = new Map();
  for (const {label, name, values} of filters) {
    if (values) {
      const options = [...new Set([...values, state[name]])].filter(Boolean);
      extra.set(name, choice(label, name, [["", "All"], ...options.map(value => [value, value])]));
    } else {
      const input = document.createElement("input");
      input.type = "date";
      field(label, input, name);
      input.addEventListener("change", () => apply(0));
      extra.set(name, input);
    }
  }
  const sort = sorts && choice("Sort by", "sort", Object.entries(sorts));
  const direction = sorts && choice("Order", "direction", [["asc", "Ascending"], ["desc", "Descending"]]);
  const size = choice("Per page", "size", pageSizes.map(n => [String(n), String(n)]));
  button("Reset", () => onChange({page: 0, search: "", status: "", size: state.size,
    ...(sorts ? {sort: Object.keys(sorts)[0], direction: "asc"} : {})}));
  function apply(page) {
    onChange({page, size: Number(size.value), search: search.value.trim(), status: status.value,
      ...Object.fromEntries([...extra].map(([name, input]) => [name, input.value])),
      ...(sorts ? {sort: sort.value, direction: direction.value} : {})});
  }
  form.addEventListener("submit", event => { event.preventDefault(); apply(0); });
  const pager = document.createElement("div");
  pager.className = "list-pager";
  const count = result.totalElements ?? result.rows.length;
  const pages = result.totalPages ?? 1;
  const label = document.createElement("span");
  label.setAttribute("role", "status");
  label.textContent = count ? `${count} results | Page ${state.page + 1} of ${pages}` : "No results";
  button("Previous", () => apply(state.page - 1), state.page === 0);
  pager.append(form.lastChild, label);
  button("Next", () => apply(state.page + 1), state.page + 1 >= pages);
  pager.append(form.lastChild);
  form.append(pager);
  return form;
}
