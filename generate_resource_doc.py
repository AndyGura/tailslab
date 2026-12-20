import re
from datetime import datetime, timezone

from library.read_blocks import (
    CompoundBlock,
    ArrayBlock,
    DataBlock,
    DelegateBlock,
    Padding,
    EnumLookupDelegateBlock,
    LengthPrefixedArrayBlock,
    OptionalBlock,
)
from library.read_blocks.strings import LengthPrefixedUtf8Block, UTF8Block
from library.utils.docs import add_doc_numbers
from resources import eac, blackbox
from resources.eac import psx as eac_psx, psx_audios as eac_psx_audios, psx_bitmaps as eac_psx_bitmaps
from resources.eac import tnfs_saturn as eac_tnfs_saturn
from resources.common import audios as common_audios
from resources.common import bitmaps as common_bitmaps
from resources.eac import horizons as eac_horizons
from resources.eac import field_descriptions as eac_field_descriptions
from resources.eac import fedata as eac_fedata
from resources.eac import nfs5_career as eac_nfs5_career
from resources.eac import nfs5_ai as eac_nfs5_ai
from resources.eac import nfs5_ini as eac_nfs5_ini
from resources.blackbox.bitmaps import nfsu as blackbox_bitmaps_nfsu
from resources.blackbox.maps import nfsu as blackbox_maps_nfsu
from resources.blackbox.maps import nfsu2 as blackbox_maps_nfsu2
from resources.blackbox.maps import nfs6_ps2 as blackbox_maps_nfs6_ps2
from resources.eac import nfs6_car_specs
from resources.eac.maps import nfs6 as eac_maps_nfs6
from resources.eac import ini as eac_ini
from resources.blackbox.maps import nfsmw as blackbox_maps_nfsmw
from resources.blackbox.bitmaps import nfs6_ps2 as blackbox_bitmaps_nfs6_ps2
from resources.blackbox.geometries import nfs6_ps2 as blackbox_geometries_nfs6_ps2
from resources.blackbox.audios import nfs6_ps2 as blackbox_audios_nfs6_ps2
from resources.blackbox.geometries import nfsu as blackbox_geometries_nfsu
from resources.blackbox import nfsu_cars as blackbox_nfsu_cars
from resources.blackbox import archives as blackbox_archives


def render_value_doc_str(value: str) -> str:
    return str(value).replace('*', '\\*')


def render_type(instance: DataBlock, possible_blocks_filter=None) -> str:
    schema = instance.schema
    if isinstance(instance, DelegateBlock):
        possible_blocks = [
            x
            for x in instance.possible_blocks
            if (
                not possible_blocks_filter
                or x.__class__ in possible_blocks_filter
                or (not isinstance(x, CompoundBlock) or x.schema['inline_description'])
            )
        ]
        if isinstance(instance, EnumLookupDelegateBlock):
            description = f'Type according to enum `{instance.enum_field}`:<br/>'
        else:
            description = f'One of types:<br/>'
        return description + '<br/>'.join(['- ' + render_type(x, possible_blocks_filter) for x in possible_blocks])
    if not isinstance(instance, CompoundBlock) or schema['inline_description']:
        descr = schema['block_description']
        if isinstance(instance, OptionalBlock):
            return f'Optional (if {schema["criteria"]}): {render_type(instance.child, possible_blocks_filter)}'
        if isinstance(instance, ArrayBlock):
            if isinstance(instance, LengthPrefixedArrayBlock) or isinstance(instance, LengthPrefixedUtf8Block):
                descr += f'<br/>Length field type: {instance.length_block.schema["block_description"]}'
            if getattr(instance.child, 'is_text_value', False):
                pass  # a number of a text line (NFS3 carp.txt): no byte size
            elif not isinstance(instance.child, CompoundBlock) or instance.child.schema['inline_description']:
                size = render_value_doc_str(instance.child.size_doc_str)
                descr += f'<br/>Item size: {size} ' + ('byte' if size == '1' else 'bytes')
            descr += f'<br/>Item type: {render_type(instance.child, possible_blocks_filter)}'
        return descr
    name = instance.__class__.__name__.replace('Resource', '')
    if possible_blocks_filter and instance.__class__ not in possible_blocks_filter:
        print(f'WARNING: Block class {instance.__class__.__name__} is referenced but not presented in the file')
    return f'[{name}](#{name.lower()})'


def render_description(extras):
    description = extras.get('description', 'Unknown purpose' if extras.get('is_unknown') else '-')
    # find parts in description like "<br/>- [GeoGeometry](#geogeometry), a note" and filter them with
    # possible_blocks_filter, the note included
    if possible_blocks_filter:
        possible_block_class_names = [x.__name__.replace('Resource', '') for x in possible_blocks_filter]
        block_ref_pattern = re.compile(r'<br/>\s*-\s*\[([A-Za-z0-9_]+)\]\(#.*?\)[^<]*')

        def remove_if_filtered_out(match):
            if match.group(1) not in possible_block_class_names:
                return ''
            return match.group(0)

        return block_ref_pattern.sub(remove_if_filtered_out, description)
    return description


