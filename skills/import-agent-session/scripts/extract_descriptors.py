#!/usr/bin/env python3
"""Pull embedded protobuf FileDescriptorProtos out of a Go binary (Go embeds them as raw bytes).

usage: extract_descriptors.py BINARY OUT.pb     -> writes a FileDescriptorSet, prints file names found
"""
import mmap, re, sys
from google.protobuf import descriptor_pb2

binp, out = sys.argv[1], sys.argv[2]
ok = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14}  # field numbers of FileDescriptorProto (14 = edition)


def varint(b, i):
    v = s = 0
    while True:
        c = b[i]; i += 1
        v |= (c & 0x7F) << s
        if c < 0x80:
            return v, i
        s += 7
        if s > 63:
            raise ValueError


def extent(b, start):
    """Walk protobuf fields from start; return end offset where valid FileDescriptorProto fields stop."""
    i = start
    while i < len(b):
        try:
            tag, j = varint(b, i)
            f, w = tag >> 3, tag & 7
            if f not in ok or w not in (0, 2) or (f == 1 and i > start):  # field 1 again = next file starts
                break
            if w == 0:
                _, j = varint(b, j)
            else:
                n, j = varint(b, j)
                if j + n > len(b):
                    break
                j += n
        except (ValueError, IndexError):
            break
        i = j
    return i


with open(binp, "rb") as fh:
    m = mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ)
    found = {}
    # lookahead so overlapping candidates are all tried (a stray 0x0a byte can precede the real header)
    for hit in re.finditer(rb"(?=\x0a([\x05-\x7f])([A-Za-z0-9_./-]{4,126}\.proto))", m):
        if len(hit.group(2)) != hit.group(1)[0]:
            continue
        end = extent(m, hit.start())
        raw = m[hit.start():end]
        fd = descriptor_pb2.FileDescriptorProto()
        try:
            fd.ParseFromString(raw)
        except Exception:
            continue
        if fd.name == hit.group(2).decode() and fd.name not in found and (fd.message_type or fd.enum_type or fd.service):
            found[fd.name] = fd
fds = descriptor_pb2.FileDescriptorSet(file=found.values())
open(out, "wb").write(fds.SerializeToString())
print(len(found), "descriptors;", sum(len(f.message_type) for f in found.values()), "top-level messages")
for n in sorted(found)[:15]:
    print(" ", n)
