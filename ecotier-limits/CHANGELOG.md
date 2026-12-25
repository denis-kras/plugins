# Changelog

Newest first.

## 0.1.2 (2026-12-25)

- Fixed: with Claude Code 2.1.358 the line read "limits unknown: Claude Code sent 2 model limits
  and does not name them", although only one model limit was sent. That version sends a
  `fastWeeklyPace` object after `usageScopes`, with a `utilization` figure of its own, and the
  script counted every `utilization` from `usageScopes` to the end of the event. It now reads
  only the `usageScopes` object.

## 0.1.1 (2026-12-18)

- README: says where the plugin has been tested. No change to the hook or the script.

## 0.1.0 (2026-12-17)

- First release: one `UserPromptSubmit` hook and `scripts/limits.sh`. Does nothing unless Eco-Fable
  mode of EcoTier 0.4.0 or later is on.
