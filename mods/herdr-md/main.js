// herdr.md panel: shows and edits the shared agent context inside Herdr.
// Reads and saves go through ~/.herdr-md/store.py, which holds the same OS lock as log.py and
// sync.py, refuses to overwrite a newer file, and syncs every agent's copy after a save.
// Shows as a side block (layout node id "herdr-md", or props.block) or as a window (palette).
import { View, div, svg } from "gpui-kit";
import { v_flex, h_flex, EditorState, Editor } from "gpui-base";
import { exec, home, appHome, notify, readTextFile, writeTextFile, watchFolder, nextCommand, run, theme, settings, checking, props, closeOverlay } from "herdr";

const SCRIPTS = () => home().replace(/\\/g, "/") + "/.herdr-md";
const DRAFT = () => appHome().replace(/\\/g, "/") + "/data/herdr-md-draft.md";
// python3 on macOS/Linux; on Windows python3 is often a store stub, so also try python and py -3.
const PYTHONS = [["python3"], ["python"], ["py", "-3"]];
const PY_CHECK = ["-c", "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)"];

export default class HerdrMd extends View {
  init(_props, cx) {
    this.base = null;      // { text, sha } the editor's draft is based on
    this.path = null;      // the source file, as store.py resolved it
    this.ed = null;
    this.dirty = false;
    this.outside = false;  // the file changed on disk while there were unsaved edits
    this.status = "";
    this.busy = false;
    this.polling = false;
    this.python = null;
    if (checking()) return;
    cx.spawn(async (cx) => { await this.op(cx, () => this.load(cx)); this.watch(cx); });
    // Fallback when folder watching is unavailable: re-read every 10 s (cheap: sha compare).
    cx.timer.every(10000, (cx) => { if (this.polling && !this.busy) cx.spawn(async (cx) => this.load(cx)); });
    cx.spawn(async (cx) => {
      for (;;) {
        const c = await nextCommand();
        if (c === "save") await this.op(cx, () => this.save(cx));
        else if (c === "sync") await this.op(cx, () => this.sync(cx));
        else if (c === "reload") await this.op(cx, () => this.load(cx, true));
        else if (c === "focus") this.ed?.focus();
        cx.notify();
      }
    });
  }

  async close() { this.closed = true; this.watcher?.cancel(); this.ed?.release(); }

  // One operation at a time, for buttons and keys alike.
  async op(cx, fn) {
    if (this.busy) return;
    this.busy = true; cx.notify();
    try { await fn(); } finally { this.busy = false; cx.notify(); }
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

  async watch(cx) {
    for (;;) {
      try {
        this.watcher = watchFolder(SCRIPTS());
        const paths = await this.watcher;
        if (this.closed) return;
        const name = (this.path || "herdr.md").replace(/\\/g, "/").split("/").pop().toLowerCase();
        const root = SCRIPTS().toLowerCase().replace(/\/$/, "");
        if (paths.some(p => { const q = p.replace(/\\/g, "/").toLowerCase().replace(/\/$/, ""); return q.endsWith("/" + name) || q === root; })) {
          if (!this.busy) await this.load(cx);
        }
      } catch (e) {
        if (this.closed) return;
        this.polling = true;  // e.g. Herdr's watch limit reached: fall back to the timer
        this.status = "Watching unavailable · checking every 10 s";
        cx.notify();
        return;
      }
    }
  }

  async load(cx, force = false) {
    let d;
    try { d = await this.store(["read"]); }
    catch (e) { this.status = "Can't read herdr.md: " + e.message; cx.notify(); return; }
    if (d.error) { this.status = d.error; cx.notify(); return; }
    this.path = d.path;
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
      this.base = { text: d.text, sha: d.sha };
    } else if (force || d.sha !== this.base.sha) {
      if (this.dirty && !force) {
        // Keep the draft and the version it is based on; Save will refuse and say so.
        this.outside = true;
        this.status = "herdr.md changed outside · Reload to get it (discards your edits)";
      } else {
        this.ed.set_value(d.text);
        this.base = { text: d.text, sha: d.sha };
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
      await writeTextFile(draft, text, await readTextFile(draft));
      const r = await this.store(["save", draft, this.base.sha]);
      if (r.conflict) {
        this.outside = true;
        this.status = "Not saved: herdr.md changed since you opened it";
        notify({ title: "herdr.md not saved", body: "Another agent changed the file while you were editing. Copy your edit, press Reload, then apply it again.", level: "warning" });
      } else if (r.saved) {
        this.base = { text, sha: r.sha };
        this.dirty = this.ed.value() !== text;  // typing during the save stays unsaved
        this.outside = false;
        this.status = `Saved · ${r.checked} agent files checked, ${r.changed} updated` + (r.errors?.length ? `, ${r.errors.length} failed` : "");
        if (r.errors?.length) notify({ title: "herdr.md saved, some agents not updated", body: r.errors.join("\n").slice(-400), level: "warning" });
      } else {
        throw new Error(r.error || "unknown error");
      }
    } catch (e) {
      this.status = "Save failed";
      notify({ title: "herdr.md save failed", body: String(e.message || e), level: "error" });
    }
    cx.notify();
  }

  async sync(cx) {
    try {
      const r = await this.py([SCRIPTS() + "/sync.py"]);
      const out = (r.stdout || "").trim();
      this.status = out || (r.code === 0 ? "Synced" : "Sync failed");
      if (r.code !== 0) notify({ title: "herdr.md sync had errors", body: (r.stderr || out).trim().slice(-400), level: "error" });
    } catch (e) {
      this.status = "Sync failed";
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
    const flag = this.outside ? "● changed outside" : this.dirty ? "● unsaved" : "";
    const header = h_flex().h(38).px(10).gap(6).items_center().flex_none().border_b(1).border_color(t.border)
      .child(svg("mods/herdr-md/doc.svg").size(14).text_color(t.accent))
      .child(div().text_size(13).font_semibold().text_color(t.foreground).child("herdr.md"))
      .child(div().text_size(11).text_color(this.outside ? t.blocked : t.working).child(flag))
      .child(div().flex_1())
      .child(button("hm-reload", "Reload", action((cx) => this.load(cx, true))))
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
