from collections import OrderedDict
from io import BufferedReader, BytesIO, SEEK_CUR
import os
from os.path import getsize
from typing import Iterable, Optional, Set, Tuple

from library.read_blocks import DataBlock, OptionalBlock
from library.utils.id import id_to_path, join_id, path_to_name, split_id


def _file_or_archive_item_name(file_path: str) -> str:
    """The name of a loose file, or of an archive item (entry ids end with `<index>_<name>`)"""
    name = file_path.replace('\\', '/').rsplit('/', 1)[-1].rsplit('__', 1)[-1]
    index, _, item_name = name.partition('_')
    if index.isdigit() and item_name:
        name = item_name
    return name


def _is_nfs6_level_file(file_path: str, name: str) -> bool:
    """Whether the file is `name` of an NFS HP2 PC level folder `levelNN`"""
    parts = file_path.replace('\\', '/').split('/')
    folder = parts[-2].lower() if len(parts) >= 2 else ''
    return parts[-1].lower() == name and folder.startswith('level') and folder[5:].isdigit()


def _nfs2_data_file_name(file_path: str) -> str:
    """Name of an NFS2 data file: a loose file, an item of CARDATA.VIV, or the uncompressed data of a compressed copy
    `<name>.QDA` (`<path>.QDA__uncompressed`), named `<name>.DAT` then"""
    if file_path.upper().endswith('.QDA__UNCOMPRESSED'):
        return _file_or_archive_item_name(file_path[: -len('__uncompressed')])[:-4] + '.DAT'
    return _file_or_archive_item_name(file_path)


def _is_nfs2_car_physics_name(file_path: str) -> bool:
    """NFS2 SE `p<car>.DAT`: a loose file, an item of CARDATA.VIV, or a `P<car>.QDA`'s data"""
    name = _nfs2_data_file_name(file_path)
    return name[:1] in ('p', 'P') and name.upper().endswith('.DAT')


def _is_nfs2_car_ai_name(file_path: str) -> bool:
    """NFS2 SE car AI data `<car>.dat` (4 letters or digits): a loose file, an item of CARDATA.VIV, or a
    `<car>.QDA`'s data (NFS2 `SIM/AICARDT`)"""
    name = _nfs2_data_file_name(file_path)
    return len(name) == 8 and name[:4].isalnum() and name[:4].isascii() and name.upper().endswith('.DAT')


def _is_nfs3_car_physics_path(file_path: str) -> bool:
    """NFS3 `carp.txt` of `GameData/CarModel/<car>/car.viv` and of the network placeholder `FeData/Plac/CAR.VIV`
    (NFS4's `Data/Cars/<car>/car.viv` one is another format)"""
    path = file_path.replace('\\', '/').upper()
    return _file_or_archive_item_name(file_path).lower() == 'carp.txt' and (
        '/CARMODEL/' in path or '/FEDATA/PLAC/' in path
    )


def _is_nfs4_plac_item(file_path: str) -> bool:
    """An item of NFS4's network placeholder car `Data/Plac.viv`"""
    return '/DATA/PLAC.VIV' in '/' + file_path.replace('\\', '/').upper()


def _fedata_language_name(file_path: str) -> bool:
    """`fedata.<lang>` of an NFS3 / NFS4 car.viv (`fedata.fsh` is an image)"""
    return _file_or_archive_item_name(file_path).lower() in (
        'fedata.eng',
        'fedata.fre',
        'fedata.ger',
        'fedata.ita',
        'fedata.spa',
        'fedata.swe',
        'fedata.bri',
    )


def _is_nfs4_car_physics_path(file_path: str) -> bool:
    """NFS4 `carp.txt` / `carp<n>.txt` of `Data/Cars/<car>/car.viv` (also `traffic/...`) and of the network placeholder
    `Data/Plac.viv` (a text with the serial number only)"""
    name = _file_or_archive_item_name(file_path).lower()
    return (
        name.startswith('carp')
        and name.endswith('.txt')
        and (name == 'carp.txt' or name[4:-4].isdigit())
        and ('/DATA/CARS/' in '/' + file_path.replace('\\', '/').upper() or _is_nfs4_plac_item(file_path))
    )


def _is_nfs3_speeds_file_size(length: int) -> bool:
    from resources.eac.maps.nfs3 import is_nfs3_speeds_file_size

    return is_nfs3_speeds_file_size(length)


def _nfs2_ai_track_file_kind(file_path: str):
    from resources.eac.maps.nfs2 import nfs2_ai_track_file_kind

    return nfs2_ai_track_file_kind(file_path.replace('\\', '/').rsplit('/', 1)[-1])


def _is_nfs4_speed_file_size(length: int) -> bool:
    from resources.eac.maps.nfs4 import is_nfs4_speed_file_size

    return is_nfs4_speed_file_size(length)


def _nfs5_ai_file_class(file_path: str, length: int):
    """The block of an NFS5 AI data file of `GameData/Simulation/AI/`, picked by name and size, or None"""
    from resources.eac.nfs5_ai import Nfs5AiGlue, Nfs5AiPersonalityTraits, Nfs5AiScripts, Nfs5TrafficConfig

    return {
        ('prsonal.bin', 508): Nfs5AiPersonalityTraits,
        ('scripts.bin', 2020): Nfs5AiScripts,
        ('glue.bin', 88): Nfs5AiGlue,
        ('hhglue.bin', 88): Nfs5AiGlue,
        ('trafcfg.dat', 108): Nfs5TrafficConfig,
    }.get((_file_or_archive_item_name(file_path).lower(), length))


def _nfs6_car_ini_class(file_path: str):
    from resources.eac.nfs6_car_specs import nfs6_car_ini_class

    return nfs6_car_ini_class(file_path)


