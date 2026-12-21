#!/usr/bin/env python3
"""Assemble the final demo video from a fresh VHS render.

Run order (from the repo root):
    rm -f /tmp/marshal-demo-*.ts /tmp/marshal-demo-scenes.txt
    MARSHAL_DEMO_HOST=user@host vhs demo/demo.tape      # raw render (long-sleep tape)
    python3 demo/build_video.py                          # trim + slides + interleave

Inputs:
    demo/demo.mp4                      the raw VHS render (overwritten with the final)
    /tmp/marshal-demo-start.ts         player wall-clock start stamp
    /tmp/marshal-demo-end.ts           player wall-clock end-card stamp
    /tmp/marshal-demo-scenes.txt       per-scene stamps (s1..s5, s3g)

What it does:
    1. Finds T1 = the first title-card frame (cyan scan) -> typing offset.
    2. Trims the typed-command opening (START_TRIM) and the post-end-card
       dead tail, using the wall-clock stamps (this VHS build does not wait
       for commands, so the tape ends on a long Sleep).
    3. Generates four presentation slides (matplotlib, 1280x720, dark theme).
    4. Splits the trimmed video at the s3/s4/s5 scene stamps and interleaves:
       slide-problem | title+S1+S2 | slide-gains | S3 | slide-cage | S4 |
       slide-alwayson | S5+end-card.
    5. Concatenates everything (identical encode params) -> demo/demo.mp4.
"""
import io
import subprocess
import sys
from pathlib import Path

from PIL import Image

REPO = Path(__file__).resolve().parent.parent
RAW = REPO / "demo" / "demo.mp4"
BUILD = Path("/tmp/marshal-build")
SLIDES = BUILD / "slides"

START_TRIM = 1.01          # verified: frame at 1.01 s is the title card, no command text
CARD_LAG = 0.05            # start stamp -> first card print (clear+printf through the pty)
END_HOLD = 5.0             # seconds of end-card hold after the stamp
SLIDE_DURATIONS = [6.0, 5.0, 5.0, 5.0]

BG = "#0d1117"
TITLE = "#4dd0e1"
BODY = "#e6edf3"
FOOT = "#8b949e"

SLIDES_TEXT = [
    ("The problem: caches are managed by accident", [
        "Every turn re-reads the whole conversation - 10.2 s of pure re-processing at 64K tokens",
        "The cache keeps whatever ran last, not what will run next",
        "Finished conversations squat on ~400 MiB of memory each",
        "Past a hidden slot-count limit, reuse collapses to zero - silently",
        "The obvious fix is dangerous: an agent with infrastructure access is one prompt injection from disaster",
    ]),
    ("The gains - what to watch for", [
        "Session starts: 0.83 s cold -> 0.16 s with the warming keeper (5x)",
        "Retention: 0.990 after 20 minutes idle - eviction is capacity-driven, not time-driven",
        "Dead conversations get retired - ~400 MiB each reclaimed",
        "Sub-agent forks inherit 99.4% of the parent's context",
    ]),
    ("The cage - a live test", [
        "The agent's only network exit: the one engine it serves",
        "Enforced by the kernel: Landlock, seccomp, network namespace - default deny",
        "Next: a test instruction tries to reach the outside world - watch it die with exit 7",
        "The agent logs the denial with evidence and continues its job",
    ]),
    ("Always-on, with receipts", [
        "A ten-minute round: keep warm, check budget, write one line of evidence",
        "Every action logged: timestamp, action, evidence, reason - real clocks, no rounding",
        "In the repo: the agent, the cage, 15 raw result files, a runbook, six engine maps",
        "github.com/nikghodki/cache-marshal - MIT",
    ]),
]


def sh(cmd):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("FAILED: %s\n%s" % (cmd, r.stderr[-800:]))
    return r.stdout


def cyan_count(png_bytes):
    img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    px = img.load()
    w, h = img.size
    return sum(1 for y in range(0, h, 2) for x in range(0, w, 2)
               if px[x, y][0] < 120 and px[x, y][1] > 140 and px[x, y][2] > 140)


def frame(video, t):
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(t), "-i", str(video),
                        "-frames:v", "1", "-f", "image2", "-"], capture_output=True)
    return r.stdout


def find_first_card(video):
    t = 0.0
    while t < 5.0:
        if cyan_count(frame(video, t)) > 400:
            return t
        t += 0.25
    sys.exit("no title card found in the render")


