"""Action log with a screenshot per step, written as markdown."""
import time
from pathlib import Path


class StepLog:
    def __init__(self, pg, shots_dir, md_path, title, rel_prefix):
        self.pg = pg
        self.dir = Path(shots_dir); self.dir.mkdir(parents=True, exist_ok=True)
        self.md = Path(md_path)
        self.title = title
        self.rel = rel_prefix
        self.steps = []
        self.notes = []
        self.t0 = time.time()

    def step(self, kind, action, purpose, wait_s=None, shot=True, user=True):
        n = len(self.steps) + 1
        name = f"{n:02d}.png"
        if shot:
            try:
                self.pg.screenshot(path=str(self.dir / name), full_page=False)
            except Exception:
                name = ""
        self.steps.append(dict(n=n, kind=kind, action=action, purpose=purpose,
                               wait=wait_s, shot=name if shot else "", user=user))

    def note(self, text):
        self.notes.append(text)

    def write(self, extra=""):
        users = [s for s in self.steps if s["user"]]
        proc = sum(s["wait"] or 0 for s in self.steps)
        lines = [f"# {self.title}", "",
                 f"User actions counted: **{len(users)}**  ·  tool processing/waiting time: **{proc:.1f} s**  ·  "
                 f"wall time of the scripted run: {time.time() - self.t0:.0f} s", "",
                 "| # | Kind | Action | What it was for | Tool time (s) | Screenshot |",
                 "|---|---|---|---|---|---|"]
        for s in self.steps:
            w = f"{s['wait']:.2f}" if s["wait"] is not None else ""
            shot = f"[{s['shot']}]({self.rel}/{s['shot']})" if s["shot"] else ""
            kind = s["kind"] if s["user"] else f"({s['kind']})"
            lines.append(f"| {s['n']} | {kind} | {s['action']} | {s['purpose']} | {w} | {shot} |")
        if self.notes:
            lines += ["", "## Notes", ""] + [f"- {t}" for t in self.notes]
        if extra:
            lines += ["", extra]
        self.md.write_text("\n".join(lines) + "\n", encoding="utf-8")
