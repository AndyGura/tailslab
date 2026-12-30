import json
import logging
import os
from string import Template
from typing import Callable
from typing import Dict
from typing import List
from typing import Tuple

from library.utils import path_join
from .blender_scripts import get_blender_save_script, run_blender
from .gg_web_engine_exporter import ensure_gg_web_engine_exporter_installed, export_option_names
from .glb_morph_targets import add_glb_morph_targets, add_glb_vertex_attributes
from .mesh import SubMesh


class Scene:
    def __init__(
        self,
        name: str = 'scene',
        sub_meshes: List[SubMesh] = None,
        obj_name: str = 'geometry',
        mtl_name: str = 'material',
        bake_textures: bool = True,
        mtl_texture_names: List[str] = None,
        mtl_texture_path_func: Callable[[str], str] = lambda x: x,
        mtl_texture_alpha_modes: Dict[str, str] = None,
        mtl_flat_colors: Dict[str, Tuple[int, int, int]] = None,
        dummies: List[dict] = None,
        curves: List[dict] = None,
        object_properties: Dict[str, dict] = None,
        extras: Dict[str, object] = None,
        meta_extras: Dict[str, object] = None,
        extra_script: str = None,
        skip_obj_export: bool = False,
        skip_mtl_export: bool = False,
        directory: str = '',
        export_normals: bool = True,
        unlit: bool = False,
        texture_filter: str = None,
        texture_wraps: Tuple[str, str] = None,
        mtl_alpha_cutoffs: Dict[str, float] = None,
    ):
        self.name = name
        self.sub_meshes = sub_meshes or []
        self.obj_name = obj_name
        self.mtl_name = mtl_name
        self.bake_textures = bake_textures
        self.mtl_texture_names = mtl_texture_names or []
        self.mtl_texture_path_func = mtl_texture_path_func
        # texture name -> "blend" (translucent), "cutout" (alpha is a mask) or "opaque" (alpha is data for a shader),
        # written to MTL as non-standard "alpha_mode" statement, which is used by GUI preview
        self.mtl_texture_alpha_modes = mtl_texture_alpha_modes or {}
        # material name -> (r, g, b) 0..255 of a material without texture, written to MTL as "Kd" only
        self.mtl_flat_colors = mtl_flat_colors or {}
        self.dummies = dummies or []
        self.curves = curves or []
        # mesh name -> custom properties of the object, written to "<obj_name>_extra.json" next to the dummies
        self.object_properties = object_properties or {}
        # more top level keys of "<obj_name>_extra.json", for importers (not given to Blender)
        self.extras = extras or {}
        # more top level keys of the gg-web-engine ".meta", added after the exporter's own keys (not given to Blender)
        self.meta_extras = meta_extras or {}
        self.extra_script = extra_script or ''
        self.skip_obj_export = skip_obj_export
        self.skip_mtl_export = skip_mtl_export
        # sub-directory of the export path for all files of this scene, so that scenes with the same file names
        # (e.g. one "body"/"geometry.obj"/"material.mtl" model per folder) are exported in one go
        self.directory = directory
        # False: the gg-web-engine GLB has no NORMAL / TANGENT attributes, for consumers that draw it unlit. Blender
        # then splits no vertex per face normal either, only along texture coordinate seams
        self.export_normals = export_normals
        # How the game draws the materials, with the alpha modes and flat colours above: `unlit` (no lighting: MTL
        # "illum 0", GLB KHR_materials_unlit), the textures' `texture_filter` ("nearest" or "linear" without mipmaps,
        # "linear_mipmap") and `texture_wraps` ((s, t): "clamp", "repeat" or "mirror"), and the cut-off of a "cutout"
        # material by name (default 0.5). The GLB of an unlit scene gets all of them as the gg-web-engine exporter's
        # material settings (`_gg_scene_export_options`, `glb_material_properties`); a lit scene's GLB materials stay
        # as Blender writes them, for consumers lighting them their own way. What MTL can't hold goes to
        # "<mtl_name>_mtl.json" next to it (`mtl_sidecar`)
        self.unlit = unlit
        self.texture_filter = texture_filter
        self.texture_wraps = texture_wraps
        self.mtl_alpha_cutoffs = mtl_alpha_cutoffs or {}

    def glb_material_properties(self) -> Dict[str, dict]:
        """Material name (as the readers of the OBJ take it, `_read_name`) -> its `gg_<setting>` custom properties of
        the gg-web-engine exporter: the alpha mode and cut-off of a textured material, the colour ("rrggbb", sRGB) of a
        flat one. Unlit scenes with materials in the GLB (`bake_textures`) only"""
        if not self.unlit or not self.bake_textures:
            return {}
        properties = {}
        for name in self.mtl_texture_names:
            settings = {}
            if name in self.mtl_texture_alpha_modes:
                settings['alpha_mode'] = self.mtl_texture_alpha_modes[name]
            if name in self.mtl_alpha_cutoffs:
                settings['alpha_cutoff'] = self.mtl_alpha_cutoffs[name]
            if settings:
                properties[_read_name(name)] = settings
        for name, color in self.flat_colors().items():
            properties[_read_name(name)] = {'color': ''.join(f'{c:02x}' for c in color)}
        return properties

    def flat_colors(self) -> Dict[str, Tuple[int, int, int]]:
        """The materials without a texture and their colours: `mtl_flat_colors` and, in an unlit scene, white for any
        other material of its meshes ("untextured"), which would get Blender's grey base colour in the GLB (three's
        MTLLoader takes a material missing from the MTL as white)"""
        colors = dict(self.mtl_flat_colors)
        if self.unlit:
            textured = set(self.mtl_texture_names)
            for sub_mesh in self.sub_meshes:
                if sub_mesh.texture_id and sub_mesh.texture_id not in textured:
                    colors.setdefault(sub_mesh.texture_id, (255, 255, 255))
        return colors

    def mtl_sidecar(self) -> Dict[str, dict]:
        """Material name (as the readers of the OBJ take it, `_read_name`) -> what its MTL entry can't hold:
        `alpha_cutoff`, `texture_filter`, `wrap_s`, `wrap_t` (the exporter's setting names), the textured materials
        having any"""
        sidecar = {}
        for name in sorted(set(self.mtl_texture_names)):
            settings = {}
            if name in self.mtl_alpha_cutoffs:
                settings['alpha_cutoff'] = self.mtl_alpha_cutoffs[name]
            if self.texture_filter:
                settings['texture_filter'] = self.texture_filter
            if self.texture_wraps:
                settings['wrap_s'], settings['wrap_t'] = self.texture_wraps
            if settings:
                sidecar[_read_name(name)] = settings
        return sidecar


