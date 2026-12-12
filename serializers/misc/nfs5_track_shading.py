"""How Porsche.exe draws an NFS5 (Porsche Unleashed) track CRP ("karT"), for the track export's `track_shading.json`:
the shading of each material (`nfs5_track_material_shading`: its EAGL render method and parameters) and the fog keys
of the track's sky settings (`nfs5_track_fog`: `GameData/Track/Sky/<track>.bin`). Notes, addresses and probe scripts:
nfs-web `decomp/nfs5/port-work/track-look/`."""

import struct
from typing import Dict, List, Optional

from serializers.misc.nfs5_car_model import nfs5_material_parameters

# EAGL layer types of the track render methods (Material_RenderStateFactory 0x449b70; below 0x8000
# EaglLayer_CreateDefault 0x53f980)
LAYER_DIFFUSE = 6  # `df`: the vertex colours (the `fd` part, by the `Id` layer 0x4499e0 on the indexed methods)
LAYER_RENDER_STATE = 8  # `Rs`: 6 ints of THRASH states (EaglRenderState_Apply 0x540660)
LAYER_UV_ANIMATION = 0x8001  # `UV` (0x448cc0)
LAYER_FAKE_SORT = 0x800F  # `F1` (0x449aa0), `F2` (0x449af0)

# The render state block of a method without one (EaglRenderState_Apply: the states as THRASH starts)
_DEFAULT_RENDER_STATE = (1, 0, 0, 1, 0, -1)

# The fog key table of the sky settings (FUN_0045a490): 0x30-byte records from here, at most 400
_FOG_KEYS_OFFSET = 0x1A5C
_FOG_KEY_SIZE = 0x30
_FOG_KEYS_MAX = 400


def nfs5_render_method_blocks(data: bytes) -> Dict[int, bytes]:
    """The constant data blocks of an `htMR` render method (`nfs5_render_method`) by their layer key: the parameters
    of a material that has none of its own (16-byte records key, offset, size after the layers, their data after
    them)"""
    num_groups, num_layers, num_blocks = struct.unpack_from('<3I', data, 0x10)
    blocks_at = 0x1C + 16 * (num_groups + num_layers)
    data_at = blocks_at + 16 * num_blocks
    blocks = {}
    for i in range(num_blocks):
        key, offset, size = struct.unpack_from('<3I', data, blocks_at + 16 * i)
        blocks.setdefault(key, data[data_at + offset : data_at + offset + size])
    return blocks