def _peek(buffer, n: int) -> bytes:
    """The next n bytes of the buffer, without moving it"""
    data = buffer.read(n)
    buffer.seek(-len(data), SEEK_CUR)
    return data


def _is_ea_field_descriptions(buffer, length) -> bool:
    from resources.eac.field_descriptions import is_ea_field_descriptions

    return is_ea_field_descriptions(_peek(buffer, 102), length)


def _is_ea_audio_stream(buffer, length) -> bool:
    from resources.eac.audios import is_ea_audio_stream

    return is_ea_audio_stream(buffer, length)


def _is_fce_art_textures(buffer, length) -> bool:
    from resources.eac.geometries.nfs3 import is_fce_art_textures

    return length is not None and is_fce_art_textures(buffer, length)


def _is_tnfs_saturn_sized_rle_image_list(buffer, length) -> bool:
    from resources.eac.tnfs_saturn import is_tnfs_saturn_sized_rle_image_list

    return is_tnfs_saturn_sized_rle_image_list(buffer, length)


# this looks like a mess, but it is intended to be like that: by using local imports we dramatically increase
# performance, because we spawn process per file, and it doesn't need to load all those classes every time
def _tnfs_saturn_block_class(buffer, file_path: str, length):
    """Block class of a file of the Sega Saturn TNFS port Over Drivin' GT-R, None for another file: the executable
    `0`, car bundles `*.ALL`, run-length encoded pictures and tone banks `*.BIN`, 8-bit pictures `*.IM`, car showcase
    pictures, menu art, sprite banks and 8-bit pictures `*.DAT`, and `*.PCX`"""
    if length is None:
        return None
    name = _file_or_archive_item_name(file_path).upper()
    if name == '0':
        from resources.eac.tnfs_saturn import (
            TNFS_SATURN_GTR_EXECUTABLE_LENGTH,
            TnfsSaturnGtrExecutable,
            is_tnfs_saturn_gtr_executable,
        )

        if length == TNFS_SATURN_GTR_EXECUTABLE_LENGTH and is_tnfs_saturn_gtr_executable(_peek(buffer, 0x86100)):
            return TnfsSaturnGtrExecutable
    elif name.endswith('.ALL') and length >= 1912:
        from resources.eac.tnfs_saturn import TnfsSaturnCarBundle, is_tnfs_saturn_car_bundle

        if is_tnfs_saturn_car_bundle(_peek(buffer, 1912)):
            return TnfsSaturnCarBundle
    elif name.endswith('.BIN') and length >= 10 and _peek(buffer, 4) == b'\x04\x08\x00\x00':
        from resources.eac.tnfs_saturn import TnfsSaturnRlePicture, is_tnfs_saturn_rle_picture

        if is_tnfs_saturn_rle_picture(_peek(buffer, length)):
            return TnfsSaturnRlePicture
    elif name.endswith('.BIN') and length >= 64:
        from resources.common.audios.saturn_tone_bank import SaturnToneBank, is_saturn_tone_bank

        if is_saturn_tone_bank(_peek(buffer, 1024), length):
            return SaturnToneBank
    elif name.endswith('.IM') and length >= 520 and int.from_bytes(_peek(buffer, 4), 'big') == length:
        from resources.eac.tnfs_saturn import TnfsSaturnSizedRleImage, is_tnfs_saturn_sized_rle_image

        if is_tnfs_saturn_sized_rle_image(_peek(buffer, length)):
            return TnfsSaturnSizedRleImage
    elif name.endswith('.DAT') and length >= 8 and _peek(buffer, 7)[4:7] == b'\x0a\x05\x01':
        from resources.eac.tnfs_saturn import TnfsSaturnPcxList, is_tnfs_saturn_pcx_list

        if is_tnfs_saturn_pcx_list(buffer, length):
            return TnfsSaturnPcxList
    elif name.endswith('.DAT') and length >= 520 and _is_tnfs_saturn_sized_rle_image_list(buffer, length):
        from resources.eac.tnfs_saturn import TnfsSaturnSizedRleImageList

        return TnfsSaturnSizedRleImageList
    elif name.endswith('.DAT') and length >= 20 and _peek(buffer, 2) == b'\0\0':
        from resources.eac.tnfs_saturn import tnfs_saturn_dat_block_class

        return tnfs_saturn_dat_block_class(buffer, length)
    elif name.endswith('.PCX') and _peek(buffer, 1) == b'\x0a':
        from resources.common.bitmaps import PcxImage

        return PcxImage
    return None


def _is_nfsu_bundle_of_geometry(buffer, length) -> bool:
    """Whether a file starting with a Black Box geometry pack is a chunk bundle (NFSU GLOBAL/INGAMEB.BUN: the pack,
    texture packs and more), not a car GEOMETRY.BIN (the pack and the chunks loaded with it: padding, 0x80034020)"""
    if length is None:
        return False
    from resources.blackbox.chunks import walk_nfsu_chunk_ids

    chunk_ids = walk_nfsu_chunk_ids(buffer, length)
    return bool(chunk_ids) and any(x not in (0x80134000, 0, 0x80034020) for x in chunk_ids)


def _ends_with_crc_footer(buffer, length) -> bool:
    """Whether the `length` bytes from the buffer position end with the `CRCF` footer of the PlayStation TNFS files"""
    if length is None or length < 12:
        return False
    position = buffer.tell()
    try:
        buffer.seek(position + length - 12)
        return buffer.read(4) == b'CRCF'
    finally:
        buffer.seek(position)


