// herdr.md panel: shows and edits the shared agent context inside Herdr.
// Reads and saves go through ~/.herdr-md/store.py, which holds the same OS lock as log.py and
// sync.py and refuses to overwrite a newer file; after a save the panel runs sync.py as a second step.
// Shows as a side block (layout node id "herdr-md", or props.block) or as a window (palette).
import { View, div, svg } from "gpui-kit";
import { v_flex, h_flex, EditorState, Editor } from "gpui-base";
import { exec, home, appHome, notify, writeTextFile, watchFolder, nextCommand, run, theme, settings, checking, props, closeOverlay } from "herdr";

const SCRIPTS = () => home().replace(/\\/g, "/") + "/.herdr-md";
// A new draft file per save: two panels (or two saves) never share one. store.py deletes it.
const DRAFT = () => appHome().replace(/\\/g, "/") + "/data/herdr-md-draft-" + Date.now().toString(36) + Math.random().toString(36).slice(2, 8) + ".md";
const dirOf = (p) => (p ? p.replace(/\\/g, "/").replace(/\/[^/]*$/, "") : null);
// python3 on macOS/Linux; on Windows python3 is often a store stub, so also try python and py -3.
const PYTHONS = [["python3"], ["python"], ["py", "-3"]];
const PY_CHECK = ["-c", "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)"];
// sync.py prints one "[herdr.md] <path>: <error>" line per failed target. Name EVERY failed target,
// never cut: each as the shortest path tail (folder/file, then more folders) that no other failed
// target shares, up to the full path. Then the count and the first reason.
const errorLines = (text) => {
  const lines = String(text || "").trim().split("\n").map(l => l.replace(/^\[herdr\.md\]\s*/, "").trim()).filter(Boolean);
  const failed = [], other = [];
  for (const l of lines) {
    const i = l.indexOf(": ");
    const path = i > 0 ? l.slice(0, i).replace(/\\/g, "/") : "";
    if (/\.md$/i.test(path)) failed.push({ raw: l.slice(0, i), parts: path.split("/"), why: l.slice(i + 2) });
    else other.push(l);
  }
  if (!failed.length) return lines.join("\n");
  const tail = (f, n) => f.parts.slice(-n).join("/");
  for (const f of failed) {
    let n = Math.min(2, f.parts.length);
    while (n < f.parts.length && failed.some(g => g !== f && tail(g, n).toLowerCase() === tail(f, n).toLowerCase())) n++;
    f.name = tail(f, n);
  }
  // Still equal (e.g. a "\" inside a Linux folder name): show those exactly as sync.py printed them.
  // sync.py writes each real file once, so two failed targets never share the raw path.
  for (const f of failed) {
    if (failed.some(g => g !== f && g.name.toLowerCase() === f.name.toLowerCase())) f.name = f.raw;
  }
  return `Not updated (${failed.length}): ${failed.map(f => f.name).join(", ")}\nFirst reason: ${failed[0].why}` +
    (other.length ? "\n" + other.join("\n") : "");
};

export default class HerdrMd extends View {
  init(_props, cx) {
    this.base = null;      // { text, sha, path } the editor's draft is based on
    this.path = null;      // the source file as store.py last resolved it (real path)
    this.ed = null;
    this.dirty = false;
    this.outside = false;  // the file changed on disk while there were unsaved edits
    this.status = "";
    this.busy = false;     // an operation (Save/Sync/Reload) is running
    this.reading = false;  // a background read is running
    this.pending = false;  // something wanted a read while busy: do one afterwards
    this.gen = 0;          // bumped when an operation starts and ends; a read that started earlier is stale
    this.polling = false;
    this.readError = null; // last background/foreground read error, until a read succeeds
    this.retryWatch = null;
    this.python = null;
    this.watchDir = null;
    if (checking()) return;
    cx.spawn(async (cx) => { await this.op(cx, () => this.read(cx, { own: true })); });
    cx.spawn(async (cx) => this.watch(cx));
    // Catch-up for missed watch events: a cheap sha compare every 30 s (every 10 s when watching failed).
    // While watching is down, every 6th tick (about a minute) also wakes the watcher to try again.
    let tick = 0;
    cx.timer.every(10000, (cx) => {
      tick++;
      if (this.polling && tick % 6 === 0) this.wakeWatch();
      if (this.polling || tick % 3 === 0) cx.spawn(async (cx) => this.bg(cx));
    });
    cx.spawn(async (cx) => {
      for (;;) {
        const c = await nextCommand();
        if (c === "save") await this.op(cx, () => this.save(cx));
        else if (c === "sync") await this.op(cx, () => this.sync(cx));
        else if (c === "reload") await this.op(cx, () => this.read(cx, { force: true, own: true }));
        else if (c === "focus") this.ed?.focus();
        cx.notify();
      }
    });
  }

  async close() { this.closed = true; this.watcher?.cancel(); this.wakeWatch(); this.ed?.release(); }

