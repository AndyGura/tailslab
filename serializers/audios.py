import json
import os
import re
import subprocess
import traceback
import wave
from typing import List, Dict, Optional, Tuple

from config import general_config
from library.utils import audio_ima_adpcm_codec, audio_ea_xa_codec, format_exception, path_join
from library.utils.file_utils import find_file_case_insensitive
from library.linked_files import LinkedFile
from library.utils.id import id_to_path, is_file_id
from serializers import BaseFileSerializer
from serializers.base import DIRECTORY_UI, UiSerialization, write_skipped


# the address of the context ffmpeg's log lines name ("[in#0 @ 0x799940c000]"), another one in every run
_FFMPEG_CONTEXT_ADDRESS = re.compile(r' @ 0x[0-9a-fA-F]+')


def ffmpeg_error_text(stderr: bytes) -> str:
    """The end of an ffmpeg error output, without the addresses of its log lines' contexts: the same in every run (the
    error lines of a conversion's skipped.txt)"""
    return _FFMPEG_CONTEXT_ADDRESS.sub('', stderr.decode(errors='replace'))[-500:]


def eacs_loop_meta(header: Dict) -> Dict:
    """`loop`, `loop_start_time_ms`, `loop_end_time_ms` of the loop of an EACS header (`EacsAudioHeader`, `AsfAudio`):
    `repeat_loop_length` samples from `repeat_loop_beginning` (the TNFS DOS mixer jumps back to the loop start when it
    reaches start + length, 0xa6c1a; vgmstream `ea_1snh.c` alike), the end its last sample"""
    loop_start_time_ms = 1000 * header['repeat_loop_beginning'] / header['sampling_rate']
    return {
        'loop': header['repeat_loop_length'] > 0,
        'loop_start_time_ms': loop_start_time_ms,
        'loop_end_time_ms': loop_start_time_ms + 1000 * (header['repeat_loop_length'] - 1) / header['sampling_rate'],
    }


class EacsAudioSerializer(BaseFileSerializer):
    def serialize(self, data: dict, path: str, id=None, block=None, meta: dict = None, **kwargs) -> List[str]:
        super().serialize(data, path)
        wave_bytes = data['wave_data']
        if data['header']['compression'] == 2:
            wave_bytes = audio_ima_adpcm_codec.decode_block(wave_bytes, data['header']['channels'])
        else:
            # signed
            if data['header']['sound_resolution'] == 1:
                wav = list()
                for i in range(len(wave_bytes)):
                    wav.append(int.from_bytes(wave_bytes[i : i + 1], byteorder='little', signed=True) + 128)
                wave_bytes = bytes(wav)
            # unsigned
            else:
                wave_bytes = wave_bytes
        header = data['header']
        meta = {**eacs_loop_meta(header), **(meta or {})}
        return write_wav_with_meta(
            path, wave_bytes, header['channels'], header['sampling_rate'], meta, header['sound_resolution']
        )


class FfmpegSupportedAudioSerializer(BaseFileSerializer):
    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        super().serialize(data, path)
        wav_path = f'{path}.wav'
        subprocess.run(
            [general_config().ffmpeg_executable, '-y', '-nostats', '-loglevel', '0', '-i', id, wav_path], check=True
        )
        return [wav_path, write_meta(path, eacs_loop_meta(data))]


def decode_ea_sound_patch_layer(layer: Dict, wave_data: bytes) -> Tuple[bytes, int, int]:
    """Wave data of a layer of `EaSoundPatch` as (PCM bytes, sample width in bytes, channels). 8-bit PCM is unsigned,
    16-bit is signed little endian, as in WAV files"""
    channels = layer.get('channels', 1)
    num_samples = layer['num_samples']
    if layer.get('version', 0) == 0:
        codec = layer.get('codec')
        if codec is None:
            return wave_data[: num_samples * channels * 2], 2, channels
        if codec == 7:
            frames = (num_samples + 27) // 28
            return (
                audio_ea_xa_codec.decode_v1(wave_data[: frames * 0x0F * channels], channels, num_samples),
                2,
                channels,
            )
        raise NotImplementedError(f'Unsupported codec {codec}' + (' (EA MicroTalk)' if codec == 9 else ''))
    codec = layer.get('codec_2')
    if codec == 8:
        return wave_data[: num_samples * channels * 2], 2, channels
    if codec == 9:
        return bytes((x + 128) & 0xFF for x in wave_data[: num_samples * channels]), 1, channels
    if codec is None and channels == 1:
        return audio_ea_xa_codec.decode_v2(wave_data, num_samples), 2, channels
    raise NotImplementedError(f'Unsupported codec {codec} with {channels} channels, header version {layer["version"]}')


