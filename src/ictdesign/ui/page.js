"use strict";
// Builds each command's form from what the server says of it, copies the picked files to the
// job's folder, runs it and shows the outcome. All text is set as text, never as HTML.

const $ = (id) => document.getElementById(id);
let forms = [];
let current = null; // the form on the page
let picked = {}; // files by field
let last = ""; // the job whose results are on the page
let shown = 0; // counts forms, so an old job can't write under a new one

function make(tag, props = {}, ...children) {
  const el = Object.assign(document.createElement(tag), props);
  el.append(...children);
  return el;
}

async function ask(method, path, body) {
  const options = { method };
  if (body !== undefined) options.body = body instanceof File ? body : JSON.stringify(body);
  let reply;
  try {
    reply = await fetch(path, options);
  } catch {
    throw new Error("The page has stopped. Start ictutils ui again and use its new address.");
  }
  const data = await reply.json();
  if (!reply.ok) throw new Error(sentence(data.error));
  return data;
}

const sentence = (s) => s.charAt(0).toUpperCase() + s.slice(1) + (/[.!?]$/.test(s) ? "" : ".");
const count = (n, one) => `${n} ${one}${n === 1 ? "" : "s"}`;

function size(bytes) {
  if (bytes < 1000) return `${bytes} B`;
  if (bytes < 1e6) return `${Math.round(bytes / 1e3)} KB`;
  return `${(bytes / 1e6).toFixed(1)} MB`;
}

// --- picking files ---

const fits = (file, accept) =>
  !accept || accept.split(",").some((end) => file.name.toLowerCase().endsWith(end));

function filePicker(field) {
  const many = field.kind !== "file";
  const chosen = make("span", { className: "chosen" });
  const box = make("div", { className: "pick" });
  const say = (skipped = 0) => {
    const files = picked[field.dest] || [];
    const names = files.length === 1 ? files[0].name : count(files.length, "file");
    chosen.textContent = files.length ? names : many ? "or drop files here" : "or drop a file here";
    if (skipped) chosen.textContent += ` (${skipped} of another type left out)`;
    clear.hidden = !files.length;
  };
  const take = (list) => {
    const all = [...list];
    const good = all.filter((f) => fits(f, field.accept));
    if (all.length) picked[field.dest] = many ? good : good.slice(0, 1);
    say(all.length - good.length);
  };
  const picker = (label, folder) => {
    const input = make("input", { type: "file", hidden: true, multiple: many });
    if (field.accept && !folder) input.accept = field.accept;
    if (folder) input.webkitdirectory = true;
    input.dataset.dest = field.dest;
    input.addEventListener("change", () => { take(input.files); input.value = ""; });
    const button = make("button", { type: "button", textContent: label });
    button.setAttribute("aria-label", `${label}: ${field.label}`);
    button.addEventListener("click", () => input.click());
    box.append(button, input);
  };
  const clear = make("button", { type: "button", className: "quiet", textContent: "Clear" });
  clear.addEventListener("click", () => { delete picked[field.dest]; say(); });
  picker(many ? "Choose files" : "Choose file", false);
  if (field.kind === "folder") picker("Choose a folder", true);
  box.append(chosen, clear);
  box.addEventListener("dragover", (e) => { e.preventDefault(); box.classList.add("over"); });
  box.addEventListener("dragleave", () => box.classList.remove("over"));
  box.addEventListener("drop", (e) => {
    e.preventDefault();
    box.classList.remove("over");
    take(e.dataTransfer.files);
  });
  say();
  return box;
}

// --- the form ---

function control(field) {
  const id = `field-${field.dest}`;
  const hint = make("p", { className: "hint", id: `${id}-hint`, textContent: field.hint });
  let input;
  if (["file", "files", "folder"].includes(field.kind)) {
    const name = make("span", { className: "name", textContent: field.label });
    return make("div", { className: "field" }, name, hint, filePicker(field));
  }
  if (field.kind === "check" || field.kind === "write") {
    input = make("input", { type: "checkbox", checked: field.on && !field.missing });
    input.disabled = Boolean(field.missing) || (field.kind === "write" && field.required);
    if (field.missing) hint.textContent += `. To use this, run: ${field.missing}`;
  } else if (field.kind === "choice") {
    input = make("select");
    if (!field.default) input.append(make("option", { value: "", textContent: "Any" }));
    for (const c of field.choices) input.append(make("option", { value: c, textContent: c }));
    if (field.default) input.value = field.default;
    if (field.required) input.options[0].textContent = field.default ? field.default : "Choose one";
  } else if (field.kind === "lines") {
    input = make("textarea", { rows: 2 });
    hint.textContent += ". One to a line";
  } else {
    input = make("input", { type: field.kind, value: field.default });
    if (field.kind === "number") input.step = "any";
  }
  input.id = id;
  input.name = field.dest;
  input.setAttribute("aria-describedby", hint.id);
  const label = make("label", { htmlFor: id, textContent: field.label });
  return input.type === "checkbox"
    ? make("div", { className: "field check" }, input, label, hint)
    : make("div", { className: "field" }, label, hint, input);
}

function group(title, fields) {
  return make("fieldset", {}, make("legend", { textContent: title }), ...fields.map(control));
}

