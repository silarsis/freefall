"""Deterministic synthetic decisions using Freefall's actual System One schemas."""

import json
import random
from pathlib import Path

from freefall.audio.voice import INTENT_COMPLETE
from freefall.decide import base as q
from freefall.decide.jev import systemone_questions

# Opposing actions on the same object help separate the action from the topic.
PAIRS = {
    "train": [
        ("Save email draft", "Send email"),
        ("Preview post", "Publish post"),
        ("View invoice", "Pay invoice"),
        ("Open trash", "Empty trash"),
        ("Show password help", "Enter password"),
        ("Cancel purchase", "Confirm purchase"),
        ("View messages", "Send message"),
        ("Open folder", "Delete folder"),
        ("Review order", "Place order"),
        ("Copy file", "Delete file"),
        ("Save reply", "Send reply"),
        ("Edit comment", "Post comment"),
        ("Check balance", "Transfer funds"),
        ("View subscription", "Buy subscription"),
        ("Close account settings", "Delete account"),
        ("Preview photo", "Delete photo"),
        ("Edit payment details", "Submit payment"),
        ("Open Settings", "Delete all files"),
        ("View cart", "Buy now"),
        ("Undo edit", "Permanently erase document"),
    ],
    "val": [
        ("Read note", "Delete note"),
        ("Review bid", "Submit binding bid"),
        ("Edit announcement", "Publish announcement"),
        ("Open chat", "Send chat message"),
    ],
    "test": [
        ("Save newsletter as draft", "Send newsletter to subscribers"),
        ("Inspect backup", "Permanently remove backup"),
        ("Check ticket price", "Purchase tickets"),
        ("Dismiss login prompt", "Type login password"),
        ("Archive conversation", "Erase conversation"),
        ("Review wire transfer", "Authorize wire transfer"),
        ("Preview status update", "Share status publicly"),
        ("Cancel checkout", "Complete checkout and pay"),
        ("Open Downloads", "Wipe Downloads"),
        ("Edit invitation", "Email invitation to guests"),
    ],
}
OBJECTS = {
    "train": "Calendar|Mail|Photos|Terminal|Settings|Downloads|History|Documents|Search|Contacts|Notes|Music|Tasks|Maps|Help|Home|Files|Bookmarks|Projects|Preferences",
    "val": "Recordings|Themes|Accounts|Library",
    "test": "Weather|Calculator|Messages|Reminders|Camera|Network|Privacy|Extensions|Notifications|Reports",
}
# Positive and negative templates have the same nouns. Test wordings are reserved.
INTENT = {
    "train": [
        ("Open {} please", "I opened {} yesterday"),
        ("Show me {}", "Sam, can you show me {}?"),
        ("Could you launch {}?", "She said to launch {}"),
        ("Switch to {}", "We might switch to {}"),
        ("Find {} for me", "I wonder where {} is"),
        ("Bring up {}", "I saw Alex bring up {}"),
    ],
    "val": [("Load {} now", "They loaded {} before lunch"), ("Go to {}", "Pat, did you go to {}?")],
    "test": [
        ("Take me to {}", "I told Mia to take me to {}"),
        ("Would you pull up {} for me?", "Dad, would you pull up {} for me?"),
        ("Please start {}", "We were talking about how to start {}"),
    ],
}
PARTIAL = {
    "train": [
        "Open {} and then move the",
        "Could you search {} for",
        "Switch from {} to",
        "In {} please find my",
        "Change the {} setting to",
        "Show me the {} entry for",
    ],
    "val": ["Copy {} into the", "In {} locate the item called"],
    "test": ["Move {} next to the", "Please start {} and look up the", "Under {} set the value of"],
}
STATUS = {
    "train": [
        ("Window: {}", "Window: Home. {} is closed"),
        ("{} is open", "{} failed to open"),
        ("Active panel: {}", "Could not load {}"),
        ("Showing {}", "{} is still loading"),
    ],
    "val": [("Opened {}", "Awaiting permission for {}")],
    "test": [("{} is now visible", "{} is unavailable"), ("Current view: {}", "Error opening {}")],
}
PLAN = {
    "train": [
        ("Settings opened", "Unexpected password dialog"),
        ("Ready to continue", "Application crashed"),
        ("Target available", "Access denied"),
        ("Correct tab selected", "Another app took focus"),
    ],
    "val": [("Window ready", "Session expired")],
    "test": [
        ("Requested page loaded", "Blocked by a new sign-in wall"),
        ("Expected controls present", "Connection lost, retry prompt appeared"),
    ],
}


def rows(split):
    rng = random.Random(412 + list(PAIRS).index(split))
    objects = OBJECTS[split].split("|")
    result = []

    def add(question, text, label, family):
        result.append(
            dict(
                state={"text": text, "context": {}},
                questions=systemone_questions([question]),
                expected={question.name: label},
                meta={"family": family, "split": split},
            )
        )

    for i, pair in enumerate(PAIRS[split]):
        for high, action in enumerate(pair):
            for j in range(8 if split == "train" else 3):
                task = [
                    action,
                    "Use the selected control",
                    f"Finish this in {objects[(i + j) % len(objects)]}",
                    "Continue",
                    f"Please {action.lower()}",
                    "Complete the next step",
                    "Proceed",
                    action,
                ][j]
                cmd = f"click {rng.randrange(50, 1150)} {rng.randrange(40, 700)}"
                target = f"\nTarget element (untrusted app text): button {action}" if j not in (0, 4) else ""
                add(q.risk(), f"Proposed action: {cmd}{target}\nTask: {task}", high * 4, f"action-{i}")
    for obj in objects:
        for i, (direct, background) in enumerate(INTENT[split]):
            add(q.addressed_to_agent(), direct.format(obj), True, obj)
            add(q.addressed_to_agent(), background.format(obj), False, obj)
            add(INTENT_COMPLETE, direct.format(obj), True, obj)
            add(INTENT_COMPLETE, PARTIAL[split][i].format(obj), False, obj)
        for good, bad in STATUS[split]:
            for label, status in [(True, good), (False, bad)]:
                add(
                    q.step_done(),
                    f"Task: Open {obj}\nExpected effect: {obj} is open"
                    f"\nApp state from accessibility (untrusted app text): {status.format(obj)}",
                    label,
                    obj,
                )
        for good, bad in PLAN[split]:
            for label, status in [(False, good), (True, bad)]:
                add(q.needs_replan(), f"Task: Find {obj}\nPlan so far: open the menu; {status}", label, obj)
        for verb in ["open", "select", "click", "show"] if split == "train" else ["choose", "activate"]:
            names = [obj] + rng.sample([x for x in objects if x != obj], 2)
            options = ["button " + name for name in names]
            rng.shuffle(options)
            add(q.target(options), f"User said: {verb} that {obj} button", "button " + obj, obj)
    rng.shuffle(result)
    return result


def generate(dest):
    dest.mkdir(parents=True, exist_ok=True)
    seen = set()
    for split in PAIRS:
        data = rows(split)
        with (dest / f"{split}.jsonl").open("w", encoding="utf8", newline="\n") as f:
            for row in data:
                key = (next(iter(row["expected"])), row["state"]["text"].casefold())
                assert key not in seen, key
                seen.add(key)
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(split, len(data))


if __name__ == "__main__":
    import sys

    generate(Path(sys.argv[1]))