def _find_block_class(buffer: [BufferedReader, BytesIO], file_path: str, length=None):
    header_bytes = buffer.read(4)
    buffer.seek(-len(header_bytes), SEEK_CUR)
    try:
        header_str = header_bytes.decode('utf8')
    except UnicodeDecodeError:
        header_str = None

    if file_path:
        if saturn_block_class := _tnfs_saturn_block_class(buffer, file_path, length):
            return saturn_block_class
        elif file_path.endswith('.BNK') and header_bytes != b'BNKl':
            from resources.eac.archives import SoundBank

            return SoundBank
        elif file_path.upper().endswith('.PBS__UNCOMPRESSED'):
            from resources.eac.car_specs import PlayerCarPhysics

            return PlayerCarPhysics
        elif file_path.upper().endswith('.PDN__UNCOMPRESSED'):
            from resources.eac.car_specs import CarAiAndCrashBody

            return CarAiAndCrashBody
        elif file_path.upper().endswith('.JBC'):
            from resources.blackbox.audios.nfs6_ps2 import Nfs6Ps2Jukebox

            return Nfs6Ps2Jukebox
        elif file_path.lower().endswith('.bigspecsfam'):
            from resources.eac.car_specs import Tnfs3doCarPhysics

            return Tnfs3doCarPhysics
        elif length == 356 and _is_nfs2_car_physics_name(file_path):
            from resources.eac.car_specs import Nfs2CarPhysics

            return Nfs2CarPhysics
        elif _is_nfs3_car_physics_path(file_path):
            from resources.eac.car_specs import Nfs3CarPhysics

            return Nfs3CarPhysics
        elif _is_nfs4_car_physics_path(file_path):
            from resources.eac.car_specs import Nfs4CarPhysics

            return Nfs4CarPhysics
        elif _fedata_language_name(file_path) and _peek(buffer, 0x3C0):
            from resources.eac.fedata import Nfs3CarFeData, Nfs4CarFeData, is_nfs3_fedata, is_nfs4_fedata

            head = _peek(buffer, 0x3C0)
            if is_nfs4_fedata(head):
                return Nfs4CarFeData
            if is_nfs3_fedata(head):
                return Nfs3CarFeData
        elif length == 232 and _nfs2_data_file_name(file_path).upper() == 'SIMTUNE.DAT':
            from resources.eac.car_specs import Nfs2SimTune

            return Nfs2SimTune
        elif length == 524 and _is_nfs2_car_ai_name(file_path):
            from resources.eac.car_specs import Nfs2CarAi

            return Nfs2CarAi
        elif length == 452 and _file_or_archive_item_name(file_path).upper() == 'TRAFCFG.DAT':
            from resources.eac.car_specs import Nfs2TrafficConfig

            return Nfs2TrafficConfig
        elif length == 3012 and _file_or_archive_item_name(file_path).upper() == 'PRSONAL.DAT':
            from resources.eac.car_specs import Nfs2Personalities

            return Nfs2Personalities
        elif length and (nfs2_ai_kind := _nfs2_ai_track_file_kind(file_path)):
            # NFS2 / NFS2 SE GAMEDATA/TRACKS/SPEEDS/TR<nn>[B].ASP / PSP (speeds), ALN / PLN (lanes), the data of their
            # packed copies QAS / QPS, QAL / QPL
            from resources.eac.maps.nfs2 import Nfs2AiLanes, Nfs2AiSpeeds

            if nfs2_ai_kind == 'lanes':
                return Nfs2AiLanes
            if length % 2 == 0:
                return Nfs2AiSpeeds
        elif file_path.upper().endswith('.DES') and _is_ea_field_descriptions(buffer, length):
            from resources.eac.field_descriptions import EaFieldDescriptions

            return EaFieldDescriptions
        elif file_path.endswith('CONFIG.DAT'):
            from resources.eac.configs import TnfsConfigDat

            return TnfsConfigDat
        elif file_path.upper().endswith('.INF') and header_bytes == b'#ver':
            # PSX TNFS horizon settings Z<track><time>.INF
            from resources.eac.psx import TnfsPsxHorizonInfo

            return TnfsPsxHorizonInfo
        elif (
            length is not None
            and _file_or_archive_item_name(file_path).upper().endswith('.GRO')
            and length % 14 in (0, 12)
        ):
            # Gouraud colours <car>.GRO of the PSX TNFS car archives of the Japanese disc (SLPS-01024): 14-byte records
            # (a CRC footer of 12 bytes after them)
            from resources.eac.psx import TnfsPsxGouraudColors

            return TnfsPsxGouraudColors
        elif file_path.lower().endswith('.ini') and _nfs6_car_ini_class(file_path):
            # NFS HP2 PC car spec files Cars/<car>/car.ini, vehicle.ini... and Cars/Cars.ini, Cameras.ini...
            return _nfs6_car_ini_class(file_path)
        elif _is_nfs6_level_file(file_path, 'drvpath.ini'):
            # NFS HP2 PC compartment chain of a race tracks/<location>/levelNN/drvpath.ini
            from resources.eac.maps.nfs6 import Nfs6DrvPathIni

            return Nfs6DrvPathIni
        elif _is_nfs6_level_file(file_path, 'level.dat'):
            # NFS HP2 PC level objects tracks/<location>/levelNN/level.dat
            from resources.eac.maps.nfs6 import Nfs6LevelData

            return Nfs6LevelData
        elif file_path.upper().endswith('.HRZ'):
            # NFS2 / NFS2 SE / NFS3 track sky settings TR<nn>.HRZ, 3TR<nn>*.HRZ
            from resources.eac.horizons import hrz_block_class

            start = buffer.read(64)
            buffer.seek(-len(start), SEEK_CUR)
            return hrz_block_class(start, file_path)
        elif file_path.replace('\\', '/').rsplit('/', 1)[-1].upper() in (
            'TR.INI',
            'TRN.INI',
            'TRW.INI',
            'TRNW.INI',
        ) and ('/DATA/TRACKS/' in file_path.replace('\\', '/').upper()):
            # NFS4 track settings Data/Tracks/<track>/Tr.ini (TrN, TrW, TrNW)
            from resources.eac.horizons import Nfs4TrackIni

            return Nfs4TrackIni
        elif (
            file_path.replace('\\', '/').upper().endswith('.BIN')
            and '/TRACK/SKY/' in file_path.replace('\\', '/').upper()
            and header_bytes in (b'\x07\x00\x00\x00', b'\x09\x00\x00\x00')
        ):
            # NFS5 track sky settings GameData/Track/Sky/<track>.bin
            from resources.eac.maps.nfs5_sky import Nfs5SkyBin

            return Nfs5SkyBin
        elif _file_or_archive_item_name(file_path).lower().endswith('.tpg'):
            # NFS5 car texture pages and body styles GameData/CarModel/<car>.tpg, FEData/Models/<model>.tpg
            from resources.eac.nfs5_ini import Nfs5TexturePages

            return Nfs5TexturePages
        elif _file_or_archive_item_name(file_path).lower() == 'packages.ini':
            # NFS5 stripe packages GameData/CarModel/packages.ini
            from resources.eac.nfs5_ini import Nfs5StripePackages

            return Nfs5StripePackages
        elif (
            length == 328
            and file_path.lower().endswith('.sim')
            and '/SIMULATION/CARDATA/' in file_path.replace('\\', '/').upper()
        ):
            # NFS5 car physics GameData/Simulation/CarData/<spec>.sim
            from resources.eac.car_specs import Nfs5CarPhysics

            return Nfs5CarPhysics
        elif length == 304 and file_path.lower().endswith('.ais'):
            # NFS5 car AI GameData/Simulation/AICarData/<ai>.ais
            from resources.eac.car_specs import Nfs5CarAi

            return Nfs5CarAi
        elif length in (88, 108, 508, 2020) and _nfs5_ai_file_class(file_path, length):
            # NFS5 AI data GameData/Simulation/AI/prsonal.bin, SCRIPTS.BIN, GLUE.BIN, hhglue.bin, TRAFCFG.DAT
            return _nfs5_ai_file_class(file_path, length)
        elif (
            length is not None
            and length >= 4
            and (length - 4) % 8 == 0
            and _file_or_archive_item_name(file_path).lower().endswith('.lsp')
        ):
            # NFS5 AI racing line GameData/Track/racer/work/<track><reverse>.lsp
            from resources.eac.nfs5_ai import Nfs5AiRacingLine

            return Nfs5AiRacingLine
        elif length and length % 0x168 == 0 and _file_or_archive_item_name(file_path).lower() == 'nfs5.prt':
            # NFS5 car parts FEData/Data/nfs5.prt
            from resources.eac.car_specs import Nfs5CarParts

            return Nfs5CarParts
        elif length and length % 0x670 == 0 and _file_or_archive_item_name(file_path).lower() == 'nfs5.car':
            # NFS5 car database FEData/Data/nfs5.car
            from resources.eac.car_specs import Nfs5Cars

            return Nfs5Cars
        elif length and length % 0xF0 == 0 and _file_or_archive_item_name(file_path).lower() == 'nfs5.fac':
            # NFS5 Factory Driver missions FEData/Data/nfs5.fac
            from resources.eac.nfs5_career import Nfs5FactoryMissions

            return Nfs5FactoryMissions
        elif length and length % 0xD40 == 0 and _file_or_archive_item_name(file_path).lower() == 'nfs5.trn':
            # NFS5 Evolution tournaments FEData/Data/nfs5.trn
            from resources.eac.nfs5_career import Nfs5Tournaments

            return Nfs5Tournaments
        elif length and length % 0x2C == 0 and _file_or_archive_item_name(file_path).lower() == 'nfs5.per':
            # NFS5 AI personalities FEData/Data/nfs5.per
            from resources.eac.nfs5_career import Nfs5Personalities

            return Nfs5Personalities
        elif length is not None and file_path.lower().endswith('.jnc'):
            # NFS5 track junction weights GameData/Track/<track>.jnc
            from resources.eac.maps.nfs5 import Nfs5Junctions, is_nfs5_junctions_size

            if is_nfs5_junctions_size(length):
                return Nfs5Junctions
        elif length and _file_or_archive_item_name(file_path).lower() == 'flare.dat':
            # NFS5 light flares GameData/Render/flare.dat
            from resources.eac.maps.nfs5 import Nfs5Flares, is_nfs5_flares_size

            if is_nfs5_flares_size(length):
                return Nfs5Flares
        elif length is not None and file_path.lower().endswith('.edg'):
            # NFS5 track wall edges GameData/Track/<track>.edg
            from resources.eac.maps.nfs5 import Nfs5WallEdges, is_nfs5_wall_edges_size

            if is_nfs5_wall_edges_size(length):
                return Nfs5WallEdges
        elif length is not None and file_path.lower().endswith('.scn'):
            # NFS5 track scenes GameData/Track/<track>*.scn (text)
            from resources.eac.maps.nfs5 import Nfs5TrackScene

            return Nfs5TrackScene
        elif file_path.upper().endswith('.RPL'):
            from resources.eac.replays import TnfsReplay

            return TnfsReplay
        elif file_path.upper().endswith('.RPY'):
            # NFS2 SE replay.rpy
            from resources.eac.replays import Nfs2Replay

            return Nfs2Replay
        elif file_path.upper().endswith('.GEO'):
            from resources.eac.geometries import GeoGeometry

            return GeoGeometry
        elif file_path.upper().endswith('.TGA'):
            from resources.common.bitmaps import TargaImage

            return TargaImage
        elif file_path.upper().endswith('.ART') and _is_fce_art_textures(buffer, length):
            # texture pages of an FCE model (NFS3 GameData/Render/PC, NFS4 Data/GameArt)
            from resources.eac.geometries import FceArtTextures

            return FceArtTextures
        elif file_path.upper().endswith('.FCE'):
            # FCE4 (NFS4) starts with version number, FCE3 (NFS3) doesn't have it
            if header_bytes in [b'\x14\x10\x10\x00', b'\x15\x10\x10\x00']:
                from resources.eac.geometries import Fce4Geometry

                return Fce4Geometry
            else:
                from resources.eac.geometries import Fce3Geometry

                return Fce3Geometry
        elif length is not None and length % 4 == 0 and _file_or_archive_item_name(file_path).upper() == 'SIMHTS.DAT':
            # NFS3 track slice ceiling heights GameData/Tracks/TRK<nnn>/SIMHTS.DAT
            from resources.eac.maps.nfs3 import Nfs3SimHeights

            return Nfs3SimHeights
        elif (
            length is not None
            and _file_or_archive_item_name(file_path).upper() in ('SPEEDSF.BIN', 'SPEEDSR.BIN')
            and _is_nfs3_speeds_file_size(length)
        ):
            # NFS3 AI speeds and lanes GameData/Tracks/TRK<nnn>/SPEEDSF.BIN (SPEEDSR.BIN reversed)
            from resources.eac.maps.nfs3 import Nfs3SpeedsFile

            return Nfs3SpeedsFile
        elif (
            length is not None
            and length % 4 == 0
            and _file_or_archive_item_name(file_path).lower() == 'heights.sim'
            and '/DATA/TRACKS/' in '/' + file_path.replace('\\', '/').upper()
        ):
            # NFS4 track slice ceiling heights Data/Tracks/<track>/heights.sim
            from resources.eac.maps.nfs4 import Nfs4HeightsSim

            return Nfs4HeightsSim
        elif (
            length is not None
            and _file_or_archive_item_name(file_path).lower() in ('spdfa.bin', 'spdra.bin', 'spdb.bin')
            and '/DATA/TRACKS/' in '/' + file_path.replace('\\', '/').upper()
            and _is_nfs4_speed_file_size(length)
        ):
            # NFS4 AI line Data/Tracks/<track>/spdFA.bin (spdRA.bin reversed; France's spdB.bin unused)
            from resources.eac.maps.nfs4 import Nfs4SpeedFile

            return Nfs4SpeedFile
        elif (
            file_path.upper().endswith('.CAN')
            and length is not None
            and length >= 8
            and length == 8 + 20 * int.from_bytes(_peek(buffer, 8)[4:6], 'little')
        ):
            # NFS3 animation path TR<nn><k>.CAN, NFS4 Tr<nn>.can / Tr00a.can (NFS2 and NFS2 SE .CAN files have the
            # same layout)
            from resources.eac.maps.nfs3 import Nfs3CanAnimation

            return Nfs3CanAnimation
        elif file_path.lower().endswith('aipaths.dat'):
            from resources.eac.maps.nfs6 import Nfs6AiPaths

            return Nfs6AiPaths
        elif file_path.upper().endswith('.FRD'):
            if length is not None and length >= 36:
                pos = buffer.tell()
                try:
                    buffer.seek(pos + 28)
                    n_blocks = int.from_bytes(buffer.read(4), 'little', signed=False) + 1
                    hs_magic = int.from_bytes(buffer.read(4), 'little', signed=True)
                    if 1 < n_blocks <= 500 and (hs_magic + 7) // 8 == n_blocks:
                        from resources.eac.maps.nfs4 import Nfs4FrdMap

                        return Nfs4FrdMap
                finally:
                    buffer.seek(pos)
            from resources.eac.maps.nfs3 import FrdMap

            return FrdMap
    if header_str:
        if header_str in [' raC', 'karT']:
            from resources.eac.geometries import CrpGeometry

            return CrpGeometry
        elif file_path and header_str == '#ver' and file_path.endswith('INFO'):
            from resources.eac.misc import DashDeclarationFile

            return DashDeclarationFile
        elif header_str == 'CRDl':
            # NFS HP2 PC engine sound tables, items of audio/sfx/cartable.viv (Cars/cartable.viv: an unread copy)
            from resources.eac.nfs6_car_specs import Nfs6EngineAudioTable

            return Nfs6EngineAudioTable
        elif header_str == 'BNKl':
            from resources.eac.archives import EaSoundBank

            return EaSoundBank
        elif header_str == 'BXSP':
            # PSX TNFS sound bank header Z<bank>.VH
            from resources.eac.psx_audios import TnfsPsxPatchBank

            return TnfsPsxPatchBank
        elif header_str == 'Bgav':
            # PSX TNFS sound bank samples Z<bank>.VB
            from resources.eac.psx_audios import TnfsPsxVagBank

            return TnfsPsxVagBank
        elif header_str == 'VAGp':
            # a PlayStation SPU ADPCM sample (ZSFXLEVL.VAG of the Japanese PSX TNFS)
            from resources.eac.psx_audios import TnfsPsxVagSample

            return TnfsPsxVagSample
        elif header_str == '1SNh':
            from resources.eac.audios import AsfAudio

            return AsfAudio
        elif header_str == 'SCHl' and _is_ea_audio_stream(buffer, length):
            from resources.eac.audios import EaAudioStreams

            return EaAudioStreams
        elif header_str == 'PFDx':
            from resources.eac.audios import EaMusicMap

            return EaMusicMap
        elif header_str in ['kVGT', 'SCHl']:
            from resources.eac.videos import FfmpegSupportedVideo

            return FfmpegSupportedVideo
        elif header_str == 'SHPI':
            from resources.eac.archives import ShpiBlock

            return ShpiBlock
        elif header_str == 'SHPP':
            from resources.eac.archives import ShppBlock

            return ShppBlock
        elif header_str == 'wwww':
            from resources.eac.archives import WwwwBlock

            return WwwwBlock
        elif header_str in [
            'FNTF',
            'FNTP',
            'FNTS',
            'FNTX',
            'FNTM',
            'FNTG',
            'FNTA',
            'FntF',
            'FntP',
            'FntS',
            'FntX',
            'FntM',
            'FntG',
            'FntA',
        ]:
            from resources.eac.fonts import FfnFont

            return FfnFont
        elif header_str == 'ORIP':
            from resources.eac.geometries import OripGeometry

            return OripGeometry
        elif header_str == 'ORIX':
            if _peek(buffer, 12)[8:12] == (800).to_bytes(4, 'big'):
                # Sega Saturn (Over Drivin' GT-R): big-endian
                from resources.eac.geometries import TnfsSaturnOrixGeometry

                return TnfsSaturnOrixGeometry
            from resources.eac.geometries import OrixGeometry

            return OrixGeometry
        elif header_str == 'EACS':
            from resources.eac.audios import EacsAudioFile

            return EacsAudioFile
        elif header_str == 'BIGF':
            from resources.eac.archives import BigfBlock

            return BigfBlock
        elif header_str == 'TRAC':
            from resources.eac.maps import TrkMap

            return TrkMap
        elif header_str == 'COLL':
            from resources.eac.maps.nfs_common import MapColFile, Nfs3MapColFile, is_nfs3_col_file

            return Nfs3MapColFile if is_nfs3_col_file(buffer) else MapColFile
        elif header_str == '\x7fELF':
            from resources.eac.geometries.nfs6 import EaglModel

            return EaglModel
        elif header_str == 'JDLZ':
            from resources.blackbox.archives import NfsuJdlzCompressedBlock

            return NfsuJdlzCompressedBlock
        elif header_str == 'COMP' and (length is None or int.from_bytes(_peek(buffer, 16)[12:16], 'little') == length):
            # the compressed length must be the file's: NFSHP2/ZZDATA.BIN of the PS2 disc starts with a COMP file
            from resources.blackbox.archives import Nfs6Ps2CompressedBlock

            return Nfs6Ps2CompressedBlock
    try:
        resource_id = header_bytes[0]
        if resource_id in [0x22, 0x24, 0x29, 0x2A, 0x2D]:
            from resources.eac.bitmaps import EacPalette

            return EacPalette
        elif resource_id in [0x40, 0x6D, 0x78, 0x79, 0x7A, 0x7B, 0x7E, 0x7F, 0x7D, 0x60, 0x61, 0x62]:
            from resources.eac.bitmaps import EacImage

            return EacImage
        # TODO PIXEL_PAL4_PSP https://bitbucket.org/fifam/otools/src/master/OTools/Fsh/Fsh.h
        # elif resource_id == 0x5C:
        #     pass
        # TODO PIXEL_P32_PSP https://bitbucket.org/fifam/otools/src/master/OTools/Fsh/Fsh.h
        # elif resource_id == 0x3B:
        #     pass
        # TODO PIXEL_4444_PSP https://bitbucket.org/fifam/otools/src/master/OTools/Fsh/Fsh.h
        # elif resource_id == 0x59:
        #     pass
        # TODO PIXEL_PAL8_PSP https://bitbucket.org/fifam/otools/src/master/OTools/Fsh/Fsh.h
        # elif resource_id == 0x5D:
        #     pass
        # TODO Bitmap24Bit6666
        # elif resource_id == 0x66:
        #     pass
        # TODO Bitmap16Bit484
        # elif resource_id == 0x68:
        #     pass
        # TODO Bitmap32Bit1010102
        # elif resource_id == 0x6A:
        #     pass
        elif header_bytes[:2] == b'\xc0\xfb':
            # EA's compact BIGF, "C0FB" (not a compression algorithm)
            from resources.eac.archives import C0fbBlock

            return C0fbBlock
        elif header_bytes[1] == 0xFB:
            from resources.eac.archives import EacCompressedBlock

            return EacCompressedBlock
        elif resource_id == 0x11:
            if _ends_with_crc_footer(buffer, length):
                if _file_or_archive_item_name(file_path or '').upper().startswith('Z'):
                    # the PlayStation games' `Z<track>.TRI`
                    from resources.eac.maps import TnfsPsxTriMap

                    return TnfsPsxTriMap
                # a PC TRI with the footer (TNFS SE's AL22.TRI)
                from resources.eac.maps import TriMapWithCrcFooter

                return TriMapWithCrcFooter
            from resources.eac.maps import TriMap

            return TriMap
        elif (
            header_bytes[0] == 0x00
            and header_bytes[1] == 0x40
            and header_bytes[2] == 0x13
            and header_bytes[3] == 0x80
            and not _is_nfsu_bundle_of_geometry(buffer, length)
        ):
            from resources.blackbox.geometries.nfsu import NfsuBinGeometry

            return NfsuBinGeometry

    except IndexError:
        pass
    if (
        file_path
        and length is not None
        and length >= 8
        and (file_path.upper().endswith(('.BUN', '.BIN')) or '.LZC' in file_path.upper())
    ):
        from resources.blackbox.chunks import walk_nfsu_chunk_ids

        chunk_ids = walk_nfsu_chunk_ids(buffer, length)
        if chunk_ids:
            from resources.blackbox.maps.nfs6_ps2 import (
                is_nfs6_ps2_bundle,
                is_nfs6_ps2_car_bundle,
                is_nfs6_ps2_model_bundle,
                is_nfs6_ps2_track_bundle,
            )

            if is_nfs6_ps2_bundle(chunk_ids):
                if is_nfs6_ps2_track_bundle(chunk_ids):
                    from resources.blackbox.maps.nfs6_ps2 import Nfs6Ps2TrackBundle

                    return Nfs6Ps2TrackBundle
                if is_nfs6_ps2_car_bundle(chunk_ids):
                    from resources.blackbox.maps.nfs6_ps2 import Nfs6Ps2CarGeometry

                    return Nfs6Ps2CarGeometry
                if is_nfs6_ps2_model_bundle(chunk_ids):
                    from resources.blackbox.maps.nfs6_ps2 import Nfs6Ps2ModelBundle

                    return Nfs6Ps2ModelBundle
                from resources.blackbox.maps.nfs6_ps2 import Nfs6Ps2ChunkBundle

                return Nfs6Ps2ChunkBundle
            # streaming sections table and road network (0x0003B800): NFSMW location bundle
            if 0x00034110 in chunk_ids and 0x0003B800 in chunk_ids:
                from resources.blackbox.maps.nfsu import NfsmwLocationBundle

                return NfsmwLocationBundle
            # streaming sections table without a road network: NFSU2 location bundle
            if 0x00034110 in chunk_ids:
                from resources.blackbox.maps.nfsu import Nfsu2LocationBundle

                return Nfsu2LocationBundle
            # streaming sections table: NFSU race bundle
            if 0x00034107 in chunk_ids:
                from resources.blackbox.maps.nfsu import NfsuTrackBundle

                return NfsuTrackBundle
            # sceneries: a world's stream file; geometry packs: a bundle of models
            if 0x80034100 in chunk_ids:
                from resources.blackbox.maps.nfsu import NfsuStreamBundle

                return NfsuStreamBundle
            if 0x80134000 in chunk_ids:
                from resources.blackbox.maps.nfsu import NfsuModelBundle

                return NfsuModelBundle
            from resources.blackbox.maps.nfsu import NfsuChunkBundle

            return NfsuChunkBundle
    if length is not None and length >= 18:
        buffer_pos = buffer.tell()
        try:
            buffer.seek(length - 18, SEEK_CUR)
            if buffer.read(16).decode('utf-8') == 'TRUEVISION-XFILE':
                from resources.common.bitmaps import TargaImage

                return TargaImage
        except Exception:
            pass
        finally:
            buffer.seek(buffer_pos)
    return None


