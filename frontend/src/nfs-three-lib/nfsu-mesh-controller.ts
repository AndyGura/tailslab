import {
  AdditiveBlending,
  BufferGeometry,
  DoubleSide,
  Material,
  Matrix3,
  Mesh,
  MeshBasicMaterial,
  NormalBlending,
  Object3D,
  Scene,
  SRGBColorSpace,
  Texture,
  TextureLoader,
  Vector2,
} from 'three';
import { SCENE_SKY_MEAN_GLSL, sceneSkyCube } from './scene-sky';
import { TextureAnimation, TextureAnimationFrames } from './texture-animation';

/**
 * The effect (fx\*.efx) NFS Underground draws a mesh with (Speed1.exe 0x40c890, by the mesh flags): "world" (texel x
 * vertex colour x 2), "worldreflect" (plus the scene mirrored, wet roads), "worldbone" (skinned crowds, lit), "car"
 */
export type NfsuEffect = 'world' | 'worldreflect' | 'worldbone' | 'car';

/** How a texture is drawn (its texture info, Speed1.exe 0x40f3d0) */
export type NfsuObjectShading = {
  effect: NfsuEffect;
  // alpha_usage_type 1: alpha test, passing alpha > 0xAA (D3DCMP_GREATER, set at 0x408b60)
  alpha_test: boolean;
  // alpha_blend_type: none (Z writes), alpha (SRCALPHA, INVSRCALPHA), additive (SRCALPHA, ONE), no Z writes
  blend: 'none' | 'alpha' | 'additive';
  // texture scrolling (scroll_type, world effects only): 1 smooth, 2 in steps of `step` s, 3 fixed `offset`; `speed`
  // in texture lengths per second
  scroll?: { type: number; speed: [number, number]; step: number; offset: [number, number] };
  // an animated texture: frames per second, the exported textures of the frames from the object's own on
  animation?: TextureAnimation;
};

/**
 * The offset NFSU adds to the texture coordinates of a scrolling texture at `time` seconds of the world clock
 * (Speed1.exe 0x40f3d0, TextureOffset): the fraction (truncated toward zero) of time x speed, the time in steps of
 * `step` for type 2, the fixed offset for type 3
 */
export const nfsuScrollOffset = (scroll: NonNullable<NfsuObjectShading['scroll']>, time: number): [number, number] => {
  if (scroll.type === 3) {
    return scroll.offset;
  }
  const t = scroll.type === 2 && scroll.step > 0 ? Math.trunc(time / scroll.step) : time;
  return scroll.speed.map(speed => {
    const v = t * speed;
    return v - Math.trunc(v);
  }) as [number, number];
};

/** "model.json" of TailsLab's NfsuSolidSerializer */
export type NfsuModelInfo = {
  format_version: number;
  // exported object name ("<mesh>__<texture>") -> its shading
  objects: { [name: string]: NfsuObjectShading };
  texture_names?: { [hash: string]: string };
};

const EFFECTS: { [effect in NfsuEffect]: number } = { world: 0, worldreflect: 1, worldbone: 2, car: 2 };

/** Uniforms shared by the shaded materials */
class SceneUniforms {
  readonly cube = { value: null as Texture | null };
  readonly cubeMatrix = { value: new Matrix3() };
  readonly hasSky = { value: 0 };
}

/**
 * The game's effects in the shader of a material (three.js' lighting, tone mapping and alpha test not used), in 8-bit
 * display values as the D3D pixel shaders (ps_1_1) work:
 * - world (fx\world.efx): texel x vertex colour x 2, alpha too, saturated;
 * - worldreflect (fx\worldreflect.efx): that plus the reflected scene x vertex alpha x texel alpha, alpha 1;
 * - worldbone / car: the vertex colour is not read, the vertex is lit (worldbone: harmonics x diffuse scale x texel x
 *   2).
 * The alpha test discards alpha <= 0xAA. Drawn from both sides (the effects' CullMode NONE).
 * Scrolling textures move their texture coordinates by `nfsuScrollOffset` (the uniform nfsuUvOffset).
 * SKIPPED: the reflection is the game's render of the scene mirrored about the road (ReflectedTex), here the scene's
 * sky in the direction of the view ray mirrored about the triangle; the harmonic lighting coefficients
 * (HarmonicCoeff, DiffuseMin / DiffuseRange) are run-time values, here the mean of the scene's sky above and below the
 * horizon by the normal's height (grey 0.5 without a sky); filtering of the texels in linear values
 * (D3D filters the stored values)
 */