class EaSoundBankSerializer(BaseFileSerializer):
    """Every layer of every sound to `<index>.wav` + `<index>.meta.json` (`<index>_layer_<n>` for the second and next
    layers of a sound), index in hex as in TNFS sound banks"""

    # tags, which describe wave data and are not needed next to a wav file
    WAVE_DATA_TAGS = ['data_offset', 'data_offset_channel_2', 'unk_0x8a', 'codec', 'codec_2', 'version']

    def __init__(self):
        super().__init__(is_dir=True)

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        super().serialize(data, path)
        patch_block = block.field_blocks_map['items'].child
        output = []
        skipped = []
        for index, item in zip(block.item_indices(data), data['items']):
            for layer_index, layer in enumerate(patch_block.layers(item)):
                name = hex(index) + (f'_layer_{layer_index}' if layer_index > 0 else '')
                try:
                    output.extend(self._serialize_layer(layer, block.wave_data(data, layer), path_join(path, name)))
                except Exception as ex:
                    traceback.print_exc()
                    skipped.append((name, format_exception(ex)))
        output += write_skipped(path, skipped)
        return output

    def _serialize_layer(self, layer: Dict, wave_data: bytes, path: str) -> List[str]:
        pcm, sample_width, channels = decode_ea_sound_patch_layer(layer, wave_data)
        sampling_rate = layer.get('sampling_rate', 22050)
        meta = {
            **ea_sound_patch_loop_meta(layer, layer['num_samples'], sampling_rate),
            **{k: v for k, v in layer.items() if k not in self.WAVE_DATA_TAGS},
        }
        return write_wav_with_meta(path, pcm, channels, sampling_rate, meta, sample_width)


def ea_sound_patch_loop_meta(layer: Dict, num_samples: int, sampling_rate: int) -> Dict:
    """`loop`, `loop_start_time_ms`, `loop_end_time_ms` of a layer of `EaSoundPatch`: a sound loops when it has one of
    `loop_start` / `loop_end` (inclusive sample indices), from 0 / up to the last sample when the other one is missing"""
    is_loop = 'loop_start' in layer or 'loop_end' in layer
    loop_start = layer.get('loop_start', 0) if is_loop else 0
    loop_end = layer.get('loop_end', num_samples - 1) if is_loop else num_samples - 1
    return loop_meta(is_loop, loop_start, loop_end, sampling_rate)


def write_wav(path: str, pcm: bytes, channels: int, sampling_rate: int, sample_width: int = 2):
    with wave.open(path, 'w') as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(sample_width)
        wf.setframerate(sampling_rate)
        wf.writeframesraw(pcm)


def write_meta(stem: str, meta: dict) -> str:
    """`<stem>.meta.json` of a WAV: the loop keys (`loop_meta`) and the sample's settings, read by nfs-web"""
    with open(f'{stem}.meta.json', 'w') as file:
        file.write(json.dumps(meta, indent=4))
    return f'{stem}.meta.json'


def write_wav_with_meta(
    stem: str, pcm: bytes, channels: int, sampling_rate: int, meta: dict, sample_width: int = 2
) -> List[str]:
    """`<stem>.wav` (PCM of `sample_width` bytes per sample, channels interleaved) and `<stem>.meta.json`"""
    write_wav(f'{stem}.wav', pcm, channels, sampling_rate, sample_width)
    return [f'{stem}.wav', write_meta(stem, meta)]


def loop_meta(loop: bool, start: int, end: int, rate: int) -> Dict:
    """`loop`, `loop_start_time_ms`, `loop_end_time_ms` of the meta of a WAV: `start` / `end` the first / last sample of
    the loop (of the sample without one)"""
    return {'loop': loop, 'loop_start_time_ms': 1000 * start / rate, 'loop_end_time_ms': 1000 * end / rate}