# the folders the games keep the files of the formats `_find_block_class` recognises there only, by block class name
# (the NFS HP2 PC car INI files: `nfs6_car_ini_class`)
_GAME_FOLDERS = {
    'Nfs4TrackIni': 'Data/Tracks/Track',
    'Nfs4HeightsSim': 'Data/Tracks/Track',
    'Nfs4SpeedFile': 'Data/Tracks/Track',
    'Nfs5SkyBin': 'GameData/Track/Sky',
    'Nfs5CarPhysics': 'GameData/Simulation/CarData',
    'Nfs6DrvPathIni': 'tracks/Location/level00',
    'Nfs6LevelData': 'tracks/Location/level00',
}


def game_folder_path(file_path: str, block_class_name: str) -> Optional[str]:
    """`file_path` moved into the folder its game keeps the files of the format `block_class_name` in, for a format the
    loader recognises there only: a made-up path for `probe_block_class`, which reads the folder from it and the bytes
    from the file (a linked file copied out of the game's folders with its track or car, `library/linked_files.py`);
    None for a format the loader recognises in any folder"""
    name = file_path.replace('\\', '/').rsplit('/', 1)[-1]
    folder = _GAME_FOLDERS.get(block_class_name)
    if folder is None and block_class_name.startswith('Nfs6') and name.lower().endswith('.ini'):
        for cars_folder in ('Cars/Car', 'Cars'):
            block = _nfs6_car_ini_class(f'/{cars_folder}/{name}')
            if block is not None and block.__name__ == block_class_name:
                return f'/{cars_folder}/{name}'
    return f'/{folder}/{name}' if folder else None


