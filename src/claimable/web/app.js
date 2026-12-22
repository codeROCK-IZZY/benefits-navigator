"use strict";
// Claimable web client. No frameworks, no tracking; the description goes to /api/check and nowhere else.

const $ = (id) => document.getElementById(id);
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v; else el.setAttribute(k, v);
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}
const money = (n) => "$" + (Number.isInteger(n) || n >= 100 ? Math.round(n).toLocaleString("en-US") : n.toFixed(2));
const FIELD = {
  state: "State", age: "Your age", spouse: "Spouse", children: "Children's ages", earned: "Earnings",
  social_security: "Social Security", other_income: "Other income", child_support: "Child support",
  rent: "Housing cost", childcare: "Child care", medical: "Medical costs", assets: "Savings",
  pregnant: "Pregnant", disabled: "Disability", utilities: "Utilities", "not counted": "Not counted",
};

async function post(path, body) {
  const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-Claimable": "1" }, body: JSON.stringify(body) });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Something went wrong. Check the description and try again.");
  return data;
}

function setStatus(msg, err) { const s = $("status"); s.textContent = msg; s.classList.toggle("err", !!err); }

async function check() {
  const text = $("text").value.trim();
  if (text.length < 10) { setStatus("Tell us a little more about your household first.", true); $("text").focus(); return; }
  $("go").disabled = true;
  setStatus("Checking eight programs…");
  try {
    const a = await post("/api/check", { text });
    setStatus("");
    if (a.status === "need_more") showQuestions(a); else showResults(a);
  } catch (e) {
    setStatus(e.message, true);
  } finally {
    $("go").disabled = false;
  }
}

function showQuestions(a) {
  $("results").hidden = true;
  const f = $("q-form");
  f.replaceChildren();
  a.questions.forEach((q, i) => {
    f.append(h("div", { class: "q" }, h("label", { for: "q" + i }, q.question), h("input", { type: "text", id: "q" + i, "data-field": q.field, autocomplete: "off" })));
  });
  f.append(h("div", { class: "actions" }, h("button", { type: "submit" }, "Continue")));
  $("questions").hidden = false;
  f.querySelector("input").focus();
}

function answerQuestions(ev) {
  ev.preventDefault();
  const extra = [...$("q-form").querySelectorAll("input")].map((i) => i.value.trim()).filter(Boolean)
    .map((v) => (/[.!?]$/.test(v) ? v : v + "."));
  if (!extra.length) return;
  $("text").value = ($("text").value.trim() + " " + extra.join(" ")).trim();
  $("questions").hidden = true;
  check();
}

function value(p) {
  if (p.monthly) return money(p.monthly) + " a month";
  if (p.annual) return money(p.annual) + " a year";
  if (p.program === "medicaid" || p.program === "chip") return "Health coverage";
  if (p.program === "wic") return "Food package";
  if (p.program === "school_meals") return p.name.startsWith("Reduced") ? "Reduced price" : "Free meals";
  return "";
}

function program(p, open) {
  const steps = h("ol", { class: "steps" }, p.steps.map((s) => h("li", { class: s.passed === true ? "pass" : s.passed === false ? "fail" : null },
    s.text, s.source ? h("span", { class: "src" }, "Source: ", h("a", { href: s.source.url, rel: "noopener", target: "_blank" }, s.source.title)) : null)));
  const apply = p.status === "likely" ? h("div", { class: "apply" },
    h("p", {}, h("strong", {}, "How to apply: "), h("a", { href: p.apply, rel: "noopener", target: "_blank" }, p.apply.replace(/^https:\/\/(www\.)?/, ""))),
    p.bring.length ? h("p", {}, "Usually asked for:") : null,
    p.bring.length ? h("ul", {}, p.bring.map((b) => h("li", {}, b))) : null) : null;
  return h("li", { class: "program" },
    h("header", {}, h("h3", {}, p.name), h("span", { class: "value" }, p.status === "likely" ? value(p) : "Not likely")),
    p.who_names && p.who_names.length && p.status === "likely" ? h("p", { class: "who" }, "For " + p.who_names.join(", ")) : null,
    h("details", { open: open ? "" : null }, h("summary", {}, p.status === "likely" ? "Why you may qualify" : "Why not"), steps, apply));
}

function showResults(a) {
  $("questions").hidden = true;
  const sum = $("summary");
  sum.replaceChildren();
  const m = a.summary.match(/\$[\d,]+ a year/);
  if (m) {
    const [before, after] = a.summary.split(m[0]);
    sum.append(before, h("span", { class: "amount" }, m[0]), after);
  } else sum.textContent = a.summary;
  $("asof").textContent = "Based on " + a.as_of + ".";

  const dl = $("facts");
  dl.replaceChildren();
  for (const f of a.facts) {
    const v = Array.isArray(f.value) ? f.value.map((x) => (x === null ? "?" : x)).join(", ") : typeof f.value === "number" ? (f.field === "age" ? f.value : money(f.value) + (f.field === "assets" ? "" : " a month")) : f.value === true ? "Yes" : String(f.value);
    dl.append(h("dt", {}, FIELD[f.field] || f.field), h("dd", {}, v, " ", f.quote ? h("q", {}, f.quote) : null));
  }
  $("assumed").textContent = [a.assumed.length ? "We assumed " + a.assumed.join("; ") + "." : "", ...(a.notes || [])].filter(Boolean).join(" ");

  const likely = a.programs.filter((p) => p.status === "likely");
  const order = a.likely;
  likely.sort((x, y) => order.indexOf(x.program) - order.indexOf(y.program));
  $("ledger").replaceChildren(...likely.map((p, i) => program(p, i === 0)));
  const others = a.programs.filter((p) => p.status !== "likely");
  $("others").replaceChildren(...others.map((p) => program(p, false)));
  $("others-h").textContent = others.length ? `Programs that don't look likely (${others.length})` : "";
  $("results").hidden = false;
  $("r-h").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
}

async function loadExamples() {
  try {
    const r = await fetch("/api/examples");
    const ex = await r.json();
    $("examples").replaceChildren(...ex.map((e) => {
      const b = h("button", { type: "button" }, e.label);
      b.addEventListener("click", () => { $("text").value = e.text; $("text").focus(); });
      return b;
    }));
  } catch { /* examples are optional */ }
}

$("describe").addEventListener("submit", (ev) => { ev.preventDefault(); check(); });
$("q-form").addEventListener("submit", answerQuestions);
loadExamples();
