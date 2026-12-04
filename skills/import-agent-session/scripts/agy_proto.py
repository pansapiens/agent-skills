"""Decode Antigravity protobuf (conversations/*.db) using descriptors extracted from the language server.

    from agy_proto import load_pool, trajectory_from_db
"""
import json, sqlite3
from google.protobuf import descriptor_pb2, descriptor_pool, json_format, message_factory
from google.protobuf import any_pb2, duration_pb2, empty_pb2, struct_pb2, timestamp_pb2, wrappers_pb2, field_mask_pb2

WELL_KNOWN = [m.DESCRIPTOR for m in (any_pb2, duration_pb2, empty_pb2, struct_pb2, timestamp_pb2, wrappers_pb2, field_mask_pb2)]


def load_pool(descriptor_set_path):
    fds = descriptor_pb2.FileDescriptorSet()
    fds.ParseFromString(open(descriptor_set_path, "rb").read())
    by = {f.name: f for f in fds.file}
    pool = descriptor_pool.DescriptorPool()
    for d in WELL_KNOWN:
        fp = descriptor_pb2.FileDescriptorProto()
        d.CopyToProto(fp)
        pool.Add(fp)
    failed = {}

    def add(name, stack=()):
        if name in failed or name in stack:
            return False
        try:
            pool.FindFileByName(name)
            return True
        except KeyError:
            pass
        f = by.get(name)
        if f is None:  # not recoverable from the binary (mostly option/annotation files): empty stub
            pool.Add(descriptor_pb2.FileDescriptorProto(name=name, syntax="proto3"))
            return True
        if not all(add(d, stack + (name,)) for d in f.dependency):
            failed[name] = "dependency missing"
            return False
        try:
            pool.Add(f)
            return True
        except Exception as e:  # noqa: BLE001
            if "Edition" in str(e) and "later than" in str(e):  # newer edition than this runtime knows: retry as 2023
                f.edition = descriptor_pb2.EDITION_2023
                try:
                    pool.Add(f)
                    return True
                except Exception as e2:  # noqa: BLE001
                    e = e2
            failed[name] = str(e)[:80]
            return False

    for n in by:
        add(n)
    return pool, failed


def msg_class(pool, full_name):
    return message_factory.GetMessageClass(pool.FindMessageTypeByName(full_name))


def to_dict(m, pool):
    # pool resolves google.protobuf.Any payloads (tool-call arguments) against the Antigravity schema
    return json_format.MessageToDict(m, preserving_proto_field_name=False, descriptor_pool=pool)


def count_unknown(m):
    """Number of fields in m (recursively) that the schema does not know; their bytes are not in the JSON."""
    from google.protobuf import unknown_fields as uf
    n = len(uf.UnknownFieldSet(m))
    for f, v in m.ListFields():
        if f.message_type is None:
            continue
        vals = v.values() if f.message_type.GetOptions().map_entry else (v if f.label == 3 else [v])
        n += sum(count_unknown(x) for x in vals if hasattr(x, "ListFields"))
    return n


def trajectory_from_db(pool, db_bytes, wal_bytes=None, with_unknown=False):
    """Rebuild the structure a .trajectory.json holds from the bytes of a conversations/<id>.db (+ optional -wal)."""
    import os, tempfile
    Traj = msg_class(pool, "gemini_coder.Trajectory")
    with tempfile.TemporaryDirectory() as td:  # WAL must sit beside the db so sqlite replays it
        p = os.path.join(td, "c.db")
        open(p, "wb").write(db_bytes)
        if wal_bytes:
            open(p + "-wal", "wb").write(wal_bytes)
        c = sqlite3.connect(p)
        t = Traj()
        row = c.execute("select trajectory_id,cascade_id,trajectory_type,source from trajectory_meta").fetchone()
        if row:
            t.trajectory_id, t.cascade_id, t.trajectory_type, t.source = row
        for (b,) in c.execute("select step_payload from steps order by idx"):
            t.steps.add().ParseFromString(b)
        for table, field in (("gen_metadata", "generator_metadata"), ("executor_metadata", "executor_metadatas"),
                             ("parent_references", "parent_references"), ("battle_mode_infos", "battle_mode_infos")):
            for (b,) in c.execute(f"select data from {table} order by idx"):
                getattr(t, field).add().ParseFromString(b)
        row = c.execute("select data from trajectory_metadata_blob").fetchone()
        if row:
            t.metadata.ParseFromString(row[0])
        c.close()
    return (to_dict(t, pool), count_unknown(t)) if with_unknown else to_dict(t, pool)