def ea_audio_stream_pcm16(chunks: bytes, channels: int) -> bytes:
    """Wave data of the SCDl chunks of an EA audio stream with a version 0 header without codec: each chunk holds the
    amount of samples (4 bytes) and the samples, 16-bit little endian, channels interleaved"""
    res = bytearray()
    pos = 0
    while pos + 8 <= len(chunks):
        chunk_id, size = chunks[pos : pos + 4], int.from_bytes(chunks[pos + 4 : pos + 8], 'little')
        if size < 8:
            break
        if chunk_id == b'SCDl' and size >= 12:
            num_samples = int.from_bytes(chunks[pos + 8 : pos + 12], 'little')
            res += chunks[pos + 12 : min(pos + size, pos + 12 + num_samples * 2 * channels)]
        pos += size
    return bytes(res)


def _music_map_files(id: str) -> List[str]:
    """The `.LIN`, else `.MAP` music map (`EaMusicMap`) next to a `.MUS` file (any case), none for an archive item"""
    from library import require_file

    if not is_file_id(id):
        return []
    stem = os.path.splitext(id_to_path(id))[0]
    found = []
    for extension in ['lin', 'map']:
        map_path = find_file_case_insensitive(f'{stem}.{extension}')
        try:
            if map_path and require_file(map_path, lazy=False)[1].__class__.__name__ == 'EaMusicMap':
                found.append(map_path)
        except Exception:
            traceback.print_exc()
    return found


def _is_interactive_music(id: str) -> bool:
    from library import require_resource

    (_, _, data), _ = require_resource(id)
    return is_file_id(id) and isinstance(data, dict) and len(data.get('streams') or []) > 1


EA_MUSIC_MAP = LinkedFile(
    'ea_music_map',
    'Music map',
    'The `.LIN` (NFS3: the linear song), else `.MAP` named as the `.MUS` next to it: the order of the streams, '
    'the play-through',
    _music_map_files,
    applies=_is_interactive_music,
    formats=('EaMusicMap',),
)