  wakeWatch() { const r = this.retryWatch; this.retryWatch = null; r?.(); }

  // One operation at a time, for buttons and keys alike. Reads that were in flight are made stale.
  async op(cx, fn) {
    if (this.busy) return;
    this.busy = true; this.gen++; cx.notify();
    try { await fn(); } finally {
      this.busy = false; this.gen++; cx.notify();
      if (this.pending) cx.spawn(async (cx) => this.bg(cx));
    }
  }

  // Background read (watcher, timers): never runs while an operation is busy, it just asks for one later.
  async bg(cx) {
    if (this.closed) return;
    if (this.busy || this.reading) { this.pending = true; return; }
    this.reading = true;
    try {
      do { this.pending = false; await this.read(cx); } while (this.pending && !this.busy && !this.closed);
    } finally { this.reading = false; }
  }

  async py(args) {
    if (!this.python) {
      for (const cmd of PYTHONS) {
        try {
          const r = await exec(cmd[0], [...cmd.slice(1), ...PY_CHECK], { timeout: 10000 });
          if (r.code === 0) { this.python = cmd; break; }
        } catch { /* not installed */ }
      }
      if (!this.python) throw new Error("Python 3 not found (tried python3, python, py -3)");
    }
    return exec(this.python[0], [...this.python.slice(1), ...args], { timeout: 30000 });
  }

  async store(args) {
    const r = await this.py([SCRIPTS() + "/store.py", ...args]);
    let data = null;
    try { data = JSON.parse((r.stdout || "").trim().split("\n").pop()); } catch { /* not JSON */ }
    if (!data) throw new Error((r.stderr || r.stdout || `store.py exited ${r.code}`).trim().slice(-300));
    return data;
  }

  // Watches the folder of the source file (it can be moved with config.json); restarts if that folder changes.
  async watch(cx) {
    while (!this.closed) {
      const dir = dirOf(this.path);
      if (!dir) { await new Promise((resolve) => { this.pathKnown = resolve; }); continue; }
      this.watchDir = dir;
      try {
        this.watcher = watchFolder(dir);
        const paths = await this.watcher;
        if (this.closed) return;
        this.polling = false;
        if (this.watchDir !== dirOf(this.path)) continue;  // cancelled because the folder moved
        const name = this.path.replace(/\\/g, "/").split("/").pop().toLowerCase();
        const root = dir.toLowerCase().replace(/\/$/, "");
        if (paths.some(p => { const q = p.replace(/\\/g, "/").toLowerCase().replace(/\/$/, ""); return q.endsWith("/" + name) || q === root; })) {
          await this.bg(cx);
        }
      } catch (e) {
        if (this.closed) return;
        if (this.watchDir !== dirOf(this.path)) continue;
        // e.g. Herdr's watch limit reached or no such folder: poll with the timer, and try to watch
        // again when the timer wakes us (about a minute) or the source folder changes.
        this.polling = true;
        if (!this.ed) this.status = "Watching unavailable · checking every 10 s";
        cx.notify();
        await new Promise((resolve) => { this.retryWatch = resolve; });
      }
    }
  }

  // The only place that reads the file. A result is dropped when an operation started or ended
  // meanwhile (gen changed) or, for background reads, while one is running; then a later read follows.
  async read(cx, { force = false, own = false } = {}) {
    const g = this.gen;
    let d = null, err = null;
    try { d = await this.store(["read"]); if (d.error) err = d.error; } catch (e) { err = e.message; }
    if (this.closed) return;
    if (g !== this.gen || (this.busy && !own)) { this.pending = true; return; }
    if (err) {
      // Visible until a later read succeeds (flag in the header), even from a background read.
      this.readError = err;
      this.status = "Can't read herdr.md: " + err;
      cx.notify();
      return;
    }
    if (this.readError) { this.readError = null; this.status = ""; }
    this.path = d.path;
    if (this.watchDir && this.watchDir !== dirOf(d.path)) { this.watcher?.cancel(); this.wakeWatch(); }
    this.pathKnown?.();
    if (!this.ed) {
      const t = theme();
      this.ed = EditorState.new({
        language: "markdown", value: d.text, soft_wrap: true, line_numbers: false, folding: false,
        font_family: settings().font_family,
        syntax: { heading: t.ansi4, strong: t.ansi3, code: t.ansi2, list: t.ansi5, link: t.ansi6, quote: t.dim, comment: t.dim },
      });
      this.ed.on("change", (_e, cx) => {
        const dirty = this.ed.value() !== this.base?.text;
        if (dirty !== this.dirty) { this.dirty = dirty; cx.notify(); }
      });
      this.base = { text: d.text, sha: d.sha, path: d.path };
    } else if (force || d.sha !== this.base.sha || d.path !== this.base.path) {
      if (this.dirty && !force) {
        // Keep the draft and the version it is based on; Save will refuse and say so.
        this.outside = true;
        this.status = "herdr.md changed outside · Reload to get it (discards your edits)";
      } else {
        this.ed.set_value(d.text);
        this.base = { text: d.text, sha: d.sha, path: d.path };
        this.dirty = false; this.outside = false;
        this.status = force ? "Reloaded" : "Updated from disk";
      }
    }
    cx.notify();
  }

