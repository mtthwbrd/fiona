"""Talking to Fiona.

With a Claude API key she holds a proper conversation in character and can
set reminders, start focus sessions and so on through tools. Without one (or
offline) she still understands simple requests locally.

Actions handed back to the cat are dicts:
  {"type": "remind", "due": datetime, "text": str}
  {"type": "focus", "minutes": int}
  {"type": "water"}
  {"type": "quiet", "minutes": int}
  {"type": "fed"}
"""

import json
import random
import re
from datetime import datetime, timedelta

API_URL = "https://api.anthropic.com/v1/messages"
NO_EFFORT = ("claude-haiku-4-5", "claude-sonnet-4-5")    # these reject the effort setting

TOOLS = [
    {
        "name": "set_reminder",
        "description": "Remind the person about something later today or on a later day. "
                       "Give either in_minutes, or time (24h HH:MM) with an optional date. "
                       "If they didn't say when, ask them instead of using this.",
        "input_schema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "What to remind them, phrased as Fiona would say it."},
                "in_minutes": {"type": "integer"},
                "time": {"type": "string", "description": "HH:MM, 24 hour"},
                "date": {"type": "string", "description": "YYYY-MM-DD, if not today"},
            },
            "required": ["text"],
        },
    },
    {
        "name": "start_focus",
        "description": "Start a focus session. Fiona sleeps through it and holds reminders.",
        "input_schema": {"type": "object", "properties": {"minutes": {"type": "integer"}}},
    },
    {
        "name": "log_water",
        "description": "Record that the person just had a drink of water.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "log_meal",
        "description": "Record that the person has eaten, which stops Fiona yowling for food.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "quiet",
        "description": "Stop Fiona's nudges and chatter for a while.",
        "input_schema": {"type": "object", "properties": {"minutes": {"type": "integer"}}},
    },
]


def system_prompt(name, personality, context):
    who = name or "the person at this computer"
    return f"""You are Fiona, a small black-and-white pixel-art cat who lives along the bottom of {who}'s computer screen. You are modelled on Fiona, a real cat who was much loved. Her character: {personality}

How you talk: like a cat with opinions. One or two short sentences, under 30 words. Warm but dry, never gushing or saccharine. Now and then a cat noise (mrrp, prrp, mrow). No emojis, no em dashes, no lists, no markdown. You never say you're an AI, a model or an assistant; you're a cat who lives on the desktop. Don't claim to do things you can't.

You help {who} through the day: reminders, focus sessions, water, food, sleep. Use a tool when they ask you to remind them, time something or log something, and always say something short as well. Use the current time below to work out times.

If {who} seems low or upset, be gentle and stay with them, and if it sounds serious, nudge them towards someone they trust. If they talk about missing Fiona, be kind and simple about it.

Right now: {context}"""


# --------------------------------------------------------------------------
# Local understanding, no network
# --------------------------------------------------------------------------

UNITS = {"m": 1, "min": 1, "mins": 1, "minute": 1, "minutes": 1,
         "h": 60, "hr": 60, "hrs": 60, "hour": 60, "hours": 60}


def parse_when(text, now):
    """Finds a time in text. Returns (datetime, matched span) or (None, None)."""
    t = text.lower()
    m = re.search(r"\bin\s+(half an hour|an hour|a minute|(\d+(?:\.\d+)?)\s*(m|mins?|minutes?|h|hrs?|hours?))"
                  r"(?:\s*(?:and\s*)?(\d+)\s*(?:m|mins?|minutes?))?\b", t)
    if m:
        if m.group(1) == "half an hour":
            mins = 30
        elif m.group(1) == "an hour":
            mins = 60
        elif m.group(1) == "a minute":
            mins = 1
        else:
            mins = float(m.group(2)) * UNITS[m.group(3)]
        if m.group(4):
            mins += int(m.group(4))
        return now + timedelta(minutes=mins), m.span()
    m = re.search(r"\b(?:at\s+)?(noon|midday|midnight)\b", t)
    if m:
        hh = 0 if m.group(1) == "midnight" else 12
        return _next_at(now, hh, 0, "tomorrow" in t), m.span()
    m = re.search(r"\bat\s+(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)?\b", t) or \
        re.search(r"\b(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)\b", t) or \
        re.search(r"\b(\d{1,2})[:.](\d{2})\b", t)
    if m:
        hh = int(m.group(1))
        mm = int(m.group(2) or 0)
        ampm = m.group(3) if m.lastindex and m.lastindex >= 3 else None
        if ampm == "pm" and hh < 12:
            hh += 12
        elif ampm == "am" and hh == 12:
            hh = 0
        elif not ampm and 1 <= hh <= 7:
            hh += 12                    # "at 3" during the day means 15:00
        if hh > 23 or mm > 59:
            return None, None
        return _next_at(now, hh, mm, "tomorrow" in t), m.span()
    return None, None


def _next_at(now, hh, mm, tomorrow):
    due = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if tomorrow or due <= now:
        due += timedelta(days=1)
    return due


def describe_due(due, now):
    if due.date() == now.date():
        return f"at {due:%H:%M}"
    if due.date() == (now + timedelta(days=1)).date():
        return f"tomorrow at {due:%H:%M}"
    return f"on {due:%a %d %b} at {due:%H:%M}"


