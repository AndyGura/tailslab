from library.read_blocks import DataBlock
from serializers.base import BaseFileSerializer, DelegateBlockSerializer, PlainBinarySerializer
from .archives import (
    ShpiArchiveSerializer,
    ShppArchiveSerializer,
    WwwwArchiveSerializer,
    SoundBankSerializer,
    BigfArchiveSerializer,
)
from .audios import (
    EacsAudioSerializer,
    FfmpegSupportedAudioSerializer,
    EaSoundBankSerializer,
    EaAudioStreamsSerializer,
    Nfs6Ps2JukeboxSerializer,
    Nfs6Ps2JukeboxTrackSerializer,
    SaturnToneBankSerializer,
    TnfsPsxVagBankSerializer,
    TnfsPsxVagSampleSerializer,
)
from .bitmaps import (
    ImageSerializer,
    TargaImageSerializer,
    PcxImageSerializer,
    PsxImageSerializer,
    PaletteSerializer,
    ShpiTextSerializer,
    NfsuTexturePackSerializer,
    Nfs6Ps2TexturePackSerializer,
    PackTextureSerializer,
)
from .fonts import FfnFontSerializer
from .geometries import (
    OripGeometrySerializer,
    OrixGeometrySerializer,
    GeoGeometrySerializer,
    CrpGeometrySerializer,
    Fce3GeometrySerializer,
    FceArtTexturesSerializer,
    Fce4GeometrySerializer,
    EaglModelSerializer,
    Nfs6Ps2CarSerializer,
    Nfs6Ps2ModelBundleSerializer,
    Nfs6Ps2MeshSerializer,
    Nfs6Ps2SolidPackSerializer,
    TnfsSaturnOrixGeometrySerializer,
    NfsuBinGeometrySerializer,
    NfsuSolidSerializer,
)
from .json import (
    JsonSerializer,
    ReversibleJsonSerializer,
    Nfs3CarPhysicsSerializer,
    CarFeDataSerializer,
    Nfs2ReplaySerializer,
)
from .complete_json import CompleteJsonSerializer
from .horizons import EacHorizonSettingsSerializer
from .nfs6_ps2_car_specs import Nfs6Ps2ChunkBundleSerializer
from .nfsu_car_specs import NfsuCarSpecsSerializer
from .ini import IniFileSerializer
from .misc.ea_field_descriptions import EaFieldDescriptionsSerializer
from .maps import (
    TriMapSerializer,
    TnfsPsxTriMapSerializer,
    TrkMapSerializer,
    FrdMapSerializer,
    Nfs4FrdMapSerializer,
    Nfs6AiPathsSerializer,
    Nfs6Ps2TrackBundleSerializer,
)
from .blackbox_world import (
    BlackBoxStreamSerializer,
    NfsuModelBundleSerializer,
    NfsuWorldSerializer,
    Nfsu2WorldSerializer,
    NfsmwWorldSerializer,
)
from .videos import FfmpegSupportedVideoSerializer
from .tnfs_saturn import (
    TnfsSaturnCarBundleSerializer,
    TnfsSaturnFrontendArtSerializer,
    TnfsSaturnGtrExecutableSerializer,
    TnfsSaturnPcxListSerializer,
    TnfsSaturnRlePictureSerializer,
    TnfsSaturnSizedRleImageListSerializer,
    TnfsSaturnSizedRleImageSerializer,
    TnfsSaturnSpriteBanksSerializer,
)


def get_serializer(block: DataBlock, data) -> BaseFileSerializer:
    if isinstance(block, Exception):
        raise block
    serializer_class = block.serializer_class()
    if not serializer_class:
        raise NotImplementedError(f'Serializer for resource {block.__class__.__name__} not implemented!')
    return serializer_class()
