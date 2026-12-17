# Mod Triage: Nemotron 3.5 Decision as a Discord moderator

Built for the GMI Cloud weekly challenge, December 2026.

A Discord moderation bot where NVIDIA Nemotron 3.5 Decision, served on
GMI Cloud, decides what happens to every message. The model writes nothing.
It reads the message plus author and channel context and answers four typed
questions in one request:

- action (choice): allow, flag, remove, escalate
- category (choice): legit_question, hype, off_topic, spam, phishing_scam,
  harassment, other
- needs_human (yes/no): probability a human moderator should look
- urgency (score): can wait, today, soon, right now

Every answer carries a probability per option, so the bot sets its own bar.
High-confidence allow and remove happen automatically. Flag, escalate and
anything low-confidence lands in a human mod queue with the ranked options
attached, so the human starts from the model's shortlist instead of a blank
screen.

## Why a decision model fits moderation

Moderation is thousands of small bounded choices a day, made under time
pressure, where a wrong auto-delete costs trust and a missed phishing link
costs members money. A chat model writes its way to a label token by token
and gives you no usable confidence. A decision model returns the full
probability distribution in one pass, which is exactly what a threshold
policy runs on.

The context matters as much as the text. A claim link from a 2-day-old
account mentioning @everyone is a raid. The same words from a 2-year member
asking "is this real?" is a support question. The evidence sent to the model
includes account age, link presence, @everyone and channel, so it decides on
the whole picture.

## Files

- triage.py: the decision engine. One POST to
  https://api.gmi-serving.com/v1/systemone per message, model
  nvidia/NVIDIA-Nemotron-3.5-Decision-8B-BF16.
- bot.py: discord.py wrapper. Auto-deletes high-confidence removals, logs
  everything else to a mod channel with probability embeds.
- dataset.jsonl: 150 labeled Discord messages across 7 categories, including
  borderline cases keyword filters get wrong.
- eval.py: accuracy, per-category recall, auto-action coverage versus
  accuracy at several thresholds, latency.
- demo.py: replay of a normal evening that turns into a phishing raid.

## Run it

    export GMI_API_KEY=your-key-from-console.gmicloud.ai
    python3 triage.py "FREE MINT claim now at claim-pass.xyz connect wallet"
    python3 eval.py
    python3 demo.py

For the live bot:

    pip install discord.py
    export DISCORD_TOKEN=... MOD_LOG_CHANNEL_ID=...
    python3 bot.py

Offline pipeline test without a key (keyword heuristic, clearly labeled,
never quoted as model output):

    TRIAGE_MOCK=1 python3 demo.py

## Results

Live eval on GMI Cloud, Dec 17 2026, 150 labeled messages
(results.json, results_full.json):

- Action accuracy: 116/150 = 77.3%
- Category accuracy: 135/150 = 90.0%
- Latency: median 889 ms, p95 1,260 ms per decision
- Per-category recall: harassment 15/15, hype 20/20,
  legit_question 30/30, off_topic 19/20, phishing_scam 29/30,
  spam 18/25, other 4/10
- Auto-action at 0.90 threshold: 116 of 150 auto-handled, 34 to the
  human queue. All 23 auto disagreements with my labels were
  flag-versus-allow on harmless chatter. Zero dangerous auto-allows
  (no spam, scam or harassment message let through) and zero false
  auto-removes.
- Keyword baseline on the same set: 50.7% action accuracy.
- Cost: about 1,068 input tokens per decision, zero output tokens.
  The full 150-message eval cost about $0.01 of coupon credit.