function nfsuEffectInShader(
  material: Material,
  scene: SceneUniforms,
  uvOffset: { value: Vector2 },
  effect: number,
  alphaTest: boolean,
  srgb: boolean,
) {
  const previous = material.onBeforeCompile;
  const previousKey = material.customProgramCacheKey;
  material.onBeforeCompile = (shader, renderer) => {
    previous.call(material, shader, renderer);
    Object.assign(shader.uniforms, {
      nfsuCube: scene.cube,
      nfsuCubeMatrix: scene.cubeMatrix,
      nfsuHasSky: scene.hasSky,
      nfsuUvOffset: uvOffset,
    });
    shader.uniforms['nfsuMapSrgb'] = {
      get value() {
        return (material as MeshBasicMaterial).map?.colorSpace === SRGBColorSpace ? 1 : 0;
      },
    };
    shader.vertexShader = shader.vertexShader
      .replace(
        '#include <fog_pars_vertex>',
        `#include <fog_pars_vertex>
        uniform samplerCube nfsuCube;
        uniform mat3 nfsuCubeMatrix;
        uniform float nfsuHasSky;
        varying vec4 vNfsuColor;
        varying vec3 vNfsuWorld;
        ${SCENE_SKY_MEAN_GLSL}`,
      )
      .replace(
        '#include <fog_vertex>',
        `#include <fog_vertex>
        {
          vNfsuWorld = ( modelMatrix * vec4( transformed, 1.0 ) ).xyz;
          // the vertex colour as stored, 0..1 (OBJ colours are sRGB to three.js)
          #if defined( USE_COLOR_ALPHA )
          vec4 c = color;
          #elif defined( USE_COLOR )
          vec4 c = vec4( color.rgb, 1.0 );
          #else
          vec4 c = vec4( 0.5 );
          #endif
          ${srgb ? 'c.rgb = mix( c.rgb * 12.92, pow( max( c.rgb, 0.0 ), vec3( 1.0 / 2.4 ) ) * 1.055 - 0.055, step( 0.0031308, c.rgb ) );' : ''}
          ${
            effect === 2
              ? `{
            // lit: the sky above and below the horizon by the normal's height, 0.5 without a sky
            vec3 n = mat3( modelMatrix ) * normal;
            float up = length( n ) > 0.0 ? normalize( n ).z * 0.5 + 0.5 : 0.5;
            vec3 light = nfsuHasSky > 0.5
              ? mix( sceneSkyMean( nfsuCube, nfsuCubeMatrix, -1.0 ), sceneSkyMean( nfsuCube, nfsuCubeMatrix, 1.0 ), up )
              : vec3( 0.5 );
            c = vec4( light, 0.5 );
          }`
              : ''
          }
          vNfsuColor = floor( c * 255.0 + 0.5 ) / 255.0;
        }`,
      );
    shader.fragmentShader = shader.fragmentShader
      .replace(
        '#include <fog_pars_fragment>',
        `#include <fog_pars_fragment>
        uniform samplerCube nfsuCube;
        uniform mat3 nfsuCubeMatrix;
        uniform float nfsuHasSky;
        uniform float nfsuMapSrgb;
        uniform vec2 nfsuUvOffset;
        varying vec4 vNfsuColor;
        varying vec3 vNfsuWorld;`,
      )
      .replace(
        '#include <opaque_fragment>',
        `#include <opaque_fragment>
        {
          #ifdef USE_MAP
          vec4 texel = texture2D( map, vMapUv + nfsuUvOffset );
          if ( nfsuMapSrgb > 0.5 ) {
            texel = vec4( sRGBTransferOETF( texel ).rgb, texel.a );
          }
          #else
          vec4 texel = vec4( 1.0 );
          #endif
          texel = floor( texel * 255.0 + 0.5 ) / 255.0;
          vec4 c = vNfsuColor;
          vec4 nfsuOut = clamp( texel * c * 2.0, 0.0, 1.0 );
          if ( ${alphaTest ? '1' : '0'} == 1 && floor( nfsuOut.a * 255.0 + 0.5 ) <= 170.0 ) {
            discard;
          }
          ${
            effect === 1
              ? `{
            // the scene mirrored about the triangle, by the vertex and texel alphas
            vec3 n = normalize( cross( dFdx( vNfsuWorld ), dFdy( vNfsuWorld ) ) );
            vec3 v = normalize( vNfsuWorld - cameraPosition );
            vec3 reflected = nfsuHasSky > 0.5
              ? sRGBTransferOETF( vec4( textureCube( nfsuCube, nfsuCubeMatrix * reflect( v, n ) ).rgb, 1.0 ) ).rgb
              : vec3( 0.0 );
            nfsuOut = vec4( clamp( nfsuOut.rgb + c.a * texel.a * reflected, 0.0, 1.0 ), 1.0 );
          }`
              : ''
          }
          gl_FragColor = vec4( sRGBTransferEOTF( vec4( nfsuOut.rgb, 1.0 ) ).rgb, nfsuOut.a );
        }`,
      );
  };
  material.customProgramCacheKey = () =>
    `${previousKey.call(material)}|nfsu-${effect}-${alphaTest ? 'test' : 'none'}-${srgb ? 'srgb' : 'linear'}`;
  material.needsUpdate = true;
}

