"""Discord moderation triage powered by NVIDIA Nemotron 3.5 Decision on GMI Cloud.

One request per message. The model does not write anything: it reads the
evidence (message plus author and channel context) and answers four typed
questions in a single pass:

  action      choice  allow / flag / remove / escalate
  category    choice  legit_question / hype / off_topic / spam /
                      phishing_scam / harassment / other
  needs_human noul    probability a human moderator should look
  urgency     score   can wait / today / soon / right now

Every answer comes back with a probability per option, so the bot sets its
own bar: high-confidence allow and remove happen automatically, everything
else lands in a human mod queue with the ranked options attached.

Auth: set GMI_API_KEY in the environment. On the build machine the key can
also come from the registered custom.gmi-cloud connection through the
dynamic credentials surrogate; the key itself never lives in a file.

Mock mode (TRIAGE_MOCK=1) swaps the model for a keyword heuristic so the
pipeline can be tested offline. Mock numbers are never model numbers.
"""

import json
import os
import re
import sys
import time
import urllib.request

ENDPOINT = "https://api.gmi-serving.com/v1/systemone"
MODEL = "nvidia/NVIDIA-Nemotron-3.5-Decision-8B-BF16"
AUTO_THRESHOLD = float(os.environ.get("AUTO_THRESHOLD", "0.90"))

QUESTIONS = {
    "action": {
        "type": "choice",
        "instructions": (
            "You are the first-pass moderator of a large Discord community. "
            "What should happen to this message?"
        ),
        "criteria": {
            "allow": "normal community message, leave it up, no moderator needed",
            "flag": "probably fine or borderline, keep it up but a human moderator should review it",
            "remove": "spam, scam, phishing or rule-breaking promotion, delete it now",
            "escalate": "harassment, threats, doxxing or a safety issue, a human moderator must step in immediately",
        },
    },
    "category": {
        "type": "choice",
        "instructions": "Which category best describes this message?",
        "criteria": {
            "legit_question": "a real question or support request about the project, events or community",
            "hype": "celebration, greetings, memes, excitement, normal community chatter",
            "off_topic": "unrelated to this community, politics, other projects, personal drama",
            "spam": "promotional spam, referral links, repeated shilling, fake giveaway entries",
            "phishing_scam": "fake mint or airdrop claim links, impersonation of mods or support, wallet drainers, seed phrase requests, DM scams",
            "harassment": "targeted insults, threats, doxxing, sustained mocking of a member",
            "other": "none of the above fits",
        },
    },
    "needs_human": {
        "type": "noul",
        "instructions": "Does a human moderator need to look at this message?",
    },
    "urgency": {
        "type": "score",
        "instructions": "How urgent is moderator action on this message?",
        "criteria": ["can wait", "today", "soon", "right now"],
    },
}


def build_state(text, channel, author_age_days, has_link, mentions_everyone):
    return (
        "Discord message in channel #" + str(channel) + ".\n"
        "Author account age: " + str(author_age_days) + " days.\n"
        "Contains a link: " + ("yes" if has_link else "no") + ".\n"
        "Mentions @everyone: " + ("yes" if mentions_everyone else "no") + ".\n"
        "Message: " + text
    )


def _post(payload):
    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        ENDPOINT,
        data=body,
        headers={"Content-Type": "application/json", "User-Agent": "nemotron-triage/1.0 (Discord moderation bot)"},
        method="POST",
    )
    api_key = os.environ.get("GMI_API_KEY", "").strip()
    if api_key:
        request.add_header("Authorization", "Bearer " + api_key)
    else:
        sys.path.insert(0, "/opt/hatch/workflow-skills/custom-connector-setup/bin")
        from dynamic_credentials import add_surrogate_to_request

        add_surrogate_to_request(
            request, "custom.gmi-cloud", allowed_hosts=["api.gmi-serving.com"]
        )

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args):
            raise RuntimeError("redirect refused, verify the endpoint")

    started = time.time()
    with urllib.request.build_opener(NoRedirect()).open(request, timeout=30) as resp:
        raw = resp.read().decode("utf-8")
    latency_ms = int((time.time() - started) * 1000)
    return json.loads(raw), latency_ms


def _answers_by_name(response):
    """Find the per-question answers wherever the API nests them."""
    if not isinstance(response, dict):
        raise ValueError("unexpected response shape: " + json.dumps(response)[:500])
    for key in ("answers", "results", "questions", "output", "data"):
        nested = response.get(key)
        if isinstance(nested, dict) and any(name in nested for name in QUESTIONS):
            return nested
    if any(name in response for name in QUESTIONS):
        return response
    raise ValueError("no question answers in response: " + json.dumps(response)[:500])


