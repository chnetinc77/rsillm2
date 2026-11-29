"""Compare runs: running-best val and heldout per generation, plus improver-edit counts."""
import glob, sqlite3
for db in sorted(glob.glob("runs/*/archive.db")):
    con = sqlite3.connect(db)
    rows = con.execute("select gen,val,heldout,improver_changed from agents order by id").fetchall()
    best_v, best_h, edits = 0, 0, 0
    print(f"\n== {db}  ({len(rows)} agents)")
    for gen, val, held, ch in rows:
        best_v = max(best_v, val); edits += ch
        if held is not None: best_h = max(best_h, held)
        print(f"gen {gen:3d}  val={val:.3f} best_val={best_v:.3f}  best_heldout={best_h:.3f}  improver_edits={edits}")
