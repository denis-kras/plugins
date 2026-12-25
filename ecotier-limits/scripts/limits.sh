#!/bin/sh
# ecotier-limits: tell the session which plan limit is tighter, the weekly total or the Fable share.
#
# Runs as a UserPromptSubmit hook. It does nothing unless Eco-Fable mode of the ecotier plugin is
# on, which it tells from the rules file ~/.claude/rules/ecotier-eco-fable.md. When the mode is on
# it prints one line, which Claude Code adds to the session's context:
#   eco-fable: save total | week 14% used, Fable 10% used | read just now
#   eco-fable: save fable | Fable 31% used, week 22% used | read 3 min ago
#   eco-fable: save fable | limits unknown: <what went wrong>
#
# Where the figures come from: one small `claude -p` call (a one-word reply, no tools, no saved
# session). Claude Code reports the plan's usage figures in its stream-json output as a
# `rate_limit_event`. Claude Code makes the call with its own sign-in; this script reads no token
# and no credentials file, and contacts nothing itself.
#
# The answer is kept in <Claude config folder>/ecotier-limits for 5 minutes. An older answer, up
# to an hour old, is still printed at once and refreshed in the background, so a prompt waits for
# the small call only the first time and after a long pause.
#
# The two fields it reads (unifiedWindows.seven_day and usageScopes) are not in the documented
# part of that event. If they are missing or change, the line says so and the mode saves Fable.
# Other fields of the event are not read, whatever they hold.
#
# It always exits 0. Options, for use by hand: --now reads the figures before answering.
# Tested with Claude Code 2.1.351 and 2.1.358.

MAX_AGE=300        # seconds an answer is fresh
STALE_OK=3600      # seconds an old answer may still be shown while a new one is fetched
CALL_TIMEOUT=45    # seconds the small call may take
MODEL=${ECOTIER_LIMITS_MODEL:-haiku}
CONFIG=${CLAUDE_CONFIG_DIR:-$HOME/.claude}
CACHE=${ECOTIER_LIMITS_FILE:-$CONFIG/ecotier-limits}
MODE_FILE=$CONFIG/rules/ecotier-eco-fable.md

[ -f "$MODE_FILE" ] || exit 0            # Eco-Fable mode is off: say nothing
[ -z "$ECOTIER_PROBE" ] || exit 0        # this is the small call itself: do not start another

now=$(date +%s)

field() { # field <name>: the value saved under that name, or nothing
    [ -f "$CACHE" ] && sed -n "s/^$1=//p" "$CACHE" | head -n 1
}

is_number() {
    case $1 in ''|*[!0-9.]*|*.*.*) return 1 ;; *) return 0 ;; esac
}

save() { # save <lines...>: replace the saved answer in one step
    dir=$(dirname "$CACHE")
    mkdir -p "$dir" 2>/dev/null
    printf '%s\n' "$@" > "$CACHE.tmp.$$" 2>/dev/null && mv -f "$CACHE.tmp.$$" "$CACHE" 2>/dev/null
}

fail() { # fail <reason>: remember that reading the figures failed, and why
    save "read_at=$now" "error=$1"
}

