import { proceduralSkyBodies, ProceduralSky3dOpts } from '@gg-web-engine/core';
import { Matrix3, Matrix4, Scene, Texture } from 'three';

/**
 * The sun of a scene's sky, for car shaders lit by the scene instead of the game's lights: unit direction towards it
 * in the world (z up), color 0..1 (display values, times its intensity)
 */
export type SceneSun = { direction: [number, number, number]; color: [number, number, number] };

/** The sun of a gg-web-engine procedural sky (proceduralSkyBodies) */
export const proceduralSkySun = (sky: ProceduralSky3dOpts): SceneSun => {
  const { sunDirection, sunLight } = proceduralSkyBodies(sky);
  const c = sunLight.color;
  return {
    direction: [sunDirection.x, sunDirection.y, sunDirection.z],
    color: [(c >> 16) & 0xff, (c >> 8) & 0xff, c & 0xff].map(x => (x / 255) * sunLight.intensity) as [
      number,
      number,
      number,
    ],
  };
};

// three.js WebGLBackground: a cube texture of images (not a render target) is mirrored in x
const CUBE_FLIP = new Matrix3().set(-1, 0, 0, 0, 1, 0, 0, 0, 1);
// the rotation of a scene's background, set by sceneSkyCube for each draw
const backgroundRotation = new Matrix4();

/**
 * `scene.userData` key of an app's sky as a cube texture, for the readers here (sceneSkyCube), for when
 * `scene.background` can't hold it: a sky drawn by a shader (gg-web-engine's dynamic procedural sky), a background lent
 * to a backdrop pass while the scene is drawn. Read before `scene.background` and looked up as the background is
 * (`scene.backgroundRotation`, mirrored in x unless it is a render target's texture)
 */
export const SCENE_SKY_CUBE = 'skyCube';

/**
 * `scene.userData` key of the top colour of the track's sky, a number 0xRRGGBB, set by the app's track loader: NFS4's
 * Tr.ini [strip] `hrzSkyTopColor` (black when the track draws a black sky, `hrzShouldDrawBlack`), which nfs4.exe's car
 * chrome colours start from (Render_CarChrome 0x50d6f0, fce4ChromeColors). Read by sceneSkyTopColor
 */
export const SCENE_SKY_TOP_COLOR = 'skyTopColor';

/** The sky top colour of `scene` (SCENE_SKY_TOP_COLOR) as 0xRRGGBB, white (0xffffff) when it has none */
export const sceneSkyTopColor = (scene: Scene | null | undefined): number => {
  const color = scene?.userData[SCENE_SKY_TOP_COLOR];
  return typeof color === 'number' ? color & 0xffffff : 0xffffff;
};

/**
 * The track light at a world point (TailsLab's export axes: x, y forward, z up) as 0xRRGGBB, null off the road: NFS4's
 * mean vertex shading of the drawn road polygon under the point (nfs4.exe 0x439880: the mean of its 4 vertex colours)
 */
export type SceneTrackLight = (x: number, y: number, z: number) => number | null;

/**
 * `scene.userData` key of the scene's SceneTrackLight, set by the app's track loader (NFS4: the road polygons' vertex
 * shading). Read by sceneTrackLight; FceCarMeshController lights the FCE4 chrome by it (fce4CarTrackLight)
 */
export const SCENE_TRACK_LIGHT = 'trackLight';

/** The SceneTrackLight of `scene` (SCENE_TRACK_LIGHT), null when it has none */
export const sceneTrackLight = (scene: Scene | null | undefined): SceneTrackLight | null => {
  const trackLight = scene?.userData[SCENE_TRACK_LIGHT];
  return typeof trackLight === 'function' ? (trackLight as SceneTrackLight) : null;
};

const cubeTexture = (x: unknown): Texture | null => (x && (x as any).isCubeTexture ? (x as Texture) : null);

/**
 * The sky of `scene`: `scene.userData[SCENE_SKY_CUBE]` when it is a cube texture, else `scene.background` when it is
 * one, else null. Sets `matrix` to turn a world direction into the direction to look up in it, as three.js turns it as
 * the background (WebGLBackground)
 */
export const sceneSkyCube = (scene: Scene | null | undefined, matrix: Matrix3): Texture | null => {
  const sky = scene ? (cubeTexture(scene.userData[SCENE_SKY_CUBE]) ?? cubeTexture(scene.background)) : null;
  if (sky && scene) {
    matrix.setFromMatrix4(backgroundRotation.makeRotationFromEuler(scene.backgroundRotation)).transpose();
    if (!(sky as any).isRenderTargetTexture) {
      matrix.premultiply(CUBE_FLIP);
    }
  }
  return sky;
};

/**
 * GLSL (vertex shader): `sceneSkyMean( cube, matrix, side )`, the mean color of the sky cube above (side 1.0) or
 * below (side -1.0) the horizon (world z up), in display values 0..1: cosine-weighted samples of 3 rings of 8
 * directions (15, 45 and 75 degrees from the horizon), averaged in linear values. The game's hemisphere ambient
 * (sky and ground colors) of a scene
 */
export const SCENE_SKY_MEAN_GLSL = `
vec3 sceneSkyMean( samplerCube cube, mat3 matrix, float side ) {
  vec3 sum = vec3( 0.0 );
  float weight = 0.0;
  for ( int i = 0; i < 3; i++ ) {
    float e = ( float( i ) + 0.5 ) * 0.5235988;
    for ( int j = 0; j < 8; j++ ) {
      float a = float( j ) * 0.7853982;
      vec3 d = vec3( cos( e ) * cos( a ), cos( e ) * sin( a ), side * sin( e ) );
      sum += textureLod( cube, matrix * d, 0.0 ).rgb * sin( e );
      weight += sin( e );
    }
  }
  vec3 c = clamp( sum / weight, 0.0, 1.0 );
  return mix( c * 12.92, pow( c, vec3( 1.0 / 2.4 ) ) * 1.055 - 0.055, step( 0.0031308, c ) );
}`;
