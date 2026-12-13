#!/usr/bin/env python3
"""merge_certs.py TURBO_DIR OUT PART.json... : certificates recorded in parts (each part a group of the slice's test
files, all at one commit, after the same install) merged into one with Akatheon Turbo's own merge (poly/cert_merge in
the release archive: the parts' files are disjoint, so every test is kept as its part recorded it). The untracked
inputs' hashes are the union of the parts' (each part hashed the untracked files its own tests read); a path two parts
hashed differently is given a hash no file has, so every test that read it is selected. Prints what it merged.
Turbo 1.5 writes a Python suite's certificates in a compact form (each test file's shared part as one suite-wide base
and each file's differences, "file_shared_form": "base-1"), which the archive's merge does not read: a part in that
form is expanded first, exactly as Turbo's own reader expands it on load (the base's items less the file's "-", plus
its "+"), so no file's shared part is lost. A form this script does not know is refused (the merge fails, and the pull
requests run every test until the next recording), never merged as if it were plain."""
import json, os, subprocess, sys


def key(x):
    return (x if isinstance(x, int) and not isinstance(x, bool) else 0, x if isinstance(x, str) else "")


def expanded(c, path):
    """the plain form of certificates written in Turbo 1.5's base-1 form (each file's shared part: the suite-wide base
    without its "-" items, plus its "+" items, as Turbo reads it); plain ones as they are"""
    assert "lists_form" not in c, f"{path}: certificates with their lists as ids (an RSpec suite's form): not a Python part"
    form = c.get("file_shared_form")
    if form is None:
        return c
    assert form == "base-1", f"{path}: a certificates form this merge does not know ({form!r}): refused"
    base, fs = c["file_shared_base"], {}
    for f, e in c["file_shared_diff"].items():
        o = {}
        for k, v in e.items():
            if isinstance(base.get(k), list) and isinstance(v, dict):
                minus = {key(x) for x in v["-"]}
                items = {key(x): x for x in base[k] if key(x) not in minus}
                for x in v["+"]:
                    items[key(x)] = x
                o[k] = [items[i] for i in sorted(items)]
            else:
                o[k] = v
        fs[f] = o
    out = {k: v for k, v in c.items() if k not in ("file_shared_form", "file_shared_base", "file_shared_diff", "file_shared")}
    out["file_shared"] = fs
    return out

turbo, out, parts = sys.argv[1], sys.argv[2], sys.argv[3:]
assert parts, "no parts"
loaded = [expanded(json.load(open(p)), p) for p in parts]
# the parts in the plain form, for the archive's merge (which reads the plain form alone)
plain = []
for i, (p, c) in enumerate(zip(parts, loaded)):
    q = f"{out}.part{i}.plain.json"
    json.dump(c, open(q, "w"))
    plain.append(q)
revs = {c["rev"] for c in loaded}
assert len(revs) == 1, f"parts recorded at different commits: {revs}"
seen = {}
for p, c in zip(parts, loaded):
    files = {n.split("::")[0] for n in c["tests"]}
    for f in files:
        assert f not in seen, f"{f} recorded in {seen[f]} and {p}"
        seen[f] = p
    print(f"{p}: {len(c['tests'])} tests, {len(files)} files, {len(c.get('untracked', {}))} untracked")
acc = plain[0]
for i, p in enumerate(plain[1:], 1):
    nxt = f"{out}.step{i}"
    subprocess.run([sys.executable, os.path.join(turbo, "poly", "ak_run.py"), "cert_merge", acc, p, nxt], check=True)
    if acc != plain[0]:
        os.remove(acc)
    acc = nxt
merged = json.load(open(acc))
untracked, conflicts = {}, []
for c in loaded:
    for path, h in c.get("untracked", {}).items():
        if path in untracked and untracked[path] != h:
            conflicts.append(path)
        untracked.setdefault(path, h)
for path in conflicts:
    untracked[path] = "parts-disagree"
merged["untracked"] = dict(sorted(untracked.items()))
want = sum(len(c["tests"]) for c in loaded)
assert len(merged["tests"]) == want, (len(merged["tests"]), want)
json.dump(merged, open(out, "w"))
for q in plain + ([acc] if acc not in plain else []):
    os.remove(q)
print(f"merged: {len(merged['tests'])} tests from {len(parts)} parts at {merged['rev'][:10]}, {len(untracked)} untracked"
      f" ({len(conflicts)} hashed differently by two parts: {conflicts[:5]})")
