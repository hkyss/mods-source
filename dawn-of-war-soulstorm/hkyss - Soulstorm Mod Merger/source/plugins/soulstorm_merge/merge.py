import argparse
import hashlib
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rgd import Rgd, Names, Table, T_TABLE, T_TABLE_INT, _fmt
from sga import Sga
from textmerge import merge_text

TABLES = (T_TABLE, T_TABLE_INT)
STOCK_ARCHIVES = (
    ("DXP2", "DXP2Data-New.sga"),
    ("DXP2", "DXP2Data.sga"),
    ("W40k", "W40kData.sga"),
)
ATTRIB_LAYERS = (("DXP2", "Data", "attrib"), ("W40k", "Data", "attrib"))
SCRIPT_LAYERS = (("DXP2", "Data", "ai"), ("W40k", "Data", "ai"))
DATA = "data"
REPORT = "report.txt"
STATE = "state.txt"
SKIP = {"meta.ini"}
MERGE_VERSION = 3


def child(folder, name):
    direct = os.path.join(folder, name)
    if os.path.isdir(direct):
        return direct
    try:
        for entry in os.listdir(folder):
            if entry.lower() == name.lower() and os.path.isdir(os.path.join(folder, entry)):
                return os.path.join(folder, entry)
    except OSError:
        pass
    return None


def find_dir(folder, parts):
    for part in parts:
        folder = child(folder, part)
        if folder is None:
            return None
    return folder


def mod_files(folder):
    found = {}
    for dirpath, _, files in os.walk(folder):
        for fn in files:
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, folder).replace("/", "\\")
            if rel.lower() not in SKIP:
                found[rel.lower()] = (rel, full)
    return found


def attrib_files(folder):
    return layer_files(folder, ATTRIB_LAYERS, ".rgd")


def script_files(folder):
    return layer_files(folder, SCRIPT_LAYERS, ".ai")


def layer_files(folder, layers, suffix):
    found = {}
    for parts in layers:
        root = find_dir(folder, parts)
        if root is None:
            continue
        for dirpath, _, files in os.walk(root):
            for fn in files:
                if not fn.lower().endswith(suffix):
                    continue
                full = os.path.join(dirpath, fn)
                rel = os.path.relpath(full, root).replace("/", "\\")
                found.setdefault(rel.lower(), (rel, full))
    return found


def stock_index(game, folder="attrib", suffix=".rgd"):
    found = {}
    for parts in STOCK_ARCHIVES:
        path = os.path.join(game, *parts)
        if not os.path.isfile(path):
            continue
        sga = Sga(path)
        for entry in sga.files:
            name = entry.path.replace("/", "\\").lower()
            if name.startswith(folder + "\\") and name.endswith(suffix):
                found.setdefault(name[len(folder) + 1:], (sga, entry))
    return found


def index(table):
    found = table.__dict__.get("_index")
    if found is None:
        found = {entry[0]: entry for entry in table.entries}
        table._index = found
    return found


def same(a, b):
    if a is None or b is None:
        return a is b
    if a[1] != b[1]:
        return False
    if a[1] in TABLES:
        return same_table(a[2], b[2])
    return a[2] == b[2]


def same_table(a, b):
    if a is b:
        return True
    if len(a.entries) != len(b.entries):
        return False
    other = index(b)
    return all(same(entry, other.get(entry[0])) for entry in a.entries)


def show(entry):
    if entry is None:
        return "removed"
    if entry[1] in TABLES:
        return "a table"
    return _fmt(entry[1], entry[2])


def pick_layout(out, candidates):
    keys = [entry[0] for entry in out.entries]
    for table in candidates:
        if table is not None and table.layout is not None and [e[0] for e in table.entries] == keys:
            return table.layout
    return None


def merge_table(base, layers, path, names, conflicts):
    keys = []
    seen = set()
    for table in ([base] if base is not None else []) + [t for _, t in layers]:
        for entry in table.entries:
            if entry[0] not in seen:
                seen.add(entry[0])
                keys.append(entry[0])
    keys.sort()
    out = Table(layers[-1][1].kind)
    for h in keys:
        old = index(base).get(h) if base is not None else None
        changes = [(mod, index(t).get(h)) for mod, t in layers if not same(index(t).get(h), old)]
        if not changes:
            if old is not None:
                out.entries.append(old)
            continue
        winner, top = changes[-1]
        key = path + names.name(h)
        if top is not None and top[1] in TABLES:
            subs = [(mod, e[2]) for mod, e in changes if e is not None and e[1] == top[1]]
            lost = [(mod, e) for mod, e in changes if e is None or e[1] != top[1]]
            for mod, e in lost:
                conflicts.append((key, winner, show(top), mod, show(e)))
            sub_base = old[2] if old is not None and old[1] == top[1] else None
            out.entries.append((h, top[1], merge_table(sub_base, subs, key + ".", names, conflicts)))
            continue
        for mod, e in changes[:-1]:
            if not same(e, top):
                conflicts.append((key, winner, show(top), mod, show(e)))
        if top is not None:
            out.entries.append(top)
    out.layout = pick_layout(out, [base] + [t for _, t in reversed(layers)])
    return out


