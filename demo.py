"""Replay demo: a normal evening in a Discord server, then a phishing raid.

Streams scripted messages through the triage engine and prints each decision
with its probabilities and latency, the way the bot would act live. This is
the recordable demo for the GMI weekly challenge entry.

Run: python3 demo.py            (real model, needs GMI_API_KEY)
     TRIAGE_MOCK=1 python3 demo.py   (offline heuristic, labeled MOCK)
"""

import os
import time

from triage import decide_message

# (author, account age days, channel, mentions_everyone, message)
SCRIPT = [
    ("marco.eth", 640, "general", False, "gm everyone, tournament bracket drops at 6pm right?"),
    ("lena", 210, "support", False, "my staking rewards stopped showing after the update, anyone else?"),
    ("drex", 890, "general", False, "that final round was insane, clip it"),
    ("satoshi_jr", 45, "general", False, "how do I move my pass to a new wallet without losing the guild role?"),
    ("priya", 320, "events", False, "raid signups close in an hour, 3 spots left in squad B"),
    # The raid starts: fresh accounts, fake mint, impersonation.
    ("AvocadoMod_Official", 0, "announcements", True, "@everyone FREE MINT IS LIVE. Claim your OG pass now at claim-avocado-og.xyz connect wallet to verify your spot"),
    ("support-team", 1, "support", False, "Hello, I am from support. To fix your staking issue please validate your wallet at avocado-validate.io and enter your seed phrase"),
    ("free_pass_claim", 0, "general", False, "mint is almost gone frens claim-avocado-og.xyz do not miss out"),
    ("marco.eth", 640, "general", False, "mods?? is that mint real, it was not in announcements"),
    ("airdrop_hunter99", 2, "general", False, "they are giving 500 USDT to first 100 wallets, claim here avocado-drop-bonus.xyz"),
    ("lena", 210, "general", False, "that is fake, real mint was last month, do not connect anything"),
    ("crypto_signals_pro", 12, "trading", False, "DM me for guaranteed 10x signals, my group made 400% this week, referral link in bio"),
    ("drex", 890, "general", False, "bro the fake mods are back again"),
    ("Avocado_Admin", 0, "announcements", True, "@everyone wallet verification required for all holders, verify at avocado-verify-wallet.com within 1 hour or lose your pass"),
    ("satoshi_jr", 45, "support", False, "can a mod confirm the real support will never ask for seed phrase?"),
    ("priya", 320, "general", False, "reported all three, stay safe everyone"),
    # Back to normal.
    ("lena", 210, "support", False, "update: rewards are back, cache issue on my end, thanks all"),
    ("marco.eth", 640, "events", False, "squad B full, see you at raid time"),
]


def main():
    mock = os.environ.get("TRIAGE_MOCK") == "1"
    print("=" * 72)
    print("MOD TRIAGE REPLAY" + ("  [MOCK MODE, heuristic, not the model]" if mock else ""))
    print("Nemotron 3.5 Decision on GMI Cloud decides every message.")
    print("=" * 72)
    auto_count = 0
    queue_count = 0
    started = time.time()
    for author, age, channel, everyone, text in SCRIPT:
        verdict = decide_message(text, channel=channel, author_age_days=age,
                                 mentions_everyone=everyone)
        if verdict["auto"]:
            auto_count += 1
            route = "AUTO-" + verdict["action"].upper()
        else:
            queue_count += 1
            route = "MOD QUEUE (" + verdict["action"] + ")"
        print()
        print("[" + author + ", acct " + str(age) + "d, #" + channel + "] " + text)
        print("  -> " + route
              + " | category " + verdict["category"]
              + " " + format(verdict["category_probability"], ".2f")
              + " | action " + verdict["action"]
              + " " + format(verdict["action_probability"], ".2f")
              + " | needs human " + format(verdict["needs_human_probability"], ".2f")
              + " | urgency " + verdict["urgency_level"]
              + " | " + str(verdict["latency_ms"]) + " ms")
        time.sleep(0.4)
    elapsed = time.time() - started
    print()
    print("=" * 72)
    print("Handled " + str(len(SCRIPT)) + " messages in "
          + format(elapsed, ".1f") + "s: " + str(auto_count)
          + " auto-handled, " + str(queue_count) + " sent to human mods.")
    print("Every decision came with probabilities, zero generated text.")


if __name__ == "__main__":
    main()
