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
from parsers import clean_id, load_dbf_data


def _calc_real_img_len(img_buf: bytearray | bytes, off: int) -> int:
    if off < 0 or off + 1039 > len(img_buf):
        return -1
    if bytes(img_buf[off : off + 3]) not in (b"\x00\xff\x00", b"\x00\x80\x00", b"\x00\x2c\x01"):
        return -1
    sc = struct.unpack_from("<I", img_buf, off + 1035)[0]
    if sc == 0 or sc > 2000:
        return -1
    q = off + 1039
    for _ in range(sc):
        ez = img_buf.find(b"\x00", q)
        if ez == -1 or ez + 13 > len(img_buf):
            return -1
        q = ez + 1
        pc = struct.unpack_from("<I", img_buf, q)[0]
        q += 12 + pc * 24
        if q > len(img_buf):
            return -1
    return q - off


def _repair_anim_index_tables(
    idx_data: bytes,
    img_raw: bytes,
    anm_raw: bytes,
    base_map: dict[str, str],
) -> tuple[bytes, bytes, bytes, int, int]:
    """Лечит повреждённые записи -INDEX.OPT / -IMAGES.OPT / -ANIMS.OPT в BatUnits.ff и ISOUnit.ff."""
    img_buf = bytearray(img_raw)
    anm_buf = bytearray(anm_raw)
    cnt = read_u32(idx_data, 0)
    p = 4
    entries = []
    valid_img_by_name: dict[str, tuple[int, int, int]] = {}
    valid_by_fid_sfx: dict[tuple[int, str], tuple[int, int]] = {}
    valid_by_suffix: dict[str, tuple[int, int]] = {}

    for _ in range(cnt):
        fid = read_u32(idx_data, p)
        p += 4
        ez = idx_data.find(b"\x00", p)
        raw_nm = idx_data[p:ez] if ez != -1 else idx_data[p:]
        p = (ez + 1) if ez != -1 else len(idx_data)
        off, sz = struct.unpack_from("<II", idx_data, p)
        p += 8
        up_nm = raw_nm.decode("ascii", errors="ignore").upper()
        entries.append((fid, raw_nm, up_nm, off, sz))
        real_len = _calc_real_img_len(img_buf, off) if fid != 0xFFFFFFFF else -1
        if fid != 0xFFFFFFFF and real_len > 0 and real_len == sz:
            valid_img_by_name[up_nm] = (fid, off, sz)
            if len(up_nm) > 10 and up_nm[:6] in ("G000UU", "G001UU"):
                sfx = up_nm[10:]
                valid_by_fid_sfx[(fid, sfx)] = (off, sz)
                valid_by_suffix.setdefault(sfx, (off, sz))

    in_img_by_name: dict[str, tuple[int, int]] = {}
    scan_p = 0
    while scan_p + 1040 < len(img_buf):
        blk_len = _calc_real_img_len(img_buf, scan_p)
        if blk_len > 0:
            ez = img_buf.find(b"\x00", scan_p + 1039)
            in_nm = img_buf[scan_p + 1039 : ez].decode("ascii", errors="ignore").upper()
            in_img_by_name[in_nm] = (scan_p, blk_len)
            scan_p += blk_len
            continue
        scan_p += 1

    repaired_cnt = 0
    removed_cnt = 0
    img_records = []
    anim_entries = []

    for fid, raw_nm, up_nm, off, sz in entries:
        if fid == 0xFFFFFFFF:
            anim_entries.append((raw_nm, up_nm, off, sz))
            continue

        real_len = _calc_real_img_len(img_buf, off)
        if real_len > 0 and real_len == sz:
            img_records.append((raw_nm, up_nm, struct.pack("<I", fid) + raw_nm + b"\x00" + struct.pack("<II", off, sz)))
            continue

        found_loc = in_img_by_name.get(up_nm)
        if found_loc:
            new_off, new_len = found_loc
            img_records.append((raw_nm, up_nm, struct.pack("<I", fid) + raw_nm + b"\x00" + struct.pack("<II", new_off, new_len)))
            repaired_cnt += 1
            continue

        donor_desc = None
        if len(up_nm) > 10 and up_nm[:6] in ("G000UU", "G001UU"):
            u_pref, sfx = up_nm[:10], up_nm[10:]
            if (fid, sfx) in valid_by_fid_sfx:
                d_off, d_sz = valid_by_fid_sfx[(fid, sfx)]
                donor_desc = bytes(img_buf[d_off : d_off + d_sz])
            if not donor_desc:
                cur_d = base_map.get(u_pref, "")
                seen_d = set()
                while cur_d and cur_d not in seen_d:
                    seen_d.add(cur_d)
                    if (cur_d + sfx) in valid_img_by_name:
                        _, d_off, d_sz = valid_img_by_name[cur_d + sfx]
                        donor_desc = bytes(img_buf[d_off : d_off + d_sz])
                        break
                    cur_d = base_map.get(cur_d, "")
            if not donor_desc and sfx in valid_by_suffix:
                d_off, d_sz = valid_by_suffix[sfx]
                donor_desc = bytes(img_buf[d_off : d_off + d_sz])

        if donor_desc and len(donor_desc) > 1039:
            ez = donor_desc.find(b"\x00", 1039)
            if ez != -1 and ez - 1039 <= 60:
                donor_desc = donor_desc[:1039] + raw_nm + b"\x00" + donor_desc[ez + 1:]
            new_off = len(img_buf)
            img_buf.extend(donor_desc)
            img_records.append((raw_nm, up_nm, struct.pack("<I", fid) + raw_nm + b"\x00" + struct.pack("<II", new_off, len(donor_desc))))
            repaired_cnt += 1
        else:
            removed_cnt += 1

    valid_frame_names = {r[1] for r in img_records}
    final_records = [(r[0], r[2]) for r in img_records]

    for raw_nm, up_nm, off, sz in anim_entries:
        u_pref = up_nm[:10] if len(up_nm) >= 10 and up_nm[:6] in ("G000UU", "G001UU") else ""
        if off + 4 > len(anm_buf):
            removed_cnt += 1
            continue
        fc = read_u32(anm_buf, off)
        ap = off + 4
        frames = []
        changed_anm = False
        broken_ref = False
        for _ in range(fc):
            fn, ap = read_cstring(anm_buf, ap)
            fup = fn.upper()
            if u_pref and len(fup) >= 10 and fup[:6] in ("G000UU", "G001UU") and not fup.startswith(u_pref):
                cand = u_pref + fup[10:]
                if cand in valid_frame_names:
                    fn, fup, changed_anm = cand, cand, True
            if fup not in valid_frame_names:
                broken_ref = True
            frames.append(fn)

        if broken_ref:
            removed_cnt += 1
            continue

        if changed_anm:
            new_off = len(anm_buf)
            anm_buf += struct.pack("<I", len(frames))
            for f in frames:
                anm_buf += f.encode("ascii") + b"\x00"
            off, sz = new_off, len(anm_buf) - new_off
            repaired_cnt += 1

        final_records.append((raw_nm, struct.pack("<I", 0xFFFFFFFF) + raw_nm + b"\x00" + struct.pack("<II", off, sz)))

    final_records.sort(key=itemgetter(0))
    new_idx = bytearray(struct.pack("<I", len(final_records)))
    for _, re_bytes in final_records:
        new_idx += re_bytes

    return bytes(new_idx), bytes(img_buf), bytes(anm_buf), repaired_cnt, removed_cnt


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
            kept = [
                r for r in all_recs
                if r["is_not_deleted"] == 1 and (r["id"] <= 10 or r["id"] in referenced_ids)
            ]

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

            idx_opt_name = next((n for n in files_by_name if n.endswith("INDEX.OPT")), None)
            anims_opt_name = next((n for n in files_by_name if n.endswith("ANIMS.OPT")), None)
            ev_img_name = next((n for n in files_by_name if n.endswith("IMAGES.OPT")), None)

            # 2а. Анимационные архивы BatUnits.ff / ISOUnit.ff — авторемонт и сортировка IndexMap
            if idx_opt_name and anims_opt_name and ev_img_name:
                base_map = {}
                gunits_p = filepath.parent.parent / "Globals" / "Gunits.dbf"
                if gunits_p.exists():
                    for r in load_dbf_data(str(gunits_p)):
                        u = clean_id(r.get("UNIT_ID")).upper()
                        b = clean_id(r.get("BASE_UNIT")).upper()
                        if u and b and b != "G000000000":
                            base_map[u] = b
                raw_idx = _read_rec_bytes(f_in, active_by_id[files_by_name[idx_opt_name]])
                raw_img = _read_rec_bytes(f_in, active_by_id[files_by_name[ev_img_name]])
                raw_anm = _read_rec_bytes(f_in, active_by_id[files_by_name[anims_opt_name]])
                new_idx, new_img, new_anm, rep_c, rem_c = _repair_anim_index_tables(raw_idx, raw_img, raw_anm, base_map)
                overrides[files_by_name[idx_opt_name]] = new_idx
                overrides[files_by_name[ev_img_name]] = new_img
                overrides[files_by_name[anims_opt_name]] = new_anm
                if rep_c or rem_c:
                    print(f"[MQRC Rebuilder] {filepath.name}: IndexMap вылечен (восстановлено={rep_c}, очищено={rem_c})")

            # 2б. Атлас больших портретов Events.ff (-INDEX.OPT + -IMAGES.OPT) — сжимаем дескрипторы без потери кадров
            ev_idx_name = idx_opt_name if (idx_opt_name and not anims_opt_name) else None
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

            live_ids = set(files_by_name.values())
            if idx_opt_name and anims_opt_name and idx_opt_name in files_by_name:
                cur_idx_bytes = overrides.get(files_by_name[idx_opt_name]) or _read_rec_bytes(f_in, active_by_id[files_by_name[idx_opt_name]])
                c_i = read_u32(cur_idx_bytes, 0)
                p_i = 4
                for _ in range(c_i):
                    f_id = read_i32(cur_idx_bytes, p_i)
                    ez_i = cur_idx_bytes.find(b"\x00", p_i + 4)
                    if ez_i == -1:
                        break
                    p_i = ez_i + 9
                    if f_id != -1:
                        live_ids.add(f_id)
            elif ev_idx_name and ev_idx_name in files_by_name:
                cur_ev_bytes = overrides.get(files_by_name[ev_idx_name]) or _read_rec_bytes(f_in, active_by_id[files_by_name[ev_idx_name]])
                if len(cur_ev_bytes) >= 8:
                    r_cnt, f_fid = struct.unpack_from("<II", cur_ev_bytes, 0)
                    live_ids.add(f_fid)
                    p_e = 8
                    for i_e in range(r_cnt):
                        ez_e = cur_ev_bytes.find(b"\x00", p_e)
                        if ez_e == -1:
                            break
                        p_e = ez_e + 1
                        if i_e < r_cnt - 1 and p_e + 12 <= len(cur_ev_bytes):
                            _, _, c_fid = struct.unpack_from("<III", cur_ev_bytes, p_e)
                            live_ids.add(c_fid)
                            p_e += 12
                        else:
                            p_e += 8

            kept = [
                r for r in all_recs
                if r["is_not_deleted"] == 1 and (r["id"] <= 10 or r["id"] in live_ids)
            ]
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

