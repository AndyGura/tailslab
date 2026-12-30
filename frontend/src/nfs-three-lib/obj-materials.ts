import {
  ClampToEdgeWrapping,
  LinearFilter,
  LinearMipmapLinearFilter,
  Material,
  MeshBasicMaterial,
  MeshPhongMaterial,
  MirroredRepeatWrapping,
  NearestFilter,
  RepeatWrapping,
  Texture,
  Wrapping,
} from 'three';
import { MTLLoader } from 'three/examples/jsm/loaders/MTLLoader.js';

export type MtlWrap = 'clamp' | 'repeat' | 'mirror';

/**
 * What a material's MTL entry can't hold, by the gg-web-engine exporter's setting names: the cut-off of a "cutout"
 * material, the texture's filter ("nearest" and "linear" without mipmaps) and wraps. The converter writes them by
 * material name to "<mtl name>_mtl.json" next to the MTL (serializers/common/three_d/scenes.py `Scene.mtl_sidecar`)
 */
export interface MtlMaterialSettings {
  alpha_cutoff?: number;
  texture_filter?: 'nearest' | 'linear' | 'linear_mipmap';
  wrap_s?: MtlWrap;
  wrap_t?: MtlWrap;
}

const WRAPS: Record<MtlWrap, Wrapping> = {
  clamp: ClampToEdgeWrapping,
  repeat: RepeatWrapping,
  mirror: MirroredRepeatWrapping,
};

/** URL of the JSON next to an MTL ("<name>.mtl" -> "<name>_mtl.json"), its query kept */
export function mtlSidecarUrl(mtlUrl: string): string {
  return mtlUrl.replace(/\.mtl(?=$|\?)/i, '_mtl.json');
}

/** The settings of the materials of the MTL at `mtlUrl` (`MtlMaterialSettings` by name), none without its JSON */
export async function loadMtlSidecar(mtlUrl: string): Promise<Record<string, MtlMaterialSettings>> {
  try {
    const response = await fetch(mtlSidecarUrl(mtlUrl));
    return response.ok ? await response.json() : {};
  } catch {
    return {};
  }
}

/**
 * Alpha mode of a material, the converter's "alpha_mode" statement of its MTL entry. "blend" materials are
 * translucent: they go to three.js' transparent pass, without writing depth. "cutout" ones stay opaque and use the
 * alpha test (at `cutoff`), so they are depth-sorted correctly and don't disappear behind glass. "opaque" ones ignore
 * the alpha (data for a shader, e.g. a reflection mask). Without the statement, textured materials are blended with
 * alpha test and untextured ones stay as loaded (opaque, unless the MTL sets an opacity)
 */
export function setupMaterialAlphaMode(m: Material, alphaMode: string | undefined, cutoff = 0.5) {
  m.alphaTest = alphaMode === 'opaque' ? 0 : cutoff;
  if (alphaMode === 'opaque') {
    m.transparent = false;
  } else if (alphaMode === 'blend') {
    m.transparent = true;
    m.depthWrite = false;
  } else if (alphaMode === 'cutout') {
    m.transparent = false;
  } else if ((m as MeshBasicMaterial).map) {
    m.transparent = true;
  }
}

/** A material's texture sampled as `settings` say: its filter (mipmaps with "linear_mipmap" only) and wraps */
export function setupMtlTexture(texture: Texture, settings: MtlMaterialSettings) {
  const filter = settings.texture_filter;
  if (filter) {
    texture.magFilter = filter === 'nearest' ? NearestFilter : LinearFilter;
    texture.minFilter =
      filter === 'nearest' ? NearestFilter : filter === 'linear' ? LinearFilter : LinearMipmapLinearFilter;
    texture.generateMipmaps = filter === 'linear_mipmap';
  }
  if (settings.wrap_s) {
    texture.wrapS = WRAPS[settings.wrap_s];
  }
  if (settings.wrap_t) {
    texture.wrapT = WRAPS[settings.wrap_t];
  }
  // the loader uploads the image once it has it
  if (texture.image) {
    texture.needsUpdate = true;
  }
}

/**
 * The materials of an MTL file as the converter writes them, in place of the ones three's MTLLoader makes (a
 * MeshPhongMaterial for every entry, `illum` and the texture options ignored): an entry of `illum 0` (unlit: a model
 * its game draws without lighting) is a MeshBasicMaterial of the same texture, colour (`Kd`, sRGB), opacity and side;
 * every material gets its alpha mode (`setupMaterialAlphaMode`) and the settings of the MTL's JSON (`sidecar`,
 * `loadMtlSidecar`). Call after `preload()`, before OBJLoader takes the materials (`setMaterials`)
 */
export function setupMtlMaterials(
  creator: MTLLoader.MaterialCreator,
  sidecar: Record<string, MtlMaterialSettings> = {},
) {
  for (const [name, info] of Object.entries(creator.materialsInfo)) {
    // MTLLoader keeps every statement of an entry, by its name in lower case
    const statements = info as Record<string, unknown>;
    let material = creator.create(name);
    if (String(statements['illum']).trim() === '0' && material instanceof MeshPhongMaterial) {
      const unlit = new MeshBasicMaterial({
        name,
        map: material.map,
        alphaMap: material.alphaMap,
        color: material.color,
        opacity: material.opacity,
        transparent: material.transparent,
        side: material.side,
      });
      material.dispose();
      creator.materials[name] = material = unlit;
    }
    const settings = sidecar[name] ?? {};
    setupMaterialAlphaMode(material, statements['alpha_mode'] as string | undefined, settings.alpha_cutoff);
    const map = (material as MeshBasicMaterial).map;
    if (map) {
      setupMtlTexture(map, settings);
    }
  }
}
