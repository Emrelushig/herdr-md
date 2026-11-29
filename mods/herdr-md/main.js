// herdr.md panel: shows and edits the shared agent context inside Herdr.
// Save → writes the file and runs sync.py to refresh every agent's copy.
// Shows as a side block (layout node id "herdr-md") or as a window (palette: "herdr.md").
import { View, div, svg } from "gpui-kit";
import { v_flex, h_flex, EditorState, Editor } from "gpui-base";
import { exec, home, notify, readTextFile, writeTextFile, watchFolder, nextCommand, run, theme, settings, checking, props, closeOverlay } from "herdr";

const ROOT = () => home().replace(/\\/g, "/") + "/.herdr-md";
const FILE = () => ROOT() + "/herdr.md";

// python3 on macOS/Linux, python on Windows (whose python3 is often a non-working store stub).
async function python(args) {
  let first = null;
  for (const cmd of ["python3", "python"]) {
    try {
      const r = await exec(cmd, args, { timeout: 20000 });
      if (r.code === 0) return r;
      first ??= r;
    } catch (e) { first ??= { code: -1, stdout: "", stderr: String(e) }; }
  }
  return first;
}

export default class HerdrMd extends View {
  init(_props, cx) {
    this.disk = null;      // last text read from disk
    this.ed = null;
    this.dirty = false;
    this.status = "";
    this.busy = false;
    if (checking()) return;
    cx.spawn(async (cx) => { await this.load(cx); });
    // Reload when the file changes outside (defter.py, another agent) and nothing is unsaved.
    cx.spawn(async (cx) => {
      for (;;) {
        this.watch = watchFolder(ROOT());
        const paths = await this.watch;
        if (this.closed) return;
        if (paths.some(p => /herdr\.md$/i.test(p) || p.replace(/\\/g, "/").replace(/\/$/, "") === ROOT())) await this.load(cx);
      }
    });
    cx.spawn(async (cx) => {
      for (;;) {
        const c = await nextCommand();
        if (c === "save") await this.save(cx);
        else if (c === "sync") await this.sync(cx);
        else if (c === "focus") this.ed?.focus();
        cx.notify();
      }
    });
  }

  async close() { this.closed = true; this.watch?.cancel(); this.ed?.release(); }

  async load(cx, force = false) {
    const text = await readTextFile(FILE());
    if (text === null) { this.status = "herdr.md not found"; cx.notify(); return; }
    if (!this.ed) {
      const t = theme();
      this.ed = EditorState.new({
        language: "markdown", value: text, soft_wrap: true, line_numbers: false, folding: false,
        font_family: settings().font_family,
        syntax: { heading: t.ansi4, strong: t.ansi3, code: t.ansi2, list: t.ansi5, link: t.ansi6, quote: t.dim, comment: t.dim },
      });
      this.ed.on("change", (_e, cx) => {
        const d = this.ed.value() !== this.disk;
        if (d !== this.dirty) { this.dirty = d; cx.notify(); }
      });
      this.disk = text;
    } else if (text !== this.disk) {
      if (this.dirty && !force) {
        this.status = "File changed outside · press Reload to get it";
      } else {
        this.ed.set_value(text);
        this.dirty = false;
        this.status = "Updated from disk";
      }
      this.disk = text;
    }
    cx.notify();
  }

  async save(cx) {
    if (!this.ed || this.busy) return;
    const next = this.ed.value();
    if (next === this.disk) { await this.sync(cx); return; }
    this.busy = true; cx.notify();
    try {
      const current = await readTextFile(FILE());
      if (current !== this.disk) {
        this.status = "Not saved: the file changed elsewhere";
        notify({ title: "herdr.md not saved", body: "The file changed while you were editing (e.g. defter.py). Press Reload and redo your change.", level: "warning" });
        return;
      }
      await writeTextFile(FILE(), next, current);
      this.disk = next; this.dirty = false;
    } catch (e) {
      this.status = "Save failed";
      notify({ title: "herdr.md save failed", body: String(e), level: "error" });
      return;
    } finally { this.busy = false; cx.notify(); }
    await this.sync(cx, "Saved · ");
  }

  async sync(cx, prefix = "") {
    this.busy = true; cx.notify();
    try {
      const r = await python([ROOT() + "/sync.py"]);
      const out = (r.stdout || r.stderr || "").trim();
      this.status = prefix + (r.code === 0 ? (out || "Synced") : "Sync failed");
      if (r.code !== 0) notify({ title: "herdr.md sync failed", body: out.slice(-300), level: "error" });
    } catch (e) {
      this.status = "Sync failed";
      notify({ title: "herdr.md sync failed", body: String(e), level: "error" });
    }
    this.busy = false; cx.notify();
  }

  render() {
    const t = theme();
    const stop = (_e, cx) => cx.stop_propagation();
    const button = (id, label, onClick, primary = false) => h_flex().id(id).h(24).px(9).flex_none().items_center().rounded(6)
      .text_size(12).bg(primary ? t.solid : t.surface).text_color(primary ? t.solid_foreground : t.muted)
      .border(1).border_color(t.border).hover(s => s.bg(t.hover).text_color(t.foreground))
      .on_mouse_down("left", stop).on_click(onClick).child(label);
    const header = h_flex().h(38).px(10).gap(6).items_center().flex_none().border_b(1).border_color(t.border)
      .child(svg("mods/herdr-md/doc.svg").size(14).text_color(t.accent))
      .child(div().text_size(13).font_semibold().text_color(t.foreground).child("herdr.md"))
      .child(div().text_size(11).text_color(this.dirty ? t.working : t.dim).child(this.dirty ? "● unsaved" : ""))
      .child(div().flex_1())
      .child(button("hm-reload", "Reload", (_e, cx) => cx.spawn(async (cx) => this.load(cx, true))))
      .child(button("hm-sync", this.busy ? "…" : "Sync", (_e, cx) => { if (!this.busy) cx.spawn(async (cx) => this.sync(cx)); }))
      .child(button("hm-save", "Save", (_e, cx) => cx.spawn(async (cx) => this.save(cx)), this.dirty))
      .child(div().id("hm-close").size(24).flex_none().flex().items_center().justify_center().rounded(6).text_color(t.dim)
        .hover(s => s.bg(t.hover).text_color(t.foreground)).on_mouse_down("left", stop)
        .on_click(() => { const o = props()?.overlay; if (o) closeOverlay(o); else run("layout.hide", { id: "herdr-md" }); }).child(svg("mods/pane/close.svg").size(12)));
    const body = this.ed
      ? Editor.new(this.ed).font_family(settings().font_family).text_size(13).flex_1().min_h(0)
      : div().flex_1().p(12).text_color(t.dim).text_size(12).child(this.status || "Loading…");
    const footer = h_flex().h(24).px(10).items_center().flex_none().border_t(1).border_color(t.border)
      .text_size(11).text_color(t.dim).child(div().truncate().child(this.status || "Ctrl+S to save · saving syncs every agent"));
    return v_flex().id("herdr-md-root").size_full().min_w(0).bg(t.chrome).child(header).child(body).child(footer);
  }
}