def _read_name(material_name: str) -> str:
    """A material name as Blender's OBJ import and three's OBJ / MTL loaders take it: without the blanks around it (TNFS
    bitmap names such as "BAR ")"""
    return material_name.strip()


def track_map_scene(chunked: bool, **overrides) -> Scene:
    """The `map` scene of a track export (`map.obj`, `map.glb` + `map.meta`: the whole track; `chunked`: no OBJ, its
    meshes go to `terrain_chunk_scene`s), textures `textures/<name>.png` of its `terrain.mtl`"""
    settings = {'mtl_texture_path_func': lambda x: f'textures/{x}.png', 'skip_obj_export': chunked, **overrides}
    return Scene(name='map', obj_name='map', mtl_name='terrain', **settings)


def terrain_chunk_scene(name: str, sub_meshes: List[SubMesh], **overrides) -> Scene:
    """A chunk of a chunked track export (`terrain_chunk_<i>`, nfs-web loads them by these names): its meshes, the
    materials of the `map` scene's `terrain.mtl`"""
    settings = {'mtl_name': 'terrain', 'bake_textures': False, 'skip_mtl_export': True, **overrides}
    return Scene(name=name, sub_meshes=sub_meshes, obj_name=name, **settings)


def road_path_curve(points, closed: bool = True, properties: Dict[str, list] = None) -> dict:
    """The `road_path` curve of a track's `map` scene (nfs-web reads it): `points` (x, y, z) in game axes (Y up),
    exported with y and z swapped; `properties`: a list of values per point"""
    curve = {'name': 'road_path', 'closed': closed, 'points': [[p[0], p[2], p[1]] for p in points]}
    if properties is not None:
        curve['properties'] = properties
    return curve


