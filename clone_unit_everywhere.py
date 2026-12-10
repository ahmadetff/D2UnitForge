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
        if REC_INDEX_ID in self.active_records:
            act_cnt = sum(1 for r in self.record_list if r['is_not_deleted'] == 1 and r['id'] != REC_INDEX_ID)
            del_cnt = sum(1 for r in self.record_list if r['is_not_deleted'] != 1)
            needed_size = 20 + act_cnt * 16 + 4 + del_cnt * 16
            table_cap = max(1024, ((needed_size + 1023) // 1024) * 1024)
            rec0 = self.active_records[REC_INDEX_ID]
            if rec0['size'] != table_cap:
                rec0['raw_block'] = bytearray(table_cap)
                rec0['real_size'] = table_cap
                rec0['size'] = table_cap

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
        with open(out_path, 'wb') as f:
            f.write(self.header)
            for rec in self.record_list:
                f.write(b'MQRC')
                f.write(struct.pack(
                    '<iiiiii', rec['unk1'], rec['id'], rec['size'],
                    rec['real_size'], rec['is_not_deleted'], rec['magic']
                ))
                f.write(rec['raw_block'])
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

    @staticmethod
    def _decode_raw_uid(raw_uid: int) -> str:
        mod_num = (raw_uid >> 24) & 0xFF
        return f"G{mod_num:03d}UU{raw_uid & 0xFFFF:04X}"

    def _encode_raw_uid(self, uid_str: str) -> int:
        u = uid_str.strip().upper()
        mod_num = int(u[1:4]) if (len(u) >= 4 and u.startswith("G") and u[1:4].isdigit()) else 0
        hex_tail = u[6:] if len(u) > 6 else u[-4:]
        hex_part = int(hex_tail, 16) if all(c in "0123456789ABCDEF" for c in hex_tail) else 0
        base_type = (self.unit_prefix_mask & 0x00FF0000) or 0x00060000
        return ((mod_num & 0xFF) << 24) | base_type | (hex_part & 0xFFFF)

    def _parse_sndinfo(self):
        rec = self.active_records[self.files["SNDINFO.DAT"]]
        data = bytes(rec['raw_block'][:rec['size']])
        count = read_i32(data, 0)
        off = 4
        for _ in range(count):
            raw_uid = read_i32(data, off)
            self.unit_prefix_mask = raw_uid & 0x00FF0000
            uid_str = self._decode_raw_uid(raw_uid)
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

        raw_id = self.units[t_uid]['raw_id'] if t_uid in self.units else self._encode_raw_uid(t_uid)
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
        for fname, rec_id in sorted(self.files.items(), key=itemgetter(0)):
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

    def _all_mod_prefixes(self) -> list[str]:
        prefs = ["G000"]
        for name in self.files:
            if len(name) >= 6 and name.startswith("G") and name[1:4].isdigit() and name[4:6] == "UU":
                gp = name[:4]
                if gp not in prefs:
                    prefs.append(gp)
        return prefs

    def _resolve_donor_prefix(self, d_pref: str) -> str:
        cands = [d_pref]
        if len(d_pref) >= 4 and d_pref.startswith("G") and d_pref[1:4].isdigit():
            for gp in self._all_mod_prefixes():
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
            if (len(d_pref) >= 4 and d_pref.startswith("G") and d_pref[1:4].isdigit()
                    and len(t_pref) >= 4 and t_pref.startswith("G") and t_pref[1:4].isdigit()):
                for gp in self._all_mod_prefixes():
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
            return self._clone_events_ff(d_pref.upper(), t_pref.upper(), ev_idx_id, ev_img_id, None)

        # 3. Обычные портреты (Faces.ff) — создаем физические копии блоков под t_pref
        cloned_map = self._duplicate_file_records(d_pref, t_pref)
        return len(cloned_map)

    def _clone_anim_ff(self, d_pref: str, t_pref: str, idx_id: int, anims_id: int) -> int:
        idx_rec = self.active_records[idx_id]
        anims_rec = self.active_records[anims_id]
        idx_data = bytes(idx_rec['raw_block'][:idx_rec['size']])
        anims_buf = bytearray(anims_rec['raw_block'][:anims_rec['size']])

        pref_pairs = [(d_pref, t_pref)]
        if (len(d_pref) >= 4 and d_pref.startswith("G") and d_pref[1:4].isdigit()
                and len(t_pref) >= 4 and t_pref.startswith("G") and t_pref[1:4].isdigit()):
            for gp in self._all_mod_prefixes():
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

    def _clone_events_ff(self, d_pref: str, t_pref: str, idx_id: int, img_id: int, new_png_fid: int | None = None) -> int:
        """Клонирует PNG-лист с уникальным FID и собирает дескриптор в -IMAGES.OPT без сдвига координат."""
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

        if not records:
            return 0

        for i, r in enumerate(records):
            r['own_fid'] = first_fid if i == 0 else records[i - 1]['c']

        d_uid = d_pref.upper()
        t_uid = t_pref.upper()
        donor_rec = next((r for r in records if r['name'] == d_uid), None)
        if not donor_rec and len(d_uid) >= 10:
            tail = d_uid[4:]
            donor_rec = next((r for r in records if len(r['name']) >= 10 and r['name'][4:] == tail), None)
        if not donor_rec:
            return 0

        donor_png_fid = donor_rec['own_fid']
        src_png_rec = self.all_records.get(donor_png_fid)
        if not src_png_rec:
            return 0

        png_name = f"{t_uid}.PNG"
        if png_name in self.files and self.files[png_name] != donor_png_fid:
            target_fid = self.files[png_name]
        else:
            target_fid = max(self.all_records.keys()) + 1

        raw_png = bytes(src_png_rec['raw_block'][:src_png_rec['size']])
        new_png_rec = {
            'unk1': 0, 'id': target_fid, 'size': len(raw_png), 'real_size': len(raw_png),
            'is_not_deleted': 1, 'magic': 0, 'raw_block': bytearray(raw_png)
        }
        if target_fid in self.active_records:
            self.record_list.remove(self.active_records[target_fid])
        self.record_list.append(new_png_rec)
        self.active_records[target_fid] = new_png_rec
        self.all_records[target_fid] = new_png_rec
        self.files[png_name] = target_fid

        d_a, d_b = donor_rec['a'], donor_rec['b']
        desc_src = bytes(img_buf[d_a : d_a + d_b])
        old_name_end = desc_src.find(b'\x00', 1039)
        if old_name_end != -1 and old_name_end - 1039 <= 60:
            desc_new = desc_src[:1039] + t_uid.encode('ascii') + b'\x00' + desc_src[old_name_end + 1:]
        else:
            desc_new = desc_src

        new_a = len(img_buf)
        new_b = len(desc_new)
        img_buf.extend(desc_new)

        existing_rec = next((r for r in records if r['name'] == t_uid), None)
        if existing_rec:
            existing_rec['a'] = new_a
            existing_rec['b'] = new_b
            existing_rec['own_fid'] = target_fid
        else:
            records.append({
                'name': t_uid,
                'raw_name': t_uid.encode('ascii'),
                'a': new_a,
                'b': new_b,
                'c': None,
                'own_fid': target_fid,
            })

        records.sort(key=lambda x: x['raw_name'].upper())
        head_rec = next(iter(records))
        new_idx = bytearray(struct.pack('<II', len(records), head_rec['own_fid']))
        for i, r in enumerate(records):
            new_idx += r['raw_name'] + b'\x00'
            if i < len(records) - 1:
                new_idx += struct.pack('<III', r['a'], r['b'], records[i + 1]['own_fid'])
            else:
                new_idx += struct.pack('<II', r['a'], r['b'])

        idx_rec['raw_block'] = new_idx
        idx_rec['size'] = len(new_idx)
        idx_rec['real_size'] = len(new_idx)

        img_rec['raw_block'] = img_buf
        img_rec['size'] = len(img_buf)
        img_rec['real_size'] = len(img_buf)
        return 1

    def _sort_events_index_if_present(self):
        return

    def save(self, out_path: Path):
        self._sort_events_index_if_present()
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

    # 1. Sounds\Battle.wdt (только если передан sound)
    wdt_items = [it for it in clones if it.get("sound")]
    wdt_path = root / "Sounds" / "Battle.wdt"
    if wdt_items and wdt_path.exists():
        ensure_backup(wdt_path)
        wdt = BattleWdtHandler(wdt_path)
        for item in wdt_items:
            d_id = item["sound"]
            t_id = item["target"]
            fb_list = item.get("sound_fallbacks") or []
            ok = wdt.clone_unit(d_id, t_id, fallback_donors=fb_list)
            print(f"[Battle.wdt] {d_id} -> {t_id}: {'OK' if ok else 'Донор не найден'}")
        wdt.save(wdt_path)

    # 2. Sounds\Midgard.wdb (только если передан sound_wdb или sound)
    wdb_items = [it for it in clones if (it.get("sound_wdb") or it.get("sound"))]
    wdb_path = root / "Sounds" / "Midgard.wdb"
    if wdb_items and wdb_path.exists():
        ensure_backup(wdb_path)
        wdb = MidgardWdbHandler(wdb_path)
        for item in wdb_items:
            d_id = item.get("sound_wdb") or item.get("sound")
            t_id = item["target"]
            cnt = wdb.clone_unit(d_id, t_id)
            print(f"[Midgard.wdb] {d_id} -> {t_id}: склонировано {cnt} реплик")
        wdb.save(wdb_path)

    # 3. Графические архивы Imgs\*.ff (только те архивы, для которых есть задачи)
    ff_mapping = [
        ("ISOUnit.ff", "iso"),
        ("BatUnits.ff", "battle"),
        ("Faces.ff", "face"),
        ("Events.ff", "face"),
    ]
    for ff_name, donor_key in ff_mapping:
        ff_items = [it for it in clones if it.get(donor_key)]
        ff_path = root / "Imgs" / ff_name
        if ff_items and ff_path.exists():
            ensure_backup(ff_path)
            ff = GraphicsFfHandler(ff_path)
            for item in ff_items:
                d_id = item[donor_key]
                t_id = item["target"]
                cnt = ff.clone_unit(d_id, t_id)
                print(f"[{ff_name}] {d_id} -> {t_id}: склонировано {cnt} записей")
            ff.save(ff_path)

def delete_unit_assets(game_dir: str, target_uid: str):
    """Удаляет все следы пользовательского юнита из Battle.wdt, Midgard.wdb и Imgs/*.ff."""
    root = Path(game_dir)
    t_pref = target_uid.strip().upper()
    if not (len(t_pref) == 10 and t_pref.startswith("G") and t_pref[1:4].isdigit() and t_pref[4:6] == "UU"):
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
            if del_i is not None:
                if del_i == 0:
                    new_first_fid = records[0]["c"] if records[0]["c"] is not None else first_fid
                else:
                    new_first_fid = first_fid
                    records[del_i - 1]["c"] = records[del_i]["c"]
                records.pop(del_i)
                new_idx = bytearray(struct.pack("<II", len(records), new_first_fid))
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
