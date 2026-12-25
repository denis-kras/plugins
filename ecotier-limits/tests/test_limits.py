"""Tests for scripts/limits.sh. A fake `claude` stands in for the real one, so nothing is spent.

The fake prints the stream-json lines it is given in FAKE_OUT and records each call in FAKE_CALLS.
Needs `sh` on PATH (on Windows: run the tests from Git Bash).
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
LIMITS = ROOT / "scripts" / "limits.sh"
RESET = int(time.time()) + 3 * 86400

FAKE = """import os, sys, time
with open(os.environ["FAKE_CALLS"], "a") as fh:
    fh.write(" ".join(sys.argv[1:]) + "|probe=" + os.environ.get("ECOTIER_PROBE", "") + "|cwd=" + os.getcwd() + "\\n")
time.sleep(float(os.environ.get("FAKE_SLEEP", "0")))
sys.stderr.write(os.environ.get("FAKE_ERR", ""))
sys.stdout.write(open(os.environ["FAKE_OUT"], encoding="utf-8").read())
sys.exit(int(os.environ.get("FAKE_EXIT", "0")))
"""


# The usage event in the layout Claude Code 2.1.358 sends (seen 2026-12-25). The figures, times
# and ids are placeholders. It has one model limit, and after usageScopes a fastWeeklyPace object
# that has a "utilization" of its own.
LAYOUT_2_1_358 = ('{"type":"rate_limit_event","rate_limit_info":{"status":"allowed","resetsAt":1900000000,'
                  '"rateLimitType":"seven_day","overageStatus":"rejected","overageDisabledReason":"placeholder",'
                  '"isUsingOverage":false,"unifiedWindows":{"seven_day":{"utilization":0.4,"resetsAt":1900000000,'
                  '"status":"allowed"}},"usageScopes":{"others":{"264d05e766ec":{"utilization":0.1,'
                  '"resets_at":1900000000,"at_limit":false}}},"fastWeeklyPace":{"utilization":0.4,'
                  '"resetsAt":1900000000}},"uuid":"u","session_id":"s","written_at":"2026-01-01T00:00:00.000Z"}')


def event(week, scopes=None, claimed=None, spaced=False, pace=None):
    usage = {}
    if claimed is not None:
        usage["claimed"] = {"usage_scope": "aaa", "utilization": claimed, "resets_at": RESET, "at_limit": False}
    usage["others"] = {k: {"utilization": v, "resets_at": RESET, "at_limit": False} for k, v in (scopes or {}).items()}
    info = {"status": "allowed", "resetsAt": RESET, "rateLimitType": "seven_day", "overageStatus": "rejected"}
    if week is not None:
        info["unifiedWindows"] = {"seven_day": {"utilization": week, "resetsAt": RESET, "status": "allowed"},
                                  "seven_day_overage_included": {"utilization": 0.99, "resetsAt": RESET}}
    info["usageScopes"] = usage
    if pace is not None:                   # sent AFTER the model limits since Claude Code 2.1.358
        info["fastWeeklyPace"] = {"utilization": pace, "resetsAt": RESET}
    entry = {"type": "rate_limit_event", "rate_limit_info": info, "uuid": "u", "session_id": "s"}
    return json.dumps(entry) if spaced else json.dumps(entry, separators=(",", ":"))


@pytest.fixture
def box(tmp_path):
    fake = tmp_path / "fake_claude.py"
    fake.write_text(FAKE, encoding="utf-8")
    config = tmp_path / "config"
    (config / "rules").mkdir(parents=True)
    mode = config / "rules" / "ecotier-eco-fable.md"
    mode.write_text("# Eco-Fable mode: on\n", encoding="utf-8")
    env = dict(os.environ)
    for name in ("ECOTIER_PROBE", "ECOTIER_LIMITS_FILE", "ECOTIER_LIMITS_MODEL"):
        env.pop(name, None)
    env.update(CLAUDE_CONFIG_DIR=config.as_posix(), FAKE_OUT=str(tmp_path / "out.jsonl"),
               FAKE_CALLS=str(tmp_path / "calls.txt"), ECOTIER_LIMITS_SYNC="1",
               ECOTIER_CLAUDE="%s %s" % (Path(sys.executable).as_posix(), fake.as_posix()))

    class Box:
        cache = config / "ecotier-limits"
        mode_file = mode
        folder = config

        def stream(self, *lines):
            (tmp_path / "out.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")

        def run(self, *args, **extra):
            e = dict(env)
            for key, value in extra.items():
                if value is None:
                    e.pop(key, None)
                else:
                    e[key] = value
            p = subprocess.run(["sh", LIMITS.as_posix(), *args], env=e, capture_output=True, text=True,
                               stdin=subprocess.DEVNULL, timeout=120)
            return p.returncode, p.stdout.strip(), p.stderr

        def calls(self):
            f = tmp_path / "calls.txt"
            return f.read_text().splitlines() if f.exists() else []

        def saved(self):
            return dict(line.split("=", 1) for line in self.cache.read_text(encoding="utf-8").splitlines() if "=" in line)

        def age_by(self, seconds):
            data = self.saved()
            data["read_at"] = str(int(float(data["read_at"])) - seconds)
            self.cache.write_text("".join("%s=%s\n" % kv for kv in data.items()), encoding="utf-8", newline="\n")

    return Box()


# ---------------------------------------------------------------- the mode switch

def test_it_says_nothing_and_starts_nothing_while_the_mode_is_off(box):
    box.mode_file.unlink()
    box.stream(event(0.14, {"x": 0.10}))
    assert box.run() == (0, "", "")
    assert box.calls() == []
    assert not box.cache.exists()


def test_it_says_nothing_inside_its_own_small_call(box):
    box.stream(event(0.14, {"x": 0.10}))
    assert box.run(ECOTIER_PROBE="1") == (0, "", "")
    assert box.calls() == []


# ---------------------------------------------------------------- the answer

def test_week_higher_means_save_the_total(box):
    box.stream('{"type":"system","subtype":"init"}', event(0.14, {"264d05e766ec": 0.10}), '{"type":"result"}')
    code, out, err = box.run()
    assert (code, err) == (0, "")
    assert out == "eco-fable: save total | week 14% used, Fable 10% used | read just now"


def test_fable_higher_means_save_fable(box):
    box.stream(event(0.22, {"264d05e766ec": 0.31}))
    assert box.run()[1] == "eco-fable: save fable | Fable 31% used, week 22% used | read just now"


def test_a_tie_saves_fable(box):
    box.stream(event(0.2, {"x": 0.2}))
    assert box.run()[1].startswith("eco-fable: save fable | Fable 20% used, week 20% used")


def test_whole_numbers_and_small_figures(box):
    box.stream(event(1, {"x": 0.005}))
    assert box.run()[1].startswith("eco-fable: save total | week 100% used, Fable 1% used")


def test_the_last_event_wins(box):
    box.stream(event(0.10, {"x": 0.30}), event(0.40, {"x": 0.30}))
    assert box.run()[1].startswith("eco-fable: save total | week 40% used, Fable 30% used")


def test_a_scope_the_call_itself_claims_is_counted(box):
    box.stream(event(0.50, claimed=0.60))
    assert box.run()[1].startswith("eco-fable: save fable | Fable 60% used, week 50% used")


def test_the_other_weekly_window_is_not_taken_for_the_week(box):
    box.stream(event(0.14, {"x": 0.10}))  # the event also carries seven_day_overage_included at 0.99
    assert "week 14%" in box.run()[1]


def test_a_figure_after_the_model_limits_is_not_a_model_limit(box):
    box.stream(event(0.40, {"264d05e766ec": 0.10}, pace=0.40))
    assert box.run()[1] == "eco-fable: save total | week 40% used, Fable 10% used | read just now"


def test_the_event_in_the_layout_claude_code_2_1_358_sends(box):
    box.stream('{"type":"system","subtype":"init"}', LAYOUT_2_1_358, '{"type":"result"}')
    assert box.run()[1] == "eco-fable: save total | week 40% used, Fable 10% used | read just now"


def test_the_weekly_pace_is_not_taken_for_the_fable_limit(box):
    box.stream(event(0.14, pace=0.14))     # no model limit at all: the pace figure must not stand in for one
    out = box.run()[1]
    assert "sent no model limit" in out and "Fable" not in out.split("limits unknown")[0]


def test_spaces_in_the_json_do_not_matter(box):
    box.stream(event(0.14, {"x": 0.10}, spaced=True))
    assert box.run()[1].startswith("eco-fable: save total | week 14% used, Fable 10% used")


# ---------------------------------------------------------------- when it cannot tell

@pytest.mark.parametrize("lines,reason", [
    (['{"type":"result","result":"ok"}'], "sent no usage figures"),
    ([event(None, {"x": 0.1})], "sent no weekly figure"),
    ([event(0.14)], "sent no model limit"),
    ([event(0.14, {"x": 0.1, "y": 0.2})], "sent 2 model limits"),
    ([event(0.14, {"x": 0.1}, claimed=0.3)], "sent 2 model limits"),
    ([event(0.14, {"x": 0.1, "y": 0.2}, pace=0.14)], "sent 2 model limits"),
    ([event(0.14, {"x": 0.1, "y": 0.2}, pace=0.14, spaced=True)], "sent 2 model limits"),
    (["not json at all"], "sent no usage figures"),
])
def test_anything_unclear_is_unknown_and_saves_fable(box, lines, reason):
    box.stream(*lines)
    code, out, _ = box.run()
    assert code == 0
    assert out.startswith("eco-fable: save fable | limits unknown: ")
    assert reason in out
    assert "\n" not in out


def test_a_failing_claude_is_unknown_and_says_what_it_said(box):
    box.stream("")
    code, out, _ = box.run(FAKE_EXIT="3", FAKE_ERR="Not logged in\nsecond line\n")
    assert code == 0
    assert out == ("eco-fable: save fable | limits unknown: the test call to Claude Code failed "
                   "with exit code 3: Not logged in")


def test_a_missing_claude_is_unknown(box):
    code, out, _ = box.run(ECOTIER_CLAUDE="no-such-program-ecotier-test")
    assert code == 0 and out.startswith("eco-fable: save fable | limits unknown: the test call to Claude Code failed")


def test_no_claude_on_path_is_unknown(box, tmp_path):
    empty = tmp_path / "emptybin"
    empty.mkdir()
    sh_dir = os.path.dirname(subprocess.run(["sh", "-c", "command -v sh"], capture_output=True, text=True).stdout.strip())
    tools = subprocess.run(["sh", "-c", "cygpath -w /usr/bin 2>/dev/null || echo /usr/bin"], capture_output=True,
                           text=True).stdout.strip()
    code, out, _ = box.run(ECOTIER_CLAUDE=None, PATH=os.pathsep.join([str(empty), tools, sh_dir or "/bin", "/bin"]))
    assert code == 0
    assert out == "eco-fable: save fable | limits unknown: the `claude` command was not found on PATH"


def test_a_broken_saved_answer_is_replaced(box):
    box.cache.write_text("garbage\n", encoding="utf-8")
    box.stream(event(0.14, {"x": 0.10}))
    assert box.run()[1].startswith("eco-fable: save total")


# ---------------------------------------------------------------- how often it asks

def test_a_fresh_answer_is_reused_for_five_minutes(box):
    box.stream(event(0.14, {"x": 0.10}))
    box.run()
    box.stream(event(0.90, {"x": 0.10}))
    box.age_by(290)
    assert box.run()[1] == "eco-fable: save total | week 14% used, Fable 10% used | read 4 min ago"
    assert len(box.calls()) == 1
    box.age_by(20)
    assert "week 90%" in box.run()[1]
    assert len(box.calls()) == 2


def test_now_reads_the_figures_at_once(box):
    box.stream(event(0.14, {"x": 0.10}))
    box.run()
    box.stream(event(0.90, {"x": 0.10}))
    assert "week 90%" in box.run("--now")[1]


def test_an_answer_from_before_the_weekly_reset_is_not_used(box):
    box.cache.write_text("read_at=%d\nweek=0.99\nfable=0.5\nresets_at=%d\n" % (time.time(), time.time() - 10),
                         encoding="utf-8", newline="\n")
    box.stream(event(0.01, {"x": 0.02}))
    assert "week 1% used" in box.run()[1]


def test_a_failure_is_remembered_for_five_minutes(box):
    box.stream('{"type":"result"}')
    box.run()
    box.run()
    assert len(box.calls()) == 1
    box.age_by(301)
    box.run()
    assert len(box.calls()) == 2


def test_an_older_answer_is_shown_at_once_and_refreshed_behind(box):
    box.stream(event(0.14, {"x": 0.10}))
    box.run()
    box.age_by(600)
    box.stream(event(0.90, {"x": 0.10}))
    started = time.time()
    code, out, _ = box.run(ECOTIER_LIMITS_SYNC=None, FAKE_SLEEP="3")
    waited = time.time() - started
    assert out == "eco-fable: save total | week 14% used, Fable 10% used | read 10 min ago"
    assert waited < 2.5, "the prompt waited %.1f s for the background refresh" % waited
    deadline = time.time() + 20
    while time.time() < deadline and box.saved().get("week") != "0.9":
        time.sleep(0.3)
    assert box.saved().get("week") == "0.9"
    assert "week 90%" in box.run()[1]


def test_an_answer_over_an_hour_old_is_not_shown(box):
    box.stream(event(0.14, {"x": 0.10}))
    box.run()
    box.age_by(3700)
    box.stream(event(0.90, {"x": 0.10}))
    assert "week 90%" in box.run(ECOTIER_LIMITS_SYNC=None)[1]


# ---------------------------------------------------------------- the small call

def test_the_call_is_small_has_no_tools_and_saves_no_session(box):
    box.stream(event(0.14, {"x": 0.10}))
    box.run()
    call = box.calls()[0]
    for part in ("-p Reply with the single word ok.", "--model haiku", "--output-format stream-json", "--verbose",
                 "--tools ", "--no-session-persistence", "--disable-slash-commands", "--setting-sources project"):
        assert part in call, part
    assert "|probe=1|" in call
    assert call.replace("\\", "/").endswith("/config/ecotier-probe")


def test_the_model_can_be_chosen(box):
    box.stream(event(0.14, {"x": 0.10}))
    box.run(ECOTIER_LIMITS_MODEL="sonnet")
    assert "--model sonnet" in box.calls()[0]


def test_the_answer_file_can_be_put_elsewhere(box, tmp_path):
    other = tmp_path / "elsewhere" / "limits"
    box.stream(event(0.14, {"x": 0.10}))
    box.run(ECOTIER_LIMITS_FILE=other.as_posix())
    assert "week=0.14" in other.read_text(encoding="utf-8")
    assert not box.cache.exists()


def test_it_leaves_no_temporary_files(box):
    box.stream(event(0.14, {"x": 0.10}))
    box.run()
    box.stream("")
    box.run("--now", FAKE_EXIT="1")
    assert sorted(p.name for p in box.folder.iterdir()) == ["ecotier-limits", "ecotier-probe", "rules"]


# ---------------------------------------------------------------- the plugin files

def test_the_hook_runs_the_script_on_each_prompt_and_nothing_else():
    hooks = json.loads((ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    assert list(hooks) == ["UserPromptSubmit"]
    (group,) = hooks["UserPromptSubmit"]
    (hook,) = group["hooks"]
    assert hook["command"] == 'sh "${CLAUDE_PLUGIN_ROOT}/scripts/limits.sh"'


def test_the_script_has_unix_line_endings():
    assert b"\r" not in LIMITS.read_bytes()


def test_the_version_is_the_newest_changelog_entry():
    import re
    version = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
    first = re.search(r"^## (\S+) \(\d{4}-\d{2}-\d{2}\)", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.M)
    assert first and first.group(1) == version


def test_the_small_call_keeps_no_memory_folder():
    assert "CLAUDE_CODE_DISABLE_AUTO_MEMORY=1" in LIMITS.read_text(encoding="utf-8")