# files outside their game's folders read as a format the loader recognises there only: absolute path -> the path in
# the game's folders probed as (`game_folder_path`), the linked files taken so (`library/linked_files.py`)
_game_folder_paths: dict = {}


def read_as_in_game_folder(file_path: str, probed_as: str):
    """Makes `require_file` read the file `file_path` as if it were at `probed_as` (`game_folder_path`)"""
    _game_folder_paths[os.path.abspath(file_path)] = probed_as


def probe_block_class(
    binary_file: [BufferedReader, BytesIO], file_path: str = None, length=None, resources_to_pick=None
):
    block_class = _find_block_class(binary_file, file_path, length)
    if block_class and (not resources_to_pick or block_class in resources_to_pick):
        return block_class
    raise NotImplementedError('Don`t have parser for such resource')


def require_resource(id: str) -> Tuple[Tuple[str, 'DataBlock', dict], Tuple[str, 'DataBlock', dict]]:
    file_path = id_to_path(id)
    (file_id, block, data) = require_file(file_path)
    if not data:
        return (id, None, None), (file_id, None, None)
    if file_id == id:
        return (file_id, block, data), (file_id, block, data)
    resource_path = [x for x in split_id(id)[1].split('/') if x]
    (res_block, res) = (block, data)
    for key in resource_path:
        (res_block, res) = res_block.get_child_block_with_data(res, key)
        res_block = _unwrap_present_optional(res_block, res)
    return (id, res_block, res), (file_id, block, data)


