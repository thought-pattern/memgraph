#!/usr/bin/env python3
"""Extract the hexadecimal GNU build-id from an ELF file's PT_NOTE / SHT_NOTE sections."""

from pathlib import Path
from struct import unpack_from
from sys import argv, exit as sys_exit


def scan_note_region(data: bytes, endian: str, offset: int, size: int) -> str:
    """Scan an ELF note region (PT_NOTE or SHT_NOTE) for a GNU build-id."""
    if offset < 0 or size <= 0 or offset >= len(data):
        return ""
    pos = offset
    end = min(len(data), offset + size)
    while pos + 12 <= end:
        namesz, descsz, note_type = unpack_from(endian + "III", data, pos)
        pos += 12
        if pos + namesz > end:
            break
        name_bytes = data[pos : pos + namesz]
        pos += (namesz + 3) & ~3
        if pos + descsz > end:
            break
        desc_bytes = data[pos : pos + descsz]
        pos += (descsz + 3) & ~3
        if note_type == 3 and name_bytes.rstrip(b"\x00") == b"GNU" and desc_bytes:
            return desc_bytes.hex().lower()
    return ""


def read_elf_gnu_build_id(elf_path: Path) -> str:
    """Return lowercase hex GNU build-id from elf_path, or empty string if absent."""
    data = elf_path.read_bytes()
    if len(data) < 52 or data[:4] != b"\x7fELF":
        return ""
    if data[4] not in (1, 2) or data[5] not in (1, 2):
        return ""
    is_64 = data[4] == 2
    endian = "<" if data[5] == 1 else ">"
    if is_64:
        if len(data) < 64:
            return ""
        e_phoff = unpack_from(endian + "Q", data, 32)[0]
        e_shoff = unpack_from(endian + "Q", data, 40)[0]
        e_phentsize = unpack_from(endian + "H", data, 54)[0]
        e_phnum = unpack_from(endian + "H", data, 56)[0]
        e_shentsize = unpack_from(endian + "H", data, 58)[0]
        e_shnum = unpack_from(endian + "H", data, 60)[0]
        min_phdr = 40
        min_shdr = 40
    else:
        e_phoff = unpack_from(endian + "I", data, 28)[0]
        e_shoff = unpack_from(endian + "I", data, 32)[0]
        e_phentsize = unpack_from(endian + "H", data, 42)[0]
        e_phnum = unpack_from(endian + "H", data, 44)[0]
        e_shentsize = unpack_from(endian + "H", data, 46)[0]
        e_shnum = unpack_from(endian + "H", data, 48)[0]
        min_phdr = 20
        min_shdr = 24

    if e_phoff > 0 and e_phentsize >= min_phdr:
        for idx in range(e_phnum):
            base = e_phoff + idx * e_phentsize
            if base + e_phentsize > len(data):
                break
            p_type = unpack_from(endian + "I", data, base)[0]
            if p_type != 4:
                continue
            if is_64:
                p_offset = unpack_from(endian + "Q", data, base + 8)[0]
                p_filesz = unpack_from(endian + "Q", data, base + 32)[0]
            else:
                p_offset = unpack_from(endian + "I", data, base + 4)[0]
                p_filesz = unpack_from(endian + "I", data, base + 16)[0]
            found_hex = scan_note_region(data, endian, p_offset, p_filesz)
            if found_hex:
                return found_hex

    if e_shoff > 0 and e_shentsize >= min_shdr:
        for idx in range(e_shnum):
            base = e_shoff + idx * e_shentsize
            if base + e_shentsize > len(data):
                break
            sh_type = unpack_from(endian + "I", data, base + 4)[0]
            if sh_type != 7:
                continue
            if is_64:
                sh_offset = unpack_from(endian + "Q", data, base + 24)[0]
                sh_size = unpack_from(endian + "Q", data, base + 32)[0]
            else:
                sh_offset = unpack_from(endian + "I", data, base + 16)[0]
                sh_size = unpack_from(endian + "I", data, base + 20)[0]
            found_hex = scan_note_region(data, endian, sh_offset, sh_size)
            if found_hex:
                return found_hex
    return ""


def main() -> int:
    """CLI entrypoint printing the ELF GNU build-id to stdout."""
    if len(argv) < 2:
        return 1
    target = Path(argv[1])
    if not target.is_file():
        return 1
    bid = read_elf_gnu_build_id(target)
    if not bid:
        return 1
    print(bid)
    return 0


if __name__ == "__main__":
    sys_exit(main())