fetch() { # make the small call and save the figures, or the reason there are none
    now=$(date +%s)
    folder=$CONFIG/ecotier-probe          # an empty folder: no project settings or memory
    mkdir -p "$folder" 2>/dev/null || { fail "could not create the folder $folder"; return; }
    mkdir -p "$(dirname "$CACHE")" 2>/dev/null
    if [ -n "$ECOTIER_CLAUDE" ]; then run=$ECOTIER_CLAUDE
    elif command -v claude >/dev/null 2>&1; then run=claude
    else fail "the \`claude\` command was not found on PATH"; return
    fi
    limit=
    command -v timeout >/dev/null 2>&1 && limit="timeout $CALL_TIMEOUT"
    err=$CACHE.err.$$
    out=$(cd "$folder" && ECOTIER_PROBE=1 CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 $limit $run -p "Reply with the single word ok." \
        --model "$MODEL" --output-format stream-json --verbose --setting-sources project \
        --disable-slash-commands --tools "" --no-session-persistence </dev/null 2>"$err")
    code=$?
    said=$(head -n 1 "$err" 2>/dev/null | cut -c1-160)
    rm -f "$err"
    event=$(printf '%s\n' "$out" | grep '"rate_limit_event"' | tail -n 1 | tr -d ' ')
    if [ -z "$event" ]; then
        if [ "$code" = 124 ]; then fail "the test call to Claude Code did not finish in $CALL_TIMEOUT seconds"
        elif [ "$code" != 0 ]; then fail "the test call to Claude Code failed with exit code $code: ${said:-no message}"
        else fail "Claude Code sent no usage figures; they come only with a Pro, Max or Ultra sign-in"
        fi
        return
    fi
    window=$(printf '%s' "$event" | sed -n 's/.*"seven_day":{\([^}]*\)}.*/\1/p')
    week=$(printf '%s' "$window" | sed -n 's/.*"utilization":\([0-9.]*\).*/\1/p')
    resets=$(printf '%s' "$window" | sed -n 's/.*"resetsAt":\([0-9]*\).*/\1/p')
    if ! is_number "$week"; then
        fail "Claude Code sent no weekly figure (the layout of its usage report may have changed)"; return
    fi
    # Only the usageScopes object itself, cut at its closing brace: Claude Code 2.1.358 sends a
    # fastWeeklyPace object after it, and that one has a "utilization" of its own.
    scopes=$(printf '%s' "$event" | awk '{
        i = index($0, "\"usageScopes\":{")
        if (!i) exit
        s = substr($0, i + 14); n = length(s); depth = 0; quoted = 0
        for (k = 1; k <= n; k++) {
            c = substr(s, k, 1)
            if (quoted) { if (c == "\\") k++; else if (c == "\"") quoted = 0; continue }
            if (c == "\"") quoted = 1
            else if (c == "{") depth++
            else if (c == "}" && --depth == 0) { print substr(s, 1, k); exit }
        }
    }')
    count=$(printf '%s' "$scopes" | grep -o '"utilization":[0-9.]*' | wc -l | tr -d ' ')
    if [ "$count" = 0 ]; then
        fail "Claude Code sent no model limit, so this plan may have no separate Fable limit"; return
    fi
    if [ "$count" != 1 ]; then
        fail "Claude Code sent $count model limits and does not name them, so the Fable one cannot be told apart"; return
    fi
    fable=$(printf '%s' "$scopes" | grep -o '"utilization":[0-9.]*' | sed 's/.*://')
    if ! is_number "$fable"; then
        fail "Claude Code sent a model limit that is not a number"; return
    fi
    save "read_at=$now" "week=$week" "fable=$fable" "resets_at=$resets"
}

answer() { # print the line for the saved answer
    now=$(date +%s)
    read_at=$(field read_at)
    error=$(field error)
    if [ -n "$error" ]; then
        echo "eco-fable: save fable | limits unknown: $error"
        return
    fi
    week=$(field week); fable=$(field fable)
    if ! is_number "$week" || ! is_number "$fable" || ! is_number "$read_at"; then
        echo "eco-fable: save fable | limits unknown: the saved answer in $CACHE could not be read"
        return
    fi
    awk -v w="$week" -v f="$fable" -v age="$((now - read_at))" 'BEGIN {
        when = (age < 60) ? "read just now" : "read " int(age / 60) " min ago"
        wp = int(w * 100 + 0.5) "%"; fp = int(f * 100 + 0.5) "%"
        if (f >= w) print "eco-fable: save fable | Fable " fp " used, week " wp " used | " when
        else        print "eco-fable: save total | week " wp " used, Fable " fp " used | " when
    }'
}

age() { # seconds since the saved answer was read, or a huge number if there is none that can be used
    read_at=$(field read_at)
    if ! is_number "$read_at"; then echo 999999999; return; fi
    resets=$(field resets_at)
    if is_number "$resets" && [ -n "$resets" ] && [ "$now" -ge "${resets%%.*}" ]; then
        echo 999999999; return            # a new week has started since
    fi
    a=$((now - ${read_at%%.*}))
    [ "$a" -ge 0 ] || a=999999999
    echo "$a"
}

old=$(age)
if [ "$1" = "--now" ] || [ "$old" -ge "$STALE_OK" ]; then
    fetch
elif [ "$old" -ge "$MAX_AGE" ]; then
    if [ -n "$ECOTIER_LIMITS_SYNC" ]; then
        fetch
    else
        # show the answer we have and read a new one for next time, without making the prompt wait
        ( fetch ) </dev/null >/dev/null 2>&1 &
    fi
fi
answer
exit 0