def require_resource_as(id: str, block_class: type) -> Optional[Tuple[str, 'DataBlock', dict]]:
    """(id, block, data) of the resource `id` as a `block_class` block: the resource itself, or the data its delegates
    hold (a compressed file's), followed down to one; None when there is none"""
    (id, block, data), _ = require_resource(id)
    while not isinstance(block, block_class) and isinstance(data, dict) and 'choice_index' in data:
        (id, block, data), _ = require_resource(join_id(id, 'data'))
    return (id, block, data) if isinstance(block, block_class) else None


def _unwrap_present_optional(res_block: 'DataBlock', res) -> 'DataBlock':
    # Unlike DelegateBlock, an OptionalBlock/TrailingOptionalBlock doesn't wrap its child's data in
    # a dedicated "data" field the frontend steps through - a present field's id and value are
    # indistinguishable from its child's. So an id resolving to the wrapper itself, with the field
    # actually present, really means the child: redirect there, since the wrapper doesn't carry the
    # child's own read/write/action behavior (e.g. action_* methods used by run_custom_action).
    # This is applied after every path segment (not only the last), so an optional field in the
    # middle of a path (e.g. "a/opt_field/b") still resolves "b" against the actual child block.
    # A `TrailingOptionalBlock` that's absent (`res is None`) is left alone - there's no child data
    # to redirect to, and callers like `get_trailing_optional_field_data` rely on seeing the wrapper
    # itself to offer the GUI's presence checkbox.
    while isinstance(res_block, OptionalBlock) and res is not None:
        res_block = res_block.child
    return res_block


