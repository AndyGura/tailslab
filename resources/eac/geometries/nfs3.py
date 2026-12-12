from typing import Dict, List, Optional

from library.read_blocks import (
    DeclarativeCompoundBlock,
    UTF8Block,
    IntegerBlock,
    ArrayBlock,
    BitFlagsBlock,
    BytesBlock,
    DecimalBlock,
    CountOf,
    REMAINING,
)
from library.spatial_edit import DummySpatialEditable, MeshSpatialEditable, SpatialHandle, stored_value
from resources.eac.fields.misc import Point3D

# size of FCE3 header. Offsets of all data tables are relative to it
FCE3_HEADER_SIZE = 0x1F04

FCE3_PART_NAMES = [
    'High body',
    'Left front wheel',
    'Right front wheel',
    'Left rear wheel',
    'Right rear wheel',
    'Medium body',
    'Medium right front wheel',
    'Medium left front wheel',
    'Medium right rear wheel',
    'Medium left rear wheel',
    'Low body',
    'Tiny body',
    'High headlights',
]


class FceColor(DeclarativeCompoundBlock):
    inline_description = (
        'Car color in HSB. Every component is 0..255: hue = degrees / 360 * 255, '
        'saturation = percent / 100 * 255, brightness = percent / 100 * 255. nfs3.exe paints a car texel '
        '(0x49cc50) with brightness * texel blue / (255 - transparency) (transparency 255: brightness * texel '
        'blue), truncated, at most 255, converted to RGB with hue sector = hue * 6 >> 8 (0x49ca50)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        hue = (IntegerBlock(length=4), {'description': 'Hue'})
        saturation = (IntegerBlock(length=4), {'description': 'Saturation'})
        brightness = (IntegerBlock(length=4), {'description': 'Brightness'})
        transparency = (
            IntegerBlock(length=4),
            {
                'description': 'Transparency. nfs3.exe uses it as the shading of the paint: a texel of blue '
                '255 - transparency shows the color at its brightness'
            },
        )


class Fce3Triangle(DeclarativeCompoundBlock):
    block_description = 'A single triangle of FCE mesh'

    class Fields(DeclarativeCompoundBlock.Fields):
        tex_page = (
            IntegerBlock(length=4),
            {
                'description': 'Texture page index. 0 for car models (texture car00.tga), other values are used '
                'by models of several pages, the cone and the police officers (the pages of their `.art`)'
            },
        )
        vertex_indices = (
            ArrayBlock(child=IntegerBlock(length=4), length=3),
            {
                'description': 'Vertex indices, local to the part: add `part_first_vertex` of the part to get index '
                'in `vertices`'
            },
        )
        unk0 = (ArrayBlock(child=IntegerBlock(length=4), length=3), {'is_unknown': True})
        flags = (
            BitFlagsBlock(
                length=4,
                flag_names=[(0, 'matte'), (1, 'high_chrome'), (2, 'no_cull'), (3, 'semi_transparent')],
            ),
            {
                'description': 'Triangle flags. "matte": no environment reflection (underbody), "high_chrome": '
                'strong reflection (windows), "no_cull": triangle is visible from both sides, "semi_transparent": '
                'translucent triangle (windows). Triangle is visible behind a semi-transparent triangle only if it '
                'has smaller index. nfs3.exe (0x49cfa0, 0x49dbf0): the body part (0) gets a second, environment '
                'mapped pass with the sky texture (`SKY.FSH` `CHRD`, a 4444 texture), vertex color 0x7f7f7f7f, '
                '"high_chrome" 0xffffffff, "matte" none, added to the framebuffer (Direct3D driver D3DA.DLL: '
                'source alpha, one; D3DTBLEND_MODULATEALPHA: texel times vertex color, alpha texel alpha times vertex '
                'alpha); texture coordinates from the '
                'vertex normals (0x49db70, a sphere map). In the race "semi_transparent" triangles are drawn white '
                "with vertex alpha 0x4f (CarDraw_SetAlphas 0x49d720 from 0x4ba071; none of NFS3's own models has "
                'one), the others with alpha 0xff, 0x8f when lit (the carlight option); every polygon is blended, '
                'its alpha the texel alpha times the vertex alpha'
            },
        )
        u = (
            ArrayBlock(child=DecimalBlock(length=4), length=3),
            {'description': 'Texture U coordinates of 3 vertices, 0..1'},
        )
        v = (
            ArrayBlock(child=DecimalBlock(length=4), length=3),
            {'description': 'Texture V coordinates of 3 vertices, 0..1, from bottom to top'},
        )


def _standard_offset(ctx, table: str) -> int:
    num_vertices = len(ctx.data('vertices'))
    num_triangles = len(ctx.data('triangles'))
    offsets = {
        'vertices': 0,
        'normals': 12 * num_vertices,
        'triangles': 24 * num_vertices,
        'reserve1': 24 * num_vertices + 56 * num_triangles,
        'reserve2': 56 * num_vertices + 56 * num_triangles,
        'reserve3': 68 * num_vertices + 56 * num_triangles,
    }
    return offsets[table]


class FceMeshSpatialEditable(DummySpatialEditable, MeshSpatialEditable):
    """The mesh of an FCE model (FCE3, FCE4) as its export (`Fce3GeometrySerializer`) writes it, for the GUI's vertex
    and polygon editing: the vertices of the parts at their part's position, axes x, z, y; the triangles of the parts as
    the export's faces; handle parts by part index (the levels of detail of the cones and the cars share vertex
    positions); the `normals` in the same axes (the export's `vn`). The dummies are the `dummy_positions` (the
    export's dummies, same axes)"""

    mesh_has_normals = True

    dummy_spatial_edit_description = (
        'Move the dummies: the points the game draws the lights at (their names tell which light), the license plate '
        'and effects of NFS4'
    )

    def dummy_handles(self, read_data) -> List[SpatialHandle]:
        handles = []
        for index in range(min(read_data['num_dummies'], 16)):
            position = read_data['dummy_positions'][index]
            name = read_data['dummy_names'][index].split('\x00')[0]
            handles.append(
                {
                    'id': str(index),
                    'chunk': 0,
                    'position': [position['x'], position['z'], position['y']],
                    'rotation': None,
                    'label': f'Dummy {index} ({name})' if name else f'Dummy {index}',
                    'data_path': f'dummy_positions/{index}',
                }
            )
        return handles

    def dummy_values(self, read_data, handle_id: str, position: List[float]) -> Dict:
        target = {'x': position[0], 'y': position[2], 'z': position[1]}
        return {f'dummy_positions/{handle_id}': stored_value(self.field_blocks_map['dummy_positions'].child, target)}

    @staticmethod
    def _parts(read_data) -> range:
        return range(min(read_data['num_parts'], 64))

    @staticmethod
    def _part_name(read_data, part: int) -> str:
        return read_data['part_names'][part].split('\x00')[0]

    def _vertex_part(self, read_data, index: int) -> Optional[int]:
        """The first part whose vertices include `vertices` item `index`"""
        return next(
            (
                part
                for part in self._parts(read_data)
                if 0 <= index - read_data['part_first_vertex'][part] < read_data['part_num_vertices'][part]
            ),
            None,
        )

    def _triangle_part(self, read_data, index: int) -> Optional[int]:
        """The first part whose triangles include `triangles` item `index`"""
        return next(
            (
                part
                for part in self._parts(read_data)
                if 0 <= index - read_data['part_first_triangle'][part] < read_data['part_num_triangles'][part]
            ),
            None,
        )

    def _part_vertices(self, read_data, table: str, offset: bool) -> List[Optional[List[float]]]:
        """`table` (vertices, normals) in export axes for the vertices of the parts, offset by their part's position"""
        values = read_data[table]
        result: List[Optional[List[float]]] = [None] * len(values)
        for part in self._parts(read_data):
            pos = read_data['part_positions'][part] if offset else {'x': 0, 'y': 0, 'z': 0}
            first = read_data['part_first_vertex'][part]
            for i in range(max(first, 0), min(first + read_data['part_num_vertices'][part], len(values))):
                if result[i] is None:
                    v = values[i]
                    result[i] = [v['x'] + pos['x'], v['z'] + pos['z'], v['y'] + pos['y']]
        return result

    def mesh_vertices(self, read_data) -> List[Optional[List[float]]]:
        return self._part_vertices(read_data, 'vertices', True)

    def mesh_vertex_normals(self, read_data) -> List[Optional[List[float]]]:
        return self._part_vertices(read_data, 'normals', False)

    def mesh_normal_values(self, read_data, index: int, normal: List[float]) -> Dict:
        target = {'x': normal[0], 'y': normal[2], 'z': normal[1]}
        return {f'normals/{index}': stored_value(self.field_blocks_map['normals'].child, target)}

    def mesh_polygons(self, read_data) -> List[Optional[Dict]]:
        triangles = read_data['triangles']
        polygons: List[Optional[Dict]] = [None] * len(triangles)
        for part in self._parts(read_data):
            first_vertex = read_data['part_first_vertex'][part]
            num_vertices = read_data['part_num_vertices'][part]
            first = read_data['part_first_triangle'][part]
            for t in range(max(first, 0), min(first + read_data['part_num_triangles'][part], len(triangles))):
                triangle = triangles[t]
                # the export skips a triangle of a vertex out of its part and writes the corners in stored order
                if polygons[t] is None and all(0 <= i < num_vertices for i in triangle['vertex_indices']):
                    polygons[t] = {
                        'vertices': [first_vertex + i for i in triangle['vertex_indices']],
                        'two_sided': bool(triangle['flags']['no_cull']),
                    }
        return polygons

    def mesh_vertex_values(self, read_data, index: int, position: List[float]) -> Dict:
        pos = read_data['part_positions'][self._vertex_part(read_data, index)]
        target = {
            'x': float(position[0]) - pos['x'],
            'y': float(position[2]) - pos['y'],
            'z': float(position[1]) - pos['z'],
        }
        return {f'vertices/{index}': stored_value(self.field_blocks_map['vertices'].child, target)}

    def mesh_vertex_data_path(self, read_data, index: int) -> Optional[str]:
        return f'vertices/{index}'

    def mesh_polygon_textures(self, read_data, indices: List[int], resource_id: str) -> List:
        # texture page N of <name>.fce is the TGA <name>0N next to it (in car.viv), else the N-th TGA by name, as the
        # export (`_find_fce_siblings`); an NFS4 prop's .art pages are not offered
        import re

        from library.texture_refs import TextureRef
        from library.utils.id import join_id, parse_item_id
        from serializers.geometries import _find_fce_siblings

        file_name, textures = _find_fce_siblings(resource_id)
        stem = re.escape((file_name or '').rsplit('.', 1)[0])
        own = [name for name, _ in textures if stem and re.fullmatch(stem + r'\d\d', name, re.IGNORECASE)]
        pages = own or [name for name, _ in textures]
        item_id = parse_item_id(resource_id)
        refs = []
        for page in dict.fromkeys(read_data['triangles'][i]['tex_page'] for i in indices):
            if not 0 <= page < len(pages):
                refs.append(TextureRef(f'Page {page}', missing='No TGA of this texture page next to the model'))
                continue
            if not item_id:
                refs.append(TextureRef(pages[page], missing='A TGA file of the folder: open it on its own'))
                continue
            from library import require_resource

            (_, _, archive), _ = require_resource(item_id[0])
            k = next(
                k
                for k, child in enumerate(archive['children'])
                if (child['alias'] or '').lower() == f'{pages[page]}.tga'.lower()
            )
            refs.append(TextureRef(pages[page], join_id(item_id[0], 'children', str(k), 'item', 'data')))
        return refs

    def mesh_polygon_data_path(self, read_data, index: int) -> Optional[str]:
        return f'triangles/{index}'

    def mesh_vertex_part(self, read_data, index: int) -> Optional[str]:
        return str(self._vertex_part(read_data, index))

    def mesh_polygon_part(self, read_data, index: int) -> Optional[str]:
        return str(self._triangle_part(read_data, index))

    def mesh_vertex_label(self, read_data, index: int) -> str:
        part = self._vertex_part(read_data, index)
        k = index - read_data['part_first_vertex'][part]
        return f'Vertex {k} of part {part} ({self._part_name(read_data, part)})'

    def mesh_polygon_label(self, read_data, index: int) -> str:
        part = self._triangle_part(read_data, index)
        k = index - read_data['part_first_triangle'][part]
        return f'Triangle {k} of part {part} ({self._part_name(read_data, part)})'


class Fce3Geometry(FceMeshSpatialEditable, DeclarativeCompoundBlock):
    block_description = (
        'FCE 3D model, version 3 (NFS3: Hot Pursuit). Used for cars (car.fce in '
        'car.viv), police officers, menu models. Consists of up to 64 parts, each of them is a separate mesh '
        'with own position, and up to 16 "dummies": named points, which are used for lights. Coordinate system: '
        'X points right, Y up, Z forward. The unit is meter. Texture is a TGA image car00.tga, which is located '
        'next to car.fce in car.viv'
    )
    serializer = 'Fce3GeometrySerializer'

    class Fields(DeclarativeCompoundBlock.Fields):
        unk0 = (IntegerBlock(length=4), {'is_unknown': True})
        num_triangles = (
            IntegerBlock(length=4, programmatic_value=CountOf('triangles')),
            {'usage': 'io,doc', 'description': 'Number of triangles in the model'},
        )
        num_vertices = (
            IntegerBlock(length=4, programmatic_value=CountOf('vertices')),
            {'usage': 'io,doc', 'description': 'Number of vertices in the model'},
        )
        num_arts = (
            IntegerBlock(length=4),
            {
                'description': 'Number of texture pages ("arts"). nfs3.exe (Car_LoadModel 0x49d450) loads '
                '`<model>00.tga` for a model of 1 when there is one, else the pages of `<model>.art` (`FceArtTextures`)'
            },
        )
        vertices_offset = (
            IntegerBlock(length=4, programmatic_value=lambda ctx: _standard_offset(ctx, 'vertices')),
            {
                'usage': 'io,doc',
                'description': 'Offset of vertices table, relative to header end (0x1F04). Tables go one after another '
                'in order: vertices, normals, triangles, reserved areas 1-3',
            },
        )
        normals_offset = (
            IntegerBlock(length=4, programmatic_value=lambda ctx: _standard_offset(ctx, 'normals')),
            {'usage': 'io,doc', 'description': 'Offset of normals table, relative to header end'},
        )
        triangles_offset = (
            IntegerBlock(length=4, programmatic_value=lambda ctx: _standard_offset(ctx, 'triangles')),
            {'usage': 'io,doc', 'description': 'Offset of triangles table, relative to header end'},
        )
        reserve1_offset = (
            IntegerBlock(length=4, programmatic_value=lambda ctx: _standard_offset(ctx, 'reserve1')),
            {'usage': 'io,doc', 'description': 'Offset of reserved area 1, relative to header end'},
        )
        reserve2_offset = (
            IntegerBlock(length=4, programmatic_value=lambda ctx: _standard_offset(ctx, 'reserve2')),
            {'usage': 'io,doc', 'description': 'Offset of reserved area 2, relative to header end'},
        )
        reserve3_offset = (
            IntegerBlock(length=4, programmatic_value=lambda ctx: _standard_offset(ctx, 'reserve3')),
            {'usage': 'io,doc', 'description': 'Offset of reserved area 3, relative to header end'},
        )
        half_size = (
            Point3D(child=DecimalBlock(length=4)),
            {
                'description': 'Half-size of the whole model (bounding box) along x (right), y (up), z (forward): '
                "nfs3.exe uses it as the half extents of the car's collision box. The gg-web-engine export writes it "
                'as it is, in these axes, to `collisionHalfSize` of the `.meta` (the GLB has y and z swapped: x right, '
                'y forward, z up)'
            },
        )
        num_dummies = (IntegerBlock(length=4), {'description': 'Number of used dummies, 0..16'})
        dummy_positions = (
            ArrayBlock(child=Point3D(child=DecimalBlock(length=4)), length=16),
            {'description': 'Positions of dummies. Only first `num_dummies` are used'},
        )
        num_parts = (IntegerBlock(length=4), {'description': 'Number of used parts, 0..64'})
        part_positions = (
            ArrayBlock(child=Point3D(child=DecimalBlock(length=4)), length=64),
            {
                'description': 'Positions of parts. Vertices of the part are relative to it. Only first `num_parts` '
                'are used'
            },
        )
        part_first_vertex = (
            ArrayBlock(child=IntegerBlock(length=4), length=64),
            {'description': 'Index of first vertex of each part'},
        )
        part_num_vertices = (
            ArrayBlock(child=IntegerBlock(length=4), length=64),
            {'description': 'Number of vertices in each part'},
        )
        part_first_triangle = (
            ArrayBlock(child=IntegerBlock(length=4), length=64),
            {'description': 'Index of first triangle of each part'},
        )
        part_num_triangles = (
            ArrayBlock(child=IntegerBlock(length=4), length=64),
            {'description': 'Number of triangles in each part'},
        )
        num_primary_colors = (IntegerBlock(length=4), {'description': 'Number of primary car colors, 0..16'})
        primary_colors = (
            ArrayBlock(child=FceColor(), length=16),
            {'description': 'Primary car colors. Only first `num_primary_colors` are used'},
        )
        num_secondary_colors = (IntegerBlock(length=4), {'description': 'Number of secondary car colors, 0..16'})
        secondary_colors = (
            ArrayBlock(child=FceColor(), length=16),
            {'description': 'Secondary car colors. Only first `num_secondary_colors` are used'},
        )
        dummy_names = (
            ArrayBlock(child=UTF8Block(length=64, encoding='latin-1'), length=16),
            {
                'description': 'Names of dummies (bytes after the zero are leftovers, some of them not UTF-8). The '
                'name defines the light nfs3.exe draws at the dummy (CarDraw_Lights 0x4b8740): first letter is the '
                'kind ("H": headlight, "T": tail light, "S": siren), second the facing ("F": front, "R": rear: the '
                'colour, brightness and size of the glow, which fades as the light turns away), third the side '
                '("L": the siren\'s left colour), fourth the phase the headlights flash in while a cop\'s siren is on '
                '("O" / "E"), fifth "N": no reflection on a wet road. Every car has HFLO, HFRE, TRLN, TRRN, the cops '
                'SMLN, SMRN too'
            },
        )
        part_names = (
            ArrayBlock(child=UTF8Block(length=64, encoding='latin-1'), length=64),
            {
                'description': 'Names of parts. For car models, the role of the part is defined by its index, '
                'not by name: ' + ', '.join(f'{i}: {x}' for i, x in enumerate(FCE3_PART_NAMES))
            },
        )
        unk1 = (BytesBlock(length=256), {'is_unknown': True})
        vertices = (
            ArrayBlock(child=Point3D(child=DecimalBlock(length=4)), length='num_vertices'),
            {'description': 'Vertex positions, relative to position of their part'},
        )
        normals = (
            ArrayBlock(child=Point3D(child=DecimalBlock(length=4)), length='num_vertices'),
            {
                'description': 'Vertex normals. nfs3.exe lights the vertices by them (the carlight option, '
                'CarDraw_LightVertices 0x49da30: a colour from the minimum by the dot product with the light up to the '
                'maximum, the minimum facing away) and maps the chrome from them (CarDraw_EnvMapUVs 0x49db70)'
            },
        )
        triangles = (
            ArrayBlock(child=Fce3Triangle(), length='num_triangles'),
            {'description': 'Triangles'},
        )
        reserve1 = (
            BytesBlock(length=(lambda ctx: 32 * ctx.data('num_vertices'), '32 * num_vertices')),
            {'is_unknown': True},
        )
        reserve2 = (
            BytesBlock(length=(lambda ctx: 12 * ctx.data('num_vertices'), '12 * num_vertices')),
            {'is_unknown': True},
        )
        reserve3 = (
            BytesBlock(length=(lambda ctx: 12 * ctx.data('num_vertices'), '12 * num_vertices')),
            {'is_unknown': True},
        )


class FceArtPage(DeclarativeCompoundBlock):
    inline_description = 'A texture page of an .art file'

    class Fields(DeclarativeCompoundBlock.Fields):
        width = (
            IntegerBlock(length=4),
            {'description': 'Width in texels. A page of width or height 0 has no texture: its polygons are untextured'},
        )
        height = (IntegerBlock(length=4), {'description': 'Height in texels'})
        texels = (
            BytesBlock(length=(lambda ctx: 4 * ctx.data('width') * ctx.data('height'), '4 * width * height')),
            {
                'description': 'Texels row by row from the top, 4 bytes each: blue, green, red, alpha. nfs3.exe '
                '(Car_ConvertTexture 0x49cd00) makes a 1555 texture of them, alpha 0 transparent, any other value '
                "opaque; a texel of alpha below 0xff takes the model's first secondary colour when it has one (as "
                'the secondary colour paints a car texture, `FceColor`)'
            },
        )


class FceArtTextures(DeclarativeCompoundBlock):
    block_description = (
        'The texture pages of an FCE model, `<model>.art` next to `<model>.fce`: NFS3 `GameData/Render/PC` '
        '`CONE.ART` and the police officers `COP0.ART`..`COP4.ART`. nfs3.exe (Car_LoadModel 0x49d450) loads '
        '`<model>00.tga` as the texture of a model of one texture page (`num_arts` 1) when there is one, else the '
        'pages of `<model>.art` (Car_LoadArtTextures 0x49d130), page k for the triangles of `tex_page` k, each resampled '
        'to a square of the largest power of two both of its sizes reach (Car_ConvertTextureFit 0x49cea0). The cone '
        'is drawn at the cones of the slices around the camera (0x494170), the officer of a track (COP0 tracks 0 and '
        '4, COP2 2 and 6, COP3 3 and 7, COP4 8, COP1 the others: 0x4b7c60). NFS4 `Data/GameArt/*.art` the same: '
        'nfs4.exe (Fce_LoadModel 0x4efb80) has the rule, reads the pages as nfs3.exe (0x4ef730: rows as stored, a '
        "page of size 0 none) and paints them by the model's colour sets (none in the props): the pursuit "
        'objects `HayBale` and `median` (0x522780), the flare (0x4302a0)'
    )
    serializer = 'FceArtTexturesSerializer'

    class Fields(DeclarativeCompoundBlock.Fields):
        pages = (
            ArrayBlock(child=FceArtPage(), byte_length=(REMAINING, 'up to the end of the file')),
            {'description': 'The texture pages, as many as `num_arts` of the model'},
        )


def is_fce_art_textures(buffer, length: int) -> bool:
    """Texture pages (width, height, 4 bytes per texel) filling the file to its end"""
    import struct

    start = buffer.tell()
    pos = 0
    try:
        while pos < length:
            header = buffer.read(8)
            if len(header) < 8:
                return False
            width, height = struct.unpack('<II', header)
            if width > 4096 or height > 4096:
                return False
            pos += 8 + 4 * width * height
            buffer.seek(start + pos)
        return pos == length and length > 0
    finally:
        buffer.seek(start)
