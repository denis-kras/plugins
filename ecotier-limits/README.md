# ecotier-limits

An add-on for [EcoTier](https://github.com/denis-kras/ecotier)'s Eco-Fable mode. You don't install it by hand: `/ecotier:enable-eco-fable` offers to install it, and `/ecotier:disable-eco-fable` removes it.

It is one hook and one shell script, `scripts/limits.sh`. While Eco-Fable mode is on, the script tells each session whether more of your weekly total or of your Fable limit is used. While the mode is off it prints nothing and starts nothing.

It keeps its last reading in `~/.claude/ecotier-limits` and runs its small call in the empty folder `~/.claude/ecotier-probe`. `/ecotier:disable-eco-fable` deletes both.

Tested on Windows 10 with Git for Windows. It has not been run on macOS, on Linux, or on Windows without Git for Windows. If it fails there, please open an issue.

What it costs, what it needs and what its 🔴 messages mean are in the [EcoTier README](https://github.com/denis-kras/ecotier#save-fable-usage-optional), under "Save Fable usage". Tests: `python -m pytest tests` (they need `sh`).