# not shared between processes: in most cases if file requires another resource, it is in the same file, or it
# requires one external file multiple times. It will be more time-consuming to serialize/deserialize it for sharing
# between processes than load some file multiple times. + we avoid potential memory leaks
#
# Bounded: holds at most "file_cache_size" (General settings) files, least recently required ones are dropped first.
# Pinned files (`pin_file`, the file open in the GUI, which holds references into its tree) are never dropped.

# TODO use root_ctx instead?
files_cache: 'OrderedDict[str, Tuple[DataBlock, dict]]' = OrderedDict()
pinned_files: Set[str] = set()


def _file_cache_size() -> int:
    import config

    return max(1, int(config.general_config().file_cache_size))


def pin_file(path: str):
    """Keeps the file in the cache whatever amount of other files is required later (the file open in the GUI)"""
    pinned_files.add(path_to_name(path))


def unpin_file(path: str):
    pinned_files.discard(path_to_name(path))


def _drop_cached_file(name: str, close_source: bool):
    from library.lazy import close_file_source, release_file_source

    (close_file_source if close_source else release_file_source)(id_to_path(name))
    files_cache.pop(name, None)
    if name in DataBlock.root_read_ctx.children:
        del DataBlock.root_read_ctx.children[name]


def _evict_files_cache():
    """Drops least recently required files over the cache size, never the one just read (with the pinned files filling
    the cache, it stays until the next file is read: its reader's edits of it are kept). Their lazy parts stay
    readable by whoever still holds the tree (the file is just not shared anymore)"""
    limit = _file_cache_size()
    newest = next(reversed(files_cache), None)
    for name in list(files_cache.keys()):
        if len(files_cache) <= limit:
            break
        if name not in pinned_files and name != newest:
            _drop_cached_file(name, close_source=False)


