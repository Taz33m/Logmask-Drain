const $ = id => document.getElementById(id);
let mode = "protected", side = "right", index = 8;
const stories = {
  replacement: ["Two templates. One new error.", "Four requests changed from 404 to 500. Would your parser notice?"],
  noise: ["New users. Same events.", "Names, IP addresses and request IDs changed. Every response code stayed the same."],
  spike: ["Same errors. Five times as many.", "404 responses rose from 4 to 20. Watch what a new-template check misses."]
};
function inspect() {
  for (const cell of document.querySelectorAll(".grid button")) cell.classList.remove("chosen");
  $(side).children[index].classList.add("chosen");
  $("row").textContent = (side === "right" ? "After" : "Before") + " / request " + (index + 1);
  const lines = batches[mode][side === "right" ? $("scenario").value : "before"].rows[index];
  ["raw","masked","template"].forEach((id, n) => {
    const words = lines[n].split(" ");
    const highlighted = document.createElement("mark");
    highlighted.textContent = words.pop();
    $(id).replaceChildren(words.join(" ") + " ", highlighted);
  });
}
function draw(id, rows) {
  const count = new Set(rows.map(r => r[2])).size;
  $(id+"N").textContent = count + (count === 1 ? " template" : " templates") + " / 48 requests";
  const totals = {};
  $(id).replaceChildren(...rows.map(([raw], i) => {
    const code = raw.slice(-3);
    totals[code] = (totals[code] || 0) + 1;
    const cell = document.createElement("button");
    cell.className = "s" + code;
    cell.textContent = code;
    cell.setAttribute("aria-label", (id === "left" ? "Before" : "After") + " request " + (i+1) + ", HTTP " + code);
    cell.onclick = () => { side = id; index = i; inspect(); };
    return cell;
  }));
  $(id+"C").replaceChildren(...Object.entries(totals).map(([code,n]) => {
    const item = document.createElement("span"), dot = document.createElement("i");
    dot.className = "s" + code;
    item.append(dot, code + " × " + n);
    return item;
  }));
}
function render() {
  const scenario = $("scenario").value;
  const result = batches[mode][scenario];
  [$("title").textContent, $("intro").textContent] = stories[scenario];
  if (scenario === "replacement" && mode === "default") $("title").textContent = "One template hides four 500s.";
  for (const m of ["default", "protected"]) $(m).setAttribute("aria-pressed", String(mode === m));
  draw("left", batches[mode].before.rows);
  draw("right", result.rows);
  const verdict = document.createElement("b");
  verdict.textContent = result.new + " new · " + result.removed + " removed";
  const explanation = result.new ? "HTTP 500 first appears at request " + result.first + " and affects " + result.affected + " requests."
    : scenario === "replacement" ? "The wildcard swallowed the status change. All 500s share a template with 200s."
    : scenario === "noise" ? "The changed identifiers introduced no new templates."
    : "No new template appeared. Alert on response counts separately.";
  $("result").replaceChildren(verdict, explanation);
  const flag = mode === "protected" ? " --preserve-field status" : "";
  $("commands").textContent = [
    "logmask synthesize before.log --backend rules --out masks.json",
    ...["before","after"].map(n => "logmask parse " + n + ".log --masks masks.json --strict-runtime" + flag + " --out " + n + ".jsonl"),
    "logmask drift before.jsonl after.jsonl --fail-on-new"
  ].join("\n");
  inspect();
}
$("scenario").onchange = () => { index = $("scenario").value === "spike" ? 0 : 8; side = "right"; render(); };
for (const m of ["default","protected"]) $(m).onclick = () => { mode = m; render(); };
render();