def write_terrain_chunks_json(path: str, positions: List[dict]) -> str:
    """`terrain_chunks.json` of a chunked track export in the folder `path`: the chunk positions ({x, y, z})"""
    chunks_file = path_join(path, 'terrain_chunks.json')
    with open(chunks_file, 'w') as f:
        json.dump([{k: float(v) for k, v in p.items()} for p in positions], f)
    return chunks_file


# Blender script helper: the options that the loaded `export_glb_meta` accepts, the others dropped with a warning in
# the Blender log (the exporter downloaded from gg-web-engine's main branch can be older than the converter)
_GG_EXPORT_OPTIONS_SCRIPT = """
import inspect

def _gg_export_option_names():
    try:
        parameters = inspect.signature(gg_web_engine_exporter.export_glb_meta).parameters
    except (TypeError, ValueError):
        return set()
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in parameters.values()):
        return None
    return set(parameters)

_gg_accepted_options = _gg_export_option_names()
_gg_ignored_options = set()

def _gg_export_options(**options):
    if _gg_accepted_options is None:
        return options
    ignored = set(options) - _gg_accepted_options - _gg_ignored_options
    if ignored:
        print('WARNING: gg-web-engine export_glb_meta does not accept', sorted(ignored), '- exported without them')
        _gg_ignored_options.update(ignored)
    return {key: value for key, value in options.items() if key in _gg_accepted_options}

def _gg_set_material_properties(properties):
    # the imported materials' `gg_<setting>` custom properties, read by an exporter that has the material settings
    # (its `material_<setting>` options): an older one would copy them into the GLB's material extras
    if _gg_accepted_options is not None and 'material_unlit' not in _gg_accepted_options:
        if 'material_unlit' not in _gg_ignored_options:
            print('WARNING: gg-web-engine export_glb_meta has no material settings - exported without them')
            _gg_ignored_options.add('material_unlit')
        return
    for name, settings in properties.items():
        material = bpy.data.materials.get(name)
        if material is not None:
            for key, value in settings.items():
                material['gg_' + key] = value
"""
# the exporter options of `_gg_scene_export_options` already logged as not accepted
_warned_missing_export_options = set()


def _gg_scene_export_options(scene: Scene) -> Dict[str, object]:
    """Options of the gg-web-engine export of the scene besides the defaults: no NORMAL / TANGENT for a scene without
    normals; no COLOR_0 of Blender's (the OBJ's colours, decoded from sRGB) for a scene with vertex colours, which
    `add_glb_vertex_attributes` writes as they are: Blender's copy would stay in the file, unused; the material
    settings of an unlit scene's materials (`Scene.unlit`, with `glb_material_properties` per material)"""
    options = {}
    if not scene.export_normals:
        options.update(export_normals=False, export_tangents=False)
    if any(len(sm.vertices) and len(sm.vertex_colors) == len(sm.vertices) for sm in scene.sub_meshes):
        options['export_vertex_color'] = 'NONE'
    if scene.unlit and scene.bake_textures:
        options['material_unlit'] = True
        if scene.texture_filter:
            options['material_texture_filter'] = scene.texture_filter
        if scene.texture_wraps:
            options['material_wrap_s'], options['material_wrap_t'] = scene.texture_wraps
    return options


def _warn_if_exporter_lacks_options(gg_exporter_dir: str, options):
    """Logs once per process the `options` the exporter doesn't accept, written without them: the Blender log is hidden
    by default"""
    accepted = export_option_names(gg_exporter_dir)
    if accepted is None:
        return
    missing = set(options) - accepted - _warned_missing_export_options
    if not missing:
        return
    _warned_missing_export_options.update(missing)
    logging.warning(
        f'The gg-web-engine Blender exporter does not accept {", ".join(sorted(missing))}: GLB files are exported '
        'without them (its default)'
    )


