import { MeshBasicMaterial, ShaderLib } from 'three';
import {
  raceObjectScenes,
  TRACK_VERTEX_SHADING_FRAGMENT,
  vertexShadingMaterial,
} from '../../../../../nfs-three-lib/track-map-entity';

describe('raceObjectScenes', () => {
  it('should list the scenes of race_objects.json at their pivots in viewer coordinates', () => {
    const layout = { format_version: 1, forward: { x: 1, y: 2, z: 3, objects: [] }, backward: null };
    expect(raceObjectScenes(layout, 'out/')).toEqual([
      { direction: 'forward', path: 'out/race_objects_forward', position: { x: 1, y: 3, z: 2 } },
    ]);
    expect(raceObjectScenes(null, 'out/')).toEqual([]);
  });
});

describe('vertexShadingMaterial', () => {
  it('should draw a copy of the terrain material with the vertex colours as the game', () => {
    const plain = new MeshBasicMaterial({ alphaTest: 0.5, transparent: true });
    const shaded = vertexShadingMaterial(plain);
    expect(shaded).not.toBe(plain);
    expect(shaded.vertexColors).toBeTrue();
    expect(plain.vertexColors).toBeFalse();
    expect(shaded.alphaTest).toBe(0.5);
    expect(shaded.transparent).toBeTrue();
    const shader = { fragmentShader: ShaderLib.basic.fragmentShader, vertexShader: '', uniforms: {} } as any;
    expect(shader.fragmentShader).toContain('#include <color_fragment>');
    shaded.onBeforeCompile(shader, null as any);
    expect(shader.fragmentShader).not.toContain('#include <color_fragment>');
    expect(shader.fragmentShader).toContain(TRACK_VERTEX_SHADING_FRAGMENT);
    expect(TRACK_VERTEX_SHADING_FRAGMENT).toContain(
      'pow( sRGBTransferOETF( vec4( vColor.rgb, 1.0 ) ).rgb, vec3( 2.2 ) )',
    );
    // one program for every such material
    expect(shaded.customProgramCacheKey()).toBe(vertexShadingMaterial(new MeshBasicMaterial()).customProgramCacheKey());
  });
});
