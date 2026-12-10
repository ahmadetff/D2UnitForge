import os
import struct
from operator import itemgetter
from pathlib import Path

from clone_unit_everywhere import (
    REC_INDEX_ID,
    REC_WDB_CAT_ID,
    REC_FF_CAT_ID,
    read_i32,
    read_u32,
    read_cstring,
    read_fixed_string,
    pack_fixed_string,
)


def _scan_mqdb_records(filepath: Path):
    """Читает только заголовки MQRC-записей (без загрузки тел блоков в RAM)."""
    file_size = filepath.stat().st_size
    records = []
    with open(filepath, "rb") as f:
        header = bytearray(f.read(28))
        if header[:4] != b"MQDB":
            raise ValueError(f"{filepath.name}: не является валидным контейнером MQDB")
        pos = 28
        while pos <= file_size - 28:
            f.seek(pos)
            rec_hdr = f.read(28)
            if len(rec_hdr) < 28 or rec_hdr[:4] != b"MQRC":
                break
            unk1, rec_id, size, real_size, is_not_deleted, magic = struct.unpack_from("<iiiiii", rec_hdr, 4)
            data_pos = pos + 28
            if real_size < 0 or data_pos + real_size > file_size:
                break
            records.append({
                "unk1": unk1,
                "id": rec_id,
                "size": size,
                "real_size": real_size,
                "is_not_deleted": is_not_deleted,
                "magic": magic,
                "data_pos": data_pos,
            })
            pos = data_pos + real_size
    return header, records


def _read_rec_bytes(f, rec: dict) -> bytes:
    f.seek(rec["data_pos"])
    return f.read(rec["size"])