EXPORT_RESOURCES = {
    'tnfsse': {
        'file_name': 'TNFS_SE.md',
        'title': 'The Need for Speed: Special Edition (TNFS SE, PC) file specs',
        'file_list': f"""**\\*INFO** track settings with unknown purpose. That's a plain text file with some values, no problem to edit manually

**\\*.AS4**, **\\*.ASF**, **\\*.EAS** audio + loop settings. {render_type(eac.audios.AsfAudio())}

**\\*.BNK** sound bank. {render_type(eac.archives.SoundBank())}

**\\*.CFM** car 3D model. {render_type(eac.archives.WwwwBlock())} with 4 entries:
- {render_type(eac.geometries.OripGeometry())} high-poly 3D model
- {render_type(eac.archives.ShpiBlock())} textures for high-poly model
- {render_type(eac.geometries.OripGeometry())} low-poly 3D model
- {render_type(eac.archives.ShpiBlock())} textures for low-poly model

**\\*.FAM** track textures, props, skybox. {render_type(eac.archives.WwwwBlock())} with 4 entries:
- {render_type(eac.archives.WwwwBlock())} (background) contains few {render_type(eac.archives.ShpiBlock())} items, terrain textures
- {render_type(eac.archives.WwwwBlock())} (foreground) contains few {render_type(eac.archives.ShpiBlock())} items, prop textures
- {render_type(eac.archives.ShpiBlock())} (skybox) contains horizon texture
- {render_type(eac.archives.WwwwBlock())} (props) contains a series of consecutive {render_type(eac.geometries.OripGeometry())} + {render_type(eac.archives.ShpiBlock())} items, 3D props

**\\*.FFN** bitmap font. {render_type(eac.fonts.FfnFont())}

**\\*.FSH** image archive. {render_type(eac.archives.ShpiBlock())}

**\\*.PBS** player car physics. {render_type(eac.car_specs.PlayerCarPhysics())}, [compressed](eac_compressions.md)

**\\*.PDN** car AI and crash body. {render_type(eac.car_specs.CarAiAndCrashBody())}, [compressed](eac_compressions.md)

**\\*.QFS** image archive. {render_type(eac.archives.ShpiBlock())}, [compressed](eac_compressions.md)

**\\*.RPL** race replay, car states and controls. {render_type(eac.replays.TnfsReplay())}

**\\*.TGV** video, I just use ffmpeg to convert it

**\\*.TRI** track path, terrain geometry, prop positions, various track properties, used by physics engine, camera work etc. {render_type(eac.maps.TriMap())}. `SIMDATA/MISC/AL22.TRI` is one followed by the CRC footer of the PlayStation files ([PsxCrcFooter](TNFS_PSX.md#psxcrcfooter))

**GAMEDATA\\CONFIG\\CONFIG.DAT** Player name, best times, whether warrior car unlocked etc. {render_type(eac.configs.TnfsConfigDat())}""",
        'blocks': {
            'Archives': [
                eac.archives.ShpiBlock(),
                eac.archives.WwwwBlock(),
                eac.archives.SoundBank(),
            ],
            'Geometries': [
                eac.geometries.OripGeometry(),
                eac.geometries.OripPolygon(),
                eac.geometries.OripMaterial(),
                eac.geometries.OripMorph(),
                eac.geometries.OripPartition(),
            ],
            'Maps': [
                eac.maps.TriMap(),
                eac.maps.RoadSplinePoint(),
                eac.maps.PropDescr(),
                eac.maps.MapProp(),
                eac.maps.TerrainEntry(),
                eac.maps.AIEntry(),
                eac.maps.ModelPropDescrData(),
                eac.maps.BitmapPropDescrData(),
                eac.maps.TwoSidedBitmapPropDescrData(),
            ],
            'Physics': [
                eac.car_specs.PlayerCarPhysics(),
                eac.car_specs.CarAiAndCrashBody(),
            ],
            'Images': [
                eac.bitmaps.EacImage(),
                eac.bitmaps.EacPalette(),
                eac.bitmaps.ShpiHotSpots(),
                eac.bitmaps.ShpiText(),
            ],
            'Fonts': [
                eac.fonts.FfnFont(),
                eac.fonts.GlyphDefinition(),
                eac.fonts.KerningItem(),
            ],
            'Audio': [
                eac.audios.AsfAudio(),
                eac.audios.EacsAudioFile(),
                eac.audios.SoundBankHeaderEntry(),
                eac.audios.EacsAudioHeader(),
            ],
            'Replays': [
                eac.replays.TnfsReplay(),
                eac.replays.TnfsReplaySetup(),
                eac.replays.TnfsReplayPlayer(),
                eac.replays.TnfsReplayHighlights(),
                eac.replays.TnfsReplayHighlightClip(),
                eac.replays.TnfsReplayRecording(),
                eac.replays.TnfsReplayPlayerFrame(),
                eac.replays.TnfsReplayOtherFrame(),
                eac.replays.TnfsReplayCarState(),
                eac.replays.TnfsReplayCollisionData(),
                eac.replays.TnfsReplayWorldState(),
                eac.replays.TnfsReplayWorldKeyframe(),
                eac.replays.TnfsReplayStats(),
            ],
            'Misc': [
                eac.configs.TnfsConfigDat(),
                eac.configs.TrackStats(),
                eac.configs.BestRaceRecord(),
            ],
        },
    },
    'tnfs_3do': {
        'file_name': 'TNFS_3DO.md',
        'title': 'The Need for Speed (TNFS, 3DO) file specs',
        'file_list': f"""**DriveData/CarData/\\*.BigSpecsFam** player car physics. {render_type(eac.car_specs.Tnfs3doCarPhysics())}""",
        'blocks': {
            'Physics': [
                eac.car_specs.Tnfs3doCarPhysics(),
            ],
        },
    },
    'tnfs_psx': {
        'file_name': 'TNFS_PSX.md',
        'title': 'The Need for Speed (TNFS, PlayStation) file specs',
        'file_list': f"""File names on the disc (SLUS-00204) are upper case. Most files end with a CRC footer: {render_type(eac_psx.PsxCrcFooter())}

**\\*.PSH** image archive. {render_type(eac.archives.ShppBlock())}. `Z<track><A|B|C>.PSH` are the textures of a track at a time of day (A morning, B midday, C evening), with the horizon images `hrz0`..`hrz7` and `rhrz`; `ZG*.PSH` are German versions of some files. The converter writes the sky sphere texture `spherical.png` next to the PNGs of a track's textures, from the horizon images and the `.INF` file of the same name

**\\*.INF** horizon settings of a track at a time of day, plain text. {render_type(eac_psx.TnfsPsxHorizonInfo())}

**Z<track>.TRI** the track: the PC TRI ([TNFS_SE.md](TNFS_SE.md#trimap)) followed by a CRC footer, {render_type(eac.maps.TnfsPsxTriMap())}. Its textures are images of `Z<track><A|B|C>.PSH` of the time of day: the texture id i * 3 + v (v = 0, 1, 2: A, B, C) is the image `%02d%c0` (else `%02d%c1`), a prop bitmap of `resource_id` r the image `%02d00` of r / 4, `ga00` / `ga01` the fence textures after the last texture found (SLUS_002.04 0x80044e5c); in rally mode `Z<track>R.PSH` is read first, its images taking their places. A model prop of `resource_id` r is the item r of `Z<track>_POR.FAM`

**Z<track>_PSH.FAM** {render_type(eac.archives.WwwwBlock())} of {render_type(eac.archives.ShppBlock())} items. The CRC footer follows its last item

**Z<track>_POR.FAM** track props. {render_type(eac.archives.WwwwBlock())} of {render_type(eac.geometries.OrixGeometry())} items, the textures of each are the item of the same index of `Z<track>_PSH.FAM`. The CRC footer follows its last item

**Z<car>.VSM**, **Z<car>.WSM** car archive. {render_type(eac.archives.BigfBlock())} of the car's files, every one ending with its own CRC footer (counted in the item length): `<car>.pbs` player car physics, {render_type(eac.car_specs.PlayerCarPhysics())}, [compressed](eac_compressions.md) (QFS3; traffic and cop cars have a 16-byte placeholder `HI\\r\\n` + CRC footer instead), `<car>.pdn` car AI and crash body, {render_type(eac.car_specs.CarAiAndCrashBody())}, [compressed](eac_compressions.md), `<car>.por` / `<car>l.por` high-poly / low-poly 3D model, {render_type(eac.geometries.OrixGeometry())}, `<car>.psh` / `<car>l.psh` their textures, {render_type(eac.archives.ShppBlock())} (high-poly: pieces `J000`.., a few named ones like the wheels `tyr1`..`tyr4` and the shadow `shad`; low-poly: `frnt`, `rear`, `side`). Every car has a VSM; the 8 racers and the Warrior (`TRAFFC`) also have a WSM: the same `.pbs` / `.pdn`, the car in another color (red / yellow F512TR, black / purple LDIABL...; the Warrior's is identical), with slightly different models. The game loads the WSM for the racers in odd car slots (`tnfs_carobj` 0x80039604: slot < number of racers and odd), so a second car of the same model (the opponent in a head-to-head race, player 2 in split screen) looks different

**Over Drivin' Skyline Memorial**, the Japanese disc (SLPS-01024, executable SLPS_010.24): most files are the US disc's. Its 8 Nissan Skylines and the bonus car in the Warrior's slot (the Nissan R390, a model of its own) replace the US cars: KPGC (KPGC110), BCNR (R33, Skyline GT-R BCNR33), KHGC (KHGC211), EHR (HR31), KBNR (R32, Skyline GT-R BNR32), KDR (KDR30), PGC (PGC10), S54B (S54B), TRAFFC (R390), the names `ZSTATS.ENG` shows. Their car archives `Z<car>.VSM` / `Z<car>.WSM` and **SPEECH.VIV** are {render_type(eac.archives.C0fbBlock())} archives, the items in no particular order, mostly upper case (`KBNR.PBS`, `KBNRL.POR`, `bcnr.psh`), each ending with its own CRC footer, one more item in the car archives: `<car>.GRO` the Gouraud colours of the high-poly model, {render_type(eac_psx.TnfsPsxGouraudColors())}. The high-poly models have Gouraud-shaded polygons (bit 0x40 of `mapping` in [OrixPolygon](#orixpolygon)) and untextured windows, the tyre images are `Tir1`..`Tir4` (exported as `tyr1`..`tyr4`, the US names)

**Z<bank>.VH**, **Z<bank>.VB** sound bank: EA's PlayStation sound library format (not Sony's VAB), the patches {render_type(eac_psx_audios.TnfsPsxPatchBank())} and the samples {render_type(eac_psx_audios.TnfsPsxVagBank())}. Banks: `Z<car>` the player's car (sample ids 1 / 2 engine loops, 3 horn, 0x20 gear shift), `ZS<car>` the car in split screen (1, 2, 3 in one channel), `ZO<car>` the car as an opponent (0x41 horn, 0x43 / 0x45 engine), `ZCOLLISN` (`ZCOLLIS0` another version of it, which no executable names) the collision bank, `ZFRNTEND` the front end. On the Japanese disc 1, 2 and 3 of a car bank are a low, a mid and a high rpm layer of the engine and the player car has no horn; its `ZO<car>` banks are the US disc's (`ZOBCNR` = `ZODIABLO`...). The converter writes a folder per `.VB` with a WAV per sample id of its `.VH` at the rate the game plays it (car banks: `engine_on`, `engine_off`, `honk`, `gear`; the Japanese disc `engine_low`, `engine_mid`, `engine_high`, `gear`; other banks `0x<id>`)

**ZSFXLEVL.VAG** (Japanese disc) a sample of its own, {render_type(eac_psx_audios.TnfsPsxVagSample())} with a CRC footer""",
        'blocks': {
            'Archives': [
                eac.archives.ShppBlock(),
                eac.archives.WwwwBlock(),
                eac.archives.BigfBlock(),
                eac.archives.BigfItemDescriptionBlock(),
                eac.archives.C0fbBlock(),
                eac.archives.C0fbItemDescriptionBlock(),
            ],
            'Physics': [
                eac.car_specs.PlayerCarPhysics(),
                eac.car_specs.CarAiAndCrashBody(),
            ],
            'Geometries': [
                eac.geometries.OrixGeometry(),
                eac.geometries.OrixPolygonTexture(),
                eac.geometries.OrixPolygon(),
                eac.geometries.OripVertexUV(),
                eac.geometries.OrixMaterial(),
                eac.geometries.OripMorph(),
                eac.geometries.OripPartition(),
                eac.geometries.NamedIndex(),
            ],
            'Images': [
                eac_psx_bitmaps.PsxImage(),
                eac_psx_bitmaps.PsxClut(),
            ],
            'Sounds': [
                eac_psx_audios.TnfsPsxPatchBank(),
                eac_psx_audios.TnfsPsxPatch(),
                eac_psx_audios.TnfsPsxVagBank(),
                eac_psx_audios.TnfsPsxVagSample(),
            ],
            'Maps': [
                eac.maps.TnfsPsxTriMap(),
                eac.maps.RoadSplinePoint(),
                eac.maps.PropDescr(),
                eac.maps.MapProp(),
                eac.maps.TerrainEntry(),
                eac.maps.AIEntry(),
                eac.maps.ModelPropDescrData(),
                eac.maps.BitmapPropDescrData(),
                eac.maps.TwoSidedBitmapPropDescrData(),
            ],
            'Misc': [
                eac_psx.TnfsPsxHorizonInfo(),
                eac_psx.PsxCrcFooter(),
                eac_psx.TnfsPsxGouraudColors(),
                eac_psx.TnfsPsxGouraudRecord(),
            ],
        },
    },
    'tnfs_saturn_gtr': {
        'file_name': 'TNFS_SATURN_GTR.md',
        'title': "Over Drivin' GT-R (TNFS, Sega Saturn) file specs",
        'file_list': f"""The Japanese Sega Saturn port of TNFS with 8 Nissans in place of the 8 cars, which keep the PC cars' file names (SUPRA = Skyline GT-R PGC10, DIABLO = Skyline GT-R BCNR33, PORSCHE = Fairlady Z 240ZG, VETTE = Skyline GT-R KPGC110, TESTA = Fairlady Z 300ZX, VIPER = Skyline GT-R BNR32, NSX = 180SX Type X, RX7 = Silvia K's). Everything is big-endian (SH-2). The folder `games/tnfs_saturn_gtr` holds the files of the disc (`CDDA/` its CD audio tracks) and the car models sliced from the executable

**0** the executable (loaded at 0x06010000), with the car models, the in-car view records and the car AI records. {render_type(eac_tnfs_saturn.TnfsSaturnGtrExecutable())}. The converter writes the car AI records as PC PDN JSON, `<car>.PDN.json` (and `WARRIOR.PDN.json`)

**CARS/\\<car\\>.ALL**, **CAR2/\\<car\\>.ALL** car bundle: physics, the textures of the two models, the cockpit pictures (`CARS` only). `CAR2` is the car's second paint. {render_type(eac_tnfs_saturn.TnfsSaturnCarBundle())}

**MODELS/\\<car\\>/high.orix**, **low.orix** car models, slices of the executable. {render_type(eac.geometries.TnfsSaturnOrixGeometry())}

**SOUNDS/\\<bank\\>.BIN** engine sounds, Sega sound driver tone banks. {render_type(common_audios.SaturnToneBank())}

**UIDATA/\\<car\\>GEN.DAT**, **MEC.DAT**, **PER.DAT** car showcase pages. {render_type(eac_tnfs_saturn.TnfsSaturnPcxList())}

**UIDATA/\\<maker\\>/MAIN.PCX** car card. {render_type(common_bitmaps.PcxImage())}

**UIDATA/FRONTEND.DAT** the menu art: sprite banks, PCX pictures, the palettes, the font. {render_type(eac_tnfs_saturn.TnfsSaturnFrontendArt())}. The converter writes `<bank>_<sprite>.png` (banks 0..3, 4 = the font glyphs, 5 = the title screen), `pcx_<index>.png` and `pcx_16_<palette>.png`

**UIDATA/SHOWCASE.DAT** the car showcase pages' sprites (palettes in FRONTEND.DAT). {render_type(eac_tnfs_saturn.TnfsSaturnSpriteBanks())}. Exported as `<bank>_<sprite>.png`

**UIDATA/ELOAD/\\<car\\>/\\<n\\>.BIN**, **UIDATA/ELOAD/LOAD.BIN**, **UIDATA/ECREDITS/0\\<n\\>.BIN** race loading pictures and credits pages. {render_type(eac_tnfs_saturn.TnfsSaturnRlePicture())}. Exported as `<name>.png`

**HORIZON/\\<prefix\\>RISE.IM**, **HORZ.IM**, **SET.IM** horizons by time of day, **DASH/HUD\\<n\\>E.IM** HUD layouts, **DASH/ETICKET.IM** the speeding ticket, **DASH/EMEM2A.IM**, **EMEM2B.IM**, **EMEM2C.IM** backup memory messages: 8-bit pictures after their size. {render_type(eac_tnfs_saturn.TnfsSaturnSizedRleImage())}. Exported as `<name>.png`

**DASH/EMEM3.DAT** two backup memory messages. {render_type(eac_tnfs_saturn.TnfsSaturnSizedRleImageList())}. Exported as `<index>.png`

**DASH/EMISC.DAT**, **TRACKS/\\*.ALL**, the traffic cars **CARS/\\<car\\>** (no extension), **REPLAY/\\***, the other **SOUNDS/\\*** and **IP.BIN** are not parsed. **TGQ/\\*.TGQ** (movies) are read as EA audio streams (`1SNh`): their sound is exported. **PARAMETERS/\\*** copies of the physics at the start of the car bundles (not converted)""",
        'blocks': {
            'Physics': [
                eac_tnfs_saturn.TnfsSaturnCarPhysics(),
                eac_tnfs_saturn.TnfsSaturnCarAiAndCrashBody(),
            ],
            'Geometries': [
                eac.geometries.TnfsSaturnOrixGeometry(),
                eac.geometries.OrixPolygonTexture(),
                eac.geometries.TnfsSaturnOrixPolygon(),
                eac.geometries.OripVertexUV(),
                eac.geometries.TnfsSaturnOrixMaterial(),
                eac.geometries.OripMorph(),
                eac.geometries.OripPartition(),
                eac.geometries.NamedIndex(),
            ],
            'Car bundles': [
                eac_tnfs_saturn.TnfsSaturnCarBundle(),
                eac_tnfs_saturn.TnfsSaturnTextureBank(),
                eac_tnfs_saturn.TnfsSaturnTextureEntry(),
                eac_tnfs_saturn.TnfsSaturnCockpit(),
                eac_tnfs_saturn.TnfsSaturnRleImage(data_length=None),
            ],
            'Images': [
                eac_tnfs_saturn.TnfsSaturnPcxList(),
                eac_tnfs_saturn.TnfsSaturnPcxListEntry(),
                eac_tnfs_saturn.TnfsSaturnFrontendArt(),
                eac_tnfs_saturn.TnfsSaturnSpriteBanks(),
                eac_tnfs_saturn.TnfsSaturnSpriteBank(),
                eac_tnfs_saturn.TnfsSaturnSpriteEntry(),
                eac_tnfs_saturn.TnfsSaturnPaletteTable(),
                eac_tnfs_saturn.TnfsSaturnFontBank(),
                eac_tnfs_saturn.TnfsSaturnFontGlyph(),
                eac_tnfs_saturn.TnfsSaturnRlePicture(),
                eac_tnfs_saturn.TnfsSaturnSizedRleImage(),
                eac_tnfs_saturn.TnfsSaturnSizedRleImageList(),
            ],
            'Audio': [
                common_audios.SaturnToneBank(),
                common_audios.SaturnToneVoice(),
                common_audios.SaturnToneLayer(),
            ],
            'Misc': [
                eac_tnfs_saturn.TnfsSaturnGtrExecutable(),
                eac_tnfs_saturn.TnfsSaturnCockpitRecord(),
            ],
        },
    },
    'nfs2': {
        'file_name': 'NFS2.md',
        'title': 'Need for Speed II (NFS2) file specs',
        'file_list': f"""**\\*.BNK** sound bank. {render_type(eac.archives.EaSoundBank())}

**GAMEDATA/AUDIO/PC/\\*.ASF** song, **GAMEDATA/AUDIO/PC/\\*.MUS** interactive music. {render_type(eac.audios.EaAudioStreams())}

**GAMEDATA/AUDIO/PC/\\*.MAP** interactive music map of the `.MUS` file of the same name. {render_type(eac.audios.EaMusicMap())}

**\\*.COL** track additional data. {render_type(eac.maps.MapColFile())}
        
**\\*.GEO** car 3D model. {render_type(eac.geometries.GeoGeometry())}
        
**\\*.FFN** bitmap font. {render_type(eac.fonts.FfnFont())}

**\\*.FSH** image archive. {render_type(eac.archives.ShpiBlock())}

**\\*.MSK** archive with some data. {render_type(eac.archives.BigfBlock())}

**\\*.QFS** image archive. {render_type(eac.archives.ShpiBlock())}, [compressed](eac_compressions.md)

**GAMEDATA/TRACKS/SPEEDS/TR\\<nn\\>.QAS**, **.QPS** (packed), **.ASP**, **.PSP** AI target speeds of the track slices, arcade / simulation, `TR\\<nn\\>B.*` backward. {render_type(eac.maps.Nfs2AiSpeeds())}

**GAMEDATA/TRACKS/SPEEDS/TR\\<nn\\>.QAL**, **.QPL** (packed), **.ALN**, **.PLN** AI lanes of the track slices, arcade / simulation, `TR\\<nn\\>B.*` backward. {render_type(eac.maps.Nfs2AiLanes())}

**\\*.TRK** main track file. {render_type(eac.maps.TrkMap())}

**GAMEDATA/TRACKS/PC/TR\\<nn\\>.HRZ** sky of a track for the software renderer, plain text. {render_type(eac_horizons.Nfs2HorizonInfo())}

**\\*.UV** video, I just use ffmpeg to convert it

**\\*.VIV** archive with some data. {render_type(eac.archives.BigfBlock())}""",
        'blocks': {
            'Archives': [
                eac.archives.ShpiBlock(),
                eac.archives.BigfBlock(),
                eac.archives.BigfItemDescriptionBlock(),
                eac.archives.EaSoundBank(),
            ],
            'Geometries': [
                eac.geometries.GeoGeometry(),
                eac.geometries.GeoMesh(),
                eac.geometries.GeoPolygon(),
            ],
            'Maps': [
                # TRK
                eac.maps.TrkMap(),
                eac.maps.TrkSuperBlock(),
                eac.maps.TrkBlock(),
                # COL
                eac.maps.MapColFile(),
                eac.maps.ColExtraBlock(),
                eac.maps.TexturesMapExtraDataRecord(),
                eac.maps.PolygonMapExtraDataRecord(),
                eac.maps.MedianExtraDataRecord(),
                eac.maps.AnimatedPropPosition(),
                eac.maps.AnimatedPropPositionFrame(),
                eac.maps.SpecialPropPosition(),
                eac.maps.PropExtraDataRecord(),
                eac.maps.PropDescriptionExtraDataRecord(),
                eac.maps.RoadLineExtraDataRecord(),
                eac.maps.PointExtraDataRecord(),
                eac.maps.TrackObjectExtraDataRecord(),
                eac.maps.RoadVectorsExtraDataRecord(),
                eac.maps.Unknown14ExtraDataRecord(),
                eac.maps.CollisionExtraDataRecord(),
                eac.maps.SoundSourceExtraDataRecord(),
                eac.maps.ColPolygon(),
                # TRACKS/SPEEDS
                eac.maps.Nfs2AiSpeeds(),
                eac.maps.Nfs2AiSpeedRecord(),
                eac.maps.Nfs2AiLanes(),
            ],
            # 'Physics': [
            # ],
            'Images': [
                eac.bitmaps.EacImage(),
                eac.bitmaps.EacPalette(),
                eac.bitmaps.ShpiHotSpots(),
                eac.bitmaps.ShpiText(),
            ],
            'Fonts': [
                eac.fonts.FfnFont(),
                eac.fonts.GlyphDefinition(),
                eac.fonts.KerningItem(),
            ],
            'Audio': [
                eac.audios.EaAudioStreams(),
                eac.audios.EaAudioStream(),
                eac.audios.EaMusicMap(),
                eac.audios.EaMusicMapNode(),
                eac.audios.EaMusicMapBranch(),
                eac.audios.EaSoundPatch(),
                eac.audios.EaSoundPatchTag(),
            ],
            'Misc': [
                eac_horizons.Nfs2HorizonInfo(),
            ],
        },
    },
    'nfs2se': {
        'file_name': 'NFS2_SE.md',
        'title': 'Need for Speed II: Special Edition (NFS2 SE) file specs',
        'file_list': f"""**\\*.BNK** sound bank. {render_type(eac.archives.EaSoundBank())}

**GAMEDATA/AUDIO/PC/\\*.ASF** song, **GAMEDATA/AUDIO/PC/\\*.MUS** interactive music. {render_type(eac.audios.EaAudioStreams())}

**GAMEDATA/AUDIO/PC/\\*.MAP** interactive music map of the `.MUS` file of the same name. {render_type(eac.audios.EaMusicMap())}

**\\*.COL** track additional data. {render_type(eac.maps.MapColFile())}

**GAMEDATA/SIM/CARDATA/P\\*.DAT**, `p<car>.DAT` in **CARDATA.VIV** car physics. {render_type(eac.car_specs.Nfs2CarPhysics())}

**simtune.dat** in **GAMEDATA/SIM/CARDATA/CARDATA.VIV** flight, bounce and collision reset tuning. {render_type(eac.car_specs.Nfs2SimTune())}

**\\<car\\>.dat** (e.g. `cala.dat`) in **GAMEDATA/SIM/CARDATA/CARDATA.VIV** car AI data. {render_type(eac.car_specs.Nfs2CarAi())}

**GAMEDATA/SIM/AI/TRAFCFG.DAT**, `trafcfg.dat` / `TRAFCFG.DAT` in **GAMEDATA/SIM/CARDATA/CARDATA.VIV** AI and traffic configuration, glue factors. {render_type(eac.car_specs.Nfs2TrafficConfig())}

**GAMEDATA/SIM/AI/PRSONAL.DAT**, `prsonal.dat` in **GAMEDATA/SIM/CARDATA/CARDATA.VIV** AI racer personalities and grid assignments. {render_type(eac.car_specs.Nfs2Personalities())}

**GAMEDATA/SIM/CARDATA/P\\*.QDA**, **GAMEDATA/CARMODEL/PC/SIMTUNE.QDA** compressed copies of the `.DAT` files of the same name (QFS3 or RefPack, the `.DAT` block inside). {render_type(eac.archives.EacCompressedBlock())}

**\\*.DES** (`P*.DES`, `SIMTUNE.DES`, `MCF1.DES`, `TRAFCFG.DES`, `PRSONAL.DES`, `SM*.DES`) the developers' field descriptions of the `.DAT` files. {render_type(eac_field_descriptions.EaFieldDescriptions())}
        
**\\*.FFN** bitmap font. {render_type(eac.fonts.FfnFont())}

**\\*.FSH** image archive. {render_type(eac.archives.ShpiBlock())}

**\\*.QFS** image archive. {render_type(eac.archives.ShpiBlock())}, [compressed](eac_compressions.md)

**GAMEDATA/TRACKS/SPEEDS/TR\\<nn\\>.QAS**, **.QPS** (packed), **.ASP**, **.PSP** AI target speeds of the track slices, arcade / simulation, `TR\\<nn\\>B.*` backward. {render_type(eac.maps.Nfs2AiSpeeds())}

**GAMEDATA/TRACKS/SPEEDS/TR\\<nn\\>.QAL**, **.QPL** (packed), **.ALN**, **.PLN** AI lanes of the track slices, arcade / simulation, `TR\\<nn\\>B.*` backward. {render_type(eac.maps.Nfs2AiLanes())}

**\\*.TRK** main track file. {render_type(eac.maps.TrkMap())}

**GAMEDATA/TRACKS/SE/3TR\\<nn\\>.HRZ** sky of a track for the 3D accelerated renderer (nfs2sea.exe), plain text. {render_type(eac_horizons.Nfs2SeHorizonInfo())}. The converter writes the sky sphere texture `spherical.png` next to the PNGs of `GAMEDATA/TRACKS/SE/TR\\<nn\\>0.QFS` (and `TR\\<nn\\>0M.QFS`, and the `textures` of the `.TRK` export) from its horizon strips (its first 8 images, `0000`..`0007`), this file and the clouds `CLD<track>` of `SKY.FSH`

**GAMEDATA/TRACKS/PC/TR\\<nn\\>.HRZ** sky of a track for the software renderer (nfs2sen.exe), plain text. {render_type(eac_horizons.Nfs2HorizonInfo())}

**replay.rpy** (in the game folder) replay of the last saved race: the race setup and the human player's control packets. {render_type(eac.replays.Nfs2Replay())}

**\\*.UV** video, I just use ffmpeg to convert it

**\\*.VIV** archive with some data. {render_type(eac.archives.BigfBlock())}""",
        'blocks': {
            'Archives': [
                eac.archives.ShpiBlock(),
                eac.archives.BigfBlock(),
                eac.archives.BigfItemDescriptionBlock(),
                eac.archives.EaSoundBank(),
            ],
            'Geometries': [
                eac.geometries.GeoGeometry(),
                eac.geometries.GeoMesh(),
                eac.geometries.GeoPolygon(),
            ],
            'Replays': [
                eac.replays.Nfs2Replay(),
                eac.replays.Nfs2GameSetup(),
                eac.replays.Nfs2GameSetupCar(),
                eac.replays.Nfs2ReplayStream(),
                eac.replays.Nfs2ReplayChunk(),
            ],
            'Maps': [
                # TRK
                eac.maps.TrkMap(),
                eac.maps.TrkSuperBlock(),
                eac.maps.TrkBlock(),
                # COL
                eac.maps.MapColFile(),
                eac.maps.ColExtraBlock(),
                eac.maps.TexturesMapExtraDataRecord(),
                eac.maps.PolygonMapExtraDataRecord(),
                eac.maps.MedianExtraDataRecord(),
                eac.maps.AnimatedPropPosition(),
                eac.maps.AnimatedPropPositionFrame(),
                eac.maps.SpecialPropPosition(),
                eac.maps.PropExtraDataRecord(),
                eac.maps.PropDescriptionExtraDataRecord(),
                eac.maps.RoadLineExtraDataRecord(),
                eac.maps.PointExtraDataRecord(),
                eac.maps.TrackObjectExtraDataRecord(),
                eac.maps.RoadVectorsExtraDataRecord(),
                eac.maps.Unknown14ExtraDataRecord(),
                eac.maps.CollisionExtraDataRecord(),
                eac.maps.SoundSourceExtraDataRecord(),
                eac.maps.ColPolygon(),
                # TRACKS/SPEEDS
                eac.maps.Nfs2AiSpeeds(),
                eac.maps.Nfs2AiSpeedRecord(),
                eac.maps.Nfs2AiLanes(),
            ],
            'Physics': [
                eac.car_specs.Nfs2CarPhysics(),
                eac.car_specs.Nfs2SimTune(),
                eac.car_specs.Nfs2SimTuneRecord(),
                eac.car_specs.Nfs2SimTuneGlueLogic(),
                eac.car_specs.Nfs2CarAi(),
                eac.car_specs.Nfs2CarAiLevers(),
                eac.car_specs.Nfs2TrafficConfig(),
                eac.car_specs.Nfs2TrafficGlue(),
                eac.car_specs.Nfs2TrafficGluePair(),
                eac.car_specs.Nfs2AiLookAhead(),
                eac.car_specs.Nfs2AiControl(),
                eac.car_specs.Nfs2Personalities(),
                eac.car_specs.Nfs2PersonalityGrid(),
                eac.car_specs.Nfs2Personality(),
                eac_field_descriptions.EaFieldDescriptions(),
                eac_field_descriptions.EaFieldDescriptionBody(),
                eac_field_descriptions.EaFieldDescriptionRecord(),
                eac_field_descriptions.EaFieldDescriptionShape(),
            ],
            'Images': [
                eac.bitmaps.EacImage(),
                eac.bitmaps.EacPalette(),
                eac.bitmaps.ShpiHotSpots(),
                eac.bitmaps.ShpiText(),
            ],
            'Fonts': [
                eac.fonts.FfnFont(),
                eac.fonts.GlyphDefinition(),
                eac.fonts.KerningItem(),
            ],
            'Audio': [
                eac.audios.EaAudioStreams(),
                eac.audios.EaAudioStream(),
                eac.audios.EaMusicMap(),
                eac.audios.EaMusicMapNode(),
                eac.audios.EaMusicMapBranch(),
                eac.audios.EaSoundPatch(),
                eac.audios.EaSoundPatchTag(),
            ],
            'Misc': [
                eac_horizons.Nfs2SeHorizonInfo(),
                eac_horizons.Nfs2HorizonInfo(),
            ],
        },
    },
    'nfs3': {
        'file_name': 'NFS3.md',
        'title': 'Need for Speed III: Hot Pursuit (NFS3) file specs',
        'file_list': f"""**\\*.BNK** sound bank. {render_type(eac.archives.EaSoundBank())}

**GameData/Audio/pc/\\*.mus** interactive music. {render_type(eac.audios.EaAudioStreams())}

**GameData/Audio/pc/\\*.map** interactive music map, **\\*.lin** linear song map of the `.mus` file of the same name. {render_type(eac.audios.EaMusicMap())}

**GameData/CarModel/\\<car\\>/car.viv: carp.txt** car physics, plain text (label and value lines). {render_type(eac.car_specs.Nfs3CarPhysics())}. The converter writes it as `carp.txt.json` (named values) and `carp.txt.bin` (the file as it is)

**GameData/CarModel/\\<car\\>/car.viv: fedata.\\<lang\\>** (eng, fre, ger, ita, spa, swe, bri) car showroom data: car list values and spec sheet texts. {render_type(eac_fedata.Nfs3CarFeData())}. The converter writes it as `fedata.<lang>.json` (every field; imports back to the same bytes) and `fedata.<lang>.bin` (the file as it is)

**GameData/Tracks/TRK\\<nnn\\>/TR\\<nn\\>\\<k\\>.CAN**, **TR\\<nn\\>00A.CAN** animation path of knocked-away objects. {render_type(eac.maps.Nfs3CanAnimation())}

**\\*.COL** track additional data. {render_type(eac.maps.Nfs3MapColFile())}
        
**\\*.ART** texture pages of an FCE model (`GameData/Render/PC`: the cone, the police officers). {render_type(eac.geometries.FceArtTextures())}

**\\*.FCE** 3D model (car.fce in car.viv: car model). {render_type(eac.geometries.Fce3Geometry())}

**\\*.FFN** bitmap font. {render_type(eac.fonts.FfnFont())}

**\\*.FRD** main track file. {render_type(eac.maps.FrdMap())}. The converter also writes `collision.json` next to the track: what nfs3.exe's road physics reads (per block the chunk 4 road polygons, their surface and road vector records, the slices' polygon rows and the track objects) in meters, for other physics engines (format: `nfs3_collision_json` in `serializers/maps.py`)

**GameData/Tracks/TRK\\<nnn\\>/3TR\\<nn\\>.HRZ** sky, fog and weather of a track (`N` night, `W` weather, `NW` both), plain text. {render_type(eac_horizons.Nfs3HorizonInfo())}. The converter writes the sky sphere texture `spherical.png` next to the PNGs of `TR\\<nn\\>0.QFS` (and the `textures` of the `.FRD` export) from its horizon strips (its first 8 images: `0000`..`0007`, `HOR1`..`HOR8`), the day file and `CLDD` / `SUND` of `SKY.FSH` (the sun settings are the text of the `SUN*` images)

**\\*.FSH** image archive. {render_type(eac.archives.ShpiBlock())}

**\\*.QFS** image archive. {render_type(eac.archives.ShpiBlock())}, [compressed](eac_compressions.md)

**GameData/Tracks/TRK\\<nnn\\>/SIMHTS.DAT** ceiling heights of the track slices. {render_type(eac.maps.Nfs3SimHeights())}

**GameData/Tracks/TRK\\<nnn\\>/SPEEDSF.BIN**, **SPEEDSR.BIN** AI speeds and lanes of the track slices, forward / reversed. {render_type(eac.maps.Nfs3SpeedsFile())}

**\\*.VIV** archive with some data. {render_type(eac.archives.BigfBlock())}""",
        'blocks': {
            'Archives': [
                eac.archives.ShpiBlock(),
                eac.archives.BigfBlock(),
                eac.archives.BigfItemDescriptionBlock(),
                eac.archives.EaSoundBank(),
            ],
            'Geometries': [
                eac.geometries.Fce3Geometry(),
                eac.geometries.Fce3Triangle(),
                eac.geometries.FceColor(),
                eac.geometries.FceArtTextures(),
                eac.geometries.FceArtPage(),
            ],
            'Maps': [
                # FRD
                eac.maps.FrdMap(),
                eac.maps.FrdBlock(),
                eac.maps.FrdPositionBlock(),
                eac.maps.FrdBlockPolygonData(),
                eac.maps.FrdBlockVroadData(),
                eac.maps.FrdXobjRef(),
                eac.maps.FrdPolyObjRef(),
                eac.maps.FrdSoundSource(),
                eac.maps.FrdLightSource(),
                eac.maps.FrdPolyBlock(),
                eac.maps.FrdPolygonsBlock(),
                eac.maps.FrdPolygonRecord(),
                eac.maps.FrdPolyObjBlock(),
                eac.maps.FrdPolyObjPolygonsBlock(),
                eac.maps.ExtraObjectBlock(),
                eac.maps.ExtraObjectDataCrossType3(),
                eac.maps.AnimData(),
                eac.maps.ExtraObjectDataCrossType4(),
                eac.maps.TextureBlock(),
                # COL
                eac.maps.Nfs3MapColFile(),
                eac.maps.Nfs3ColExtraBlock(),
                eac.maps.Nfs3TexturesMapExtraDataRecord(),
                eac.maps.PolygonMapExtraDataRecord(),
                eac.maps.MedianExtraDataRecord(),
                eac.maps.AnimatedPropPosition(),
                eac.maps.AnimatedPropPositionFrame(),
                eac.maps.SpecialPropPosition(),
                eac.maps.PropExtraDataRecord(),
                eac.maps.PropDescriptionExtraDataRecord(),
                eac.maps.Nfs3PropDescriptionExtraDataRecord(),
                eac.maps.Nfs3ColVertex(),
                eac.maps.Nfs3ColPolygon(),
                eac.maps.RoadLineExtraDataRecord(),
                eac.maps.PointExtraDataRecord(),
                eac.maps.TrackObjectExtraDataRecord(),
                eac.maps.RoadVectorsExtraDataRecord(),
                eac.maps.Unknown14ExtraDataRecord(),
                eac.maps.Nfs3CollisionExtraDataRecord(),
                eac.maps.SoundSourceExtraDataRecord(),
                eac.maps.Nfs3SimHeights(),
                eac.maps.Nfs3SpeedsFile(),
                eac.maps.Nfs3CanAnimation(),
                eac.maps.Nfs3CanKeyframe(),
                eac.maps.ColPolygon(),
            ],
            'Physics': [
                eac.car_specs.Nfs3CarPhysics(),
                eac_fedata.Nfs3CarFeData(),
            ],
            'Images': [
                eac.bitmaps.EacImage(),
                eac.bitmaps.EacPalette(),
                eac.bitmaps.ShpiHotSpots(),
                eac.bitmaps.ShpiText(),
            ],
            'Fonts': [
                eac.fonts.FfnFont(),
                eac.fonts.GlyphDefinition(),
                eac.fonts.KerningItem(),
            ],
            'Audio': [
                eac.audios.EaAudioStreams(),
                eac.audios.EaAudioStream(),
                eac.audios.EaMusicMap(),
                eac.audios.EaMusicMapNode(),
                eac.audios.EaMusicMapBranch(),
                eac.audios.EaSoundPatch(),
                eac.audios.EaSoundPatchTag(),
            ],
            'Misc': [
                eac_horizons.Nfs3HorizonInfo(),
            ],
        },
    },
    'nfs4': {
        'file_name': 'NFS4.md',
        'title': 'Need for Speed: High Stakes (NFS4) file specs',
        'file_list': f"""**Data/Audio/MUSIC/\\*.ASF** song: `GAME*` in race, `MENU*`, `GARAGE1`, `SHOW`, `CREDITS`. {render_type(eac.audios.EaAudioStreams())}

**\\*.BNK** sound bank. {render_type(eac.archives.EaSoundBank())}

**Data/Tracks/\\<track\\>/Tr\\<nn\\>.can**, **Tr00a.can** animation path of knocked-away objects. {render_type(eac.maps.Nfs3CanAnimation())}

**Data/Cars/\\<car\\>/car.viv: carp.txt** (**carp\\<n\\>.txt**) car physics, plain text (label and value lines). {render_type(eac.car_specs.Nfs4CarPhysics())}. The converter writes it as `carp.txt.json` (named values) and `carp.txt.bin` (the file as it is)

**Data/Cars/\\<car\\>/car.viv: fedata.\\<lang\\>** (eng, fre, ger, ita, spa, swe, bri) car showroom data: the car list record and spec sheet texts. {render_type(eac_fedata.Nfs4CarFeData())}. The converter writes it as `fedata.<lang>.json` (every field; imports back to the same bytes) and `fedata.<lang>.bin` (the file as it is)

**\\*.FCE** 3D model (car.fce in car.viv: car model). {render_type(eac.geometries.Fce4Geometry())}

**\\*.FFN** bitmap font. {render_type(eac.fonts.FfnFont())}

**\\*.FRD** main track file. {render_type(eac.maps.Nfs4FrdMap())}. The converter also writes `collision.json` next to the track: what nfs4.exe's road physics reads (the road polygon records, edge walls, surfaces, track objects, the ceilings of heights.sim and the AI line of spdFA.bin) in the export's metres, for other physics engines (format: `serializers/nfs4_collision.py`)

**Data/Tracks/\\<track\\>/heights.sim** ceiling heights of the track slices. {render_type(eac.maps.Nfs4HeightsSim())}

**Data/Tracks/\\<track\\>/spdFA.bin**, **spdRA.bin** AI line (speeds, lanes, lateral offsets) of the track slices, forward / reversed. {render_type(eac.maps.Nfs4SpeedFile())}

**Data/Tracks/\\<track\\>/Tr.ini** track settings (`TrN.ini` night, `TrW.ini` weather, `TrNW.ini` both): sky, clouds, fog, sun, light, glows. {render_type(eac_horizons.Nfs4TrackIni())}. The converter writes the sky sphere texture `spherical.png` next to the PNGs of `sky.qfs` from its horizon strips `HDC0`..`HDC7`, clouds `CLDD`, sun `SUND` and `Tr.ini`

**\\*.FSH** image archive. {render_type(eac.archives.ShpiBlock())}

**\\*.QFS** image archive. {render_type(eac.archives.ShpiBlock())}, [compressed](eac_compressions.md)

**\\*.VIV** archive with some data. {render_type(eac.archives.BigfBlock())}""",
        'blocks': {
            'Archives': [
                eac.archives.ShpiBlock(),
                eac.archives.BigfBlock(),
                eac.archives.BigfItemDescriptionBlock(),
                eac.archives.EaSoundBank(),
            ],
            'Geometries': [
                eac.geometries.Fce4Geometry(),
                eac.geometries.Fce4Triangle(),
                eac.geometries.Fce4Color(),
            ],
            'Maps': [
                eac.maps.Nfs4FrdMap(),
                eac.maps.Nfs4VRoadBlock(),
                eac.maps.Nfs4BlockCount(),
                eac.maps.Nfs4NeighbourData(),
                eac.maps.Nfs4TrkBlockHeader(),
                eac.maps.Nfs4PolygonVroadData(),
                eac.maps.Nfs4RefExtraObject(),
                eac.maps.Nfs4RefExtraObject2(),
                eac.maps.Nfs4XObjHeader(),
                eac.maps.Nfs4AnimKeyframe(),
                eac.maps.Nfs4AnimExtra(),
                eac.maps.Nfs4SpecialExtra(),
                eac.maps.Nfs4Polygon(),
                eac.maps.Nfs4ExtraObject(),
                eac.maps.Nfs4TrkBlock(),
                eac.maps.Nfs4SoundSource(),
                eac.maps.Nfs4LightSource(),
                eac.maps.Nfs4HeightsSim(),
                eac.maps.Nfs4SpeedFile(),
                eac.maps.Nfs3CanAnimation(),
                eac.maps.Nfs3CanKeyframe(),
            ],
            'Physics': [
                eac.car_specs.Nfs4CarPhysics(),
                eac_fedata.Nfs4CarFeData(),
            ],
            'Images': [
                eac.bitmaps.EacImage(),
                eac.bitmaps.EacPalette(),
                eac.bitmaps.ShpiHotSpots(),
                eac.bitmaps.ShpiText(),
            ],
            'Fonts': [
                eac.fonts.FfnFont(),
                eac.fonts.GlyphDefinition(),
                eac.fonts.KerningItem(),
            ],
            'Audio': [
                eac.audios.EaAudioStreams(),
                eac.audios.EaAudioStream(),
                eac.audios.EaSoundPatch(),
                eac.audios.EaSoundPatchTag(),
            ],
            'Misc': [
                eac_horizons.Nfs4TrackIni(),
            ],
        },
    },
    'nfs5': {
        'file_name': 'NFS5.md',
        'title': 'Need for Speed: Porsche Unleashed (NFS5) file specs',
        'file_list': f"""**\\*.BNK** sound bank. {render_type(eac.archives.EaSoundBank())}

**GameData/Music/zzzymus.viv** songs, archive of {render_type(eac.audios.EaAudioStreams())} items. {render_type(eac.archives.BigfBlock())}

**\\*.crp** geometry file. {render_type(eac.geometries.CrpGeometry())}, [compressed](eac_compressions.md)

**GameData/CarModel/\\<car\\>.tpg** (a front-end model's **FEData/Models/\\<model\\>.tpg** too) the texture pages and body styles of a car. {render_type(eac_nfs5_ini.Nfs5TexturePages())}

**GameData/CarModel/packages.ini** the stripe packages of every car. {render_type(eac_nfs5_ini.Nfs5StripePackages())}

**GameData/Track/\\<track\\>.jnc** junction weights of the road spline. {render_type(eac.maps.Nfs5Junctions())}

**GameData/Track/\\<track\\>.edg** wall edges of the track collision. {render_type(eac.maps.Nfs5WallEdges())}

**GameData/Render/flare.dat** the flares of the lights (track lights, the sun's lens flares). {render_type(eac.maps.Nfs5Flares())}

**GameData/Track/animdefs.txt** track object definitions, read by Porsche.exe 0x47eba0: lowercased, keeping only letters, digits and `; {{ }} = :` (so `radius=0.5` reads `05` = 5), `//` comments to the line end dropped. Sections `section:anim{{...}}` (definitions, 0x47dcf0), `section:audio{{...}}` (0x47d6b0), anything else skipped by brace matching. Keys, prefix matched in this order: `section:piece`, `tag` (the first 4 characters, upper case, as the `tag` of [CrpBasePartData](#crpbasepartdata)), `speed`, `collidetype` (`ksmackable` 3, `kcylinder` 1, `kbox` 2, anything else (e.g. `0`) leaves 0), `audiotype` (`kaudsign` 0 .. `kaudrock` 12), `mass`, `velocityfactor` (x 0.001), `frametickoffset`, `ticksperverframe` (default 8), `radius` (default 0.5), `triggerable`, `drivethru`, `drivethrough`, `dynamiclight`. A tag without a definition gets the first definition (`ENDW`, kBox): castle's two `SGN1` articles become boxes. Collidable objects of the static bundles: alps 263 cylinders (BUSH, STRE), castle 430 cylinders + 93 boxes, industrial 32 cylinders + 64 boxes, skidpad 19 boxes, monaco1..5 30..41 PILR cylinders + 3..10 SBOX boxes (castle 32 and industrial 10 more boxes in instance bundles). A `kCylinder` article collides as a post of radius 0.25 at the centre of its box (0x486690: the definition's `radius` is only the hit's crash argument), a `kBox` one as the smallest rectangle around its vertices in x / z (0x474cb0), both through the instance's transformation and two dimensional (any height); `drivethru` objects of the static bundle are passed through (a crash sound), the instance and scene bundles' objects are knocked over by the first hit when the first piece's quat group template has an animation (0x476380), else solid, and never hit when that template's animation loops (started at load). The chunked track export (maps__save_as_chunked) writes the collision world as the game builds it, faces, wall edges and objects, a `terrain_chunk_<i>.collision.json` per terrain chunk (each element in the chunk nearest to it in x / z; `serializers/misc/nfs5_track_collision.py`, checked equal to the nfs-web port's world on every track).

**GameData/Track/\\<track\\>\\*.scn** track scenes (sounds, track objects, triggers, cameras, particles), text; the converter types the sound sources (`AUDIO_ELEMENT`), objects (`GEOM_ELEMENT`), trigger lines (`TRIGGER_ELEMENT`) and cameras (`CAMERA_ELEMENT`) of the versions the game's files have and keeps the rest of the text: {render_type(eac.maps.Nfs5TrackScene())} Checked against Porsche.exe (the unprotected one, in an emulator). The parser 0x46c220 reads a file with fscanf `%s`, word by word to its end (MSVC text mode: CRLF reads as LF); the words `AUDIO_ELEMENT`, `GEOM_ELEMENT`, `TRIGGER_ELEMENT`, `CAMERA_ELEMENT` and `PARTICLE_ELEMENT` start an element, which reads its own fields (the reader at +4 of its class's vtable); any other word is skipped. The files read (0x46ccb0): every `*.scn` of the track folder whose name in upper case starts with the track's name in upper case and whose rest starts with none of `_FSTART`, `_BSTART`, `_ST` (`<track>_audio.scn`, `<track>_cameras.scn`...), in the folder's order; then the start file (0x46d600), `<track>_fstart.scn`, or `<track>_bstart.scn` in a reversed race (REVERSE 0x657430 == 1). Skill test races (race type 4) read `<track>_st<n>.scn` instead (0x46d330). The Monte Carlo circuits (monaco1..5) and the skid pad have no start file. Elements:

- `GEOM_ELEMENT` (CGeomElem, constructor 0x46a0d0, reader 0x46a2b0): a version (`%d`), then for versions 1..5 the position (`%f %f %f`), the rotation (3x3, `%f` x 9, by rows), then version 1, 2: `%d` x 6 (the first is the object tag, +0x7c); version 3: `%d` x 7 (the second is the tag); version 4: `%d` x 8 (the second is the tag, the low 16 bits of the eighth a signed scale percent for x, y and z); version 5: `%d` x 7 (the second is the tag), then the scale (`%f %f %f`, percent). Versions 2 and up then read two lines with fgets (the rest of the last line, then the element's name, e.g. `Geometry Element`). Defaults: position 0, identity rotation, tag -1, scale 100. The game turns each into a scene instance of the track's template article with that tag (0x46d1d0), which collides like the track's other articles. In the game's files they are the finish banners (tag `FNSH`, 2..5 a race, no collision type). The chunked track export lists them in `track_layout.json` `scene_objects` (`forward` / `backward`: template scene, article, tag, position, rows).
- `AUDIO_ELEMENT` (CAudioElem): the sound sources, [Nfs5AudioElement](#nfs5audioelement); Porsche.exe's track sound sources are those of every file read (in the game's files `<track>_audio.scn`, industrial's `industrial_aud.scn`). Their sounds are the banks of `GameData/Sounds/track.viv` (0x4affd0: a table of 1000 entries, a bank at the number `atoi` reads from the last 7 characters of its name, `crows1_006.bnk` at 6, a later bank of a number replacing an earlier one; each of the 593 banks holds one sound).
- `CAMERA_ELEMENT` (vtable 0x5b4228, constructor 0x469230, reader 0x469330): the trackside cameras of `<track>_cameras.scn`, [Nfs5CameraElement](#nfs5cameraelement) (version 4 in every file).
- `PARTICLE_ELEMENT` (constructor 0x46b550): in no file of the game.
- `TRIGGER_ELEMENT` (CTriggerElem, vtable 0x5b4554, constructor 0x46dbe0, reader 0x46ddd0): a version (`%d`), then for versions 1..5 the position (`%f %f %f`, +8), the rotation (`%f` x 9, +0x14), a list `%d %d %f %f %f %f %f %d %d %d %d ...` (14..17 values in the game's files) whose first value is the trigger type (+0x7c), the two ends of the trigger line (`%f` x 6), `%d %f %f %f %d %f %f %f`, and the two fgets lines. The trigger list 0x628170 (filled by 0x46c8d0) holds every trigger of types 0, 1 and 2 in file order; 0x46d290(type) returns the first one of a type. Type 2 is the start: the race restart (0x410730) puts the grid on the road spline slice nearest to its position (the track position updated from slice 1 to it, 0x473210 / 0x474440), the grid places count from that slice. Type 1 is the finish: the race fraction of its slice is the finish fraction (car +0xb04). Every track's start file has exactly one of each (the forward start trigger near the course's start, the backward file's at its other end); without a start file the grid starts at slice 1 (open tracks with more than 99 junction slices: 50).

Example, `coastal_fstart.scn`: `TRIGGER_ELEMENT 5`, `-73.077545 158.425705 -372.103729`, the rotation, `2 0 1.000000 3.000000 0.250000 0.000000 200.000000 0 -1 -1 0 -1 -1 0 0 0 0` (the start), the trigger line's ends; its second trigger's list starts with `1 1` (the finish).

**GameData/Simulation/CarData/\\<spec\\>.sim** car physics. {render_type(eac.car_specs.Nfs5CarPhysics())}

**GameData/Simulation/AICarData/\\<ai\\>.ais** car AI data. {render_type(eac.car_specs.Nfs5CarAi())}

**FEData/Data/nfs5.prt** car parts. {render_type(eac.car_specs.Nfs5CarParts())}

**FEData/Data/nfs5.car** car database. {render_type(eac.car_specs.Nfs5Cars())}

**FEData/Data/nfs5.fac** Factory Driver missions. {render_type(eac_nfs5_career.Nfs5FactoryMissions())}

**FEData/Data/nfs5.trn** Evolution tournaments. {render_type(eac_nfs5_career.Nfs5Tournaments())}

**FEData/Data/nfs5.per** AI personalities. {render_type(eac_nfs5_career.Nfs5Personalities())}

**FEData/Data/nfs5.trk** tracks and their best times (15 records of 0x4a8 bytes: id, name text id, `.crp` name, pictures, lock, circuit flag, difficulty, the traffic and cop car ids of the track, speech locations, 8 records of driver, car and time in 1/100 s; Porsche.exe 0x4fb750, 0x4fae20, kept in the save folder), not parsed. Known offsets: +0 s16 track id, +4 int32 name text id (FEStrings 300..315), +8 the `.crp` name (any case), +0x6c s16 3 = locked, +0x6e s16 1 = a circuit (monaco1..5, skidpad; else an open track: one lap, LINEAR_TRACK, `FE_SendTrackOptions` 0x4ecdf0, `FE_GetRaceTrack` 0x4fc0b0), +0x7c 7 x s16 the ids of the traffic records of nfs5.car the race takes its traffic cars from (car i: entry i % 7, `FE_SendCars` 0x4ecf00; 0 on the skidpad), +0x8a 5 x s16 cop car ids. **nfs5-1.hud**, **nfs5-2.hud** the default HUD layouts copied for a new player (0x4de5b0; 5 configs of 0x1e0 / 0x68 bytes), not parsed. **nfs5.loc** is not read by Porsche.exe.

**GameData/Simulation/AI/prsonal.bin** AI personality traits. {render_type(eac_nfs5_ai.Nfs5AiPersonalityTraits())}

**GameData/Simulation/AI/SCRIPTS.BIN** AI scripts. {render_type(eac_nfs5_ai.Nfs5AiScripts())}

**GameData/Simulation/AI/GLUE.BIN**, **hhglue.bin** AI catch-up factors (loaded, never read). {render_type(eac_nfs5_ai.Nfs5AiGlue())}

**GameData/Simulation/AI/TRAFCFG.DAT** AI physics parameters (the game uses its built-in copy, 0x5cc0e0). {render_type(eac_nfs5_ai.Nfs5TrafficConfig())}

**GameData/Track/racer/work/\\<track\\>\\<reverse\\>.lsp** AI racing line. {render_type(eac_nfs5_ai.Nfs5AiRacingLine())}

`GameData/Simulation/AI/`: **tuning.bin** (NFS4's sheet: read by Ai_LoadTuning 0x40ace0, its results read by nothing), **SPREAD.BIN** (not loaded), not parsed; the CSVs are the developers' sources, not read.
        
**\\*.FFN** bitmap font. {render_type(eac.fonts.FfnFont())}

**\\*.FSH** image archive. {render_type(eac.archives.ShpiBlock())}

**\\*.ENV** image archive. {render_type(eac.archives.ShpiBlock())}

**GameData/Track/Sky/\\<track\\>.fsh**, **.txt**, **.bin** the sky of the track of that name (alps.crp: Alps.\\*), checked against the unprotected Porsche.exe: sky maps (`st1a`...: 16x16 ARGB, pixel (column j, row i) is the colour of vertex (i, j) of the sky dome, a 16x16 grid curved down from its centre), layer textures (`cc1a`...: clouds, their UV (j, i) times the scale factors), the horizon bitmap `horz` (cut into cells, one per quad of the 16 around the camera; `hor0`, `hor1`... are copies with other details), `hzcl` (16x2: the horizon quads' top and bottom vertex colours). The **.txt** lists sky levels `BEGIN`..`END` by computer capability (HIGH, MEDIUM, LOW) with `#` comments: capability, sky level type (`MULTINORMAL` or `basic`), "does this layer block the sun", then weather regions A and B (MULTINORMAL: 3 sky maps (ARGB, `none`), 3 X scale factors, 3 Y scale factors, move ratio (0 still, 50 fast, 400 slow), 3 wind speeds (0..10), 3 wind directions (degrees, north 0, east 90), warp speed, warp amount (0..1 of the UV); basic: sky map, sky map alpha (`none`, `noise`, `speed`), texture, X and Y scale factor, move ratio, wind speed, wind direction, warp speed, warp amount), then (MULTINORMAL) 3 textures: "the number of textures determines how many layers you have" (`flat` = an untextured layer, `none` = no layer; layer i is texture i coloured by sky map i). The **.bin**: {render_type(eac.maps.Nfs5SkyBin())}. See `library/utils/nfs5_sky_to_spherical.py`.

**\\*.VIV** archive with some data. {render_type(eac.archives.BigfBlock())}

**GameData/Track/Data/tr\\<nn\\>a.viv** archive of `.can` files (not parsed). {render_type(eac.archives.C0fbBlock())}""",
        'blocks': {
            'Archives': [
                eac.archives.ShpiBlock(),
                eac.archives.BigfBlock(),
                eac.archives.BigfItemDescriptionBlock(),
                eac.archives.C0fbBlock(),
                eac.archives.C0fbItemDescriptionBlock(),
                eac.archives.EaSoundBank(),
            ],
            'Maps': [
                eac.maps.Nfs5SkyBin(),
                eac.maps.Nfs5Junctions(),
                eac.maps.Nfs5Junction(),
                eac.maps.Nfs5WallEdges(),
                eac.maps.Nfs5WallEdge(),
                eac.maps.Nfs5Flares(),
                eac.maps.Nfs5Flare(),
                eac.maps.Nfs5TrackScene(),
                eac.maps.Nfs5AudioElement(),
                eac.maps.Nfs5GeomElement(),
                eac.maps.Nfs5TriggerElement(),
                eac.maps.Nfs5CameraElement(),
            ],
            'Physics': [
                eac.car_specs.Nfs5CarPhysics(),
                eac.car_specs.Nfs5CarAi(),
                eac.car_specs.Nfs5CarParts(),
                eac.car_specs.Nfs5CarPart(),
                eac.car_specs.Nfs5PartGeometryEntry(),
                eac.car_specs.Nfs5Cars(),
                eac.car_specs.Nfs5CarRecord(),
                eac.car_specs.Nfs5DashGauge(),
                eac.car_specs.Nfs5CarPaint(),
                eac.car_specs.Nfs5CarInterior(),
            ],
            'Career': [
                eac_nfs5_career.Nfs5FactoryMissions(),
                eac_nfs5_career.Nfs5FactoryMission(),
                eac_nfs5_career.Nfs5FactoryOpponent(),
                eac_nfs5_career.Nfs5Tournaments(),
                eac_nfs5_career.Nfs5Tournament(),
                eac_nfs5_career.Nfs5TournamentOpponent(),
                eac_nfs5_career.Nfs5TournamentRace(),
                eac_nfs5_career.Nfs5Personalities(),
                eac_nfs5_career.Nfs5Personality(),
                eac_nfs5_ai.Nfs5AiPersonalityTraits(),
                eac_nfs5_ai.Nfs5AiTraits(),
                eac_nfs5_ai.Nfs5AiScripts(),
                eac_nfs5_ai.Nfs5AiScript(),
                eac_nfs5_ai.Nfs5AiScriptAction(),
                eac_nfs5_ai.Nfs5AiScriptStep(),
                eac_nfs5_ai.Nfs5AiGlue(),
                eac_nfs5_ai.Nfs5TrafficConfig(),
                eac_nfs5_ai.Nfs5AiControl(),
                eac_nfs5_ai.Nfs5AiRacingLine(),
                eac_nfs5_ai.Nfs5AiLinePoint(),
            ],
            'Car model files': [
                eac_nfs5_ini.Nfs5TexturePages(),
                eac_nfs5_ini.Nfs5StripePackages(),
                *eac_nfs5_ini.NFS5_INI_SECTIONS,
                eac_ini.IniOtherSection(),
            ],
            'Geometries': [
                eac.geometries.nfs5.CrpGeometry(),
                eac.geometries.nfs5.ArticlePart(),
                eac.geometries.nfs5.TextPart2(),
                eac.geometries.nfs5.TextPart4(),
                eac.geometries.nfs5.MaterialPart(),
                eac.geometries.nfs5.FSHPart(),
                eac.geometries.nfs5.CullingPart(),
                eac.geometries.nfs5.EffectPart(),
                eac.geometries.nfs5.NormalPart(),
                eac.geometries.nfs5.TrianglePart(),
                eac.geometries.nfs5.TransformationPart(),
                eac.geometries.nfs5.UVPart(),
                eac.geometries.nfs5.VertexPart(),
                eac.geometries.nfs5.CrpSimDPart(),
                eac.geometries.nfs5.CrpSplineSlice(),
                eac.geometries.nfs5.CrpSimTPart(),
                eac.geometries.nfs5.CrpBasePart(),
                eac.geometries.nfs5.CrpBasePartData(),
                eac.geometries.nfs5.CrpBaseLodRecord(),
                eac.geometries.nfs5.CrpVertexColorPart(),
                eac.geometries.nfs5.UnkPart2(),
                eac.geometries.nfs5.UnkPart4(),
                eac.geometries.nfs5.MaterialPartData(),
                eac.geometries.nfs5.CullingPartData(),
                eac.geometries.nfs5.CullingInfoRow(),
                eac.geometries.nfs5.EffectPartData(),
                eac.geometries.nfs5.NormalPartData(),
                eac.geometries.nfs5.NormalInfoRow(),
                eac.geometries.nfs5.TrianglePartData(),
                eac.geometries.nfs5.TriangleInfoRowBase(),
                eac.geometries.nfs5.IndexRow(),
                eac.geometries.nfs5.UVData(),
                eac.geometries.nfs5.UVInfoRow(),
                eac.geometries.nfs5.VertexData(),
                eac.geometries.nfs5.VertexInfoRow(),
                eac.geometries.nfs5.VertexColorInfoRow(),
            ],
            'Images': [
                eac.bitmaps.EacImage(),
                eac.bitmaps.EacPalette(),
                eac.bitmaps.ShpiHotSpots(),
                eac.bitmaps.ShpiText(),
            ],
            'Fonts': [
                eac.fonts.FfnFont(),
                eac.fonts.GlyphDefinition(),
                eac.fonts.KerningItem(),
            ],
            'Audio': [
                eac.audios.EaAudioStreams(),
                eac.audios.EaAudioStream(),
                eac.audios.EaSoundPatch(),
                eac.audios.EaSoundPatchTag(),
            ],
            # 'Misc': [
            # ]
        },
    },
    'nfs6': {
        'file_name': 'NFS6.md',
        'title': 'Need for Speed: Hot Pursuit 2 (NFSHP2, PC) file specs',
        'file_list': f"""**compNN.o**, **trackg.o**, **skyg.o**, **levelNN\\levelG.o** track geometry. {render_type(eac.geometries.EaglModel())}

**tracks\\<location\\>\\persist.viv** **skyg.o** + **sky.fsh** the location's sky (every levelNN of the location draws the same one): meshes around the camera (cloud cap, sky band, horizon ring, the sea below the horizon in Medit, Parkland and Tropics), drawn in render method order, alpha blended, 12.4 units below the eye (NFSHP2.exe, see `library/utils/nfs6_sky_to_spherical.py`). **Tr.ini** (`[strip]` horizon, `[clouds]`, `[sun]`...), **sun.ini** and **Fog.ini** are not read by NFSHP2.exe; **levelNN\\lighting.ini** sets the sun glow (`[SunGlow]`), ambient and sun light, **levelNN\\drvpath.ini** `[effectsN]` the fog of each compartment (the sky's fog density is FogSkyDensity * FogDensity * 0.04).

**cars\\<car>\\car.viv** car: **car.o** model (also **carRigid.o**, **carM.o** and **carRigidM.o** with left and right windows swapped, **shadow.o**, bones in **skeleton.o**: {render_type(eac.geometries.EaglModel())}), **car.fsh** wheel textures. {render_type(eac.archives.BigfBlock())}

**cars\\<car>\\skin.viv** car paint textures **skinNN.fsh**, their colors are in **vehicle.ini**. {render_type(eac.archives.BigfBlock())}

**levelNN\\aipaths.dat** race route. {render_type(eac.maps.Nfs6AiPaths())}

**levelNN\\level.dat** the level's objects: the start / finish line, the start grid, the game objects. {render_type(eac.maps.Nfs6LevelData())}

**levelNN\\drvpath.ini** the compartments the race streams along its route, their fog. {render_type(eac.maps.Nfs6DrvPathIni())}

The race of a level (what the track viewer's route editing writes): `resources/eac/maps/nfs6_race.py`.

**cars\\<car>\\car.ini**, **car_hp.ini**, **car_cop.ini**, **carracer.ini** car physics (player, hot pursuit, police, AI racer). {render_type(nfs6_car_specs.Nfs6CarIni())}

**cars\\<car>\\vehicle.ini** shading, skins, paint swatches, light glows. {render_type(nfs6_car_specs.Nfs6VehicleIni())}

**cars\\<car>\\bounds.ini** bounding boxes. {render_type(nfs6_car_specs.Nfs6BoundsIni())}

**cars\\<car>\\geomdata.ini** levels of detail and damage zones of the model's geometries. {render_type(nfs6_car_specs.Nfs6GeomDataIni())}

**cars\\<car>\\damage.ini**, **lod.ini** (not read by the game). {render_type(nfs6_car_specs.Nfs6DamageIni())}, {render_type(nfs6_car_specs.Nfs6LodIni())}

**cars\\Cars.ini** the car list. {render_type(nfs6_car_specs.Nfs6CarsIni())}

**cars\\Cameras.ini** race cameras. {render_type(nfs6_car_specs.Nfs6CamerasIni())}

**cars\\RearView.ini** (not read by the game). {render_type(nfs6_car_specs.Nfs6RearViewIni())}

**cars\\reflection.ini** car reflections. {render_type(nfs6_car_specs.Nfs6ReflectionIni())}

**cars\\cartable.viv** engine sound tables **engine.rpm**, **engine.ctb**, **engine.htb**, **engine.ltb**, **engine.btb**. {render_type(nfs6_car_specs.Nfs6EngineAudioTable())}

**audio/music/\\*.asf** song (names in **music.ini**), **audio/speech/\\<language\\>/radio.viv** police radio speech (EA MicroTalk, not decoded). {render_type(eac.audios.EaAudioStreams())}

**\\*.BNK** sound bank. {render_type(eac.archives.EaSoundBank())}

**\\*.FFN** bitmap font. {render_type(eac.fonts.FfnFont())}

**\\*.FSH** image archive. {render_type(eac.archives.ShpiBlock())}

**\\*.VIV** archive with some data. {render_type(eac.archives.BigfBlock())}""",
        'blocks': {
            'Archives': [
                eac.archives.ShpiBlock(),
                eac.archives.BigfBlock(),
                eac.archives.BigfItemDescriptionBlock(),
                eac.archives.EaSoundBank(),
            ],
            'Geometries': [
                eac.geometries.EaglModel(),
                eac.geometries.EaglSectionHeader(),
            ],
            'Maps': [
                eac.maps.Nfs6AiPaths(),
                eac.maps.Nfs6AiPathGraph(),
                eac.maps.Nfs6AiPath(),
                eac.maps.Nfs6AiPathPoint(),
                eac.maps.Nfs6LevelData(),
                eac.maps.Nfs6LevelGobDefinitions(),
                eac.maps.Nfs6LevelGob(),
                eac.maps.Nfs6LevelGobReference(),
                eac.maps.Nfs6LevelGobModel(),
                eac.maps.Nfs6LevelObjects(),
                eac.maps.Nfs6LevelPlacement(),
                eac.maps.Nfs6DrvPathIni(),
                *eac_maps_nfs6.NFS6_DRVPATH_SECTIONS,
            ],
            'Car specs': [
                nfs6_car_specs.Nfs6CarIni(),
                nfs6_car_specs.Nfs6CarHpIni(),
                nfs6_car_specs.Nfs6CarCopIni(),
                nfs6_car_specs.Nfs6CarRacerIni(),
                nfs6_car_specs.Nfs6VehicleIni(),
                nfs6_car_specs.Nfs6CarsIni(),
                nfs6_car_specs.Nfs6BoundsIni(),
                nfs6_car_specs.Nfs6GeomDataIni(),
                nfs6_car_specs.Nfs6DamageIni(),
                nfs6_car_specs.Nfs6LodIni(),
                nfs6_car_specs.Nfs6CamerasIni(),
                nfs6_car_specs.Nfs6RearViewIni(),
                nfs6_car_specs.Nfs6ReflectionIni(),
                nfs6_car_specs.Nfs6EngineAudioTable(),
                *nfs6_car_specs.NFS6_CAR_SPEC_SECTIONS,
                eac_ini.IniOtherSection(),
            ],
            'Images': [
                eac.bitmaps.EacImage(),
                eac.bitmaps.EacPalette(),
                eac.bitmaps.ShpiHotSpots(),
                eac.bitmaps.ShpiText(),
            ],
            'Fonts': [
                eac.fonts.FfnFont(),
                eac.fonts.GlyphDefinition(),
                eac.fonts.KerningItem(),
            ],
            'Audio': [
                eac.audios.EaAudioStreams(),
                eac.audios.EaAudioStream(),
                eac.audios.EaSoundPatch(),
                eac.audios.EaSoundPatchTag(),
            ],
            # 'Misc': [
            # ]
        },
    },
    'nfs6_ps2': {
        'file_name': 'NFS6_PS2.md',
        'title': 'Need for Speed: Hot Pursuit 2 (NFSHP2, PlayStation 2) file specs',
        'file_list': f"""The disc keeps every file in **NFSHP2/ZZDATA.BIN**, listed by **NFSHP2/ZDIR.BIN**: 12-byte entries (Black Box hash of the file path, 2048-byte sector, size). The paths are not stored: the executable SLUS_203.62 has them (e.g. "TRACKS\\TRACKB%d.LZC").

**TRACKS/TRACKB\\<track\\>.LZC** track bundle (track = location * 10 + variant, locations 1, 2, 3, 4 and 6): sceneries, meshes, track paths, routes, the ground and wall polygons of the physics and other race data. Opened in the track viewer with its textures and sky. COMP-compressed: {render_type(blackbox_archives.Nfs6Ps2CompressedBlock())}. Next to the track's meshes the converter writes `textures.json` (the GS render settings of every exported texture), the objects drawn in races of one direction only (scenery instance flags 0x4 / 0x8: barriers, start lines) as `race_objects_forward` / `race_objects_backward` scenes with `race_objects.json` (their pivots and instances), and the topology polygons for other physics engines: `terrain_chunk_<n>.collision.json` per terrain chunk, or one `collision.json` for a track exported whole (format: `serializers/nfs6_ps2_collision.py`)

**CARS/\\<car\\>/GEOMETRY.LZC** car model (COMP-compressed; GEOMETRY.BIN uncompressed): its meshes and collision hull. Textures are in **CARS/TEXTURES.BIN** and **GLOBAL/GLOBALB.LZC**, which has the car types table (wheels, physics values). {render_type(blackbox_maps_nfs6_ps2.Nfs6Ps2CarGeometry())}

**GLOBAL/GLOBALB.LZC** global chunk bundle: besides textures and lighting materials the car types table and paints, the settings of every track ({render_type(blackbox_maps_nfs6_ps2.Nfs6Ps2TrackInfos())}), the driver characters and their body types, the AI's difficulty settings ({render_type(blackbox_maps_nfs6_ps2.Nfs6Ps2DifficultyInfo())}). {render_type(blackbox_maps_nfs6_ps2.Nfs6Ps2ChunkBundle())}

**GLOBAL/INGAMEB.LZC** (the race props, the drivers), **FRONTEND/FRONTB.LZC** (the front end's platform, track minis and car cover), a car's **DASHGEOM.BIN** (its dashboard), **GLOBAL/CHARACTERSA.BIN** (the drivers): bundles of models, opened as an archive of their chunks, a mesh pack as a list of its meshes, each in the model editor with the game's shading, a texture pack as a list of its images. {render_type(blackbox_maps_nfs6_ps2.Nfs6Ps2ModelBundle())}

**TRACKS/TEX\\<track\\>LOCATION.BIN**, **TRACKS/TEX\\<track\\>TRACK.BIN**, **GLOBAL/\\*.BIN** texture packs and other chunk bundles. {render_type(blackbox_maps_nfs6_ps2.Nfs6Ps2ChunkBundle())}

**SOUND/JUKEBOXM.JBC** in-game music: the songs of the PC game, stereo PS-ADPCM. {render_type(blackbox_audios_nfs6_ps2.Nfs6Ps2Jukebox())}""",
        'blocks': {
            'Maps': [
                blackbox_maps_nfs6_ps2.Nfs6Ps2TrackBundle(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2ModelBundle(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2ChunkBundle(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2Scenery(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2SceneryHeader(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2SceneryInfos(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2SceneryInfo(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2SceneryInstances(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2SceneryInstance(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2VisibleZones(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2VisibleZone(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2TrackPath(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2TrackPathHeader(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2TrackPathRecord(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2TrackPathPoints(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2TrackPathPoint(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2TrackPositionMarkers(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2TrackPositionMarker(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2TrackRoutes(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2TrackRoute(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2TrackRouteDrivingLine(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2TrackRoutePoint(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2Signposts(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2Signpost(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2TopologyTreeNodes(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2TopologyTreeNode(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2TopologyTreeSquares(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2TopologyTreeSquare(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2TopologyTreePolygons(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2TopologyTreePolygon(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2TopologyTreeIndexes(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2TrackInfos(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2ThisTrackInfo(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2TrackInfo(),
            ],
            'AI and drivers': [
                blackbox_maps_nfs6_ps2.Nfs6Ps2DifficultyInfo(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2DifficultySkill(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2CharacterInfos(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2CharacterInfo(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2BodyTypeInfos(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2BodyTypeInfo(),
            ],
            'Cars': [
                blackbox_maps_nfs6_ps2.Nfs6Ps2CarGeometry(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2CarTypeInfos(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2CarTypeInfo(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2CarWheel(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2CarTire(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2CarRigidBody(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2CarSuspension(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2CarDriveTrain(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2CarEngine(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2CarAero(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2CarControls(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2CarEngineSound(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2CarCamera(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2CarCameraView(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2CarGauges(),
                blackbox_geometries_nfs6_ps2.Nfs6Ps2CollisionVolumes(),
                blackbox_geometries_nfs6_ps2.Nfs6Ps2Polyhedron(),
                blackbox_geometries_nfs6_ps2.Nfs6Ps2PolyhedronVertices(),
                blackbox_geometries_nfs6_ps2.Nfs6Ps2PolyhedronVertex(),
                blackbox_geometries_nfs6_ps2.Nfs6Ps2PolyhedronEdges(),
                blackbox_geometries_nfs6_ps2.Nfs6Ps2PolyhedronEdge(),
                blackbox_geometries_nfs6_ps2.Nfs6Ps2PolyhedronFaces(),
                blackbox_geometries_nfs6_ps2.Nfs6Ps2PolyhedronFace(),
                blackbox_geometries_nfs6_ps2.Nfs6Ps2PolyhedronPlanes(),
                blackbox_geometries_nfs6_ps2.Nfs6Ps2PolyhedronPlane(),
            ],
            'Images': [
                blackbox_bitmaps_nfs6_ps2.Nfs6Ps2TexturePack(),
                blackbox_bitmaps_nfs6_ps2.Nfs6Ps2TexturePackHeader(),
                blackbox_bitmaps_nfs6_ps2.Nfs6Ps2TextureInfos(),
                blackbox_bitmaps_nfs6_ps2.Nfs6Ps2TextureInfo(),
                blackbox_bitmaps_nfs6_ps2.Nfs6Ps2MipLevel(),
                blackbox_bitmaps_nfs6_ps2.Nfs6Ps2TextureData(),
            ],
            'Geometries': [
                blackbox_geometries_nfs6_ps2.Nfs6Ps2SolidPack(),
                blackbox_geometries_nfs6_ps2.Nfs6Ps2SolidPackHeader(),
                blackbox_geometries_nfs6_ps2.Nfs6Ps2Mesh(),
                blackbox_geometries_nfs6_ps2.Nfs6Ps2MeshHeader(),
                blackbox_geometries_nfs6_ps2.Nfs6Ps2MeshTextures(),
                blackbox_geometries_nfs6_ps2.Nfs6Ps2MeshDrawGroups(),
                blackbox_geometries_nfs6_ps2.Nfs6Ps2MeshDrawGroup(),
                blackbox_geometries_nfs6_ps2.Nfs6Ps2MeshVifData(),
                blackbox.geometries.ZeroChunk(),
                blackbox.geometries.UnknownChunk(),
            ],
            'Audio': [
                blackbox_audios_nfs6_ps2.Nfs6Ps2Jukebox(),
                blackbox_audios_nfs6_ps2.Nfs6Ps2JukeboxGroup(),
                blackbox_audios_nfs6_ps2.Nfs6Ps2JukeboxEntry(),
                blackbox_audios_nfs6_ps2.Nfs6Ps2JukeboxTrack(),
            ],
        },
    },
    'nfsu': {
        'file_name': 'NFSU.md',
        'title': 'Need for Speed: Underground (NFSU) file specs',
        'file_list': f"""**CARS/\\*/GEOMETRY.BIN** car geometry. {render_type(blackbox.geometries.NfsuBinGeometry())}

**TRACKS/TRACKBnnnn.lzc** race bundle (JDLZ-compressed): streaming sections table, the drivable sections' boundaries and visible lists, race data (route, start grids and timing lines, roads, the ground for the physics). Opened in the world editor together with the city sections from **TRACKS/STREAM\\*.BUN** next to it (every circuit and sprint race: all of Olympic City, **TRACKS/STREAML1RA.BUN**); its route edited there and saved as another race of its kind. {render_type(blackbox_maps_nfsu.NfsuTrackBundle())}

**TRACKS/STREAM\\*.BUN** streamed city sections (scenery, geometry, textures), each 0x800-aligned. {render_type(blackbox_maps_nfsu.NfsuChunkBundle())}

**TRACKS/TEXnnnnTRACK.BIN**, **GLOBAL/\\*.BIN** texture packs and other chunk bundles. {render_type(blackbox_maps_nfsu.NfsuChunkBundle())}

**GLOBAL/GLOBALB.BUN** chunk bundle: the car types (names, physics, performance upgrades), the car part database, light materials, the races. {render_type(blackbox_maps_nfsu.NfsuChunkBundle())}""",
        'blocks': {
            'Maps': [
                blackbox_maps_nfsu.NfsuTrackBundle(),
                blackbox_maps_nfsu.NfsuChunkBundle(),
                blackbox_maps_nfsu.NfsuStreamingSections(),
                blackbox_maps_nfsu.NfsuStreamingSection(),
                blackbox_maps_nfsu.NfsuScenery(),
                blackbox_maps_nfsu.NfsuScenerySectionHeader(),
                blackbox_maps_nfsu.NfsuSceneryInfos(),
                blackbox_maps_nfsu.NfsuSceneryInfo(),
                blackbox_maps_nfsu.NfsuSceneryInstances(),
                blackbox_maps_nfsu.NfsuSceneryInstance(),
                blackbox_maps_nfsu.NfsuVisibleSections(),
                blackbox_maps_nfsu.NfsuSectionBoundaries(),
                blackbox_maps_nfsu.NfsuSectionBoundary(),
                blackbox_maps_nfsu.NfsuVisibleSectionLists(),
                blackbox_maps_nfsu.NfsuVisibleSectionList(),
                blackbox_maps_nfsu.NfsuRaceDrivableSections(),
                blackbox_maps_nfsu.NfsuRaceDrivableSectionList(),
                blackbox_maps_nfsu.NfsuRaceLoadedSections(),
                blackbox_maps_nfsu.NfsuRaceLoadedSectionList(),
                blackbox_maps_nfsu.NfsuTrackPath(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2TrackPathHeader(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2TrackPathRecord(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2TrackPathPoints(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2TrackPathPoint(),
                blackbox_maps_nfsu.NfsuTrackPathZones(),
                blackbox_maps_nfsu.NfsuTrackPathZone(),
                blackbox_maps_nfsu.NfsuPositionMarkers(),
                blackbox_maps_nfsu.NfsuPositionMarker(),
                blackbox_maps_nfsu.NfsuRoads(),
                blackbox_maps_nfsu.NfsuRoad(),
                blackbox_maps_nfsu.NfsuRoadLane(),
                blackbox_maps_nfsu.NfsuRoadNode(),
                blackbox_maps_nfsu.NfsuTopologyTreeNodes(),
                blackbox_maps_nfs6_ps2.Nfs6Ps2TopologyTreeNode(),
                blackbox_maps_nfsu.NfsuTopologyTreeSquares(),
                blackbox_maps_nfsu.NfsuTopologyTreeSquare(),
                blackbox_maps_nfsu.NfsuTopologyTreePolygons(),
                blackbox_maps_nfsu.NfsuTopologyTreePolygon(),
                blackbox_maps_nfsu.NfsuTopologyTreeIndexes(),
                blackbox_maps_nfsu.NfsuTopologyTreeBounds(),
                blackbox_maps_nfsu.NfsuTrackInfos(),
                blackbox_maps_nfsu.NfsuTrackInfo(),
                blackbox_maps_nfsu.NfsuRaceMessages(),
                blackbox_maps_nfsu.NfsuRaceMessage(),
            ],
            'Images': [
                blackbox_bitmaps_nfsu.NfsuTexturePack(),
                blackbox_bitmaps_nfsu.NfsuTexturePackHeader(),
                blackbox_bitmaps_nfsu.NfsuTextureHashes(),
                blackbox_bitmaps_nfsu.NfsuTextureLocations(),
                blackbox_bitmaps_nfsu.NfsuTextureLocation(),
                blackbox_bitmaps_nfsu.NfsuTextureInfos(),
                blackbox_bitmaps_nfsu.NfsuTextureInfo(),
                blackbox_bitmaps_nfsu.NfsuTextureFormats(),
                blackbox_bitmaps_nfsu.NfsuTextureFormat(),
                blackbox_bitmaps_nfsu.NfsuTexturePackInfo(),
                blackbox_bitmaps_nfsu.NfsuTexturePackDataContainer(),
                blackbox_bitmaps_nfsu.NfsuTextureData(),
            ],
            'Geometries': [
                blackbox.geometries.NfsuBinGeometry(),
                blackbox.geometries.ZeroChunk(),
                blackbox.geometries.UnknownChunk(),
                blackbox.geometries.Chunk80034020(),
                blackbox_geometries_nfsu.NfsuCollisionHull(),
                blackbox_geometries_nfsu.NfsuCollisionHullVertices(),
                blackbox_geometries_nfsu.NfsuCollisionHullVertex(),
                blackbox_geometries_nfsu.NfsuCollisionHullAdjacency(),
                blackbox.geometries.NfsuMeshChunk(),
                blackbox.geometries.NfsuMeshFacesChunk(),
                blackbox.geometries.MeshVerticesChunk(),
                blackbox.geometries.NfsuMeshMaterialsChunk(),
                blackbox.geometries.NfsuMeshMaterial(),
                blackbox.geometries.Chunk80134100(),
                blackbox.geometries.Chunk00134002(),
                blackbox.geometries.Chunk00134003(),
                blackbox.geometries.Chunk00134011(),
                blackbox.geometries.Chunk00134012(),
                blackbox.geometries.Chunk00134013(),
                blackbox.geometries.Chunk001340XX(),
                blackbox.geometries.Chunk80134008(),
                blackbox.geometries.NfsuMeshDescriptorChunk(),
                blackbox.geometries.Chunk80134001(),
                blackbox.geometries.Chunk80134020(),
                blackbox.geometries.NfsuVec3(),
                blackbox.geometries.NfsuVertex(),
                blackbox.geometries.NfsuVertexNoNormal(),
                blackbox.geometries.NfsuVertexSkinned(),
            ],
            'Cars': [
                blackbox_nfsu_cars.NfsuCarTypeInfos(),
                blackbox_nfsu_cars.NfsuCarTypeInfo(),
                blackbox_nfsu_cars.NfsuCarTypeWheel(),
                blackbox_nfsu_cars.NfsuCarTypeTire(),
                blackbox_nfsu_cars.NfsuCarTypeRigidBody(),
                blackbox_nfsu_cars.NfsuCarTypeSuspension(),
                blackbox_nfsu_cars.NfsuCarTypeDriveTrain(),
                blackbox_nfsu_cars.NfsuCarTypeEngine(),
                blackbox_nfsu_cars.NfsuCarTypeAero(),
                blackbox_nfsu_cars.NfsuCarTypeControls(),
                blackbox_nfsu_cars.NfsuCarTypeNitrous(),
                blackbox_nfsu_cars.NfsuWeightUpgrade(),
                blackbox_nfsu_cars.NfsuEngineUpgrade(),
                blackbox_nfsu_cars.NfsuTurboUpgrade(),
                blackbox_nfsu_cars.NfsuTireUpgrade(),
                blackbox_nfsu_cars.NfsuAeroUpgrade(),
                blackbox_nfsu_cars.NfsuBrakeUpgrade(),
                blackbox_nfsu_cars.NfsuSuspensionUpgrade(),
                blackbox_nfsu_cars.NfsuUniqueUpgrades(),
                blackbox_nfsu_cars.NfsuCarTypeEngineSound(),
                blackbox_nfsu_cars.NfsuCarTypeCamera(),
                blackbox_nfsu_cars.NfsuCarTypeCameraView(),
                blackbox_nfsu_cars.NfsuCarTypeGauges(),
            ],
            # 'Fonts': [
            # ],
            # 'Audio': [
            # ],
            # 'Misc': [
            # ]
        },
    },
    'nfsu2': {
        'file_name': 'NFSU2.md',
        'title': 'Need for Speed: Underground 2 (NFSU2) file specs',
        'file_list': f"""**CARS/\\*/GEOMETRY.BIN** car geometry. {render_type(blackbox.geometries.NfsuBinGeometry())}

**CARS/\\*/TEXTURES.BIN**, **CARS/TEXTURES.BIN** car texture packs, every texture compressed separately (JDLZ or HUFF). {render_type(blackbox_maps_nfsu.NfsuChunkBundle())}

**TRACKS/L4Rx.BUN** location bundle (L4RA: Bayview): streaming sections table, the sections' boundaries and visible lists, scenery overrides and groups, streamer barriers. Opened in the world editor together with the city sections from **TRACKS/STREAML4Rx.BUN** next to it. {render_type(blackbox_maps_nfsu.Nfsu2LocationBundle())}

**TRACKS/STREAML4Rx.BUN** streamed city sections (scenery, geometry, textures), each 0x800-aligned. {render_type(blackbox_maps_nfsu.NfsuChunkBundle())}

**TRACKS/ROUTESL4Rx/Routes\\*.bin** roads of the location (RoutesAll.bin: every road, drawn over the world editor's world of **TRACKS/L4Rx.BUN**), of free roam and of each race (forward / backward). {render_type(blackbox_maps_nfsu.NfsuChunkBundle())}

**GLOBAL/GLOBALB.LZC** global textures (chrome, grilles, ...) and other data. {render_type(blackbox_maps_nfsu.NfsuChunkBundle())}, [compressed](eac_compressions.md)

**GLOBAL/\\*.BUN**, **GLOBAL/\\*.BIN** texture packs and other chunk bundles. {render_type(blackbox_maps_nfsu.NfsuChunkBundle())}""",
        'blocks': {
            'Maps': [
                blackbox_maps_nfsu.Nfsu2LocationBundle(),
                blackbox_maps_nfsu.NfsuChunkBundle(),
                blackbox_maps_nfsu.Nfsu2StreamingSections(),
                blackbox_maps_nfsu.Nfsu2StreamingSection(),
                blackbox_maps_nfsu.Nfsu2VisibleSections(),
                blackbox_maps_nfsu.Nfsu2VisibleSectionsHeader(),
                blackbox_maps_nfsu.Nfsu2SectionBoundaries(),
                blackbox_maps_nfsu.Nfsu2SectionBoundary(),
                blackbox_maps_nfsu.Nfsu2VisibleSectionLists(),
                blackbox_maps_nfsu.Nfsu2VisibleSectionList(),
                blackbox_maps_nfsu.Nfsu2Scenery(),
                blackbox_maps_nfsu.NfsuScenerySectionHeader(),
                blackbox_maps_nfsu.Nfsu2SceneryInfos(),
                blackbox_maps_nfsu.Nfsu2SceneryInfo(),
                blackbox_maps_nfsu.Nfsu2SceneryInstances(),
                blackbox_maps_nfsu.Nfsu2SceneryInstance(),
                blackbox_maps_nfsu2.Nfsu2Roads(),
                blackbox_maps_nfsu2.Nfsu2Road(),
                blackbox_maps_nfsu2.Nfsu2RoadNode(),
            ],
            'Images': [
                blackbox_bitmaps_nfsu.NfsuTexturePack(),
                blackbox_bitmaps_nfsu.NfsuTexturePackHeader(),
                blackbox_bitmaps_nfsu.NfsuTextureHashes(),
                blackbox_bitmaps_nfsu.NfsuCompressedTextures(),
                blackbox_bitmaps_nfsu.NfsuCompressedTexture(),
                blackbox_bitmaps_nfsu.NfsuTextureInfos(),
                blackbox_bitmaps_nfsu.NfsuTextureInfo(),
                blackbox_bitmaps_nfsu.NfsuTextureFormats(),
                blackbox_bitmaps_nfsu.NfsuTextureFormat(),
                blackbox_bitmaps_nfsu.NfsuTexturePackInfo(),
                blackbox_bitmaps_nfsu.NfsuTexturePackDataContainer(),
                blackbox_bitmaps_nfsu.NfsuTextureData(),
            ],
            'Geometries': [
                blackbox.geometries.NfsuBinGeometry(),
                blackbox.geometries.ZeroChunk(),
                blackbox.geometries.UnknownChunk(),
                blackbox.geometries.Chunk80034020(),
                blackbox.geometries.NfsuMeshChunk(),
                blackbox.geometries.NfsuMeshFacesChunk(),
                blackbox.geometries.MeshVerticesChunk(),
                blackbox.geometries.NfsuMeshMaterialsChunk(),
                blackbox.geometries.NfsuMeshMaterial(),
                blackbox.geometries.Chunk80134100(),
                blackbox.geometries.Chunk00134002(),
                blackbox.geometries.Chunk00134003(),
                blackbox.geometries.Chunk00134011(),
                blackbox.geometries.Chunk00134012(),
                blackbox.geometries.Chunk00134013(),
                blackbox.geometries.Chunk001340XX(),
                blackbox.geometries.Chunk80134008(),
                blackbox.geometries.NfsuMeshDescriptorChunk(),
                blackbox.geometries.Chunk80134001(),
                blackbox.geometries.Chunk80134020(),
                blackbox.geometries.NfsuVec3(),
                blackbox.geometries.NfsuVertex(),
                blackbox.geometries.NfsuVertexNoNormal(),
                blackbox.geometries.NfsuVertexSkinned(),
            ],
        },
    },
    'nfsmw': {
        'file_name': 'NFSMW.md',
        'title': 'Need for Speed: Most Wanted (NFSMW, 2005) file specs',
        'file_list': f"""**CARS/\\*/GEOMETRY.BIN** car geometry. {render_type(blackbox.geometries.NfsuBinGeometry())}

**CARS/\\*/TEXTURES.BIN**, **CARS/TEXTURES.BIN** car texture packs, every texture compressed separately (JDLZ or HUFF). {render_type(blackbox_maps_nfsu.NfsuChunkBundle())}

**TRACKS/L2RA.BUN** location bundle (Rockport): streaming sections table, the sections' boundaries and visible lists, scenery overrides, groups and hierarchies, its road network. Opened in the world editor together with the city sections from **TRACKS/STREAML2RA.BUN** next to it. {render_type(blackbox_maps_nfsu.NfsmwLocationBundle())}

**TRACKS/STREAML2RA.BUN** streamed city sections (scenery, geometry, textures), each 0x800-aligned. {render_type(blackbox_maps_nfsu.NfsuChunkBundle())}

**GLOBAL/GLOBALB.BUN** global textures (chrome, grilles, ...) and other data. {render_type(blackbox_maps_nfsu.NfsuChunkBundle())}

**GLOBAL/\\*.BUN**, **GLOBAL/\\*.BIN** texture packs and other chunk bundles. {render_type(blackbox_maps_nfsu.NfsuChunkBundle())}""",
        'blocks': {
            'Maps': [
                blackbox_maps_nfsu.NfsmwLocationBundle(),
                blackbox_maps_nfsu.NfsuChunkBundle(),
                blackbox_maps_nfsu.NfsmwStreamingSections(),
                blackbox_maps_nfsu.NfsmwStreamingSection(),
                blackbox_maps_nfsu.NfsmwVisibleSections(),
                blackbox_maps_nfsu.NfsmwVisibleSectionsHeader(),
                blackbox_maps_nfsu.NfsmwSectionBoundaries(),
                blackbox_maps_nfsu.NfsmwSectionBoundary(),
                blackbox_maps_nfsu.NfsmwVisibleSectionLists(),
                blackbox_maps_nfsu.NfsmwVisibleSectionList(),
                blackbox_maps_nfsu.NfsmwScenery(),
                blackbox_maps_nfsu.NfsuScenerySectionHeader(),
                blackbox_maps_nfsu.NfsmwSceneryInfos(),
                blackbox_maps_nfsu.NfsmwSceneryInfo(),
                blackbox_maps_nfsu.NfsmwSceneryInstances(),
                blackbox_maps_nfsu.NfsmwSceneryInstance(),
                blackbox_maps_nfsmw.NfsmwRoadNetwork(),
                blackbox_maps_nfsmw.NfsmwCarpEntry(),
                blackbox_maps_nfsmw.NfsmwRoadGrid(),
                blackbox_maps_nfsmw.NfsmwRoadNetworkHeader(),
                blackbox_maps_nfsmw.NfsmwRoadNode(),
                blackbox_maps_nfsmw.NfsmwRoadProfile(),
                blackbox_maps_nfsmw.NfsmwRoad(),
                blackbox_maps_nfsmw.NfsmwRoadSegment(),
            ],
            'Images': [
                blackbox_bitmaps_nfsu.NfsuTexturePack(),
                blackbox_bitmaps_nfsu.NfsuTexturePackHeader(),
                blackbox_bitmaps_nfsu.NfsuTextureHashes(),
                blackbox_bitmaps_nfsu.NfsuCompressedTextures(),
                blackbox_bitmaps_nfsu.NfsuCompressedTexture(),
                blackbox_bitmaps_nfsu.NfsuTextureInfos(),
                blackbox_bitmaps_nfsu.NfsuTextureInfo(),
                blackbox_bitmaps_nfsu.NfsuTextureFormats(),
                blackbox_bitmaps_nfsu.NfsuTextureFormat(),
                blackbox_bitmaps_nfsu.NfsuTexturePackInfo(),
                blackbox_bitmaps_nfsu.NfsuTexturePackDataContainer(),
                blackbox_bitmaps_nfsu.NfsuTextureData(),
            ],
            'Geometries': [
                blackbox.geometries.NfsuBinGeometry(),
                blackbox.geometries.ZeroChunk(),
                blackbox.geometries.UnknownChunk(),
                blackbox.geometries.Chunk80034020(),
                blackbox.geometries.NfsmwMeshChunk(),
                blackbox.geometries.NfsmwMeshFacesChunk(),
                blackbox.geometries.NfsmwMeshVerticesChunk(),
                blackbox.geometries.NfsmwMeshMaterialsChunk(),
                blackbox.geometries.NfsmwMeshMaterial(),
                blackbox.geometries.NfsmwMeshMaterialName(),
                blackbox.geometries.Chunk80134100(),
                blackbox.geometries.Chunk00134002(),
                blackbox.geometries.Chunk00134003(),
                blackbox.geometries.NfsmwMeshHeaderChunk(),
                blackbox.geometries.Chunk00134012(),
                blackbox.geometries.Chunk00134013(),
                blackbox.geometries.Chunk001340XX(),
                blackbox.geometries.Chunk80134008(),
                blackbox.geometries.NfsuMeshDescriptorChunk(),
                blackbox.geometries.Chunk80134001(),
                blackbox.geometries.Chunk80134020(),
                blackbox.geometries.NfsuVec3(),
                blackbox.geometries.NfsuVertex(),
                blackbox.geometries.NfsmwVertex44(),
                blackbox.geometries.NfsmwVertex60(),
                blackbox.geometries.NfsuVertexSkinned(),
            ],
        },
    },
}

with open('resources/README.md', 'w') as f:
    f.write(f'# **File specs per game** #\n\n')
    f.write(
        'These specs are generated by [TailsLab](../README.md) (formerly NFS Resources Converter) from the same '
        'Python block definitions it parses and writes the files with, so they describe exactly what the parser '
        'reads.\n\n'
    )
    for game in EXPORT_RESOURCES.values():
        f.write(f'- [{game["title"]}]({game["file_name"]})\n\n')

for game in EXPORT_RESOURCES.values():
    try:
        old_contents = open('resources/' + game['file_name'], 'r').read()
    except FileNotFoundError:
        old_contents = ''
    new_contents = f"""# **{game['title']}** #

*Last time updated: {datetime.now(timezone.utc)}*

*Generated by [TailsLab](../README.md) from its parser code.*


# **Info by file extensions** #

{game['file_list']}

Did not find what you need or some given data is wrong? Please submit an
[issue](https://github.com/AndyGura/tailslab/issues/new)


# **Block specs** #"""
    possible_blocks_filter = [res.__class__ for resources in game['blocks'].values() for res in resources]
    for heading, resources in game['blocks'].items():
        new_contents += f'\n## **{heading}** ##'
        for resource in resources:
            schema = resource.schema
            new_contents += f'\n### **{resource.__class__.__name__.replace("Resource", "")}** ###'
            new_contents += f'\n#### **Size**: {render_value_doc_str(resource.size_doc_str)} bytes ####'
            if schema['block_description']:
                new_contents += f'\n#### **Description**: {schema["block_description"]} ####'
            new_contents += f'\n| Offset | Name | Size (bytes) | Type | Description |'
            new_contents += f'\n| --- | --- | --- | --- | --- |'
            offset = '0'

            def render_field(offset, key, field, extras):
                cells = [
                    render_value_doc_str(offset),
                    f'**{key}**',
                    render_value_doc_str(field.size_doc_str),
                    render_type(field, possible_blocks_filter),
                    render_description(extras),
                ]
                # a `|` of a cell's text (`|speed|`) would end the cell
                return '\n| ' + ' | '.join(cell.replace('|', '\\|') for cell in cells) + ' |'

            for key, field in resource.field_blocks:
                extras = resource.field_extras_map[key]
                usage = extras.get('usage', 'everywhere')
                if usage != 'everywhere' and 'doc' not in usage:
                    continue
                if extras.get('custom_offset'):
                    offset = extras.get('custom_offset')
                if isinstance(field, LengthPrefixedArrayBlock):
                    new_contents += render_field(
                        offset, f'num_{key}', field.length_block, {'description': f'Length of {key} array'}
                    )
                    offset = add_doc_numbers(offset, field.length_block.size_doc_str)
                    tmp_arr_field = ArrayBlock(child=field.child, length=lambda ctx: ctx.data(f'num_{key}'))
                    new_contents += render_field(offset, key, tmp_arr_field, extras)
                    offset = add_doc_numbers(offset, tmp_arr_field.size_doc_str)
                elif isinstance(field, LengthPrefixedUtf8Block):
                    new_contents += render_field(
                        offset, f'len_{key}', field.length_block, {'description': f"Length of '{key}' utf8 block"}
                    )
                    offset = add_doc_numbers(offset, field.length_block.size_doc_str)
                    tmp_utf_field = UTF8Block(length=lambda ctx: ctx.data(f'len_{key}'))
                    new_contents += render_field(offset, key, tmp_utf_field, extras)
                    offset = add_doc_numbers(offset, tmp_utf_field.size_doc_str)
                elif isinstance(field, Padding):
                    new_contents += render_field(offset, key, field, extras)
                    offset = field.to_descr
                else:
                    new_contents += render_field(offset, key, field, extras)
                    offset = add_doc_numbers(offset, field.size_doc_str)
    new_contents += '\n'

    # line 2 is the time of the update
    old_lines, new_lines = old_contents.split('\n'), new_contents.split('\n')
    if old_lines[:2] + old_lines[3:] == new_lines[:2] + new_lines[3:]:
        print('Skip writing ' + game['file_name'] + ': no changes')
    else:
        with open('resources/' + game['file_name'], 'w') as f:
            f.write(new_contents)
