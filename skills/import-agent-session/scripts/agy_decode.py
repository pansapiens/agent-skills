#!/usr/bin/env python3
"""Decode an Antigravity conversations/<id>.db (SQLite of protobuf blobs) into trajectory JSON.

Standalone companion to the import-agent-session skill; needs `pip install protobuf`.
Schema: agy_descriptors.pb beside this script, extracted from the `agy` binary with
extract_descriptors.py — regenerate if decode_unknown_fields is large (Antigravity upgraded).

usage: python3 agy_decode.py <conversations/<uuid>.db> [--wal <...db-wal>] [-o out.json]
       Writes trajectory JSON to stdout or -o FILE; one-line summary (steps, unknown fields) to stderr.
"""
import argparse, importlib.util, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("agy_proto", os.path.join(HERE, "agy_proto.py"))
agy_proto = importlib.util.module_from_spec(spec)
sys.modules["agy_proto"] = agy_proto
spec.loader.exec_module(agy_proto)


def main():
    ap = argparse.ArgumentParser(description="Decode an Antigravity .db conversation to trajectory JSON")
    ap.add_argument("db", help="path to conversations/<uuid>.db")
    ap.add_argument("--wal", help="path to the matching <uuid>.db-wal (replayed if given)")
    ap.add_argument("-o", "--out", help="output JSON file (default: stdout)")
    a = ap.parse_args()

    db = open(a.db, "rb").read()
    wal = open(a.wal, "rb").read() if a.wal else None
    pool, failed = agy_proto.load_pool(os.path.join(HERE, "agy_descriptors.pb"))
    t, unk = agy_proto.trajectory_from_db(pool, db, wal, with_unknown=True)
    js = json.dumps(t)
    if a.out:
        open(a.out, "w").write(js)
    else:
        print(js)
    steps = t.get("steps", [])
    md = (t.get("metadata") or {})
    ws = (md.get("workspaces") or [{}])[0]
    cwd = (ws.get("workspaceFolderAbsoluteUri") or "").removeprefix("file://")
    print(f"steps={len(steps)} unknown_fields={unk} cwd={cwd or '-'} "
          f"schema_files_unresolved={len(failed)} -> {a.out or 'stdout'}", file=sys.stderr)


if __name__ == "__main__":
    main()