def _write_streaming_mqdb(src_path: Path, out_path: Path, header: bytearray, kept_records: list[dict], overrides: dict[int, bytes]):
    """Потоково записывает чистый дефрагментированный MQDB-файл без загрузки всех блоков в RAM."""
    act_cnt = sum(1 for r in kept_records if r["id"] != REC_INDEX_ID)
    needed_size = 20 + act_cnt * 16 + 4
    table_cap = max(1024, ((needed_size + 1023) // 1024) * 1024)

    # Пересчитываем итоговые размеры и смещения всех блоков
    pos = 28
    rec0_offset = 0
    active_entries = []
    final_layout = []

    for rec in kept_records:
        rid = rec["id"]
        if rid == REC_INDEX_ID:
            rec0_offset = pos
            r_size = table_cap
            r_real = table_cap
        elif rid in overrides:
            r_size = len(overrides[rid])
            r_real = r_size
        else:
            r_size = rec["size"]
            r_real = rec["size"]

        if rid != REC_INDEX_ID:
            active_entries.append((rid, r_size, r_real, pos))

        final_layout.append((rec, r_size, r_real, pos))
        pos += 28 + r_real

    if rec0_offset > 0:
        struct.pack_into("<i", header, 24, rec0_offset + 28)

    active_entries.sort(key=itemgetter(3))
    idx_buf = bytearray(b"\xcd" * table_cap)
    struct.pack_into("<iiiii", idx_buf, 0, len(active_entries) + 1, 0, table_cap, table_cap, rec0_offset)
    off = 20
    for r_id, r_size, r_real, r_pos in active_entries:
        struct.pack_into("<iiii", idx_buf, off, r_id, r_size, r_real, r_pos)
        off += 16
    struct.pack_into("<i", idx_buf, off, 0)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(src_path, "rb") as f_in, open(out_path, "wb") as f_out:
        f_out.write(header)
        for rec, r_size, r_real, _ in final_layout:
            rid = rec["id"]
            f_out.write(b"MQRC")
            f_out.write(struct.pack("<iiiiii", rec["unk1"], rid, r_size, r_real, 1, rec["magic"]))
            if rid == REC_INDEX_ID:
                f_out.write(idx_buf)
            elif rid in overrides:
                f_out.write(overrides[rid])
            else:
                f_in.seek(rec["data_pos"])
                remaining = r_size
                while remaining > 0:
                    chunk = f_in.read(min(1024 * 1024, remaining))
                    if not chunk:
                        break
                    f_out.write(chunk)
                    remaining -= len(chunk)


def rebuild_archive_clean(filepath: Path) -> dict:
    """Быстрая потоковая пересборка и дефрагментация .ff, .wdt или .wdb (< 50 МБ RAM)."""
    if not filepath.exists():
        return {"ok": False, "file": filepath.name, "message": "Файл не найден"}

    before_bytes = filepath.stat().st_size
    header, all_recs = _scan_mqdb_records(filepath)
    active_by_id = {r["id"]: r for r in all_recs if r["is_not_deleted"] == 1}
    overrides: dict[int, bytes] = {}
    referenced_ids: set[int] = set()

    with open(filepath, "rb") as f_in:
        # 1. Звуковой архив Midgard.wdb
        if filepath.suffix.lower() == ".wdb" and REC_WDB_CAT_ID in active_by_id:
            cat_data = _read_rec_bytes(f_in, active_by_id[REC_WDB_CAT_ID])
            cat_hdr = cat_data[:8] if len(cat_data) >= 8 else b"WDB\x00\x02\x00\x00\x00"
            new_cat = bytearray(cat_hdr)
            off = 8
            while off + 24 <= len(cat_data):
                rid = read_i32(cat_data, off)
                raw_name = cat_data[off + 4:off + 24]
                if rid in active_by_id:
                    referenced_ids.add(rid)
                    new_cat += struct.pack("<i", rid) + raw_name
                off += 24
            overrides[REC_WDB_CAT_ID] = bytes(new_cat)
            kept = [r for r in all_recs if r["is_not_deleted"] == 1]

        # 2. Графические и боевые архивы (.ff / .wdt) с каталогом ID = 2
        elif REC_FF_CAT_ID in active_by_id:
            fl_data = _read_rec_bytes(f_in, active_by_id[REC_FF_CAT_ID])
            count = read_i32(fl_data, 0) if len(fl_data) >= 4 else 0
            files_by_name: dict[str, int] = {}
            off = 4
            for _ in range(count):
                if off + 260 > len(fl_data):
                    break
                fname = read_fixed_string(fl_data, off, 256).upper()
                fid = read_i32(fl_data, off + 256)
                if fname and fid in active_by_id:
                    files_by_name[fname] = fid
                off += 260

            # Атлас больших портретов Events.ff (-INDEX.OPT + -IMAGES.OPT) — сжимаем дескрипторы без потери кадров
            idx_opt_name = next((n for n in files_by_name if n.endswith("INDEX.OPT")), None)
            anims_opt_name = next((n for n in files_by_name if n.endswith("ANIMS.OPT")), None)
            ev_idx_name = idx_opt_name if (idx_opt_name and not anims_opt_name) else None
            ev_img_name = next((n for n in files_by_name if n.endswith("IMAGES.OPT")), None)
            if ev_idx_name and ev_img_name:
                idx_data = _read_rec_bytes(f_in, active_by_id[files_by_name[ev_idx_name]])
                img_data = _read_rec_bytes(f_in, active_by_id[files_by_name[ev_img_name]])
                rec_cnt, first_fid = struct.unpack_from("<II", idx_data, 0)
                records = []
                p = 8
                for _ in range(rec_cnt):
                    if p >= len(idx_data):
                        break
                    name_end = idx_data.find(b"\x00", p)
                    if name_end == -1:
                        break
                    raw_name = idx_data[p:name_end]
                    p = name_end + 1
                    if p + 12 <= len(idx_data):
                        a, b, c = struct.unpack_from("<III", idx_data, p)
                        p += 12
                    else:
                        a, b = struct.unpack_from("<II", idx_data, p)
                        c = None
                        p += 8
                    records.append({"raw_name": raw_name, "a": a, "b": b, "c": c})

                for i, r in enumerate(records):
                    r["own_fid"] = first_fid if i == 0 else records[i - 1]["c"]

                compact_img = bytearray()
                for r in records:
                    chunk = img_data[r["a"]:r["a"] + r["b"]]
                    r["a"] = len(compact_img)
                    r["b"] = len(chunk)
                    compact_img.extend(chunk)

                if records:
                    new_idx = bytearray(struct.pack("<II", len(records), records[0]["own_fid"]))
                    for i, r in enumerate(records):
                        new_idx += r["raw_name"] + b"\x00"
                        if i < len(records) - 1:
                            new_idx += struct.pack("<III", r["a"], r["b"], records[i + 1]["own_fid"])
                        else:
                            new_idx += struct.pack("<II", r["a"], r["b"])
                    overrides[files_by_name[ev_idx_name]] = bytes(new_idx)
                    overrides[files_by_name[ev_img_name]] = bytes(compact_img)

            fl_buf = bytearray(struct.pack("<I", len(files_by_name)))
            for fname, fid in sorted(files_by_name.items(), key=itemgetter(0)):
                fl_buf += pack_fixed_string(fname, 256) + struct.pack("<i", fid)
            overrides[REC_FF_CAT_ID] = bytes(fl_buf)
            kept = [r for r in all_recs if r["is_not_deleted"] == 1]
        else:
            return {"ok": False, "file": filepath.name, "message": "Неизвестный формат каталога MQDB"}

    tmp_out = filepath.with_suffix(filepath.suffix + ".tmp_rebuild")
    _write_streaming_mqdb(filepath, tmp_out, header, kept, overrides)
    os.replace(tmp_out, filepath)

    after_bytes = filepath.stat().st_size
    return {
        "ok": True,
        "file": filepath.name,
        "before_mb": round(before_bytes / (1024 * 1024), 2),
        "after_mb": round(after_bytes / (1024 * 1024), 2),
        "saved_mb": round((before_bytes - after_bytes) / (1024 * 1024), 2),
    }


def rebuild_all_game_archives(game_dir: str) -> list[dict]:
    """Пересобирает начисто все основные .ff, .wdt и .wdb архивы в папке игры."""
    root = Path(game_dir)
    targets = [
        root / "Imgs" / "Events.ff",
        root / "Imgs" / "Faces.ff",
        root / "Imgs" / "BatUnits.ff",
        root / "Imgs" / "ISOUnit.ff",
        root / "Sounds" / "Battle.wdt",
        root / "Sounds" / "Midgard.wdb",
    ]
    results = []
    for p in targets:
        if p.exists():
            print(f"[MQRC Rebuilder] Пересборка и дефрагментация {p.name}...")
            results.append(rebuild_archive_clean(p))
    return results

