# HERDR SHARED CONTEXT — read by every agent (Claude, Codex, Antigravity/Gemini, Grok)

Single source: `~/.herdr-md/herdr.md`
Your AGENTS.md / GEMINI.md holds a COPY of it (refreshed on every sync, log trimmed).
To add a lasting fact or rule, edit the SOURCE file (or the herdr.md panel in Herdr), never the copy.

## Shared working rhythm (everyone follows it)
Log tool: `python ~/.herdr-md/log.py <command>` (or `python3`; your name comes from HERDR_AGENT, or pass `--agent <name>` — required for writing)
1. Before starting: `log.py show` — see who is working on what; if someone holds the same files, coordinate.
2. When you start: `log.py start "task — files/folder you will touch"`
3. Important decision/finding: `log.py note "one line"` (anything another agent should know)
4. When finished: `log.py done "result, report path"`
In long sessions, re-read the source file before a new task; your copy stays as it was at launch.

## Am I inside Herdr?
- If the `HC_TERMINAL_ID` env var is set, you are in a Herdr tab (hc commands work, other agents are in sibling tabs).
- Never run `hc server restart/stop` from inside Herdr — it kills every session.

## About the user
- (Write here how the user wants to be addressed, which language to reply in, their preferences.)

## Rules
- Don't delete/overwrite a file another agent holds in "Active work" without telling them.
- When editing herdr.md by hand, leave the Active work / Shared log sections alone; log.py owns them.
- (Add your own: quota order between accounts, paths, conventions…)

## Map
- (Where your projects, briefs and reports live.)

## Active work

## Shared log