def make_slides(fps):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import textwrap

    SLIDES.mkdir(parents=True, exist_ok=True)
    pngs = []
    for i, (title, bullets) in enumerate(SLIDES_TEXT, 1):
        fig = plt.figure(figsize=(12.8, 7.2), dpi=100)
        fig.patch.set_facecolor(BG)
        ax = fig.add_axes([0, 0, 1, 1])
        ax.set_facecolor(BG)
        ax.axis("off")

        ax.text(0.07, 0.87, title, fontsize=28, fontweight="bold",
                color=TITLE, va="top", ha="left")
        # NOTE: the rule under the title is drawn with PIL AFTER savefig, not
        # with ax.plot — an ax.plot line on this axis-off axes silently kills
        # all text rendering (matplotlib 3.11.1 Agg compositing quirk, found
        # 2026-12-18 by bisection: adding the plot zeroes every text band).

        y = 0.70
        for b in bullets:
            lines = textwrap.wrap(b, 88)
            for j, ln in enumerate(lines):
                prefix = "-  " if j == 0 else "   "
                ax.text(0.07, y, prefix + ln, fontsize=16.5, color=BODY,
                        va="top", ha="left")
                y -= 0.085
            y -= 0.025

        ax.text(0.07, 0.045, "Cache Marshal", fontsize=10, color=FOOT, va="bottom")
        ax.text(0.93, 0.045, "github.com/nikghodki/cache-marshal",
                fontsize=10, color=FOOT, va="bottom", ha="right")

        png = SLIDES / ("slide-%d.png" % i)
        fig.savefig(png, facecolor=BG)
        plt.close(fig)

        # rule under the title, drawn in PIL (see NOTE above)
        img = Image.open(png).convert("RGB")
        w, h = img.size
        from PIL import ImageDraw
        d = ImageDraw.Draw(img)
        r, g, b = (int(TITLE[1:3], 16), int(TITLE[3:5], 16), int(TITLE[5:7], 16))
        y_rule = int(h * (1 - 0.80))
        d.rectangle([int(w * 0.07), y_rule - 1, int(w * 0.62), y_rule + 2],
                    fill=(r, g, b))
        img.save(png)
        pngs.append(png)

    # slide videos (same encode params as the trimmed segments)
    vids = []
    for png, dur in zip(pngs, SLIDE_DURATIONS):
        v = BUILD / (png.stem + ".mp4")
        sh('ffmpeg -y -loglevel error -loop 1 -framerate %d -i "%s" -t %s '
           '-c:v libx264 -crf 20 -preset fast -pix_fmt yuv420p -r %d "%s"'
           % (fps, png, dur, fps, v))
        vids.append(v)
    return vids


def main():
    BUILD.mkdir(parents=True, exist_ok=True)
    if not RAW.exists():
        sys.exit("no raw render at %s — run vhs demo/demo.tape first" % RAW)

    start_ts = float(Path("/tmp/marshal-demo-start.ts").read_text().strip())
    end_ts = float(Path("/tmp/marshal-demo-end.ts").read_text().strip())
    scenes = {}
    for line in Path("/tmp/marshal-demo-scenes.txt").read_text().splitlines():
        k, v = line.split()
        scenes[k] = float(v)

    raw = BUILD / "raw.mp4"
    sh('cp "%s" "%s"' % (RAW, raw))

    t1 = find_first_card(raw)
    dur = end_ts - start_ts
    end_trim = t1 + dur + END_HOLD
    print("T1=%.2f  player_dur=%.2f  end_trim=%.2f" % (t1, dur, end_trim))

    fps_out = sh('ffprobe -v error -select_streams v:0 -show_entries stream=r_frame_rate '
                 '-of default=noprint_wrappers=1:nokey=1 "%s"' % raw).strip()
    fps = int(round(eval(fps_out)))  # e.g. "15/1"
    print("fps:", fps)

    # trimmed base video
    base = BUILD / "base.mp4"
    sh('ffmpeg -y -loglevel error -ss %s -to %s -i "%s" -c:v libx264 -crf 20 -preset fast '
       '-pix_fmt yuv420p -r %d "%s"' % (START_TRIM, end_trim, raw, fps, base))

    # scene cuts in base coordinates
    def cut(name):
        return (scenes[name] - start_ts) + t1 - CARD_LAG - START_TRIM - 0.15

    cuts = [cut("s3"), cut("s4"), cut("s5")]
    base_len = end_trim - START_TRIM
    print("cuts:", ["%.2f" % c for c in cuts], "base_len: %.2f" % base_len)

    seg_bounds = [(0, cuts[0]), (cuts[0], cuts[1]), (cuts[1], cuts[2]), (cuts[2], base_len)]
    segs = []
    for i, (a, b) in enumerate(seg_bounds, 1):
        v = BUILD / ("seg-%d.mp4" % i)
        sh('ffmpeg -y -loglevel error -ss %s -to %s -i "%s" -c:v libx264 -crf 20 -preset fast '
           '-pix_fmt yuv420p -r %d "%s"' % (a, b, base, fps, v))
        segs.append(v)

    slide_vids = make_slides(fps)

    order = [slide_vids[0], segs[0], slide_vids[1], segs[1],
             slide_vids[2], segs[2], slide_vids[3], segs[3]]
    lst = BUILD / "concat.txt"
    lst.write_text("".join("file %s\n" % v for v in order))
    sh('ffmpeg -y -loglevel error -f concat -safe 0 -i "%s" -c copy "%s"' % (lst, RAW))

    final = sh('ffprobe -v error -show_entries format=duration '
               '-of default=noprint_wrappers=1:nokey=1 "%s"' % RAW).strip()
    print("final demo.mp4: %s s (~%d:%02d)" % (final, int(float(final)) // 60,
                                               int(float(final)) % 60))
    print("order: slide-problem | title+S1+S2 | slide-gains | S3 | slide-cage | S4 | "
          "slide-alwayson | S5+end")


if __name__ == "__main__":
    main()