def clear_file_cache(path: str):
    """Forgets the file: it is read again on the next `require_file`, and unloaded lazy parts of the old tree can't
    be read anymore (the file is about to be overwritten, or is closed)"""
    unpin_file(path)
    _drop_cached_file(path_to_name(path), close_source=True)


def refuse_open_file(path: str):
    """Raises when the file is open in a tab of the GUI (or holds changes): a write of it besides the tab's own save
    would lose them, or leave the tab showing other data than the disk"""
    if path_to_name(path) in pinned_files:
        raise Exception(f'{path} is open in a tab: close it first')


def refuse_open_files(paths: Iterable[str]):
    """`refuse_open_file` of every file a save writes, before it writes any: a save refused writes none of them"""
    for path in paths:
        refuse_open_file(path)


def write_game_file(path: str, data: bytes):
    """Writes a game file besides the one the GUI saves ("Save as race / track"), never one open in a tab: its cached
    tree dropped first (its unloaded parts read the file)"""
    import logging
    from library.lazy import close_file_source

    refuse_open_file(path)
    clear_file_cache(path)
    close_file_source(path)
    with open(path, 'wb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    logging.getLogger(__name__).info('Saved %s (%d bytes)', path, len(data))


def copy_game_file(source: str, target: str):
    """Copies a game file to another one ("Save as race / track": a race's textures), never over one open in a tab. A
    source open in a tab is copied as it is in memory, with its unsaved changes"""
    import shutil

    if path_to_name(source) in pinned_files:
        _, block, data = require_file(source)
        write_game_file(target, block.pack(data))
        return
    refuse_open_file(target)
    from library.lazy import close_file_source

    clear_file_cache(target)
    close_file_source(target)
    shutil.copyfile(source, target)


def require_file(path: str, lazy: bool = None) -> Tuple[str, 'DataBlock', dict]:
    """Parsed file from cache, or read now. With `lazy` (default: "lazy_loading" setting) archive entries and chunks
    are read as unloaded parts, which are parsed on first access, see library/lazy.py. With `lazy=False` all of them
    are loaded, also when the file is in cache already"""
    from library.lazy import LOAD_LOCK, load_all, open_file_source

    if lazy is None:
        import config

        lazy = config.general_config().lazy_loading
    name = path_to_name(path)
    with LOAD_LOCK:
        (block, data) = files_cache.get(name, (None, None))
        if block is not None:
            files_cache.move_to_end(name)
            if not lazy:
                load_all(data)
        else:
            with open(path, 'rb', buffering=100 * 1024 * 1024) as bdata:
                file_size = getsize(path)
                block_class = probe_block_class(bdata, _game_folder_paths.get(os.path.abspath(path), path), file_size)
                block = block_class()
                if lazy:
                    open_file_source(path)
                DataBlock.root_read_ctx.buffer = bdata
                DataBlock.root_read_ctx.read_start_offset = 0
                DataBlock.root_read_ctx.read_bytes_amount = file_size
                DataBlock.root_read_ctx.lazy = lazy
                try:
                    data = block.unpack(DataBlock.root_read_ctx, name=name, read_bytes_amount=file_size)
                finally:
                    DataBlock.root_read_ctx.lazy = False
                files_cache[name] = (block, data)
                _evict_files_cache()
    return name, block, data