def _is_meta_only_property(value) -> bool:
    """
    A list of objects or lists can't pass through Blender: it becomes an ID property array of groups / arrays, which
    the gg-web-engine exporter (`rna_idprop_value_to_python`) leaves unconverted, and its JSON dump of the `.meta`
    fails half-way
    """
    return isinstance(value, list) and any(isinstance(item, (dict, list)) for item in value)


def _blender_curve(curve: dict) -> dict:
    """The curve as the Blender script gets it: without the properties `_add_meta_curve_properties` writes"""
    properties = curve.get('properties', {})
    if not any(_is_meta_only_property(value) for value in properties.values()):
        return curve
    return {
        **curve,
        'properties': {key: value for key, value in properties.items() if not _is_meta_only_property(value)},
    }


def _add_meta_curve_properties(meta_path: str, curves: List[dict]):
    """
    Adds the curve properties that can't pass through Blender (`_is_meta_only_property`) to the curves of the `.meta`
    written by the gg-web-engine exporter, after the others. The exporter writes it with `json.dump` defaults, so the
    rest of the file stays byte-identical
    """
    meta_only = {
        curve['name']: {
            key: value for key, value in curve.get('properties', {}).items() if _is_meta_only_property(value)
        }
        for curve in curves
    }
    meta_only = {name: properties for name, properties in meta_only.items() if properties}
    if not meta_only:
        return
    with open(meta_path) as f:
        meta = json.load(f)
    for meta_curve in meta.get('curves', []):
        meta_curve.update(meta_only.get(meta_curve.get('name'), {}))
    with open(meta_path, 'w') as f:
        json.dump(meta, f)


def _add_meta_top_level_keys(meta_path: str, keys: Dict[str, object]):
    """
    Adds `Scene.meta_extras` to the `.meta` written by the gg-web-engine exporter, after its own keys. The exporter
    writes it with `json.dump` defaults, so the rest of the file stays byte-identical
    """
    if not keys:
        return
    with open(meta_path) as f:
        meta = json.load(f)
    meta.update(keys)
    with open(meta_path, 'w') as f:
        json.dump(meta, f)


# a textured material of an MTL file; `illum` 0 for an unlit one (colour on, ambient off: a constant colour), else 1
MTL_ENTRY_TEMPLATE = Template("""

newmtl $texture_name
Ka 1.000000 1.000000 1.000000
Kd 1.000000 1.000000 1.000000
Ks 0.000000 0.000000 0.000000
illum $illum
Ns 0.000000
map_Kd $texture_path""")


def mtl_sidecar_name(mtl_name: str) -> str:
    """File name of the JSON next to "<mtl_name>.mtl" with what MTL can't hold (`Scene.mtl_sidecar`)"""
    return f'{mtl_name}_mtl.json'