/** Options of NfsuMeshController */
export type NfsuMeshOptions = {
  // vertex colours read by three.js' OBJLoader (sRGB values to linear); a GLB's COLOR_0 are the raw values / 255
  srgbVertexColors?: boolean;
};

/**
 * NFS Underground models exported by TailsLab's NfsuSolidSerializer (props, scenery objects) drawn with the game's
 * effects (`nfsuEffectInShader`): the objects of "model.json" `objects` get a material of their own, their scrolling
 * and animated textures move with the time (the world clock of the game: seconds since the controller was made; the
 * game draws an animation only when every frame is in the texture pack loaded last, not checked). `baseUrl`: the
 * folder of model.json (the animation frames' textures are in its "textures/"). Depends only on three.js, so it can
 * be reused outside the GUI
 */
export class NfsuMeshController {
  private readonly scene = new SceneUniforms();
  private readonly materials: Material[] = [];
  private readonly textureLoader = new TextureLoader();
  private readonly start = performance.now();

  /** Whether the export has the game's shading (model.json "objects") */
  readonly hasGameShading: boolean;

  constructor(
    mesh: Object3D,
    readonly info: NfsuModelInfo,
    private readonly baseUrl: string = '',
    options: NfsuMeshOptions = {},
  ) {
    let shaded = false;
    mesh.traverse(o => {
      if (!(o instanceof Mesh) || o.material instanceof Array) {
        return;
      }
      const shading = info.objects?.[o.name] || info.objects?.[o.parent?.name || ''];
      if (!shading) {
        return;
      }
      shaded = true;
      this.shade(o, shading, !!options.srgbVertexColors);
    });
    this.hasGameShading = shaded;
  }

  private shade(mesh: Mesh, shading: NfsuObjectShading, srgbColors: boolean) {
    const material = (mesh.material as Material).clone();
    mesh.material = material;
    this.materials.push(material);
    material.side = DoubleSide;
    material.transparent = shading.blend !== 'none';
    material.blending = shading.blend === 'additive' ? AdditiveBlending : NormalBlending;
    material.depthWrite = shading.blend === 'none';
    material.alphaTest = 0;
    material.toneMapped = false;
    if ((mesh.geometry as BufferGeometry).getAttribute('color')) {
      material.vertexColors = true;
    }
    const uvOffset = { value: new Vector2() };
    nfsuEffectInShader(material, this.scene, uvOffset, EFFECTS[shading.effect] ?? 0, shading.alpha_test, srgbColors);
    const map = (material as MeshBasicMaterial).map;
    const frames =
      shading.animation && map
        ? new TextureAnimationFrames(map, shading.animation, name =>
            this.textureLoader.loadAsync(`${this.baseUrl}textures/${name}.png`),
          )
        : null;
    const previous = mesh.onBeforeRender;
    mesh.onBeforeRender = (renderer, scene, camera, ...rest) => {
      previous.call(mesh, renderer, scene, camera, ...rest);
      this.updateScene(scene);
      const time = (performance.now() - this.start) / 1000;
      if (shading.scroll) {
        uvOffset.value.set(...nfsuScrollOffset(shading.scroll, time));
      }
      const frame = frames?.at(time);
      if (frame) {
        (material as MeshBasicMaterial).map = frame;
      }
    };
  }

  private updateScene(scene: Scene) {
    const sky = sceneSkyCube(scene, this.scene.cubeMatrix.value);
    this.scene.cube.value = sky;
    this.scene.hasSky.value = sky ? 1 : 0;
  }

  dispose() {
    this.materials.forEach(m => m.dispose());
  }
}