def nfs5_track_material_shading(material: bytes, method: Optional[dict], blocks: Dict[int, bytes]) -> dict:
    """How Porsche.exe draws the triangles of a track `tm` material (`material`: its 312 bytes, `MaterialPartData`) by
    its render method (`nfs5_render_method` of the `htMR` part its +0x10 names, `blocks` its constant data:
    `nfs5_render_method_blocks`), each parameter the material's own else the method's. Only the layers of the groups
    every renderer builds (caps mask 0) count: the night tracks' Opaque has a second group (caps 8, the `NP` layer
    0x8004) drawing their lit windows at night over the first, not drawn here:
    - `method`: the render method's name;
    - `blend`, `blend_mode`, `cull`, `z_bias`: the `Rs` render state block (EaglRenderState_Apply 0x540660, the THRASH
      driver Drivers/dx7z.dll): alpha blending on (state 0xa = 2), the blend (state 0x38: 0 SRCALPHA / INVSRCALPHA,
      1 additive, 2 ZERO / INVSRCALPHA, 3 DESTCOLOR / ZERO), the culling (state 2: 0 none, 1 D3DCULL_CCW, 2
      D3DCULL_CW), the depth bias (state 0x18: x 2^-15 added to the screen z, negative towards the eye);
    - `vertex_colors`: the method has the `df` layer, the vertices take the colours of the `fd` part; without it
      (FullAmbient, FA_*) the `FA` layer (0x448c30) makes them white;
    - `uv_animation`: [mode, speed] of the `UV` layer (0x448cc0) or null: mode 0 v + frac(ticks x speed x 0.0001),
      mode 2 u + (1 - v) x 0.06 sin(ticks x speed x 0.0002 turns), ticks of the 128 Hz timer (0x53c2e0); mode 1
      (frames of a texture strip) is on no track;
    - `two_pass`: the method draws with the `F1` / `F2` layers (FakeSort): at the highest setting of the graphics
      option 0x657d6c (0x6197e8 = 2, GfxOptions_Apply 0x44ec91) twice, without and then with depth writes (THRASH
      state 0x39); else once with point filtering (state 7 = 0)"""
    name = material[0x10:0x20].split(b'\0')[0].decode('latin-1')
    layers = [x for x in method['layers'] if not x['caps']] if method else []
    keys = method['keys'] if method else []
    parameters = nfs5_material_parameters(material)

    def parameter(layer_type: int) -> Optional[bytes]:
        layer = next((x for x in layers if x['type'] == layer_type), None)
        if layer is None:
            return None
        own = parameters.get(keys.index(layer['key']))
        return own if own is not None else blocks.get(layer['key'])

    state = parameter(LAYER_RENDER_STATE)
    state = struct.unpack_from('<6i', state) if state and len(state) >= 24 else _DEFAULT_RENDER_STATE
    animation = parameter(LAYER_UV_ANIMATION)
    types = {x['type'] for x in layers}
    return {
        'method': name,
        'blend': state[1] == 2,
        'blend_mode': state[2],
        'cull': state[3],
        'z_bias': state[4],
        'vertex_colors': LAYER_DIFFUSE in types,
        'uv_animation': list(struct.unpack_from('<2i', animation)) if animation and len(animation) >= 8 else None,
        'two_pass': LAYER_FAKE_SORT in types,
    }


def _rgb(color: int) -> List[int]:
    """[r, g, b] of a D3DCOLOR (0xAARRGGBB: THRASH passes it to D3DRENDERSTATE_FOGCOLOR as it is, dx7z 0x60004afa)"""
    return [(color >> 16) & 0xFF, (color >> 8) & 0xFF, color & 0xFF]


def nfs5_track_fog(data: bytes) -> List[dict]:
    """The fog keys of a track's sky settings (`<track>.bin`, `Nfs5SkyBin`; FUN_0045a490): records of 0x30 bytes from
    0x1A5C up to one of a negative slice, at most 400: `slice` (of the road spline "DmiS"), `sky_density` and
    `sky_color` (+4, +0x10: the sky's, FUN_0045d2e0 before the sky is drawn), `density` and `color` (+8, +0x14: the
    world's, FUN_0045d3b0 after it). Porsche.exe takes the two keys around the camera's slice (FUN_0045a560: the
    slices counted around the spline), interpolates the densities linearly and cubes them (0x45a6a0), the colours
    likewise (0x45a720; a later key of no density keeps the earlier key's colour), and draws D3D EXP table fog of that
    density (above 3e-6; THRASH state 0x15 = 4, dx7z 0x600048b7). Fewer than 2 keys (the 3544-byte files, older ones):
    none, the game draws no fog"""
    keys = []
    for i in range(_FOG_KEYS_MAX):
        at = _FOG_KEYS_OFFSET + _FOG_KEY_SIZE * i
        if at + _FOG_KEY_SIZE > len(data):
            break
        slice_, sky_density, density = struct.unpack_from('<i2f', data, at)
        if slice_ < 0:
            break
        sky_color, color = struct.unpack_from('<2I', data, at + 0x10)
        keys.append(
            {
                'slice': slice_,
                'sky_density': sky_density,
                'density': density,
                'sky_color': _rgb(sky_color),
                'color': _rgb(color),
            }
        )
    return keys if len(keys) >= 2 else []