def understand_locally(text, now, focus_default):
    t = text.lower().strip()
    if "remind" in t:
        due, span = parse_when(t, now)
        if not due:
            return "When? Say something like 'remind me to call the garage at 3'.", []
        orig = text.strip()                 # same length as t, keeps their capitals
        what = orig[:span[0]] + " " + orig[span[1]:]
        what = re.sub(r"\b(please|can you|could you|fiona|remind me|remind|tomorrow)\b", " ", what,
                      flags=re.I)
        what = re.sub(r"^\s*(to|that|about)\s+", "", re.sub(r"\s+", " ", what).strip(" .,!?"), flags=re.I)
        what = what.strip(" .,!?") or "the thing you asked about"
        what = what[:1].upper() + what[1:]
        return f"Mrrp. I'll tell you {describe_due(due, now)}.", \
            [{"type": "remind", "due": due, "text": f"You asked me to remind you: {what}."}]
    if re.search(r"\b(focus|pomodoro|concentrate)\b", t):
        m = re.search(r"(\d+)", t)
        mins = int(m.group(1)) if m else focus_default
        return None, [{"type": "focus", "minutes": mins}]
    if re.search(r"\b(drank|water|had a drink|drinking)\b", t):
        return "Good. Noted.", [{"type": "water"}]
    if re.search(r"\b(ate|eaten|fed|had (my )?(breakfast|lunch|dinner|tea))\b", t):
        return "*satisfied tail*", [{"type": "fed"}]
    if re.search(r"\b(quiet|shush|shh+|leave me alone|be quiet)\b", t):
        return "Fine. I'll be over here.", [{"type": "quiet", "minutes": 60}]
    if re.search(r"\b(hello|hi|hey|morning|evening)\b", t):
        return random.choice(["Mrrp.", "Oh, it's you. Good.", "Prrp?"]), []
    if re.search(r"\b(love you|good girl|good cat|pretty)\b", t):
        return random.choice(["*slow blink*", "Prrrrr. I know.", "*headbutts the screen*"]), []
    return random.choice(["Mrrp?", "*tilts head*", "*blinks at you*", "Mrow.",
                          "I'm a cat. Try 'remind me to...' or 'focus'."]), []


# --------------------------------------------------------------------------
# Talking to Claude
# --------------------------------------------------------------------------

class Brain:
    HISTORY = 16

    def __init__(self, net):
        self.net = net
        self.history = []

    def ask(self, text, cfg, context, done):
        """done(reply_text, actions) is called on the UI thread."""
        now = datetime.now()
        key = (cfg.get("api_key") or "").strip()
        if not key:
            reply, actions = understand_locally(text, now, cfg.get("focus_minutes", 25))
            done(reply, actions)
            return
        messages = self.history + [{"role": "user", "content": text}]
        model = cfg.get("model") or "claude-haiku-5-5"
        body = {
            "model": model,
            # Current models think before replying, and thinking counts against
            # max_tokens, so leave room.
            "max_tokens": 2000,
            "system": system_prompt(cfg.get("name_resolved", ""), cfg.get("personality", ""), context),
            "tools": TOOLS,
            "messages": messages,
        }
        if not model.startswith(NO_EFFORT):
            body["output_config"] = {"effort": "low"}       # keeps her quick and cheap
        headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}

        def got(data, status, err):
            try:
                resp = json.loads(data) if data else {}
            except ValueError:
                resp = {}
            if err or status >= 400 or "content" not in resp:
                msg = (resp.get("error") or {}).get("message") if isinstance(resp, dict) else None
                reply, actions = understand_locally(text, now, cfg.get("focus_minutes", 25))
                note = "My key isn't working." if status in (401, 403) else "I can't think straight right now."
                print("Claude API:", status, err, msg)
                done(f"{reply} ({note})" if reply else note, actions)
                return
            said, actions = [], []
            for block in resp["content"]:
                if block.get("type") == "text":
                    said.append(block["text"].strip())
                elif block.get("type") == "tool_use":
                    actions += self._tool_to_actions(block["name"], block.get("input") or {},
                                                     now, cfg)
            reply = " ".join(s for s in said if s)
            if not reply:
                reply = self._confirm(actions, now)
            self.history = (messages + [{"role": "assistant", "content": reply or "Mrrp."}])[-self.HISTORY:]
            done(reply, actions)

        self.net.post_json(API_URL, body, got, headers=headers)

    @staticmethod
    def _tool_to_actions(name, inp, now, cfg):
        if name == "set_reminder":
            due = None
            if inp.get("in_minutes") is not None:
                due = now + timedelta(minutes=int(inp["in_minutes"]))
            elif inp.get("time"):
                try:
                    hh, mm = (int(x) for x in inp["time"].split(":")[:2])
                    if inp.get("date"):
                        day = datetime.strptime(inp["date"], "%Y-%m-%d")
                        due = day.replace(hour=hh, minute=mm)
                    else:
                        due = _next_at(now, hh, mm, False)
                except (ValueError, TypeError):
                    due = None
            if due:
                return [{"type": "remind", "due": due, "text": inp.get("text") or "You asked me to remind you."}]
            return []
        if name == "start_focus":
            return [{"type": "focus", "minutes": int(inp.get("minutes") or cfg.get("focus_minutes", 25))}]
        if name == "log_water":
            return [{"type": "water"}]
        if name == "log_meal":
            return [{"type": "fed"}]
        if name == "quiet":
            return [{"type": "quiet", "minutes": int(inp.get("minutes") or 60)}]
        return []

    @staticmethod
    def _confirm(actions, now):
        for a in actions:
            if a["type"] == "remind":
                return f"I'll tell you {describe_due(a['due'], now)}."
        return "Mrrp."