def merge_rgd(base, layers, names):
    conflicts = []
    template = layers[-1][1]
    root = merge_table(base.root if base else None, [(mod, r.root) for mod, r in layers], "", names, conflicts)
    template.root = root
    template.crc_mode = "crc32"
    return template.dumps(), conflicts


def signature(game, mods):
    digest = hashlib.sha1()
    digest.update(("merge|%d\n" % MERGE_VERSION).encode("utf-8"))
    for parts in STOCK_ARCHIVES:
        path = os.path.join(game, *parts)
        if os.path.isfile(path):
            st = os.stat(path)
            digest.update(("%s|%d|%d\n" % (path, st.st_size, st.st_mtime_ns)).encode("utf-8"))
    for name, folder in mods:
        digest.update(("mod|%s\n" % name).encode("utf-8"))
        for low, (rel, full) in sorted(attrib_files(folder).items()) + sorted(script_files(folder).items()):
            st = os.stat(full)
            digest.update(("%s|%d|%d\n" % (low, st.st_size, st.st_mtime_ns)).encode("utf-8"))
    return digest.hexdigest()


def holders(mods, files):
    held = {}
    for name, folder in mods:
        for low, (rel, full) in files(folder).items():
            held.setdefault(low, []).append((name, rel, full))
    return {low: layers for low, layers in held.items() if len(layers) > 1}


def read(path):
    with open(path, "rb") as f:
        return f.read()


def write(folder, rel, data):
    target = os.path.join(folder, *rel.split("\\"))
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "wb") as f:
        f.write(data)


def merge_scripts(shared, stock, folder, failed):
    merged = []
    left_out = []
    for low in sorted(shared):
        layers = shared[low]
        rel = layers[-1][1]
        try:
            sga, entry = stock[low]
            data, lost = merge_text(sga.read(entry), [(name, read(full)) for name, _, full in layers])
        except Exception as exc:
            failed.append((rel, [name for name, _, _ in layers], str(exc)))
            continue
        write(folder, rel, data)
        out = {mod for mod, _, _ in lost}
        merged.append((rel, [name for name, _, _ in layers if name not in out]))
        left_out.extend((rel,) + item for item in lost)
    return merged, left_out


def clear(out_dir):
    data = os.path.join(out_dir, DATA)
    if os.path.isdir(data):
        shutil.rmtree(data)
    for name in (REPORT, STATE):
        path = os.path.join(out_dir, name)
        if os.path.isfile(path):
            os.remove(path)