  async save(cx) {
    if (!this.ed || !this.base) return;
    const text = this.ed.value();
    if (text === this.base.text) return this.sync(cx);
    try {
      const draft = DRAFT();
      await writeTextFile(draft, text, null);  // new file: nothing to read first, no size limit on an old draft
      const r = await this.store(["save", draft, this.base.path, this.base.sha]);
      if (r.conflict) {
        this.outside = true;
        this.status = r.reason ? "Not saved: " + r.reason : "Not saved: herdr.md changed since you opened it";
        notify({ title: "herdr.md not saved", body: "The file changed while you were editing (or the source moved). Copy your edit, press Reload, then apply it again.", level: "warning" });
      } else if (r.saved) {
        // The source is written: the editor is based on it now, whatever the sync below does.
        this.base = { text, sha: r.sha, path: this.base.path };
        this.dirty = this.ed.value() !== text;  // typing during the save stays unsaved
        this.outside = false;
        this.status = "Saved · syncing…";
        cx.notify();
        await this.sync(cx, "Saved · ");
        return;
      } else {
        throw new Error(r.error || "unknown error");
      }
    } catch (e) {
      this.status = "Save failed: " + String(e.message || e).slice(0, 120);
      notify({ title: "herdr.md save failed", body: String(e.message || e), level: "error" });
    }
    cx.notify();
  }

  // Runs sync.py; `prefix` is "Saved · " when it follows a save (the save counts even if this fails).
  async sync(cx, prefix = "") {
    try {
      const r = await this.py([SCRIPTS() + "/sync.py"]);
      const out = (r.stdout || "").trim();
      this.status = prefix + (out || (r.code === 0 ? "Synced" : "Sync failed"));
      if (r.code !== 0) notify({ title: prefix ? "herdr.md saved, some agents not updated" : "herdr.md sync had errors", body: errorLines(r.stderr || out), level: prefix ? "warning" : "error" });
    } catch (e) {
      this.status = prefix + "Sync failed";
      notify({ title: "herdr.md sync failed", body: String(e.message || e), level: "error" });
    }
    cx.notify();
  }

  render() {
    const t = theme();
    const stop = (_e, cx) => cx.stop_propagation();
    const button = (id, label, onClick, primary = false) => h_flex().id(id).h(24).px(9).flex_none().items_center().rounded(6)
      .text_size(12).bg(primary ? t.solid : t.surface).text_color(primary ? t.solid_foreground : t.muted)
      .border(1).border_color(t.border).hover(s => s.bg(t.hover).text_color(t.foreground))
      .on_mouse_down("left", stop).on_click(onClick).child(label);
    const action = (fn) => (_e, cx) => cx.spawn(async (cx) => this.op(cx, () => fn(cx)));
    const flag = this.readError ? "● can't read" : this.outside ? "● changed outside" : this.dirty ? "● unsaved" : "";
    const header = h_flex().h(38).px(10).gap(6).items_center().flex_none().border_b(1).border_color(t.border)
      .child(svg("mods/herdr-md/doc.svg").size(14).text_color(t.accent))
      .child(div().text_size(13).font_semibold().text_color(t.foreground).child("herdr.md"))
      .child(div().text_size(11).text_color(this.outside || this.readError ? t.blocked : t.working).child(flag))
      .child(div().flex_1())
      .child(button("hm-reload", "Reload", action((cx) => this.read(cx, { force: true, own: true }))))
      .child(button("hm-sync", this.busy ? "…" : "Sync", action((cx) => this.sync(cx))))
      .child(button("hm-save", "Save", action((cx) => this.save(cx)), this.dirty))
      .child(div().id("hm-close").size(24).flex_none().flex().items_center().justify_center().rounded(6).text_color(t.dim)
        .hover(s => s.bg(t.hover).text_color(t.foreground)).on_mouse_down("left", stop)
        .on_click(() => {
          const p = props() ?? {};
          if (p.overlay) closeOverlay(p.overlay);
          else run("layout.hide", { id: p.block ?? "herdr-md" });
        }).child(svg("mods/pane/close.svg").size(12)));
    const body = this.ed
      ? Editor.new(this.ed).font_family(settings().font_family).text_size(13).flex_1().min_h(0)
      : div().flex_1().p(12).text_color(t.dim).text_size(12).child(this.status || "Loading…");
    const footer = h_flex().h(24).px(10).items_center().flex_none().border_t(1).border_color(t.border)
      .text_size(11).text_color(t.dim).child(div().truncate().child(this.status || "Save writes herdr.md and syncs every agent"));
    return v_flex().id("herdr-md-root").size_full().min_w(0).bg(t.chrome).child(header).child(body).child(footer);
  }
}
