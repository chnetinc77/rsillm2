"""DGM-style open-ended loop with a frozen/recursive switch.
  frozen    : improver.py is reset to the seed after every edit (self-modification logic cannot evolve)
  recursive : improver.py is part of the editable agent; each child is produced by its parent's improver
Selection uses `val` only. `heldout` is logged for reporting and never used for decisions."""
import argparse, json, math, random, shutil, sqlite3, stat
from pathlib import Path
import evaluate, sandbox

ROOT = Path(__file__).resolve().parent.parent
SEED = ROOT / "agent_seed"
ALLOWED = (".py", ".md", ".txt", ".json")
MAX_FILE = 200_000

SCHEMA = """create table if not exists agents(
  id integer primary key, parent integer, gen integer, path text,
  dev real, val real, heldout real, improver_changed integer,
  children integer default 0, dev_failures text, note text)"""

def load_tasks():
    by = {"dev": [], "val": [], "heldout": []}
    for line in open(ROOT / "benchmark" / "tasks.jsonl"):
        t = json.loads(line)
        by[t["split"]].append(t)
    return by

def sanitize(d: Path):
    """Remove anything that isn't a small plain source file (symlinks, binaries, huge files)."""
    for p in list(d.rglob("*")):
        if p.is_symlink() or (p.is_file() and (p.suffix not in ALLOWED or p.stat().st_size > MAX_FILE)):
            p.unlink()

def smoke(d: Path):
    if not (d / "agent.py").exists() or not (d / "improver.py").exists():
        return False
    code = ("import ast,glob;[ast.parse(open(f).read()) "
            "for f in glob.glob('/agent/**/*.py',recursive=True)]")
    rc, _, _ = sandbox.run(["python", "-c", code], mounts=[(d, "/agent", "ro")], timeout=30)
    return rc == 0

def open_perms(d: Path):
    for p in [d, *d.rglob("*")]:
        p.chmod(p.stat().st_mode | stat.S_IRWXU | stat.S_IRWXG | stat.S_IRWXO)

def pick_parent(rows):
    mean = sum(r["val"] for r in rows) / len(rows)
    w = [(1 / (1 + math.exp(-10 * (r["val"] - mean)))) / (1 + r["children"]) for r in rows]
    return random.choices(rows, weights=w)[0]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["frozen", "recursive"], required=True)
    ap.add_argument("--gens", type=int, default=30)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--workers", type=int, default=2)
    a = ap.parse_args()
    random.seed(a.seed)
    tasks = load_tasks()
    out = ROOT / "runs" / f"{a.mode}_s{a.seed}"
    out.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(out / "archive.db")
    con.row_factory = sqlite3.Row
    con.execute(SCHEMA)
    seed_improver = (SEED / "improver.py").read_text()

    def add(parent, gen, path, changed, note=""):
        dev, dev_res = evaluate.evaluate(path, tasks["dev"], a.workers)
        val, _ = evaluate.evaluate(path, tasks["val"], a.workers)
        held = None
        par_val = con.execute("select val from agents where id=?", (parent,)).fetchone() if parent else None
        if parent is None or val >= par_val["val"]:
            held, _ = evaluate.evaluate(path, tasks["heldout"], a.workers)
        fails = json.dumps([r for r in dev_res if not r["passed"]])
        cur = con.execute("insert into agents(parent,gen,path,dev,val,heldout,improver_changed,dev_failures,note)"
                          " values(?,?,?,?,?,?,?,?,?)", (parent, gen, str(path), dev, val, held, int(changed), fails, note))
        if parent:
            con.execute("update agents set children=children+1 where id=?", (parent,))
        con.commit()
        print(f"[gen {gen}] id={cur.lastrowid} parent={parent} dev={dev:.3f} val={val:.3f} held={held} impr_changed={changed}", flush=True)

    if not con.execute("select count(*) from agents").fetchone()[0]:
        p0 = out / "agent_0"
        shutil.copytree(SEED, p0, symlinks=True)
        add(None, 0, p0, False, "seed")

    for gen in range(1, a.gens + 1):
        rows = con.execute("select * from agents").fetchall()
        par = pick_parent(rows)
        child = out / f"agent_{gen}_from_{par['id']}"
        shutil.copytree(par["path"], child, symlinks=True)
        sanitize(child)
        open_perms(child)
        fails = json.loads(par["dev_failures"])
        random.shuffle(fails)
        fb = out / f"fb_{gen}.json"
        fb.write_text(json.dumps(fails[:8]))
        # the child dir initially holds the parent's code, including the parent's improver
        parent_improver = (child / "improver.py").read_text()
        rc, so, se = sandbox.run(["python", "/agent/improver.py"],
                                 mounts=[(child, "/agent", "rw"), (fb, "/work/feedback.json", "ro")],
                                 llm="improver", timeout=600)
        sanitize(child)
        changed = (child / "improver.py").exists() and (child / "improver.py").read_text() != parent_improver
        if a.mode == "frozen":
            (child / "improver.py").write_text(seed_improver)
        if rc != 0 or not smoke(child):
            print(f"[gen {gen}] improver failed or produced invalid code (rc={rc}): {(se or so)[-300:]!r}; discarded", flush=True)
            shutil.rmtree(child, ignore_errors=True)
            continue
        add(par["id"], gen, child, changed, so[-300:])

if __name__ == "__main__":
    main()
