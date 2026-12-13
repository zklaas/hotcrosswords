# claude-hot-cross-words-docker

Hot Cross Words' own copy of claude-docker: Claude Code in a locked-down Docker container, used for
the **Claude suggestions** (words and clues) in the crossword editor. Forked from Searle's copy on
2026-12-12 and maintained here; it does not depend on, or share anything with, any other
claude-docker install or application. It has its own images (`claude-hot-cross-words-docker:latest`,
`claude-hot-cross-words-docker-proxy:latest`), settings (`~/.config/claude-hot-cross-words-docker`),
sign-in, sessions and held memory (`~/.local/share/claude-hot-cross-words-docker`), and its own
default folder (`~/Documents/HotCrossWords`).

What a suggestion can do: nothing but answer. Hot Cross Words passes an empty folder (read-only),
the session has no tools at all, reaches only Anthropic (through a proxy container), and runs under
a policy it cannot change (no hooks, no MCP servers, no connectors). It runs headless:

    claude-hot-cross-words-docker --suggest DIR --prompt-file PROMPT [--brief-file BRIEF] [--model NAME]

prints Claude Code's `stream-json` (one JSON object a line) on stdout and everything else on stderr.

    claude-hot-cross-words-docker --serve DIR [--brief-file BRIEF] [--model NAME]

keeps one container running while the editor is open: `{"type":"serve_ready"}` when it is up; each
stdin line naming a prompt file runs a fresh, separate `claude -p` inside it (same limits as
`--suggest`), ending with `{"type":"serve_done","rc":N}`; `cancel` stops the request in progress;
end of stdin or SIGTERM ends the session (sign-in saved, containers removed).

    bash install.sh                            # install the launcher and build files
    claude-hot-cross-words-docker --rebuild    # build the two images (the first Claude suggestion does this)
    claude-hot-cross-words-docker --selftest   # check each protection
    claude-hot-cross-words-docker --help       # everything else

The `--suggest` mode: claude -p with `--tools ""` (no tools; Bash, Write, Edit, Read, Glob, Grep,
WebFetch, WebSearch and subagents denied as well), at most 2 turns, no transcript kept, not added to
the --resume list.

Tested on Linux. The launcher keeps claude-docker's Windows/macOS code paths
(`python claude-hot-cross-words-docker --install`, Docker Desktop), untested here.