def _pick_and_probabilities(answer):
    """Extract (pick, {option: probability}) from one choice answer."""
    if isinstance(answer, str):
        return answer, {}
    if not isinstance(answer, dict):
        raise ValueError("unexpected answer shape: " + json.dumps(answer)[:300])
    probabilities = {}
    for key in ("probabilities", "probability", "scores", "distribution", "options"):
        value = answer.get(key)
        if isinstance(value, dict):
            probabilities = {str(k): float(v) for k, v in value.items()}
            break
        if isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    name = item.get("option") or item.get("label") or item.get("name")
                    prob = item.get("probability")
                    if prob is None:
                        prob = item.get("score")
                    if name is not None and prob is not None:
                        probabilities[str(name)] = float(prob)
            if probabilities:
                break
    pick = None
    for key in ("choice", "pick", "answer", "label", "selected", "value"):
        if isinstance(answer.get(key), str):
            pick = answer[key]
            break
    if pick is None and probabilities:
        pick = max(probabilities, key=probabilities.get)
    if pick is None:
        raise ValueError("no pick in answer: " + json.dumps(answer)[:300])
    return pick, probabilities


def _noul_probability(answer):
    if isinstance(answer, (int, float)):
        return float(answer)
    if isinstance(answer, dict):
        for key in ("noul", "probability", "yes_probability", "p_yes", "value", "score"):
            if isinstance(answer.get(key), (int, float)):
                return float(answer[key])
        pick, probabilities = _pick_and_probabilities(answer)
        for name in ("yes", "true", "noul"):
            if name in probabilities:
                return probabilities[name]
    raise ValueError("no yes/no probability in answer: " + json.dumps(answer)[:300])


def _score_level(answer, levels):
    pick, probabilities = _pick_and_probabilities(answer)
    if pick not in levels and probabilities:
        # Score answers may come back keyed by level index; map by position.
        ordered = [probabilities.get(str(i), 0.0) for i in range(len(levels))]
        if any(ordered):
            best = max(range(len(levels)), key=lambda i: ordered[i])
            return levels[best], ordered[best]
    return pick, probabilities.get(pick, 0.0)


def decide_message(text, channel="general", author_age_days=365,
                   has_link=None, mentions_everyone=False):
    """Run one message through the decision model and return the verdict."""
    if has_link is None:
        has_link = bool(re.search(
            r"https?://|www\.|\b[\w-]+\.(xyz|io|com|net|org|gg|app|site|online|link)\b",
            text))
    if os.environ.get("TRIAGE_MOCK") == "1":
        return _mock_decide(text, author_age_days, has_link, mentions_everyone)

    payload = {
        "model": MODEL,
        "state": build_state(text, channel, author_age_days, has_link,
                             mentions_everyone),
        "questions": QUESTIONS,
    }
    response, latency_ms = _post(payload)
    answers = _answers_by_name(response)

    action, action_probs = _pick_and_probabilities(answers["action"])
    category, category_probs = _pick_and_probabilities(answers["category"])
    needs_human = _noul_probability(answers["needs_human"])
    urgency_level, urgency_prob = _score_level(
        answers["urgency"], QUESTIONS["urgency"]["criteria"])

    action_probability = action_probs.get(action, 0.0)
    auto = action in ("allow", "remove") and action_probability >= AUTO_THRESHOLD
    return {
        "action": action,
        "action_probability": action_probability,
        "action_probabilities": action_probs,
        "category": category,
        "category_probability": category_probs.get(category, 0.0),
        "category_probabilities": category_probs,
        "needs_human_probability": needs_human,
        "urgency_level": urgency_level,
        "urgency_probability": urgency_prob,
        "auto": auto,
        "latency_ms": latency_ms,
        "mock": False,
        "raw": response,
    }


def _mock_decide(text, author_age_days, has_link, mentions_everyone):
    """Keyword heuristic for offline pipeline tests. Never quote as model output."""
    lowered = text.lower()
    phishing_words = ("claim", "airdrop", "seed phrase", "verify your wallet",
                      "free mint", "connect wallet", "double your")
    spam_words = ("dm me", "referral", "signals group", "guaranteed profit")
    if has_link and any(w in lowered for w in phishing_words):
        action, category, prob = "remove", "phishing_scam", 0.93
    elif any(w in lowered for w in spam_words):
        action, category, prob = "remove", "spam", 0.88
    elif "?" in text:
        action, category, prob = "allow", "legit_question", 0.85
    else:
        action, category, prob = "allow", "hype", 0.80
    return {
        "action": action,
        "action_probability": prob,
        "action_probabilities": {action: prob},
        "category": category,
        "category_probability": prob,
        "category_probabilities": {category: prob},
        "needs_human_probability": 1.0 - prob,
        "urgency_level": "right now" if category == "phishing_scam" else "can wait",
        "urgency_probability": prob,
        "auto": action in ("allow", "remove") and prob >= AUTO_THRESHOLD,
        "latency_ms": 1,
        "mock": True,
        "raw": {},
    }


if __name__ == "__main__":
    sample = sys.argv[1] if len(sys.argv) > 1 else (
        "FREE MINT IS LIVE claim your pass now at claim-free-pass.xyz "
        "connect wallet to verify")
    result = decide_message(sample, channel="announcements", author_age_days=1,
                            mentions_everyone=True)
    result.pop("raw", None)
    print(json.dumps(result, indent=2))
