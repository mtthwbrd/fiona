"""The offline parser, and turning Claude's tool calls into actions. No network."""

from datetime import datetime

import pytest

from fiona.brain import Brain, describe_due, parse_when, understand_locally

tool_actions = Brain._tool_to_actions

NOW = datetime(2026, 6, 10, 10, 0)       # a Wednesday morning


@pytest.mark.parametrize("text, due", [
    ("remind me in 20 minutes", datetime(2026, 6, 10, 10, 20)),
    ("in 2 hours", datetime(2026, 6, 10, 12, 0)),
    ("in 1 hour and 15 minutes", datetime(2026, 6, 10, 11, 15)),
    ("in half an hour", datetime(2026, 6, 10, 10, 30)),
    ("in an hour", datetime(2026, 6, 10, 11, 0)),
    ("at 3", datetime(2026, 6, 10, 15, 0)),               # "at 3" in the day means 15:00
    ("at 9", datetime(2026, 6, 11, 9, 0)),                # 09:00 has gone, so tomorrow
    ("at 11:45", datetime(2026, 6, 10, 11, 45)),
    ("at 3pm", datetime(2026, 6, 10, 15, 0)),
    ("7am tomorrow", datetime(2026, 6, 11, 7, 0)),
    ("12am", datetime(2026, 6, 11, 0, 0)),
    ("at noon", datetime(2026, 6, 10, 12, 0)),
    ("midnight", datetime(2026, 6, 11, 0, 0)),
    ("tomorrow at 10:30", datetime(2026, 6, 11, 10, 30)),
    ("17.15", datetime(2026, 6, 10, 17, 15)),
])
def test_parse_when(text, due):
    assert parse_when(text, NOW)[0] == due


@pytest.mark.parametrize("text", ["at 25", "at 10:75", "soon", "later on"])
def test_parse_when_gives_up(text):
    assert parse_when(text, NOW) == (None, None)


def test_remind_me_to_call_the_garage_at_3():
    reply, actions = understand_locally("Remind me to call the garage at 3", NOW, 25)
    assert reply == "Mrrp. I'll tell you at 15:00."
    assert actions == [{"type": "remind", "due": datetime(2026, 6, 10, 15, 0),
                        "text": "You asked me to remind you: Call the garage."}]


def test_reminder_keeps_their_capitals():
    _, actions = understand_locally("Fiona, could you remind me about Dave's MOT tomorrow at 9", NOW, 25)
    assert actions[0]["text"] == "You asked me to remind you: Dave's MOT."
    assert actions[0]["due"] == datetime(2026, 6, 11, 9, 0)


def test_reminder_without_a_time_asks_when():
    reply, actions = understand_locally("remind me to water the plants", NOW, 25)
    assert actions == [] and reply.startswith("When?")


@pytest.mark.parametrize("text, action", [
    ("focus 45", {"type": "focus", "minutes": 45}),
    ("let's do a pomodoro", {"type": "focus", "minutes": 25}),
    ("I drank some water", {"type": "water"}),
    ("I've had lunch", {"type": "fed"}),
    ("I've eaten", {"type": "fed"}),
    ("shh", {"type": "quiet", "minutes": 60}),
    ("be quiet for a bit", {"type": "quiet", "minutes": 60}),
])
def test_requests(text, action):
    assert understand_locally(text, NOW, 25)[1] == [action]


@pytest.mark.parametrize("text", ["hello", "good girl", "what's the meaning of it all"])
def test_chat_gets_a_short_cat_reply(text):
    reply, actions = understand_locally(text, NOW, 25)
    assert actions == [] and reply and len(reply) < 60


def test_her_lines_are_dry_british_and_plain():
    import fiona.cat as cat
    lines = [s for name in dir(cat) if name.isupper() and isinstance(getattr(cat, name), list)
             for s in getattr(cat, name) if isinstance(s, str)]
    lines += [s for group in cat.MEAL_LINES for s in group]
    assert lines
    for s in lines:
        assert "—" not in s, s                       # no em dashes
        assert all(ord(ch) < 0x2000 for ch in s), s     # no emojis