def build(game, mods, out_dir, names=None, force=False):
    names = names or Names()
    os.makedirs(out_dir, exist_ok=True)
    state = signature(game, mods)
    state_path = os.path.join(out_dir, STATE)
    if not force and os.path.isfile(state_path):
        with open(state_path, encoding="utf-8") as f:
            if f.read().strip() == state:
                return None
    started = time.time()
    shared = holders(mods, attrib_files)
    shared_scripts = holders(mods, script_files)
    stock_scripts = stock_index(game, "ai", ".ai") if shared_scripts else {}
    shared_scripts = {low: layers for low, layers in shared_scripts.items() if low in stock_scripts}
    others = {}
    for name, folder in mods:
        for low, (rel, full) in mod_files(folder).items():
            if find_rel(low, ATTRIB_LAYERS, ".rgd") is None and find_rel(low, SCRIPT_LAYERS, ".ai") not in shared_scripts:
                others.setdefault(low, []).append((name, rel))
    other_shared = {low: layers for low, layers in others.items() if len(layers) > 1}
    stock = stock_index(game) if shared else {}
    clear(out_dir)
    attrib_out = os.path.join(out_dir, DATA, *ATTRIB_LAYERS[0])
    merged = []
    conflicts = []
    failed = []
    for low in sorted(shared):
        layers = shared[low]
        try:
            base = None
            if low in stock:
                sga, entry = stock[low]
                base = Rgd.parse(sga.read(entry))
            parsed = [(name, Rgd.load(full)) for name, _, full in layers]
            data, found = merge_rgd(base, parsed, names)
        except Exception as exc:
            failed.append((layers[-1][1], [name for name, _, _ in layers], str(exc)))
            continue
        rel = layers[-1][1]
        write(attrib_out, rel, data)
        merged.append((rel, [name for name, _, _ in layers], base is not None))
        conflicts.extend((rel,) + c for c in found)
    scripts, left_out = merge_scripts(
        shared_scripts, stock_scripts, os.path.join(out_dir, DATA, *SCRIPT_LAYERS[0]), failed
    )
    lines = report(mods, merged, conflicts, scripts, left_out, failed, other_shared, time.time() - started)
    with open(os.path.join(out_dir, REPORT), "w", encoding="utf-8", newline="\r\n") as f:
        f.write("\n".join(lines) + "\n")
    with open(state_path, "w", encoding="utf-8") as f:
        f.write(state + "\n")
    return {
        "merged": merged,
        "conflicts": conflicts,
        "scripts": scripts,
        "left_out": left_out,
        "failed": failed,
        "other": other_shared,
    }


def find_rel(low, layers, suffix):
    for parts in layers:
        prefix = "\\".join(parts).lower() + "\\"
        if low.startswith(prefix) and low.endswith(suffix):
            return low[len(prefix):]
    return None


def report(mods, merged, conflicts, scripts, left_out, failed, other_shared, seconds):
    lines = [
        "Merged patch for Dawn of War Soulstorm",
        "Built %s in %.1f s from %d mods, lowest priority first:" % (time.strftime("%Y-%m-%d %H:%M:%S"), seconds, len(mods)),
    ]
    lines += ["  " + name for name, _ in mods]
    lines += ["", "Files merged by field: %d" % len(merged)]
    for rel, owners, stock in merged:
        lines.append("  %s: %s%s" % (rel, ", ".join(owners), "" if stock else " (not in stock data)"))
    lines += ["", "Fields that more than one mod changes, where the higher mod wins: %d" % len(conflicts)]
    for rel, key, winner, value, loser, lost in conflicts:
        lines.append("  %s %s: %s sets %s, %s set %s" % (rel, key, winner, value, loser, lost))
    lines += ["", "AI scripts merged by line: %d" % len(scripts)]
    for rel, owners in scripts:
        lines.append("  %s: %s" % (rel, ", ".join(owners)))
    lines += ["", "Mods left out of an AI script because a higher mod changes the same lines: %d" % len(left_out)]
    for rel, mod, winner, line in left_out:
        lines.append("  %s: %s left out, %s changes the same lines near stock line %d" % (rel, mod, winner, line))
    if failed:
        lines += ["", "Files that could not be merged, where MO2 uses the higher mod: %d" % len(failed)]
        for rel, owners, error in failed:
            lines.append("  %s: %s: %s" % (rel, ", ".join(owners), error))
    lines += ["", "Other files that more than one mod holds, where MO2 uses the higher mod: %d" % len(other_shared)]
    for low in sorted(other_shared):
        layers = other_shared[low]
        lines.append("  %s: %s" % (layers[-1][1], ", ".join(name for name, _ in layers)))
    return lines


def main():
    ap = argparse.ArgumentParser(description="Merge loose attrib files of several mods by field and AI scripts by line")
    ap.add_argument("--game", required=True, help="the game folder with the stock archives")
    ap.add_argument("--out", required=True, help="the folder for the report, with the merged files under data")
    ap.add_argument("--names", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "names.txt"))
    ap.add_argument("--force", action="store_true")
    ap.add_argument("mods", nargs="+", help="mod folders that mirror the game root, lowest priority first")
    args = ap.parse_args()
    mods = [(os.path.basename(os.path.normpath(m)), m) for m in args.mods]
    result = build(args.game, mods, args.out, Names(args.names), args.force)
    if result is None:
        print("unchanged since the last build")
        return
    print("merged %d files and %d AI scripts, %d fields changed by more than one mod, %d mods left out of a script, %d failed, %d other shared files" % (
        len(result["merged"]), len(result["scripts"]), len(result["conflicts"]), len(result["left_out"]), len(result["failed"]), len(result["other"])))


if __name__ == "__main__":
    main()