function show(form) {
  current = form;
  picked = {};
  shown += 1;
  for (const b of $("commands").querySelectorAll("button")) {
    b.setAttribute("aria-current", String(b.dataset.command === form.command));
  }
  const needed = form.fields.filter((f) => f.required && f.kind !== "write");
  const written = form.fields.filter((f) => f.kind === "write");
  const others = form.fields.filter((f) => !f.required && f.kind !== "write");
  const el = make("form", { id: "form", noValidate: true });
  if (needed.length) el.append(group("What to read", needed));
  if (written.length) el.append(group("Files to make", written));
  if (others.length) {
    const more = make("details", { open: !needed.length },
      make("summary", { textContent: "Options" }), ...others.map(control));
    el.append(more);
  }
  const run = make("button", { type: "submit", className: "main", id: "run", textContent: "Run" });
  const cancel = make("button", { type: "button", id: "cancel", textContent: "Cancel", hidden: true });
  el.append(make("div", { className: "actions" }, run, cancel, make("span", { id: "progress" })));
  el.addEventListener("submit", (e) => { e.preventDefault(); start(form); });
  const parts = [make("h1", { textContent: form.title }),
    make("p", { className: "about", textContent: form.about })];
  if (form.missing) {
    run.disabled = true;
    parts.push(make("p", { className: "missing" }, "This needs a package that is not installed. " +
      "Quit, run this command, then start the page again: ",
      make("code", { textContent: form.missing })));
  }
  $("main").replaceChildren(...parts, el, make("section", { id: "result" }));
}

// --- running ---

function answers(form) {
  const out = {};
  for (const field of form.fields) {
    const input = $(`field-${field.dest}`);
    if (!input) continue;
    if (input.validity.badInput) throw new Error(`${field.label}: give a number.`);
    out[field.dest] = input.type === "checkbox" ? input.checked : input.value;
  }
  return out;
}

async function start(form) {
  const turn = shown;
  const here = () => turn === shown;
  const progress = $("progress");
  const [run, cancel] = [$("run"), $("cancel")];
  let id = "";
  let stop = false;
  run.disabled = true;
  $("result").replaceChildren();
  try {
    const given = answers(form);
    for (const f of form.fields) {
      const isFile = ["file", "files", "folder"].includes(f.kind);
      if (f.required && isFile && !(picked[f.dest] || []).length) {
        throw new Error(`Choose a file under “${f.label}” first.`);
      }
    }
    if (last) await ask("POST", `jobs/${last}/discard`, {}).catch(() => {});
    last = id = (await ask("POST", "jobs", { command: form.command })).id;
    cancel.hidden = false;
    cancel.onclick = () => { stop = true; ask("POST", `jobs/${id}/cancel`, {}).catch(() => {}); };
    const files = Object.entries(picked).flatMap(([dest, list]) => list.map((f) => [dest, f]));
    for (const [i, [dest, file]] of files.entries()) {
      if (stop || !here()) break;
      progress.textContent = `Copying file ${i + 1} of ${files.length}`;
      const name = encodeURIComponent(file.webkitRelativePath || file.name);
      await ask("PUT", `jobs/${id}/files/${dest}?name=${name}`, file);
    }
    if (!stop && here()) await ask("POST", `jobs/${id}/run`, given);
    const began = Date.now();
    let report = await ask("GET", `jobs/${id}`);
    while (report.state === "running" && here()) {
      const line = report.problems.split("\n").pop();
      progress.textContent = `Running, ${Math.round((Date.now() - began) / 1000)} s${line ? `: ${line}` : ""}`;
      await new Promise((r) => setTimeout(r, 400));
      report = await ask("GET", `jobs/${id}`);
    }
    if (here()) results(id, report);
  } catch (e) {
    if (here()) $("result").replaceChildren(make("p", { className: "error", textContent: e.message }));
  }
  if (!here()) {
    if (id) ask("POST", `jobs/${id}/discard`, {}).catch(() => {});
    return;
  }
  progress.textContent = "";
  cancel.hidden = true;
  run.disabled = false;
}

function results(id, report) {
  const heading = { pass: "Done", fail: "Done, and it found problems", error: "It could not run" };
  const parts = [make("h2", { className: report.outcome,
    textContent: heading[report.outcome] || "Canceled" })];
  if (report.outcome && report.problems) {
    parts.push(make("pre", { className: "problems", textContent: report.problems }));
  }
  if (report.files.length) {
    const link = (path, text) => make("a", { href: `jobs/${id}/${path}`, textContent: text, download: "" });
    if (report.files.length > 1) {
      const all = link("all.zip", `Download all ${report.files.length} files`);
      all.className = "button";
      parts.push(make("p", {}, all));
    }
    parts.push(make("ul", { className: "files" }, ...report.files.map((f) =>
      make("li", {}, link(`files/${f.name.split("/").map(encodeURIComponent).join("/")}`, f.name),
        " ", make("span", { textContent: size(f.size_bytes) })))));
  }
  if (report.text) parts.push(make("pre", { textContent: report.text, tabIndex: 0 }));
  $("result").replaceChildren(...parts);
  $("result").scrollIntoView({ block: "nearest" });
}

// --- the page ---

$("quit").addEventListener("click", async () => {
  await ask("POST", "quit", {}).catch(() => {});
  shown += 1;
  last = "";
  $("commands").replaceChildren();
  $("quit").hidden = true;
  $("main").replaceChildren(make("h1", { textContent: "Stopped" }),
    make("p", { textContent: "You can close this tab. To use it again, start ictutils ui." }));
});

(async () => {
  try {
    const data = await ask("GET", "forms");
    forms = data.forms;
    $("version").textContent = `ictutils ${data.version}`;
    $("commands").replaceChildren(...forms.map((f) => {
      const b = make("button", { type: "button", textContent: f.title });
      b.dataset.command = f.command;
      b.addEventListener("click", () => { if (f !== current) show(f); });
      return make("li", {}, b);
    }));
    show(forms[0]);
  } catch (e) {
    $("main").replaceChildren(make("p", { className: "error", textContent: e.message }));
  }
})();
