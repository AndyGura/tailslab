import {
  ClampToEdgeWrapping,
  Color,
  LinearFilter,
  LinearMipmapLinearFilter,
  LoadingManager,
  Mesh,
  MeshBasicMaterial,
  MeshPhongMaterial,
  MirroredRepeatWrapping,
  NearestFilter,
  SRGBColorSpace,
} from 'three';
import { MTLLoader } from 'three/examples/jsm/loaders/MTLLoader.js';
import { OBJLoader } from 'three/examples/jsm/loaders/OBJLoader.js';
import { mtlSidecarUrl, MtlMaterialSettings, setupMtlMaterials } from '../../../../../nfs-three-lib/obj-materials';

// a white 1x1 PNG, for every texture URL
const PNG =
  'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8/5+hHgAHggJ/PchI7wAAAABJRU5ErkJggg==';

// as the converter writes them: an unlit cut-out texture, a translucent one, a flat colour, and a lit texture
const MTL = `newmtl rsid
Ka 1.000000 1.000000 1.000000
Kd 1.000000 1.000000 1.000000
Ks 0.000000 0.000000 0.000000
illum 0
Ns 0.000000
map_Kd assets/rsid.png
alpha_mode cutout

newmtl shad
Ka 1.000000 1.000000 1.000000
Kd 1.000000 1.000000 1.000000
Ks 0.000000 0.000000 0.000000
illum 0
Ns 0.000000
map_Kd assets/shad.png
alpha_mode blend

newmtl flat_c81414
Ka 1.000000 1.000000 1.000000
Kd 0.784314 0.078431 0.078431
Ks 0.000000 0.000000 0.000000
illum 0
Ns 0.000000

newmtl body
Ka 1.000000 1.000000 1.000000
Kd 1.000000 1.000000 1.000000
Ks 0.000000 0.000000 0.000000
illum 1
Ns 0.000000
map_Kd assets/body.png
alpha_mode opaque
`;

const SIDECAR: Record<string, MtlMaterialSettings> = {
  rsid: { alpha_cutoff: 1, texture_filter: 'nearest', wrap_s: 'clamp', wrap_t: 'mirror' },
  shad: { texture_filter: 'linear' },
  body: { texture_filter: 'linear_mipmap' },
};

function materials(sidecar: Record<string, MtlMaterialSettings> = SIDECAR): MTLLoader.MaterialCreator {
  const manager = new LoadingManager();
  manager.setURLModifier(() => PNG);
  const creator = new MTLLoader(manager).parse(MTL, '');
  creator.preload();
  setupMtlMaterials(creator, sidecar);
  return creator;
}

describe('setupMtlMaterials', () => {
  it('makes unlit entries MeshBasicMaterials of the same texture and colour', () => {
    const creator = materials();
    const rsid = creator.create('rsid') as MeshBasicMaterial;
    expect(rsid).toBeInstanceOf(MeshBasicMaterial);
    expect(rsid.name).toBe('rsid');
    expect(rsid.map).toBeTruthy();
    expect(rsid.map!.colorSpace).toBe(SRGBColorSpace);
    expect(rsid.color.getHex()).toBe(0xffffff);
    // Kd is sRGB: 200 stays 200
    const flat = creator.create('flat_c81414') as MeshBasicMaterial;
    expect(flat).toBeInstanceOf(MeshBasicMaterial);
    expect(flat.color.getHex(SRGBColorSpace)).toBe(new Color(0xc81414).getHex(SRGBColorSpace));
    expect(flat.map).toBeNull();
    // lit entries stay MTLLoader's
    expect(creator.create('body')).toBeInstanceOf(MeshPhongMaterial);
  });

  it('gives the alpha modes and the cut-off of the JSON', () => {
    const creator = materials();
    const rsid = creator.create('rsid');
    expect(rsid.alphaTest).toBe(1);
    expect(rsid.transparent).toBeFalse();
    const shad = creator.create('shad');
    expect(shad.transparent).toBeTrue();
    expect(shad.depthWrite).toBeFalse();
    const body = creator.create('body');
    expect(body.alphaTest).toBe(0);
    expect(body.transparent).toBeFalse();
    // without the JSON a cut-out material is cut out at half alpha
    expect(materials({}).create('rsid').alphaTest).toBe(0.5);
  });

  it('samples the textures as the JSON says', () => {
    const creator = materials();
    const rsid = (creator.create('rsid') as MeshBasicMaterial).map!;
    expect([rsid.magFilter, rsid.minFilter, rsid.generateMipmaps]).toEqual([NearestFilter, NearestFilter, false]);
    expect([rsid.wrapS, rsid.wrapT]).toEqual([ClampToEdgeWrapping, MirroredRepeatWrapping]);
    const shad = (creator.create('shad') as MeshBasicMaterial).map!;
    expect([shad.magFilter, shad.minFilter, shad.generateMipmaps]).toEqual([LinearFilter, LinearFilter, false]);
    const body = (creator.create('body') as MeshPhongMaterial).map!;
    expect([body.magFilter, body.minFilter, body.generateMipmaps]).toEqual([
      LinearFilter,
      LinearMipmapLinearFilter,
      true,
    ]);
  });

  it('is what OBJLoader gives the meshes', () => {
    const creator = materials();
    const object = new OBJLoader()
      .setMaterials(creator)
      .parse('v 0 0 0\nv 1 0 0\nv 0 1 0\nvt 0 0\nvt 1 0\nvt 0 1\no rsid\nusemtl rsid\nf 1/1 2/2 3/3\n');
    const mesh = object.children[0] as Mesh;
    expect(mesh.material).toBe(creator.create('rsid'));
  });
});

describe('mtlSidecarUrl', () => {
  it('is the JSON next to the MTL, with its query', () => {
    expect(mtlSidecarUrl('/tmp/x/material.mtl')).toBe('/tmp/x/material_mtl.json');
    expect(mtlSidecarUrl('/tmp/x/terrain.mtl?v=12')).toBe('/tmp/x/terrain_mtl.json?v=12');
  });
});