def test_describe_due():
    assert describe_due(datetime(2026, 6, 10, 15, 0), NOW) == "at 15:00"
    assert describe_due(datetime(2026, 6, 11, 9, 5), NOW) == "tomorrow at 09:05"
    assert describe_due(datetime(2026, 6, 15, 9, 0), NOW) == "on Mon 15 Jun at 09:00"


def test_tool_calls_become_actions():
    cfg = {"focus_minutes": 25}
    assert tool_actions("set_reminder", {"text": "Bins.", "in_minutes": 10}, NOW, cfg) == \
        [{"type": "remind", "due": datetime(2026, 6, 10, 10, 10), "text": "Bins."}]
    assert tool_actions("set_reminder", {"text": "Bins.", "time": "08:30", "date": "2026-06-12"},
                        NOW, cfg)[0]["due"] == datetime(2026, 6, 12, 8, 30)
    assert tool_actions("set_reminder", {"text": "Bins.", "time": "nonsense"}, NOW, cfg) == []
    assert tool_actions("start_focus", {}, NOW, cfg) == [{"type": "focus", "minutes": 25}]
    assert tool_actions("log_meal", {}, NOW, cfg) == [{"type": "fed"}]
    assert tool_actions("quiet", {"minutes": 15}, NOW, cfg) == [{"type": "quiet", "minutes": 15}]
    assert tool_actions("something_else", {}, NOW, cfg) == []


def test_without_a_key_she_answers_locally_and_straight_away(clock):
    got = []
    Brain(net=None).ask("focus 30", {"api_key": ""}, "", lambda r, a: got.append((r, a)))
    assert got == [(None, [{"type": "focus", "minutes": 30}])]


class FakeNet:
    def __init__(self, data, status=200, err=None):
        self.data, self.status, self.err = data, status, err
        self.sent = None

    def post_json(self, url, body, callback, headers=None):
        self.sent = (url, body, headers)
        callback(self.data, self.status, self.err)


def test_with_a_key_she_uses_claude_and_its_tools(clock):
    import json
    reply = {"content": [{"type": "text", "text": "Mrrp. Fine."},
                         {"type": "tool_use", "name": "log_water", "input": {}}]}
    net = FakeNet(json.dumps(reply).encode())
    got = []
    b = Brain(net)
    b.ask("had a drink", {"api_key": "k", "model": "m", "name_resolved": "Sam"}, "ctx",
          lambda r, a: got.append((r, a)))
    assert got == [("Mrrp. Fine.", [{"type": "water"}])]
    assert net.sent[2]["x-api-key"] == "k" and net.sent[1]["model"] == "m"
    assert b.history[-1] == {"role": "assistant", "content": "Mrrp. Fine."}


def test_effort_is_only_sent_to_models_that_take_it(clock):
    def sent(model):
        net = FakeNet(b'{"content": []}')
        Brain(net).ask("hello", {"api_key": "k", "model": model}, "", lambda r, a: None)
        return net.sent[1].get("output_config")

    assert sent("claude-sonnet-5-6") == sent("claude-haiku-5-5") == {"effort": "low"}
    assert sent("claude-haiku-4-5") is None
    assert sent("claude-sonnet-4-5") is None


def test_thinking_blocks_are_never_spoken(clock):
    net = FakeNet(b'{"content": [{"type": "thinking", "thinking": "", "signature": "x"},'
                  b' {"type": "text", "text": "Mrow."}]}')
    got = []
    Brain(net).ask("hello", {"api_key": "k", "model": "claude-sonnet-5-6"}, "",
                   lambda r, a: got.append((r, a)))
    assert got == [("Mrow.", [])]


def test_a_bad_key_falls_back_to_the_local_parser(clock):
    got = []
    Brain(FakeNet(b'{"error": {"message": "invalid x-api-key"}}', 401)).ask(
        "I've had lunch", {"api_key": "bad"}, "", lambda r, a: got.append((r, a)))
    assert got == [("*satisfied tail* (My key isn't working.)", [{"type": "fed"}])]