def export_scenes(scenes: List[Scene], output_path: str, settings) -> List[str]:

    script_base = """
import json
from mathutils import Euler

def load_obj_extra(path):
    try:
        with open(path) as f:
            extras = json.load(f)
            for dummy in extras.get('dummies', []):
                o = bpy.data.objects.new( dummy['name'], None )
                bpy.context.scene.collection.objects.link(o)
                o.location = dummy.get('position', [0, 0, 0])
                o.rotation_mode = 'QUATERNION'
                if 'quaternion' in dummy:
                    o.rotation_quaternion = dummy['quaternion']
                else:
                    o.rotation_quaternion = Euler(tuple(dummy.get('rotation', [0, 0, 0])), 'XYZ').to_quaternion()
                dummy_props = dummy.get('properties', {})
                for key, value in dummy_props.items():
                    o[key] = value

            for name, object_props in extras.get('objects', {}).items():
                o = bpy.data.objects.get(name)
                if o is None:
                    continue
                for key, value in object_props.items():
                    o[key] = value
            
            for curve in extras.get('curves', []):
                curveData = bpy.data.curves.new(curve['name'], type='CURVE')
                curveData.dimensions = '3D'
                curveData.resolution_u = 2
                polyline = curveData.splines.new('POLY')
                polyline.points.add(len(curve['points']) - 1)
                for i, [x,y,z] in enumerate(curve['points']):
                    polyline.points[i].co = (x, y, z, 1)
                polyline.use_cyclic_u = curve.get('closed', False)
                curveOB = bpy.data.objects.new(curve['name'], curveData)
                bpy.context.collection.objects.link(curveOB)
                curve_props = curve.get('properties', {})
                for (key, value) in curve_props.items():
                    curveOB[key] = value
    except FileNotFoundError:
        pass

    """

    import_template = Template("""
bpy.ops.wm.read_factory_settings(use_empty=True)
if "$obj_file_path":
    bpy.ops.wm.obj_import(filepath="$obj_file_path", forward_axis='Y', up_axis='Z')
if "$extras_file_path":
    load_obj_extra("$extras_file_path")
        
$extra_script
    """)

    exported_files = []
    for scene in scenes:
        scene_path = path_join(output_path, scene.directory)
        if scene.directory:
            os.makedirs(scene_path, exist_ok=True)
        if not scene.skip_obj_export:
            file_path = path_join(scene_path, f'{scene.obj_name}.obj')
            with open(file_path, 'w') as f:
                if scene.mtl_name:
                    f.write(f'mtllib {scene.mtl_name}.mtl')
                face_index_increment = 1
                normal_index_increment = 1
                for sub_model in scene.sub_meshes:
                    obj, fii = sub_model.to_obj(face_index_increment, normal_index_increment=normal_index_increment)
                    f.write(obj)
                    face_index_increment += fii
                    if len(sub_model.vertices) and len(sub_model.vertex_normals) == len(sub_model.vertices):
                        normal_index_increment += len(sub_model.vertex_normals)
            exported_files.append(file_path)
        if scene.dummies or scene.curves or scene.object_properties or scene.extras:
            file_path = path_join(scene_path, f'{scene.obj_name}_extra.json')
            extras = {'dummies': scene.dummies, 'curves': [_blender_curve(curve) for curve in scene.curves]}
            if scene.object_properties:
                extras['objects'] = scene.object_properties
            extras.update(scene.extras)
            with open(file_path, 'w') as f:
                f.write(json.dumps(extras, indent=4, sort_keys=True))
            exported_files.append(file_path)
        if scene.mtl_name and not scene.skip_mtl_export:
            file_path = path_join(scene_path, f'{scene.mtl_name}.mtl')
            illum = 0 if scene.unlit else 1
            with open(file_path, 'w') as f:
                for texture_name in sorted(list({x for x in scene.mtl_texture_names})):
                    f.write(
                        MTL_ENTRY_TEMPLATE.substitute(
                            {
                                'texture_name': texture_name,
                                'texture_path': scene.mtl_texture_path_func(texture_name),
                                'illum': illum,
                            }
                        )
                    )
                    if texture_name in scene.mtl_texture_alpha_modes:
                        f.write(f'\nalpha_mode {scene.mtl_texture_alpha_modes[texture_name]}')
                for material_name, color in sorted(scene.flat_colors().items()):
                    kd = ' '.join(f'{c / 255:.6f}' for c in color)
                    f.write(
                        f'\n\nnewmtl {material_name}\nKa 1.000000 1.000000 1.000000\nKd {kd}\nKs 0.000000 0.000000 0.000000\nillum {illum}\nNs 0.000000'
                    )
            exported_files.append(file_path)
            sidecar = scene.mtl_sidecar()
            if sidecar:
                file_path = path_join(scene_path, mtl_sidecar_name(scene.mtl_name))
                with open(file_path, 'w') as f:
                    json.dump(sidecar, f, indent=4, sort_keys=True)
                exported_files.append(file_path)

    if settings.geometry__export_to_gg_web_engine or settings.geometry__save_blend:
        script = script_base
        if settings.geometry__export_to_gg_web_engine:
            # Installs/updates a local copy of gg-web-engine's own Blender exporter (see
            # gg_web_engine_exporter.py) and makes it importable from the generated script below,
            # instead of running a copy-pasted-and-drifting export routine.
            gg_exporter_dir = ensure_gg_web_engine_exporter_installed().replace('\\', '/')
            script += (
                f'\n\nimport sys\nsys.path.insert(0, "{gg_exporter_dir}")\nimport exporter as gg_web_engine_exporter\n'
            )
            options_of_scenes = [_gg_scene_export_options(scene) for scene in scenes]
            if any(options_of_scenes) or any(scene.glb_material_properties() for scene in scenes):
                script += _GG_EXPORT_OPTIONS_SCRIPT
            # the options that change what a consumer draws (vertex colours: Blender's copy stays, unused)
            _warn_if_exporter_lacks_options(
                gg_exporter_dir, {k for options in options_of_scenes for k in options if k != 'export_vertex_color'}
            )
        for scene in scenes:
            script += '\n\n' + import_template.substitute(
                {
                    'obj_file_path': path_join(scene.directory, f'{scene.obj_name}.obj')
                    if not scene.skip_obj_export
                    else '',
                    'extras_file_path': path_join(scene.directory, f'{scene.obj_name}_extra.json'),
                    'extra_script': scene.extra_script,
                }
            )
            file_path = path_join(os.getcwd(), output_path, scene.directory, scene.name)
            if settings.geometry__export_to_gg_web_engine:
                material_properties = scene.glb_material_properties()
                if material_properties:
                    script += f'\n_gg_set_material_properties({material_properties!r})\n'
                gg_export_target = file_path.replace('\\', '/')
                scene_options = _gg_scene_export_options(scene)
                options = (
                    ', **_gg_export_options(' + ', '.join(f'{k}={v!r}' for k, v in scene_options.items()) + ')'
                    if scene_options
                    else ''
                )
                script += (
                    f'\ngg_web_engine_exporter.export_glb_meta("{gg_export_target}", '
                    f'export_materials={scene.bake_textures}, copyright="Gurakl Games"{options})\n'
                )
                exported_files.append(file_path + '.glb')
                exported_files.append(file_path + '.meta')
            if settings.geometry__save_blend:
                script += '\n\n' + get_blender_save_script(out_blend_name=file_path)
                exported_files.append(file_path + '.blend')
        run_blender(path=output_path, script=script)
        if settings.geometry__export_to_gg_web_engine:
            for scene in scenes:
                scene_file_path = path_join(os.getcwd(), output_path, scene.directory, scene.name)
                # the gg-web-engine exporter writes no morph targets
                add_glb_morph_targets(scene_file_path + '.glb', scene.sub_meshes)
                # nor custom normals
                add_glb_vertex_attributes(scene_file_path + '.glb', scene.sub_meshes)
                _add_meta_curve_properties(scene_file_path + '.meta', scene.curves)
                _add_meta_top_level_keys(scene_file_path + '.meta', scene.meta_extras)

    if not settings.geometry__save_obj:
        exported_files = [
            x
            for x in exported_files
            if not (x.endswith('.obj') or x.endswith('_extra.json') or x.endswith('.mtl') or x.endswith('_mtl.json'))
        ]
        for scene in scenes:
            scene_path = path_join(output_path, scene.directory)
            if not scene.skip_obj_export:
                os.unlink(path_join(scene_path, scene.obj_name + '.obj'))
            try:
                os.unlink(path_join(scene_path, scene.obj_name + '_extra.json'))
            except:
                pass
            if scene.mtl_name and not scene.skip_mtl_export:
                os.unlink(path_join(scene_path, scene.mtl_name + '.mtl'))
                if scene.mtl_sidecar():
                    os.unlink(path_join(scene_path, mtl_sidecar_name(scene.mtl_name)))
    return exported_files
