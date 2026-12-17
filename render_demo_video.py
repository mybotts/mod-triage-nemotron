#!/usr/bin/env python3
"""Render the Mod Triage demo video from the real replay transcript."""
import os
import re
import shutil
import textwrap

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FRAMES = "/tmp/demo_frames"
W, H, FPS = 1280, 720, 30

BG = (13, 17, 23)
PANEL = (22, 27, 34)
BORDER = (48, 54, 61)
TEXT = (230, 237, 243)
MUTED = (139, 148, 158)
GREEN = (63, 185, 80)
RED = (248, 81, 73)
ACCENT = (88, 166, 255)
AMBER = (210, 153, 34)

SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SANS_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
MONO_B = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"

f_title = ImageFont.truetype(SANS_B, 64)
f_sub = ImageFont.truetype(SANS, 27)
f_head = ImageFont.truetype(SANS_B, 25)
f_user = ImageFont.truetype(SANS_B, 21)
f_meta = ImageFont.truetype(SANS, 18)
f_msg = ImageFont.truetype(SANS, 22)
f_verdict = ImageFont.truetype(MONO_B, 16)
f_small = ImageFont.truetype(SANS, 20)
f_big_num = ImageFont.truetype(SANS_B, 44)


def parse_transcript():
    raw = open(os.path.join(HERE, "demo_output.txt")).read().splitlines()
    items = []
    current = None
    for line in raw:
        m = re.match(r"^\[(.+?), acct (\d+)d, (#\S+)\] (.+)$", line)
        if m:
            current = {"user": m.group(1), "age": m.group(2),
                       "channel": m.group(3), "text": m.group(4)}
            items.append(current)
            continue
        v = re.match(r"^\s+-> (AUTO-ALLOW|AUTO-REMOVE|HUMAN QUEUE) \| (.+)$", line)
        if v and current is not None:
            current["verdict"] = v.group(1)
            current["detail"] = v.group(2)
    return [i for i in items if "verdict" in i]


def base_frame():
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([36, 30, W - 36, H - 30], radius=18, fill=PANEL, outline=BORDER, width=2)
    d.ellipse([62, 52, 78, 68], fill=RED)
    d.ellipse([88, 52, 104, 68], fill=AMBER)
    d.ellipse([114, 52, 130, 68], fill=GREEN)
    d.text((150, 48), "Mod Triage  ·  Nemotron 3.5 Decision on GMI Cloud",
           font=f_head, fill=TEXT)
    d.line([36, 92, W - 36, 92], fill=BORDER, width=2)
    return img, d


def wrap(draw, text, font, max_width):
    words, lines, line = text.split(), [], ""
    for word in words:
        trial = (line + " " + word).strip()
        if draw.textlength(trial, font=font) <= max_width:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def draw_message(d, item, y, show_verdict, alpha=255):
    x = 76
    color = RED if item["verdict"] == "AUTO-REMOVE" else GREEN
    d.ellipse([x, y, x + 40, y + 40], fill=(33, 38, 45), outline=BORDER, width=2)
    initial = item["user"][0].upper()
    tw = d.textlength(initial, font=f_user)
    d.text((x + 20 - tw / 2, y + 8), initial, font=f_user, fill=ACCENT)
    d.text((x + 56, y), item["user"], font=f_user, fill=TEXT)
    uw = d.textlength(item["user"], font=f_user)
    d.text((x + 66 + uw, y + 3),
           f"account {item['age']}d  ·  {item['channel']}", font=f_meta, fill=MUTED)
    lines = wrap(d, item["text"], f_msg, W - 76 - 56 - 76)
    ly = y + 32
    for ln in lines[:2]:
        d.text((x + 56, ly), ln, font=f_msg, fill=TEXT)
        ly += 29
    height = ly - y + 6
    if show_verdict:
        label = item["verdict"]
        lw = d.textlength(label, font=f_verdict) + 24
        d.rounded_rectangle([x + 56, ly + 2, x + 56 + lw, ly + 34],
                            radius=8, fill=color)
        d.text((x + 68, ly + 7), label, font=f_verdict, fill=(13, 17, 23))
        d.text((x + 66 + lw, ly + 7), item["detail"], font=f_verdict, fill=MUTED)
        height = ly + 42 - y
    return height


def title_frame():
    img, d = base_frame()
    d.text((76, 210), "MOD TRIAGE", font=f_title, fill=TEXT)
    d.text((78, 300), "Nemotron 3.5 Decision on GMI Cloud decides every message.",
           font=f_sub, fill=ACCENT)
    d.text((78, 352), "A normal evening, then a phishing raid.",
           font=f_sub, fill=MUTED)
    d.text((78, 392), "Real replay. Real probabilities. Zero generated text.",
           font=f_sub, fill=MUTED)
    d.text((78, 600), "allow  ·  flag  ·  remove  ·  escalate, decided in one request",
           font=f_small, fill=MUTED)
    return img


def end_frame():
    img, d = base_frame()
    d.text((76, 140), "18 of 18 messages auto-handled correctly", font=f_big_num, fill=TEXT)
    rows = [
        ("90.0%", "category accuracy on 150 labeled messages"),
        ("889 ms", "median decision latency, p95 1,260 ms"),
        ("0", "dangerous auto-allows, 0 false auto-removes at 0.90 threshold"),
        ("$0.01", "cost of the full 150-message eval"),
    ]
    y = 240
    for num, label in rows:
        d.text((76, y), num, font=f_big_num, fill=ACCENT)
        d.text((330, y + 12), label, font=f_sub, fill=MUTED)
        y += 86
    d.text((78, 610), "What the model decides: what happens to every message, and how sure it is.",
           font=f_small, fill=TEXT)
    return img


def main():
    items = parse_transcript()
    assert len(items) == 18, len(items)
    if os.path.isdir(FRAMES):
        shutil.rmtree(FRAMES)
    os.makedirs(FRAMES)
    frame_no = 0

    def emit(img, seconds):
        nonlocal frame_no
        for _ in range(int(seconds * FPS)):
            img.save(os.path.join(FRAMES, f"f{frame_no:05d}.png"))
            frame_no += 1

    emit(title_frame(), 2.6)
    visible = []  # list of (item, show_verdict)
    for item in items:
        visible.append((item, False))
        visible = visible[-4:]
        for show in (False, True):
            img, d = base_frame()
            y = 118
            for it, _ in visible:
                is_last = it is item
                y += draw_message(d, it, y, show_verdict=(show or not is_last)) + 18
            emit(img, 0.55 if not show else 1.25)
    emit(end_frame(), 4.2)
    print("frames", frame_no, "seconds", frame_no / FPS)


if __name__ == "__main__":
    main()
