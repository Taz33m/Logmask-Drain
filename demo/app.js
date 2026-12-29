const $ = id => document.getElementById(id);
const scenarios = document.querySelectorAll("[data-scenario]");
let mode = "protected", scenario = "replacement", side = "right", index = 8;

const stories = {
  replacement: ["Two templates.", "One new error.", "Four requests changed from 404 to 500. Would your parser notice?"],
  noise: ["New identifiers.", "Same events.", "Names, IPs and request IDs changed. HTTP statuses stayed the same."],
  spike: ["Four 404s.", "Now twenty.", "The same error occurs five times as often. Will the check catch it?"]
};

function inspect() {
  for (const id of ["left", "right"]) {
    const selected = id === side;
    Array.from($(id).children).forEach((cell, i) => {
      const active = selected && index === i;
      cell.classList.toggle("chosen", active);
      cell.setAttribute("aria-pressed", String(active));
      // One tab stop per batch. Arrow keys move within the grid.
      cell.tabIndex = index === i ? 0 : -1;
    });
  }
  const after = side === "right";
  const rows = batches[mode][after ? scenario : "before"].rows;
  const lines = rows[index];
  $("row").textContent = (after ? "After" : "Before") + " / Request " + String(index + 1).padStart(2, "0");
  $("other").textContent = after ? "View before" : "View after";
  $("prev").disabled = index === 0;
  $("next").disabled = index === rows.length - 1;
  const status = lines[0].slice(-3);
  const color = status === "500" ? "var(--red)" : status === "404" ? "var(--amber)" : "white";
  $("inspect").style.setProperty("--accent", color);
  ["raw", "masked", "template"].forEach((id, n) => {
    const words = lines[n].split(" ");
    const highlighted = document.createElement("mark");
    highlighted.textContent = words.pop();
    $(id).replaceChildren(words.join(" ") + " ", highlighted);
  });
}

function draw(id, rows) {
  const count = new Set(rows.map(r => r[2])).size;
  $(id + "N").textContent = rows.length + " requests / " + count + (count === 1 ? " template" : " templates");
  const totals = {};
  $(id).replaceChildren(...rows.map(([raw], i) => {
    const code = raw.slice(-3);
    totals[code] = (totals[code] || 0) + 1;
    const cell = document.createElement("button");
    const label = (id === "left" ? "Before" : "After") + " request " + (i + 1) + ", HTTP " + code;
    cell.className = "s" + code;
    cell.textContent = code;
    cell.title = label;
    cell.setAttribute("aria-label", label);
    cell.onclick = () => {
      side = id;
      index = i;
      inspect();
      if (matchMedia("(max-width: 720px)").matches) $("inspect").scrollIntoView();
    };
    return cell;
  }));
  $(id + "C").replaceChildren(...Object.entries(totals).map(([code, n]) => {
    const item = document.createElement("span"), dot = document.createElement("i");
    dot.className = "s" + code;
    item.append(dot, code + " × " + n);
    return item;
  }));
  const link = $(id === "left" ? "beforeFile" : "afterFile");
  link.href = "data:text/plain;charset=utf-8," + encodeURIComponent(rows.map(row => row[0]).join("\n") + "\n");
}

function render() {
  const result = batches[mode][scenario];
  const [first, second, intro] = stories[scenario];
  const hidden = scenario === "replacement" && mode === "default";
  $("title").replaceChildren(hidden ? "Four 500s." : first, document.createElement("br"), hidden ? "No alert." : second);
  $("intro").textContent = hidden ? "A wildcard groups 500s with 200s. Try preserving the status code." : intro;
  for (const button of scenarios) button.setAttribute("aria-pressed", String(scenario === button.dataset.scenario));
  for (const m of ["default", "protected"]) $(m).setAttribute("aria-pressed", String(mode === m));
  draw("left", batches[mode].before.rows);
  draw("right", result.rows);
  const verdict = document.createElement("b");
  verdict.textContent = result.new + " new · " + result.removed + " removed";
  const explanation = result.new ? "HTTP 500 first appears at request " + result.first + " and affects " + result.affected + " requests."
    : hidden ? "All four 500s matched an existing template."
    : scenario === "noise" ? "The changed identifiers introduced no new templates."
    : "No new template appeared. Track response counts separately to detect spikes.";
  $("result").replaceChildren(verdict, explanation);
  const flag = mode === "protected" ? " --preserve-field status" : "";
  $("commands").textContent = [
    "logmask synthesize before.log --backend rules --out masks.json",
    ...["before", "after"].map(n => "logmask parse " + n + ".log --masks masks.json --strict-runtime" + flag + " --out " + n + ".jsonl"),
    "logmask drift before.jsonl after.jsonl --fail-on-new"
  ].join("\n");
  $("copy").textContent = "Copy commands";
  inspect();
}

for (const button of scenarios) button.onclick = () => {
  scenario = button.dataset.scenario;
  index = scenario === "spike" ? 0 : 8;
  side = "right";
  render();
};
for (const m of ["default", "protected"]) $(m).onclick = () => { mode = m; render(); };
for (const id of ["left", "right"]) $(id).onkeydown = event => {
  const grid = $(id);
  const cols = getComputedStyle(grid).gridTemplateColumns.split(" ").length;
  const movement = { ArrowUp: -cols, ArrowDown: cols, ArrowLeft: -1, ArrowRight: 1 };
  if (!Object.hasOwn(movement, event.key)) return;
  event.preventDefault();
  const next = index + movement[event.key];
  if (!grid.children[next]) return;
  index = next;
  side = id;
  inspect();
  grid.children[index].focus();
};
$("other").onclick = () => { side = side === "right" ? "left" : "right"; inspect(); };
$("prev").onclick = () => { index--; inspect(); };
$("next").onclick = () => { index++; inspect(); };
$("run").onclick = () => { $("local").open = true; };
if (location.hash === "#local") $("local").open = true;
$("copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText($("commands").textContent);
    $("copy").textContent = "Copied";
  } catch {
    const range = new Range();
    range.selectNodeContents($("commands"));
    const selection = getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    $("copy").textContent = "Selected — copy manually";
  }
};
render();
