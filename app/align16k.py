#!/usr/bin/env python3
"""Re-align an ELF32 or ELF64 little-endian shared library so every PT_LOAD segment is
aligned for 16 KB memory pages (p_align >= 16384 and
p_offset %% 16384 == p_vaddr %% 16384).

Padding is inserted before each PT_LOAD whose congruence is off, and every
file offset that points past the insertion point (program headers, section
headers, e_shoff, and non-allocated section offsets) is moved along with it.
Virtual addresses, and so all relocations, stay exactly as they were."""
import os
import struct
import sys

PAGE = 16384
PT_LOAD = 1
SHT_NOBITS = 8
SHF_ALLOC = 2


def realign(data, page=PAGE):
    data = bytearray(data)
    if data[:4] != b"\x7fELF" or data[5] != 1 or data[4] not in (1, 2):
        raise ValueError("not a 32-bit or 64-bit little-endian ELF")
    if data[4] == 2:
        e_phoff, e_shoff = struct.unpack_from("<QQ", data, 0x20)
        e_phentsize, e_phnum, e_shentsize, e_shnum = struct.unpack_from("<HHHH", data, 0x36)
        phoff_field, shoff_field, ptr = 0x20, 0x28, "<Q"
        p_off, p_vaddr_off, p_filesz_off, p_align_off = 8, 16, 32, 48
        sh_offset_off = 0x10 + 8
        sh_flags_off = 8
    else:
        e_phoff, e_shoff = struct.unpack_from("<II", data, 0x1C)
        e_phentsize, e_phnum, e_shentsize, e_shnum = struct.unpack_from("<HHHH", data, 0x2A)
        phoff_field, shoff_field, ptr = 0x1C, 0x20, "<I"
        p_off, p_vaddr_off, p_filesz_off, p_align_off = 4, 8, 16, 28
        sh_offset_off = 0x10
        sh_flags_off = 8

    def segments():
        out = []
        for i in range(e_phnum):
            off = e_phoff + i * e_phentsize
            p_type, p_flags = struct.unpack_from("<II", data, off)
            p_offset = struct.unpack_from(ptr, data, off + p_off)[0]
            p_vaddr = struct.unpack_from(ptr, data, off + p_vaddr_off)[0]
            p_filesz = struct.unpack_from(ptr, data, off + p_filesz_off)[0]
            p_align = struct.unpack_from(ptr, data, off + p_align_off)[0]
            out.append(dict(i=i, hdr=off, type=p_type, offset=p_offset, vaddr=p_vaddr,
                            filesz=p_filesz, align=p_align))
        return out

    def sections():
        out = []
        for i in range(e_shnum):
            off = e_shoff + i * e_shentsize
            sh_type = struct.unpack_from("<I", data, off + 4)[0]
            sh_flags = struct.unpack_from(ptr, data, off + sh_flags_off)[0]
            sh_offset = struct.unpack_from(ptr, data, off + sh_offset_off)[0]
            out.append(dict(hdr=off, type=sh_type, flags=sh_flags, offset=sh_offset))
        return out

    moved = 0
    for seg in sorted([s for s in segments() if s["type"] == PT_LOAD], key=lambda s: s["offset"]):
        seg = [s for s in segments() if s["i"] == seg["i"]][0]
        need = (seg["vaddr"] - seg["offset"]) % page
        if need == 0:
            continue
        at = seg["offset"]
        data[at:at] = b"\0" * need
        # program headers
        for s in segments():
            if s["offset"] >= at and not (s["offset"] == 0 and s["filesz"] == 0):
                struct.pack_into(ptr, data, s["hdr"] + p_off, s["offset"] + need)
        if e_phoff >= at and e_phoff != 0:
            e_phoff += need
            struct.pack_into(ptr, data, phoff_field, e_phoff)
        # section headers
        if e_shoff >= at and e_shnum:
            e_shoff += need
            struct.pack_into(ptr, data, shoff_field, e_shoff)
        for s in sections():
            if s["offset"] >= at and s["offset"] != 0:
                struct.pack_into(ptr, data, s["hdr"] + sh_offset_off, s["offset"] + need)
        moved += need
    # raise p_align on LOAD segments
    for s in segments():
        if s["type"] == PT_LOAD and s["align"] < page:
            struct.pack_into(ptr, data, s["hdr"] + p_align_off, page)
    return bytes(data), moved


def check(data, page=PAGE):
    if data[4] == 2:
        e_phoff = struct.unpack_from("<Q", data, 0x20)[0]
        e_phentsize, e_phnum = struct.unpack_from("<HH", data, 0x36)
        ptr, p_off, p_vaddr_off, p_align_off = "<Q", 8, 16, 48
    else:
        e_phoff = struct.unpack_from("<I", data, 0x1C)[0]
        e_phentsize, e_phnum = struct.unpack_from("<HH", data, 0x2A)
        ptr, p_off, p_vaddr_off, p_align_off = "<I", 4, 8, 28
    ok = True
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        p_type = struct.unpack_from("<I", data, off)[0]
        if p_type != PT_LOAD:
            continue
        p_offset = struct.unpack_from(ptr, data, off + p_off)[0]
        p_vaddr = struct.unpack_from(ptr, data, off + p_vaddr_off)[0]
        p_align = struct.unpack_from(ptr, data, off + p_align_off)[0]
        if p_align < page or (p_offset - p_vaddr) % page:
            ok = False
    return ok


def align_tree(root):
    """Realign every .so under root (all ABIs). Returns the paths handled."""
    done = []
    for dirpath, _, names in os.walk(root):
        for name in sorted(names):
            if not name.endswith(".so"):
                continue
            path = os.path.join(dirpath, name)
            raw = open(path, "rb").read()
            if raw[:4] != b"\x7fELF":
                continue
            new, moved = realign(raw)
            if not check(new):
                raise SystemExit("%s could not be aligned for 16 KB pages" % path)
            with open(path, "wb") as f:
                f.write(new)
            done.append(path)
    return done


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "--tree":
        for root in args[1:]:
            done = align_tree(root)
            print("native libraries aligned for 16 KB pages: %d" % len(done))
        sys.exit(0)
    for path in args:
        raw = open(path, "rb").read()
        new, moved = realign(raw)
        open(path, "wb").write(new)
        print("%s: %s, %d bytes of padding added" % (path, "16 KB aligned" if check(new) else "NOT aligned", moved))
