import struct
import shutil
from operator import itemgetter
from pathlib import Path

REC_INDEX_ID = 0
REC_WDB_CAT_ID = 1
REC_FF_CAT_ID = 2
IDX_POS = 3


def read_i32(buf: bytes, off: int) -> int:
    return int.from_bytes(buf[off:off + 4], 'little', signed=True)


def read_u32(buf: bytes, off: int) -> int:
    return int.from_bytes(buf[off:off + 4], 'little', signed=False)


def read_cstring(data: bytes, offset: int = 0) -> tuple[str, int]:
    end = data.find(b'\x00', offset)
    if end == -1:
        return data[offset:].decode('ascii', errors='ignore'), len(data)
    return data[offset:end].decode('ascii', errors='ignore'), end + 1


def read_fixed_string(data: bytes, offset: int, length: int) -> str:
    chunk = data[offset:offset + length]
    end = chunk.find(b'\x00')
    if end != -1:
        chunk = chunk[:end]
    return chunk.decode('ascii', errors='ignore')


def pack_fixed_string(text: str, length: int) -> bytes:
    encoded = text.encode('ascii')[:length - 1]
    return encoded.ljust(length, b'\x00')


class MqdbBase:
    """Базовый движок работы с MQDB-контейнерами (.wdt, .wdb, .ff) и их таблицей памяти ID=0."""

    def __init__(self, filepath: Path):
        self.filepath = filepath
        self.header = bytearray()
        self.record_list: list[dict] = []
        self.active_records: dict[int, dict] = {}
        self.all_records: dict[int, dict] = {}

    def load_mqdb(self):
        raw = self.filepath.read_bytes()
        if raw[:4] != b'MQDB':
            raise ValueError(f"{self.filepath.name}: не является валидным контейнером MQDB")

        self.header = bytearray(raw[:28])
        pos = 28
        while pos <= len(raw) - 28:
            if raw[pos:pos + 4] != b'MQRC':
                break
            unk1, rec_id, size, real_size, is_not_deleted, magic = struct.unpack_from('<iiiiii', raw, pos + 4)
            data_start = pos + 28
            raw_block = bytearray(raw[data_start:data_start + real_size])
            rec_obj = {
                'unk1': unk1, 'id': rec_id, 'size': size, 'real_size': real_size,
                'is_not_deleted': is_not_deleted, 'magic': magic,
                'raw_block': raw_block
            }
            self.record_list.append(rec_obj)
            self.all_records[rec_id] = rec_obj
            if is_not_deleted == 1:
                self.active_records[rec_id] = rec_obj
            pos = data_start + real_size

    def rebuild_index_and_header(self):
        pos = 28
        rec0_offset = 0
        active_entries = []
        deleted_entries = []

        for rec in self.record_list:
            if rec['is_not_deleted'] == 1:
                if rec['id'] == REC_INDEX_ID:
                    rec0_offset = pos
                else:
                    active_entries.append((rec['id'], rec['size'], rec['real_size'], pos))
            else:
                deleted_entries.append((rec['id'], rec['size'], rec['real_size'], pos))
            pos += 28 + rec['real_size']

        if rec0_offset > 0:
            struct.pack_into('<i', self.header, 24, rec0_offset + 28)

        if REC_INDEX_ID not in self.active_records:
            return

        active_entries.sort(key=itemgetter(IDX_POS))
        deleted_entries.sort(key=itemgetter(IDX_POS))

        rec0 = self.active_records[REC_INDEX_ID]
        table_cap = rec0['size']
        needed_size = 20 + len(active_entries) * 16 + 4 + len(deleted_entries) * 16
        if needed_size > table_cap:
            table_cap = ((needed_size + 4095) // 4096) * 4096
            rec0['raw_block'] = bytearray(table_cap)
            rec0['real_size'] = table_cap
            rec0['size'] = table_cap

        buf = bytearray(b'\xcd' * table_cap)
        struct.pack_into('<iiiii', buf, 0, len(active_entries) + 1, 0, table_cap, table_cap, rec0_offset)

        off = 20
        for r_id, r_size, r_real, r_pos in active_entries:
            struct.pack_into('<iiii', buf, off, r_id, r_size, r_real, r_pos)
            off += 16

        struct.pack_into('<i', buf, off, len(deleted_entries))
        off += 4
        for r_id, r_size, r_real, r_pos in deleted_entries:
            struct.pack_into('<iiii', buf, off, r_id, r_size, r_real, r_pos)
            off += 16

        rec0['raw_block'][:table_cap] = buf

    def write_mqdb(self, out_path: Path):
        self.rebuild_index_and_header()
        out_buf = bytearray(self.header)
        for rec in self.record_list:
            out_buf += b'MQRC' + struct.pack(
                '<iiiiii', rec['unk1'], rec['id'], rec['size'],
                rec['real_size'], rec['is_not_deleted'], rec['magic']
            ) + rec['raw_block']
        out_path.write_bytes(out_buf)
class BattleWdtHandler(MqdbBase):
    """Обработчик Battle.wdt (боевые звуки и звук передвижения по карте)."""

    def __init__(self, filepath: Path):
        super().__init__(filepath)
        self.files: dict[str, int] = {}
        self.units: dict[str, dict] = {}
        self.unit_prefix_mask = 0x00060000
        self.load_mqdb()
        self._parse_dir()
        self._parse_sndinfo()

    def _parse_dir(self):
        dir_rec = self.active_records[REC_FF_CAT_ID]
        dir_data = bytes(dir_rec['raw_block'][:dir_rec['size']])
        count = read_i32(dir_data, 0)
        off = 4
        for _ in range(count):
            fname = read_fixed_string(dir_data, off, 256)
            rec_id = read_i32(dir_data, off + 256)
            self.files[fname.upper()] = rec_id
            off += 260

    def _parse_sndinfo(self):
        rec = self.active_records[self.files["SNDINFO.DAT"]]
        data = bytes(rec['raw_block'][:rec['size']])
        count = read_i32(data, 0)
        off = 4
        for _ in range(count):
            raw_uid = read_i32(data, off)
            self.unit_prefix_mask = raw_uid & 0xFFFF0000
            uid_str = f"G000UU{raw_uid & 0xFFFF:04X}"
            b_atk, e_atk = struct.unpack_from('<ii', data, off + 40)
            b_hit, e_hit = struct.unpack_from('<ii', data, off + 84)
            self.units[uid_str] = {
                'raw_id': raw_uid,
                'attack_list': read_fixed_string(data, off + 4, 33).upper(),
                'begin_atk': b_atk, 'end_atk': e_atk,
                'hit1_list': read_fixed_string(data, off + 48, 33).upper(),
                'begin_hit': b_hit, 'end_hit': e_hit,
                'hit2_list': read_fixed_string(data, off + 92, 33).upper(),
                'damaged_list': read_fixed_string(data, off + 125, 33).upper(),
                'walk_list': read_fixed_string(data, off + 158, 33).upper()
            }
            off += 192

    def clone_unit(self, donor_id: str, target_id: str, fallback_donors: list[str] | None = None) -> bool:
        d_uid = donor_id.upper()
        t_uid = target_id.upper()
        chain = []
        for cand in ([d_uid] + [str(x).upper() for x in (fallback_donors or [])]):
            if cand and cand != "G000000000" and cand in self.units and cand not in chain:
                chain.append(cand)
        if not chain:
            return False

        merged = {
            'attack_list': '', 'begin_atk': 0, 'end_atk': 0,
            'hit1_list': '', 'begin_hit': 0, 'end_hit': 0,
            'hit2_list': '', 'damaged_list': '', 'walk_list': ''
        }
        for cid in chain:
            src = self.units[cid]
            if not merged['attack_list'] and src['attack_list']:
                merged['attack_list'] = src['attack_list']
                merged['begin_atk'] = src['begin_atk']
                merged['end_atk'] = src['end_atk']
            if not merged['hit1_list'] and src['hit1_list']:
                merged['hit1_list'] = src['hit1_list']
                merged['begin_hit'] = src['begin_hit']
                merged['end_hit'] = src['end_hit']
            if not merged['hit2_list'] and src['hit2_list']:
                merged['hit2_list'] = src['hit2_list']
            if not merged['damaged_list'] and src['damaged_list']:
                merged['damaged_list'] = src['damaged_list']
            if not merged['walk_list'] and src['walk_list']:
                merged['walk_list'] = src['walk_list']

            if all(merged[k] for k in ('attack_list', 'hit1_list', 'hit2_list', 'damaged_list', 'walk_list')):
                break

        hex_tail = t_uid[6:] if len(t_uid) > 6 else t_uid[-4:]
        hex_part = int(hex_tail, 16) if all(c in "0123456789ABCDEF" for c in hex_tail) else 0
        raw_id = self.units[t_uid]['raw_id'] if t_uid in self.units else (self.unit_prefix_mask | (hex_part & 0xFFFF))
        self.units[t_uid] = {'raw_id': raw_id, **merged}
        return True

    def _relocate_file(self, filename: str, new_data: bytes):
        uname = filename.upper()
        rec_id = self.files[uname]
        rec = self.active_records[rec_id]
        rec['raw_block'] = bytearray(new_data)
        rec['size'] = len(new_data)
        rec['real_size'] = len(new_data)

    def save(self, out_path: Path):
        sorted_units = sorted(self.units.values(), key=itemgetter('raw_id'))
        snd_buf = bytearray(struct.pack('<i', len(sorted_units)))
        ids_buf = bytearray(struct.pack('<i', len(sorted_units)))

        for u in sorted_units:
            ids_buf += struct.pack('<i', u['raw_id'])
            rec = bytearray(192)
            struct.pack_into('<i', rec, 0, u['raw_id'])
            rec[4:37] = pack_fixed_string(u['attack_list'], 33)
            struct.pack_into('<ii', rec, 40, u['begin_atk'], u['end_atk'])
            rec[48:81] = pack_fixed_string(u['hit1_list'], 33)
            struct.pack_into('<ii', rec, 84, u['begin_hit'], u['end_hit'])
            rec[92:125] = pack_fixed_string(u['hit2_list'], 33)
            rec[125:158] = pack_fixed_string(u['damaged_list'], 33)
            rec[158:191] = pack_fixed_string(u['walk_list'], 33)
            snd_buf += rec

        self._relocate_file("SNDINFO.DAT", bytes(snd_buf))
        if "LSTIDS.DAT" in self.files:
            self._relocate_file("LSTIDS.DAT", bytes(ids_buf))

        dir_buf = bytearray(struct.pack('<i', len(self.files)))
        for fname, rec_id in self.files.items():
            dir_buf += pack_fixed_string(fname, 256) + struct.pack('<i', rec_id)

        dir_rec = self.active_records[REC_FF_CAT_ID]
        dir_rec['raw_block'] = dir_buf
        dir_rec['size'] = len(dir_buf)
        dir_rec['real_size'] = len(dir_buf)

        self.write_mqdb(out_path)


class MidgardWdbHandler(MqdbBase):
    """Обработчик Midgard.wdb (голосовые реплики лидеров на глобальной карте)."""

    def __init__(self, filepath: Path):
        super().__init__(filepath)
        self.cat_header = b'WDB\x00\x02\x00\x00\x00'
        self.entries: list[dict] = []
        self.load_mqdb()
        self._parse_catalog()

    def _parse_catalog(self):
        cat_rec = self.active_records[REC_WDB_CAT_ID]
        cat_data = bytes(cat_rec['raw_block'][:cat_rec['size']])
        self.cat_header = cat_data[:8]
        off = 8
        while off + 24 <= len(cat_data):
            rec_id = read_i32(cat_data, off)
            raw_name = cat_data[off + 4:off + 24]
            null_idx = raw_name.find(b'\x00')
            clean_name = (raw_name[:null_idx] if null_idx != -1 else raw_name).decode('ascii', errors='ignore')
            self.entries.append({'rec_id': rec_id, 'name': clean_name, 'raw_name': raw_name})
            off += 24

    def clone_unit(self, donor_id: str, target_id: str) -> int:
        d_pref = donor_id.upper()
        t_pref = target_id.upper()
        if d_pref == t_pref:
            return sum(1 for e in self.entries if e['name'].upper().startswith(t_pref))

        existing = {e['name'].upper() for e in self.entries if e['name'].upper().startswith(t_pref)}
        if existing:
            for e in self.entries:
                if e['name'].upper() in existing and e['rec_id'] in self.active_records:
                    old_rec = self.active_records.pop(e['rec_id'])
                    self.record_list.remove(old_rec)
            self.entries = [e for e in self.entries if e['name'].upper() not in existing]

        donor_items = [e for e in self.entries if e['name'].upper().startswith(d_pref)]
        if not donor_items:
            return 0

        max_id = max(self.all_records.keys())
        count = 0
        for item in donor_items:
            src_rec = self.all_records.get(item['rec_id'])
            if not src_rec:
                continue
            max_id += 1
            new_name = t_pref + item['name'][len(d_pref):]
            raw_audio = bytes(src_rec['raw_block'][:src_rec['size']])

            new_rec = {
                'unk1': 0, 'id': max_id, 'size': len(raw_audio), 'real_size': len(raw_audio),
                'is_not_deleted': 1, 'magic': 0, 'raw_block': bytearray(raw_audio)
            }
            self.record_list.append(new_rec)
            self.active_records[max_id] = new_rec
            self.all_records[max_id] = new_rec
            padded_name = new_name.encode('ascii')[:19].ljust(20, b'\x00')
            self.entries.append({'rec_id': max_id, 'name': new_name, 'raw_name': padded_name})
            count += 1
        return count

    def save(self, out_path: Path):
        cat_buf = bytearray(self.cat_header)
        for entry in self.entries:
            cat_buf += struct.pack('<i', entry['rec_id']) + entry['raw_name']

        cat_rec = self.active_records[REC_WDB_CAT_ID]
        cat_rec['raw_block'] = cat_buf
        cat_rec['size'] = len(cat_buf)
        cat_rec['real_size'] = len(cat_buf)
        self.write_mqdb(out_path)
class GraphicsFfHandler(MqdbBase):
    """Универсальный обработчик графических .ff архивов (ISOUnit, BatUnits, Faces, Events)."""

    def __init__(self, filepath: Path):
        super().__init__(filepath)
        self.files: dict[str, int] = {}
        self.load_mqdb()
        self._parse_filelist()

    def _parse_filelist(self):
        fl_rec = self.active_records[REC_FF_CAT_ID]
        fl_data = bytes(fl_rec['raw_block'][:fl_rec['size']])
        count = read_i32(fl_data, 0)
        off = 4
        for _ in range(count):
            name = read_fixed_string(fl_data, off, 256)
            fid = read_i32(fl_data, off + 256)
            self.files[name.upper()] = fid
            off += 260

    def _find_system_file(self, suffix: str) -> int | None:
        for fname, fid in self.files.items():
            if fname.endswith(suffix.upper()):
                return fid
        return None

    def _resolve_donor_prefix(self, d_pref: str) -> str:
        cands = [d_pref]
        if d_pref[:4] in ("G000", "G001", "G002", "G003"):
            for gp in ("G000", "G001", "G002", "G003"):
                cp = gp + d_pref[4:]
                if cp not in cands:
                    cands.append(cp)
        for cp in cands:
            if any(name.startswith(cp) for name in self.files):
                return cp
        return d_pref

    def _duplicate_file_records(self, d_pref: str, t_pref: str) -> dict[str, int]:
        """Физически копирует MQRC-блоки файлов донора в новые блоки с уникальными FID."""
        real_d_pref = self._resolve_donor_prefix(d_pref)
        donor_fl = [(name, fid) for name, fid in self.files.items() if name.startswith(real_d_pref)]
        if not donor_fl:
            return {}

        max_id = max(self.all_records.keys())
        cloned_map = {}

        for name, old_fid in donor_fl:
            new_name = t_pref + name[len(real_d_pref):]
            src_rec = self.all_records.get(old_fid)
            if not src_rec:
                continue

            # Если целевая запись уже была — обновляем её блок, иначе создаем новый FID
            if new_name in self.files and self.files[new_name] != old_fid:
                target_fid = self.files[new_name]
            else:
                max_id += 1
                target_fid = max_id

            raw_img = bytes(src_rec['raw_block'][:src_rec['size']])
            new_rec = {
                'unk1': 0, 'id': target_fid, 'size': len(raw_img), 'real_size': len(raw_img),
                'is_not_deleted': 1, 'magic': 0, 'raw_block': bytearray(raw_img)
            }
            if target_fid in self.active_records:
                self.record_list.remove(self.active_records[target_fid])

            self.record_list.append(new_rec)
            self.active_records[target_fid] = new_rec
            self.all_records[target_fid] = new_rec
            self.files[new_name] = target_fid
            cloned_map[new_name] = target_fid

        return cloned_map

    def clone_unit(self, donor_id: str, target_id: str) -> int:
        d_pref = donor_id.upper()
        t_pref = target_id.upper()

        # 1. Анимационные архивы (ISOUnit.ff, BatUnits.ff)
        idx_id = self._find_system_file("INDEX.OPT")
        anims_id = self._find_system_file("ANIMS.OPT")
        if idx_id and anims_id:
            pref_pairs = [(d_pref, t_pref)]
            if d_pref[:4] in ("G000", "G001", "G002", "G003") and t_pref[:4] in ("G000", "G001", "G002", "G003"):
                for gp in ("G000", "G001", "G002", "G003"):
                    pair = (gp + d_pref[4:], gp + t_pref[4:])
                    if pair not in pref_pairs:
                        pref_pairs.append(pair)
            for dp, tp in pref_pairs:
                donor_fl = [(name, fid) for name, fid in self.files.items() if name.startswith(dp)]
                for name, fid in donor_fl:
                    self.files[tp + name[len(dp):]] = fid
            return self._clone_anim_ff(d_pref, t_pref, idx_id, anims_id)

        # 2. Атлас больших портретов (Events.ff: -INDEX.OPT + -IMAGES.OPT)
        ev_idx_id = self._find_system_file("INDEX.OPT")
        ev_img_id = self._find_system_file("IMAGES.OPT")
        if ev_idx_id and ev_img_id:
            real_d_pref = self._resolve_donor_prefix(d_pref)
            cloned_map = self._duplicate_file_records(real_d_pref, t_pref)
            new_png_fid = next((fid for fname, fid in cloned_map.items() if fname.endswith(".PNG")), None)
            if new_png_fid is None:
                return 0
            return self._clone_events_ff(real_d_pref, t_pref, ev_idx_id, ev_img_id, new_png_fid)

        # 3. Обычные портреты (Faces.ff) — тоже создаем физические копии блоков
        cloned_map = self._duplicate_file_records(d_pref, t_pref)
        return len(cloned_map)

    def _clone_anim_ff(self, d_pref: str, t_pref: str, idx_id: int, anims_id: int) -> int:
        idx_rec = self.active_records[idx_id]
        anims_rec = self.active_records[anims_id]
        idx_data = bytes(idx_rec['raw_block'][:idx_rec['size']])
        anims_buf = bytearray(anims_rec['raw_block'][:anims_rec['size']])

        pref_pairs = [(d_pref, t_pref)]
        if d_pref[:4] in ("G000", "G001", "G002", "G003") and t_pref[:4] in ("G000", "G001", "G002", "G003"):
            for gp in ("G000", "G001", "G002", "G003"):
                pair = (gp + d_pref[4:], gp + t_pref[4:])
                if pair not in pref_pairs:
                    pref_pairs.append(pair)

        def _map_pref(s_up: str) -> str | None:
            for dp, tp in pref_pairs:
                if s_up.startswith(dp):
                    return tp + s_up[len(dp):]
            return None

        count = read_u32(idx_data, 0)
        records = []
        donor_items = []
        p = 4
        for _ in range(count):
            start = p
            fid = read_u32(idx_data, p)
            p += 4
            name, p = read_cstring(idx_data, p)
            anim_off, seq = struct.unpack_from('<II', idx_data, p)
            p += 8
            up_n = name.upper()
            if not any(up_n.startswith(tp) for _, tp in pref_pairs):
                records.append((up_n, bytes(idx_data[start:p])))
            mapped_n = _map_pref(up_n)
            if mapped_n:
                donor_items.append((mapped_n, fid, anim_off, seq))

        for new_name, fid, anim_off, seq in donor_items:
            g_ptr = anim_off
            g_count = read_u32(anims_buf, g_ptr)
            g_ptr += 4
            frames = []
            for _ in range(g_count):
                f_name, g_ptr = read_cstring(anims_buf, g_ptr)
                frames.append(f_name)

            new_anim_off = len(anims_buf)
            anims_buf += struct.pack('<I', len(frames))
            for f in frames:
                anims_buf += f.encode('ascii') + b'\x00'

            raw_entry = struct.pack('<I', fid) + new_name.encode('ascii') + b'\x00' + struct.pack('<II', new_anim_off, seq)
            records.append((new_name, raw_entry))

        records.sort(key=itemgetter(0))
        new_idx = bytearray(struct.pack('<I', len(records)))
        for _, raw_entry in records:
            new_idx += raw_entry

        idx_rec['raw_block'] = new_idx
        idx_rec['size'] = len(new_idx)
        idx_rec['real_size'] = len(new_idx)

        anims_rec['raw_block'] = anims_buf
        anims_rec['size'] = len(anims_buf)
        anims_rec['real_size'] = len(anims_buf)
        return len(donor_items)

    def _clone_events_ff(self, d_pref: str, t_pref: str, idx_id: int, img_id: int, new_png_fid: int) -> int:
        """Вставляет портрет нового юнита с его собственным уникальным FID без сдвига старых записей."""
        idx_rec = self.active_records[idx_id]
        img_rec = self.active_records[img_id]
        idx_data = bytes(idx_rec['raw_block'][:idx_rec['size']])
        img_buf = bytearray(img_rec['raw_block'][:img_rec['size']])

        count, first_fid = struct.unpack_from('<II', idx_data, 0)
        records = []
        p = 8
        for _ in range(count):
            if p >= len(idx_data):
                break
            name_end = idx_data.find(b'\x00', p)
            if name_end == -1:
                break
            raw_name = idx_data[p:name_end]
            p = name_end + 1
            if p + 12 <= len(idx_data):
                a, b, c = struct.unpack_from('<III', idx_data, p)
                p += 12
            else:
                a, b = struct.unpack_from('<II', idx_data, p)
                c = None
                p += 8
            records.append({
                'name': raw_name.decode('ascii', errors='ignore').upper(),
                'raw_name': raw_name,
                'a': a, 'b': b, 'c': c
            })

        donor_bytes_up = d_pref.upper().encode('ascii') + b'\x00'
        donor_bytes_low = d_pref.lower().encode('ascii') + b'\x00'
        pos_in_img = img_buf.find(donor_bytes_up)
        if pos_in_img == -1:
            pos_in_img = img_buf.find(donor_bytes_low)
        donor_rec = next((r for r in records if r['name'] == d_pref.upper()), None)

        if pos_in_img == -1 or not donor_rec:
            return 0

        desc_len = donor_rec['b']
        desc_start = pos_in_img - 1039
        desc_target = bytearray(img_buf[desc_start : desc_start + desc_len])

        target_bytes = t_pref.encode('ascii') + b'\x00'
        desc_target[1039 : 1039 + len(target_bytes)] = target_bytes

        new_a = len(img_buf)
        img_buf.extend(desc_target)

        existing_idx = next((i for i, r in enumerate(records) if r['name'] == t_pref), None)
        if existing_idx is not None:
            if existing_idx == 0:
                return 0
            records[existing_idx - 1]['c'] = new_png_fid
            records[existing_idx]['a'] = new_a
            records[existing_idx]['b'] = desc_len
        else:
            t_raw = t_pref.encode('ascii')
            insert_idx = len(records)
            for i, r in enumerate(records):
                if r['raw_name'].upper() > t_raw:
                    insert_idx = i
                    break

            if insert_idx == 0:
                return 0

            prev_rec = records[insert_idx - 1]
            old_c = prev_rec['c']
            prev_rec['c'] = new_png_fid

            records.insert(insert_idx, {
                'name': t_pref,
                'raw_name': t_raw,
                'a': new_a,
                'b': desc_len,
                'c': old_c
            })

        new_idx = bytearray(struct.pack('<II', len(records), first_fid))
        for i, r in enumerate(records):
            new_idx += r['raw_name'] + b'\x00'
            if i < len(records) - 1:
                new_idx += struct.pack('<III', r['a'], r['b'], r['c'])
            else:
                new_idx += struct.pack('<II', r['a'], r['b'])

        idx_rec['raw_block'] = new_idx
        idx_rec['size'] = len(new_idx)
        idx_rec['real_size'] = len(new_idx)

        img_rec['raw_block'] = img_buf
        img_rec['size'] = len(img_buf)
        img_rec['real_size'] = len(img_buf)
        return 1

    def save(self, out_path: Path):
        sorted_files = sorted(self.files.items(), key=itemgetter(0))
        fl_buf = bytearray(struct.pack('<I', len(sorted_files)))
        for name, fid in sorted_files:
            fl_buf += pack_fixed_string(name, 256) + struct.pack('<i', fid)

        fl_rec = self.active_records[REC_FF_CAT_ID]
        fl_rec['raw_block'] = fl_buf
        fl_rec['size'] = len(fl_buf)
        fl_rec['real_size'] = len(fl_buf)
        self.write_mqdb(out_path)

def ensure_backup(work_file: Path) -> Path:
    orig_file = work_file.with_name(work_file.name + ".orig")
    if not orig_file.exists():
        shutil.copy2(work_file, orig_file)
        print(f"  [Бэкап] Создан эталон: {orig_file.name}")
    return orig_file

def clone_unit_everywhere(game_dir: str, clones: list[dict]):
    """Накопительно добавляет новых юнитов в текущие архивы игры без потери ранее созданных."""
    root = Path(game_dir)

    # 1. Sounds\Battle.wdt
    wdt_path = root / "Sounds" / "Battle.wdt"
    if wdt_path.exists():
        ensure_backup(wdt_path)
        wdt = BattleWdtHandler(wdt_path)
        for item in clones:
            d_id = item.get("sound")
            t_id = item["target"]
            fb_list = item.get("sound_fallbacks") or []
            if d_id:
                ok = wdt.clone_unit(d_id, t_id, fallback_donors=fb_list)
                print(f"[Battle.wdt] {d_id} -> {t_id}: {'OK' if ok else 'Донор не найден'}")
        wdt.save(wdt_path)

    # 2. Sounds\Midgard.wdb
    wdb_path = root / "Sounds" / "Midgard.wdb"
    if wdb_path.exists():
        ensure_backup(wdb_path)
        wdb = MidgardWdbHandler(wdb_path)
        for item in clones:
            d_id = item.get("sound_wdb") or item.get("sound")
            t_id = item["target"]
            if d_id:
                cnt = wdb.clone_unit(d_id, t_id)
                print(f"[Midgard.wdb] {d_id} -> {t_id}: склонировано {cnt} реплик")
        wdb.save(wdb_path)

    # 3. Графические архивы Imgs\*.ff
    ff_mapping = [
        ("ISOUnit.ff", "iso"),
        ("BatUnits.ff", "battle"),
        ("Faces.ff", "face"),
        ("Events.ff", "face"),
    ]
    for ff_name, donor_key in ff_mapping:
        ff_path = root / "Imgs" / ff_name
        if ff_path.exists():
            ensure_backup(ff_path)
            ff = GraphicsFfHandler(ff_path)
            for item in clones:
                d_id = item.get(donor_key)
                t_id = item["target"]
                if d_id:
                    cnt = ff.clone_unit(d_id, t_id)
                    print(f"[{ff_name}] {d_id} -> {t_id}: склонировано {cnt} записей")
            ff.save(ff_path)

def delete_unit_assets(game_dir: str, target_uid: str):
    """Удаляет все следы пользовательского юнита из Battle.wdt, Midgard.wdb и Imgs/*.ff."""
    root = Path(game_dir)
    t_pref = target_uid.strip().upper()
    if not t_pref.startswith("G000UU"):
        return

    # 1. Sounds\Battle.wdt
    wdt_path = root / "Sounds" / "Battle.wdt"
    if wdt_path.exists():
        wdt = BattleWdtHandler(wdt_path)
        if t_pref in wdt.units:
            del wdt.units[t_pref]
            wdt.save(wdt_path)

    # 2. Sounds\Midgard.wdb
    wdb_path = root / "Sounds" / "Midgard.wdb"
    if wdb_path.exists():
        wdb = MidgardWdbHandler(wdb_path)
        to_del = [e for e in wdb.entries if e["name"].upper().startswith(t_pref)]
        if to_del:
            del_ids = {e["rec_id"] for e in to_del}
            for rid in del_ids:
                rec = wdb.active_records.pop(rid, None)
                wdb.all_records.pop(rid, None)
                if rec and rec in wdb.record_list:
                    wdb.record_list.remove(rec)
            wdb.entries = [e for e in wdb.entries if e["rec_id"] not in del_ids]
            wdb.save(wdb_path)

    # 3. Графические архивы Imgs\*.ff
    for ff_name in ("ISOUnit.ff", "BatUnits.ff", "Faces.ff", "Events.ff"):
        ff_path = root / "Imgs" / ff_name
        if not ff_path.exists():
            continue
        ff = GraphicsFfHandler(ff_path)
        changed = False

        # Удаляем из INDEX.OPT (анимации)
        idx_id = ff._find_system_file("INDEX.OPT")
        anims_id = ff._find_system_file("ANIMS.OPT")
        if idx_id and anims_id:
            idx_rec = ff.active_records[idx_id]
            idx_data = bytes(idx_rec["raw_block"][:idx_rec["size"]])
            count = read_u32(idx_data, 0)
            kept = []
            p = 4
            for _ in range(count):
                start = p
                p += 4
                name, p = read_cstring(idx_data, p)
                p += 8
                if name.upper().startswith(t_pref):
                    changed = True
                else:
                    kept.append(bytes(idx_data[start:p]))
            if changed:
                new_idx = bytearray(struct.pack("<I", len(kept)))
                for entry in kept:
                    new_idx += entry
                idx_rec["raw_block"] = new_idx
                idx_rec["size"] = len(new_idx)
                idx_rec["real_size"] = len(new_idx)

        # Удаляем из -INDEX.OPT (атлас больших портретов Events.ff)
        ev_idx_id = ff._find_system_file("INDEX.OPT")
        ev_img_id = ff._find_system_file("IMAGES.OPT")
        if ev_idx_id and ev_img_id:
            idx_rec = ff.active_records[ev_idx_id]
            idx_data = bytes(idx_rec["raw_block"][:idx_rec["size"]])
            count, first_fid = struct.unpack_from("<II", idx_data, 0)
            records = []
            p = 8
            for _ in range(count):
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
                records.append({"name": raw_name.decode("ascii", errors="ignore").upper(), "raw_name": raw_name, "a": a, "b": b, "c": c})

            del_i = next((i for i, r in enumerate(records) if r["name"] == t_pref), None)
            if del_i is not None and del_i > 0:
                records[del_i - 1]["c"] = records[del_i]["c"]
                records.pop(del_i)
                new_idx = bytearray(struct.pack("<II", len(records), first_fid))
                for i, r in enumerate(records):
                    new_idx += r["raw_name"] + b"\x00"
                    if i < len(records) - 1:
                        new_idx += struct.pack("<III", r["a"], r["b"], r["c"])
                    else:
                        new_idx += struct.pack("<II", r["a"], r["b"])
                idx_rec["raw_block"] = new_idx
                idx_rec["size"] = len(new_idx)
                idx_rec["real_size"] = len(new_idx)
                changed = True

        # Удаляем файлы из каталога .ff и неиспользуемые блоки MQRC
        del_files = [fname for fname in ff.files if fname.upper().startswith(t_pref)]
        if del_files:
            removed_fids = {ff.files.pop(fname) for fname in del_files}
            still_used_fids = set(ff.files.values())
            for fid in (removed_fids - still_used_fids):
                if fid > 10:
                    rec = ff.active_records.pop(fid, None)
                    ff.all_records.pop(fid, None)
                    if rec and rec in ff.record_list:
                        ff.record_list.remove(rec)
            changed = True

        if changed:
            ff.save(ff_path)


if __name__ == "__main__":

    GAME_FOLDER = r"D:\Vanilla\Disciples 2 - Rise of the Elves"

    UNITS_TO_CLONE = [
        {
            "target": "G000UU9002",
            "sound": "G000UU0096",
            "iso": "G000UU0019",
            "battle": "G000UU0104",
            "face": "G000UU0103",
        },
    ]

    clone_unit_everywhere(GAME_FOLDER, UNITS_TO_CLONE)
    print("\nВсе архивы успешно обновлены!")