class EaAudioStreamsSerializer(BaseFileSerializer):
    """EA audio streams (`EaAudioStreams`) to WAV, decoded by FFmpeg. One stream: `<name>.wav` + `<name>.meta.json`.
    More streams (`.MUS` interactive music): a folder with `<index>.wav` + `<index>.meta.json` per stream (index of the
    node in the map file next to it, else of the stream in the file) and `playthrough.wav` + `playthrough.meta.json`:
    the nodes as the map plays them from its start node with the music state value `PLAYTHROUGH_STATE_VALUE`, up to
    the first node played again (the loop start) or an end node; all streams in file order when there is no map. The
    map is the `.LIN` file (NFS3: the linear song, one branch per node) when there is one, else the `.MAP` file"""

    PLAYTHROUGH_STATE_VALUE = 50
    linked_files = [EA_MUSIC_MAP]

    def __init__(self):
        # is_dir depends on the data: method below, as in DelegateBlockSerializer
        pass

    def is_dir(self, block, data) -> bool:
        return len(data['streams']) > 1

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        path = self.output_path(path, id)
        stream_block = block.field_blocks_map['streams'].child
        streams = data['streams']
        if len(streams) == 1:
            os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
            return write_wav_with_meta(path, *self._decode_stream(stream_block, streams[0]))
        os.makedirs(path, exist_ok=True)
        map_name, music_map = self._find_music_map(id)
        stream_offsets = []
        offset = 0
        for stream in streams:
            stream_offsets.append(offset)
            offset += stream_block.estimate_packed_size(stream)
        if music_map:
            stream_index_by_offset = {x: i for i, x in enumerate(stream_offsets)}
            node_streams = [stream_index_by_offset.get(x) for x in music_map['stream_offsets']]
        else:
            node_streams = list(range(len(streams)))
        output = []
        skipped = []
        decoded = {}
        for node, stream_index in enumerate(node_streams):
            name = str(node)
            if stream_index is None:
                skipped.append((name, f'No audio stream at offset {music_map["stream_offsets"][node]}'))
                continue
            try:
                pcm, channels, sampling_rate, meta = self._decode_stream(stream_block, streams[stream_index])
            except Exception as ex:
                traceback.print_exc()
                skipped.append((name, format_exception(ex)))
                continue
            decoded[node] = (pcm, channels, sampling_rate, meta)
            output += write_wav_with_meta(path_join(path, name), pcm, channels, sampling_rate, meta)
        output = self._save_playthrough(path, decoded, map_name, music_map) + output
        output += write_skipped(path, skipped)
        return output

    @staticmethod
    def _find_music_map(id: str) -> Tuple[str, Dict]:
        """File name and data of the music map `EA_MUSIC_MAP` of a `.MUS` file, (None, None) without one"""
        from library import require_file

        map_path = EA_MUSIC_MAP.path(id) if id else None
        if not map_path:
            return None, None
        try:
            _, map_block, map_data = require_file(map_path, lazy=False)
        except Exception:
            traceback.print_exc()
            return None, None
        if map_block.__class__.__name__ != 'EaMusicMap':
            return None, None
        return os.path.basename(map_path), map_data

    def _playthrough_nodes(self, music_map, nodes) -> Tuple[List[int], int]:
        """Nodes the map plays and the index in this list of the node it loops to (None without a loop)"""
        if not music_map:
            return sorted(nodes), None
        path = []
        node = music_map['start_node']
        while node not in path and node < len(music_map['nodes']):
            path.append(node)
            map_node = music_map['nodes'][node]
            node = next(
                (
                    b['next_node']
                    for b in map_node['branches'][: map_node['num_branches']]
                    if b['min_value'] <= self.PLAYTHROUGH_STATE_VALUE <= b['max_value']
                ),
                None,
            )
            if node is None:
                return path, None
        return path, path.index(node) if node in path else None

    def _save_playthrough(self, path: str, decoded: Dict, map_name: str, music_map) -> List[str]:
        nodes, loop_index = self._playthrough_nodes(music_map, decoded.keys())
        nodes = [x for x in nodes if x in decoded]
        if not nodes:
            return []
        _, channels, sampling_rate, _ = decoded[nodes[0]]
        frame_size = 2 * channels
        pcm = bytearray()
        loop_start_frame = 0
        for i, node in enumerate(nodes):
            node_pcm, node_channels, node_sampling_rate, _ = decoded[node]
            if (node_channels, node_sampling_rate) != (channels, sampling_rate):
                raise ValueError(f'Node {node} has another format than node {nodes[0]}')
            if i == loop_index:
                loop_start_frame = len(pcm) // frame_size
            pcm += node_pcm
        num_frames = len(pcm) // frame_size
        meta = {
            'loop': loop_index is not None,
            'loop_start_time_ms': 1000 * loop_start_frame / sampling_rate if loop_index is not None else 0,
            'loop_end_time_ms': 1000 * (num_frames - 1) / sampling_rate,
            'nodes': nodes,
            **({'map': map_name, 'state_value': self.PLAYTHROUGH_STATE_VALUE} if music_map else {}),
        }
        return write_wav_with_meta(path_join(path, 'playthrough'), bytes(pcm), channels, sampling_rate, meta)

    @staticmethod
    def _decode_stream(stream_block, stream: Dict) -> Tuple[bytes, int, int, Dict]:
        """(16-bit PCM, channels, sampling rate, loop meta) of a stream of `EaAudioStreams`"""
        from resources.eac.audios import EaSoundPatch

        layer = EaSoundPatch.layers(stream['header'])[0]
        if layer.get('codec_2' if layer.get('version', 0) else 'codec') == (4 if layer.get('version', 0) else 9):
            raise NotImplementedError('Unsupported codec EA MicroTalk')
        channels = layer.get('channels', 1)
        sampling_rate = layer.get('sampling_rate', 22050)
        if not layer.get('version', 0) and 'codec' not in layer:
            # 16-bit PCM (NFS3 show1, show3, show4, show5, show7 menu music), which FFmpeg's EA demuxer refuses
            pcm = ea_audio_stream_pcm16(stream['data'], channels)
            num_samples = layer.get('num_samples', len(pcm) // (2 * channels))
            pcm = pcm[: num_samples * 2 * channels]
            return pcm, channels, sampling_rate, ea_sound_patch_loop_meta(layer, num_samples, sampling_rate)
        result = subprocess.run(
            [
                general_config().ffmpeg_executable,
                '-nostats',
                '-loglevel',
                'error',
                '-f',
                'ea',
                '-i',
                'pipe:0',
                '-f',
                's16le',
                '-acodec',
                'pcm_s16le',
                '-ac',
                str(channels),
                '-ar',
                str(sampling_rate),
                'pipe:1',
            ],
            input=stream_block.pack(stream),
            capture_output=True,
        )
        if result.returncode != 0 or not result.stdout:
            raise Exception(f'FFmpeg could not decode the stream: {ffmpeg_error_text(result.stderr)}')
        pcm = result.stdout[: len(result.stdout) - len(result.stdout) % (2 * channels)]
        num_samples = layer.get('num_samples', len(pcm) // (2 * channels))
        return pcm, channels, sampling_rate, ea_sound_patch_loop_meta(layer, num_samples, sampling_rate)


class Nfs6Ps2JukeboxTrackSerializer(BaseFileSerializer):
    """A track of NFS HP2 PS2's jukebox (`Nfs6Ps2JukeboxTrack`) to `<name>.wav` + `<name>.meta.json` (no loop). The
    interleave of its channels is the jukebox's: given by `Nfs6Ps2JukeboxSerializer`, else read from the file of `id`"""

    def serialize(self, data: dict, path: str, id=None, block=None, interleave: int = None, **kwargs) -> List[str]:
        from library.utils import audio_ps_adpcm_codec
        from resources.blackbox.audios.nfs6_ps2 import NFS6_PS2_JUKEBOX_SECTOR

        path = self.output_path(path, id)
        super().serialize(data, path)
        if interleave is None:
            from library import require_resource

            _, (_, _, jukebox) = require_resource(id)
            interleave = jukebox['interleave'] * NFS6_PS2_JUKEBOX_SECTOR
        pcm = audio_ps_adpcm_codec.decode_interleaved(
            data['wave_data'], data['channels'], interleave, data['data_size']
        )
        meta = ea_sound_patch_loop_meta({}, len(pcm) // (2 * data['channels']), data['sampling_rate'])
        return write_wav_with_meta(path, pcm, data['channels'], data['sampling_rate'], meta)


class Nfs6Ps2JukeboxSerializer(BaseFileSerializer):
    """NFS HP2 PS2's jukebox (`Nfs6Ps2Jukebox`) to a folder with `<track name>.wav` + `<track name>.meta.json` per
    track"""

    def __init__(self):
        super().__init__(is_dir=True)

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        from library.lazy import transient
        from library.utils.id import join_id
        from resources.blackbox.audios.nfs6_ps2 import NFS6_PS2_JUKEBOX_SECTOR
        from serializers.misc.path_utils import escape_chars

        super().serialize(data, path)
        interleave = data['interleave'] * NFS6_PS2_JUKEBOX_SECTOR
        output = []
        skipped = []
        for i, child in enumerate(data['children']):
            # two names end with a space
            name = escape_chars(child['alias'].strip()).replace('/', '_')
            try:
                # one track in memory at a time
                with transient(child) as entry:
                    item_block = block.item_block.possible_blocks[entry['item']['choice_index']]
                    if entry['item']['choice_index'] != 0:
                        raise Exception('Not a "VAGp" track')
                    output += Nfs6Ps2JukeboxTrackSerializer().serialize(
                        entry['item']['data'],
                        path_join(path, name),
                        id=join_id(id, 'children', str(i), 'item', 'data'),
                        block=item_block,
                        interleave=interleave,
                    )
            except Exception as ex:
                traceback.print_exc()
                skipped.append((name, format_exception(ex)))
        output += write_skipped(path, skipped)
        return output


# sample names of the Over Drivin' GT-R tone banks by the notes of their layers (roles from the data, see
# `SaturnToneBank`): player car banks, opponent banks
SATURN_CAR_BANK_NOTE_NAMES = {50: 'engine_on', 51: 'engine_off', 52: 'honk', 53: 'gear'}
SATURN_OPPONENT_BANK_NOTE_NAMES = {40: 'honk', 41: 'engine_on'}
# meta values the tone banks don't have, by sample name: those of the PC TNFS car banks (`VIPERSW.BNK`; the opponent
# horn: `OVIPMB.BNK` 0x41)
SATURN_PC_BANK_META = {
    'engine_on': {'priority': 50, 'random_range': 0, 'unknown_0x16': 0},
    'engine_off': {'priority': 50, 'random_range': 0, 'unknown_0x16': 0},
    'honk': {'priority': 50, 'random_range': 0, 'unknown_0x16': 0},
    'gear': {'priority': 30, 'random_range': 200, 'unknown_0x16': 0},
}
SATURN_PC_OPPONENT_HONK_PRIORITY = 35


def saturn_tone_layer_volume(layer: dict) -> int:
    """Volume 0..127 (the PC banks' scale, linear) of a layer: its direct output level DISDL (7 = 0 dB, 6 dB steps) and
    total level TL (0.375 dB steps)"""
    level = layer['direct_level_pan']['direct_level']
    if level == 0:
        return 0
    decibels = 6 * (7 - level) + 0.375 * layer['total_level']['level']
    return round(127 * 10 ** (-decibels / 20))


def saturn_tone_layer_pan(layer: dict) -> int:
    """Pan 0..127 (the PC banks' scale, 64 = centre, 0 = left) of a layer: DIPAN bits 0-3 attenuate the right side (bit
    4 set) or the left one, 3 dB steps, 0xF = off"""
    pan = layer['direct_level_pan']['direct_pan']
    attenuation = pan & 0xF
    if attenuation == 0:
        return 64
    gain = 0 if attenuation == 0xF else 10 ** (-3 * attenuation / 20)
    offset = round(64 * (1 - gain))
    return max(0, 64 - offset) if pan & 0x10 else min(127, 64 + offset)


def saturn_tone_stereo_pair(layers: List[dict]) -> bool:
    """Two layers playing the left and the right channel of one sound: the same sample format, length and loop, one
    panned fully to each side"""
    if len(layers) != 2:
        return False
    a, b = layers
    same = all(
        a[key] == b[key] for key in ('loop_start', 'loop_end', 'start_note', 'end_note', 'base_note', 'fine_tune')
    ) and all(a['sample_control'][k] == b['sample_control'][k] for k in ('loop_control', 'pcm_8bit'))
    pans = {a['direct_level_pan']['direct_pan'], b['direct_level_pan']['direct_pan']}
    return same and pans == {0x0F, 0x1F}


class SaturnToneBankSerializer(BaseFileSerializer):
    """A Sega Saturn tone bank (`SaturnToneBank`) to a folder of WAVs (16-bit; 8-bit samples x 256) + `.meta.json`
    with the keys of the TNFS PC car banks' export. One WAV per note range of a voice: two layers panned to the left
    and the right side are one stereo WAV (left channel first), other layers more WAVs (`_layer_<n>`). Names: the PC car
    bank names `engine_on`, `engine_off`, `honk`, `gear` for player car banks (notes 50..53), `honk` / `engine_on` for
    opponent banks (notes 40, 41), `note_<n>` otherwise. Sample rate: 44100 Hz x 2^((note - base note) / 12), what the
    SCSP plays a layer at for its note (rounded to whole Hz). Meta: `loop` (LPCTL), `loop_start_time_ms` /
    `loop_end_time_ms` (LSA / LEA: the SCSP goes back to the start at LEA), `bend_range_semitones` (the voice's),
    `volume` (DISDL, TL), `pan` (DIPAN: 64 for a stereo pair) from the bank; `priority`, `random_range`, `unknown_0x16`
    are the PC banks' values for the sample (`SATURN_PC_BANK_META`, not in the tone bank)"""

    ui = DIRECTORY_UI

    def __init__(self):
        super().__init__(is_dir=True)

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        import struct

        from resources.common.audios.saturn_tone_bank import (
            saturn_tone_layer_sample_rate,
            saturn_tone_layer_samples,
        )

        super().serialize(data, path)
        groups = []
        for voice_index, voice in enumerate(data['voices']):
            by_notes = {}
            for layer in voice['layers']:
                by_notes.setdefault((layer['start_note'], layer['end_note']), []).append(layer)
            for (start_note, _), layers in by_notes.items():
                groups.append((voice_index, voice, start_note, layers))
        notes = {start_note for _, _, start_note, _ in groups}
        if len(data['voices']) == 1 and notes == set(SATURN_CAR_BANK_NOTE_NAMES):
            note_names, is_opponent = SATURN_CAR_BANK_NOTE_NAMES, False
        elif len(data['voices']) == 1 and notes == set(SATURN_OPPONENT_BANK_NOTE_NAMES):
            note_names, is_opponent = SATURN_OPPONENT_BANK_NOTE_NAMES, True
        else:
            note_names, is_opponent = {}, False
        output = []
        for voice_index, voice, start_note, layers in groups:
            name = note_names.get(start_note) or (
                f'note_{start_note}' if len(data['voices']) == 1 else f'voice_{voice_index}_note_{start_note}'
            )
            if saturn_tone_stereo_pair(layers):
                # left: bit 4 of DIPAN set (the right side attenuated)
                left, right = sorted(layers, key=lambda x: not x['direct_level_pan']['direct_pan'] & 0x10)
                channels = [saturn_tone_layer_samples(data, left), saturn_tone_layer_samples(data, right)]
                outputs = [(name, left, channels, 64)]
            else:
                outputs = [
                    (
                        name if i == 0 else f'{name}_layer_{i}',
                        layer,
                        [saturn_tone_layer_samples(data, layer)],
                        saturn_tone_layer_pan(layer),
                    )
                    for i, layer in enumerate(layers)
                ]
            for file_name, layer, channels, pan in outputs:
                rate = round(saturn_tone_layer_sample_rate(layer))
                count = min(len(c) for c in channels)
                pcm = struct.pack(f'<{count * len(channels)}h', *[c[i] for i in range(count) for c in channels])
                pc_meta = dict(SATURN_PC_BANK_META.get(note_names.get(start_note), SATURN_PC_BANK_META['engine_on']))
                if is_opponent and note_names.get(start_note) == 'honk':
                    pc_meta['priority'] = SATURN_PC_OPPONENT_HONK_PRIORITY
                meta = {
                    **loop_meta(
                        layer['sample_control']['loop_control'] != 'no_loop',
                        layer['loop_start'],
                        layer['loop_end'],
                        rate,
                    ),
                    'bend_range_semitones': voice['mode']['bend_range'],
                    'volume': saturn_tone_layer_volume(layer),
                    'pan': pan,
                    **pc_meta,
                }
                output += write_wav_with_meta(path_join(path, file_name), pcm, len(channels), rate, meta)
        return output


def tnfs_psx_vag_pcm(channels: List[dict]) -> Tuple[bytes, int, Optional[int]]:
    """(16-bit PCM, channels interleaved; sample count; loop start sample, None without a loop) of PSX "VAGp" samples
    (`TnfsPsxVagSample`) played together as the SPU plays them: the loop of the first one, all as long as the
    shortest"""
    import numpy as np

    from library.utils.audio_ps_adpcm_codec import decode_spu_sample

    decoded = [decode_spu_sample(x['wave_data']) for x in channels]
    count = min(len(x.samples) for x in decoded)
    pcm = np.stack([x.samples[:count] for x in decoded], axis=1).astype('<i2').tobytes()
    loop_start = decoded[0].loop_start
    if loop_start is not None and loop_start >= count:
        loop_start = None
    return pcm, count, loop_start


def tnfs_psx_loop_meta(count: int, loop_start: Optional[int], rate: int) -> Dict:
    """`loop`, `loop_start_time_ms`, `loop_end_time_ms` (the last sample of the loop, as the PC banks' export) of a
    decoded PSX sample"""
    return loop_meta(loop_start is not None, loop_start or 0, count - 1, rate)


class TnfsPsxVagSampleSerializer(BaseFileSerializer):
    """A PSX "VAGp" sample file (`TnfsPsxVagSample`) to `<name>.wav` + `<name>.meta.json` (`loop`, `loop_start_time_ms`,
    `loop_end_time_ms` from the flags of its frames, `name`), at the sampling rate of its header"""

    ui = UiSerialization('wav', suffix='.wav')

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        path = self.output_path(path, id)
        super().serialize(data, path)
        pcm, count, loop_start = tnfs_psx_vag_pcm([data])
        meta = {**tnfs_psx_loop_meta(count, loop_start, data['sampling_rate']), 'name': data['name']}
        return write_wav_with_meta(path, pcm, 1, data['sampling_rate'], meta)


class TnfsPsxVagBankSerializer(BaseFileSerializer):
    """PSX TNFS sound bank samples `Z<bank>.VB` (`TnfsPsxVagBank`) to a folder of WAVs (16-bit) + `.meta.json`, one
    per sample id of the `.VH` of the same name next to it (`TnfsPsxPatchBank`, any case), as the game plays them:
    two channels are a stereo WAV (left first). Sample rate: the patch's SPU pitch x 44100 / 4096 (rounded to whole
    Hz), the rate the game plays it at for pitch value 64, the samples untouched; a pitch value v bends it by (v - 64)
    / 64 x `bend_range_semitones` semitones, the PC banks' rule (nfs-web's `TnfsEngineSoundModel`). Names: car banks
    of the US disc `engine_on`, `engine_off`, `honk`, `gear` (ids 1, 2, 3, 0x20; split screen banks `ZS<car>` have
    the first three), of the Japanese disc `engine_low`, `engine_mid`, `engine_high`, `gear`
    (`serializers/misc/tnfs_psx_car_sounds.py`), other banks `0x<id>` (`hex(id)`, the PC banks' names). Meta: `loop`,
    `loop_start_time_ms`, `loop_end_time_ms` (the flags of the ADPCM frames), the patch's `bend_range_semitones`,
    `volume`, `pan` (0x40 centre), `random_range` (cents), `random_volume_range`, `random_pan_range`, `reverb`, plus
    `pitch` (SPU pitch), `max_playback_rate` (the SPU plays no faster than 176400 Hz: the highest playback rate of the
    WAV the game reaches), `name` (the "VAGp" name, of the left channel) and for the Japanese engine layers
    `volume_by_pitch_value` (128 volumes 0..128, the layer's volume by the engine's pitch value, from the
    executable). Without a `.VH`: every sample as `<index>.wav` at its header's sampling rate"""

    ui = DIRECTORY_UI

    def __init__(self):
        super().__init__(is_dir=True)

    @staticmethod
    def _patch_bank_path(vb_path: str) -> Optional[str]:
        return find_file_case_insensitive(f'{os.path.splitext(vb_path)[0]}.vh')

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        from library.loader import id_to_path
        from resources.eac.psx_audios import (
            PSX_SPU_MAX_PITCH,
            TnfsPsxPatchBank,
            psx_spu_sample_rate,
            tnfs_psx_bank_patches,
            tnfs_psx_vag_bank_samples_by_offset,
        )
        from serializers.misc.tnfs_psx_car_sounds import tnfs_psx_car_bank

        super().serialize(data, path)
        vb_path = id_to_path(id) if id and is_file_id(id) else None
        vh_path = self._patch_bank_path(vb_path) if vb_path else None
        output = []
        if vh_path is None:
            for i, sample in enumerate(data['samples']):
                output += TnfsPsxVagSampleSerializer().serialize(sample, path_join(path, str(i)))
            return output
        with open(vh_path, 'rb') as f:
            patches = tnfs_psx_bank_patches(TnfsPsxPatchBank().unpack_from_bytes(f.read()))
        samples = tnfs_psx_vag_bank_samples_by_offset(data)
        car_bank = tnfs_psx_car_bank(vb_path, patches.keys())
        skipped = []
        for sample_id, patch in patches.items():
            name = car_bank.names[sample_id] if car_bank else hex(sample_id)
            offsets = [patch['sample_offset']] + ([patch['right_sample_offset']] if patch['channels'] == 2 else [])
            if offsets[0] < 0:
                # an empty patch (ZCOLLISN of the Japanese disc: the cop siren's)
                continue
            if any(x not in samples for x in offsets):
                skipped.append((name, f'No sample at offset {[hex(x) for x in offsets]} of the .VB'))
                continue
            channels = [samples[x] for x in offsets]
            pcm, count, loop_start = tnfs_psx_vag_pcm(channels)
            rate = round(psx_spu_sample_rate(patch['pitch']))
            meta = {
                **tnfs_psx_loop_meta(count, loop_start, rate),
                'bend_range_semitones': patch['bend_range'],
                'volume': patch['volume'],
                'pan': patch['pan'],
                'random_range': min(patch['random_pitch_range'], 1200),
                'random_volume_range': patch['random_volume_range'],
                'random_pan_range': patch['random_pan_range'],
                'reverb': patch['reverb'] != 0,
                'pitch': patch['pitch'],
                'max_playback_rate': psx_spu_sample_rate(PSX_SPU_MAX_PITCH) / rate,
                'name': channels[0]['name'],
            }
            if car_bank and sample_id in car_bank.layer_volumes:
                meta['volume_by_pitch_value'] = list(car_bank.layer_volumes[sample_id])
            output += write_wav_with_meta(path_join(path, name), pcm, len(channels), rate, meta)
        output += write_skipped(path, skipped)
        return output
