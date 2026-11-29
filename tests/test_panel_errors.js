// Checks the panel's sync-warning summary: every failed target is named, never cut.
// Run: node tests/test_panel_errors.js
const fs = require("fs");
const path = require("path");
const src = fs.readFileSync(path.join(__dirname, "..", "mods", "herdr-md", "main.js"), "utf8");
const errorLines = new Function(src.match(/const errorLines = [\s\S]*?\n};/)[0] + "\nreturn errorLines;")();

let fail = 0;
const check = (name, ok, extra = "") => { console.log((ok ? "OK   " : "FAIL ") + name + (ok ? "" : "  " + extra)); if (!ok) fail++; };

const lines = ["0 agent files checked, 0 updated, 7 failed."];
for (let i = 1; i <= 7; i++) {
  lines.push(`[herdr.md] C:\\Users\\Some Very Long User Name\\deep\\nested\\folder\\codex-${i}\\AGENTS.md: [WinError 5] Access is denied`);
}
lines.push("[herdr.md] /home/me/a very long folder name that goes on and on/.gemini/GEMINI.md: changed by another program while syncing");
const out = errorLines(lines.join("\n"));
console.log(out);
check("all 8 failed targets are named", [1, 2, 3, 4, 5, 6, 7].every(i => out.includes(`codex-${i}/AGENTS.md`)) && out.includes(".gemini/GEMINI.md"), out);
check("count is shown", out.includes("Not updated (8)"), out);
check("first reason is shown", out.includes("First reason: [WinError 5] Access is denied"), out);
const dup = errorLines([
  "[herdr.md] /work/team-east/codex/AGENTS.md: denied",
  "[herdr.md] /work/team-west/codex/AGENTS.md: denied",
  "[herdr.md] C:\\a\\x\\codex\\AGENTS.md: denied",
  "[herdr.md] C:\\b\\x\\codex\\AGENTS.md: denied",
  "[herdr.md] /home/me/.gemini/GEMINI.md: denied",
].join("\n"));
console.log(dup);
check("same folder/file under different parents are told apart",
  dup.includes("team-east/codex/AGENTS.md") && dup.includes("team-west/codex/AGENTS.md")
  && dup.includes("a/x/codex/AGENTS.md") && dup.includes("b/x/codex/AGENTS.md") && dup.includes(", .gemini/GEMINI.md"), dup);
const names = dup.split("\n")[0].replace(/^Not updated \(\d+\): /, "").split(", ");
check("every shown name is unique", new Set(names.map(n => n.toLowerCase())).size === names.length, names.join(" | "));
const bs = errorLines([
  "[herdr.md] /work/team\\east/codex/AGENTS.md: denied",
  "[herdr.md] /work/team/east/codex/AGENTS.md: denied",
].join("\n"));
console.log(bs);
const bsNames = bs.split("\n")[0].replace(/^Not updated \(\d+\): /, "").split(", ");
check("a backslash inside a Linux folder name doesn't merge two targets",
  bsNames.length === 2 && bsNames[0] !== bsNames[1] && bs.includes("/work/team\\east/codex/AGENTS.md"), bs);
check("plain text without targets passes through", errorLines("[herdr.md] sync failed: config.json is not valid JSON") === "sync failed: config.json is not valid JSON");
process.exit(fail ? 1 : 0);
