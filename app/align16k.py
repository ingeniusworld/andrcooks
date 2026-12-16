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


PT_GNU_RELRO = 0x6474E552
PT_NULL = 0
SHF_WRITE = 1
SHF_EXECINSTR = 4


def _layout(data):
    """Program headers and sections, for ELF32 and ELF64 little-endian."""
    if data[4] == 2:
        e_phoff = struct.unpack_from("<Q", data, 0x20)[0]
        e_shoff = struct.unpack_from("<Q", data, 0x28)[0]
        e_phentsize, e_phnum, e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHHHH", data, 0x36)
        ptr, wide = "<Q", True
    else:
        e_phoff = struct.unpack_from("<I", data, 0x1C)[0]
        e_shoff = struct.unpack_from("<I", data, 0x20)[0]
        e_phentsize, e_phnum, e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHHHH", data, 0x2A)
        ptr, wide = "<I", False
    phdrs = []
    for i in range(e_phnum):
        o = e_phoff + i * e_phentsize
        p_type = struct.unpack_from("<I", data, o)[0]
        if wide:
            p_vaddr = struct.unpack_from("<Q", data, o + 16)[0]
            p_memsz = struct.unpack_from("<Q", data, o + 40)[0]
        else:
            p_vaddr = struct.unpack_from("<I", data, o + 8)[0]
            p_memsz = struct.unpack_from("<I", data, o + 20)[0]
        phdrs.append(dict(hdr=o, type=p_type, vaddr=p_vaddr, memsz=p_memsz))
    secs = []
    if e_shnum and e_shstrndx < e_shnum:
        raw = []
        for i in range(e_shnum):
            o = e_shoff + i * e_shentsize
            name = struct.unpack_from("<I", data, o)[0]
            if wide:
                flags, addr = struct.unpack_from("<QQ", data, o + 8)
                size = struct.unpack_from("<Q", data, o + 32)[0]
            else:
                flags, addr = struct.unpack_from("<II", data, o + 8)
                size = struct.unpack_from("<I", data, o + 20)[0]
            raw.append((name, flags, addr, size))
        o = e_shoff + e_shstrndx * e_shentsize
        so = struct.unpack_from(ptr, data, o + (24 if wide else 16))[0]
        for name, flags, addr, size in raw:
            end = data.index(b"\0", so + name)
            secs.append(dict(name=data[so + name:end].decode(), flags=flags, addr=addr, size=size))
    return phdrs, secs


def relro_unsafe_on_16k(data, page=PAGE):
    """On a 16 KB page device the loader makes every page touched by
    PT_GNU_RELRO read-only, rounding the start down and the end up to the page
    size. A library linked for 4 KB pages can then lose write access to .data
    or .bss just after RELRO, or execute access to code just before it.
    Returns a reason string when that can happen, else None."""
    phdrs, secs = _layout(data)
    for r in phdrs:
        if r["type"] != PT_GNU_RELRO:
            continue
        start, end = r["vaddr"], r["vaddr"] + r["memsz"]
        pstart = start & ~(page - 1)
        pend = (end + page - 1) & ~(page - 1)
        for s in secs:
            if not (s["flags"] & SHF_ALLOC) or s["size"] == 0:
                continue
            a, b = s["addr"], s["addr"] + s["size"]
            if (s["flags"] & SHF_WRITE) and a < pend and b > end:
                return "%s just after RELRO would become read-only" % s["name"]
            if (s["flags"] & SHF_EXECINSTR) and a < start and b > pstart:
                return "%s just before RELRO would lose execute access" % s["name"]
    return None


def fix_relro(path, page=PAGE):
    """Drop PT_GNU_RELRO from a library whose RELRO would cover writable data
    or code on 16 KB pages. RELRO is only a hardening feature, so the library
    runs the same without it. Returns the reason, or None if unchanged."""
    data = bytearray(open(path, "rb").read())
    reason = relro_unsafe_on_16k(bytes(data), page)
    if not reason:
        return None
    phdrs, _ = _layout(bytes(data))
    for r in phdrs:
        if r["type"] == PT_GNU_RELRO:
            struct.pack_into("<I", data, r["hdr"], PT_NULL)
    open(path, "wb").write(bytes(data))
    return reason


def fix_relro_tree(root):
    changed = []
    for dirpath, _, names in os.walk(root):
        for name in sorted(names):
            if name.endswith(".so"):
                path = os.path.join(dirpath, name)
                if open(path, "rb").read(4) != b"\x7fELF":
                    continue
                reason = fix_relro(path)
                if reason:
                    changed.append((path, reason))
    return changed


def use_files_dir(path):
    """Backport of xbmc PR 28129 for the native side: CJNIContext::getCacheDir()
    asks Java for Context.getCacheDir(). Renaming that method name string to
    getFilesDir (same length) makes it ask for Context.getFilesDir() instead,
    so extracted assets live in the files folder, which Android never clears."""
    data = bytearray(open(path, "rb").read())
    old, new = b"getCacheDir\0", b"getFilesDir\0"
    n = data.count(old)
    if n != 1 or data.count(b"getFilesDir") != 0:
        raise SystemExit("%s: expected one getCacheDir string, found %d" % (path, n))
    i = data.index(old)
    data[i:i + len(old)] = new
    open(path, "wb").write(bytes(data))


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
