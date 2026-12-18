import { CubeTextureFaces, GroundProjectedSky3dEntity, Point3, ProceduralSky3dOpts, Qtrn } from '@gg-web-engine/core';
import { ThreeGgWorld, ThreeVisualTypeDocRepo } from '@gg-web-engine/three';
import { Box3, Texture, Vector3 } from 'three';
import { VIEW_MODE_IGNORE } from './view-mode-toolbar/view-mode.controller';

// Background and environment light of the 3D viewers: a still afternoon sky with a few clouds, drawn once into a
// cube texture (no drifting clouds). A track's own sky (the skybox sphere of the track viewer) is drawn over it
export const VIEWER_SKY: ProceduralSky3dOpts = {
  type: 'PROCEDURAL',
  mode: 'BAKED',
  bakeResolution: 1024,
  timeOfDay: 15,
  sunAzimuth: Math.PI / 4,
  haze: 0.15,
  clouds: { coverage: 0.35, density: 0.75, scale: 1.2 },
  cirrus: { coverage: 0.25, density: 0.4 },
  stars: 0,
  groundColor: 0x77726a,
};

// The car viewers' night: a city street at night (the panorama "Hansaplatz" of Poly Haven, CC0, made into these cube
// faces by generate_viewer_night_sky.py), its street and shop lights lighting and reflected by the cars
export const VIEWER_NIGHT_SKY_FACES: CubeTextureFaces = {
  px: 'assets/editor/sky/night_px.jpg',
  nx: 'assets/editor/sky/night_nx.jpg',
  py: 'assets/editor/sky/night_py.jpg',
  ny: 'assets/editor/sky/night_ny.jpg',
  pz: 'assets/editor/sky/night_pz.jpg',
  nz: 'assets/editor/sky/night_nz.jpg',
};

// The night of the other viewers (props, tracks, worlds: background and environment), and its sun and moon for the
// viewers lighting a model by the sky's sun (`proceduralSkySun`): the sun under
// the horizon, no sun light
export const VIEWER_NIGHT_SKY: ProceduralSky3dOpts = { ...VIEWER_SKY, timeOfDay: 22, stars: 1, moon: 1 };

// The time of day of the viewers' sky: an afternoon, or a night (the NFSU and NFSU2 races)
export type ViewerSkyTime = 'day' | 'night';

// The sky of a time of day as its sun is (`skyChange` of the model editor)
export const viewerSky = (time: ViewerSkyTime): ProceduralSky3dOpts =>
  time === 'night' ? VIEWER_NIGHT_SKY : VIEWER_SKY;

// The ambient light of the viewers' plain materials (OBJ / MTL, without a game's shading) by the time of day, a share
// of the day's
export const VIEWER_AMBIENT_SHARE: { [time in ViewerSkyTime]: number } = { day: 1, night: 0.35 };

// the night's cube texture, loaded once for every viewer
let nightCube: Promise<Texture> | null = null;
// the sky each world shows last: a city night loaded after a switch to another sky is not shown
const worldSkies = new WeakMap<ThreeGgWorld, ViewerSkyTime | 'city'>();

/**
 * The background and environment light of a viewer's world: the day sky, or at night the city panorama of a car
 * (`car`: `VIEWER_NIGHT_SKY_FACES`, the model editor projects it onto a ground too, `ViewerGroundedSky`), else the
 * procedural night sky (`VIEWER_NIGHT_SKY`: props, tracks, worlds)
 */
export function setViewerSky(world: ThreeGgWorld, time: ViewerSkyTime = 'day', car = false) {
  const city = time === 'night' && car;
  worldSkies.set(world, city ? 'city' : time);
  if (!city) {
    const sky = viewerSky(time);
    world.visualScene.setEnvironment({ background: sky, environmentMap: sky });
    return;
  }
  nightCube ??= world.visualScene.loader.loadCubeTexture(VIEWER_NIGHT_SKY_FACES);
  nightCube
    .then(cube => {
      if (worldSkies.get(world) === 'city') {
        world.visualScene.setEnvironment({ background: cube, environmentMap: cube });
      }
    })
    .catch(err => {
      // tried again by the next night sky
      nightCube = null;
      console.error('Could not load the night sky', err);
    });
}

// The night's panorama (equirectangular, its centre towards +Y as the cube's), for the ground-projected sky
export const VIEWER_NIGHT_PANORAMA = 'assets/editor/sky/night_panorama.jpg';
// how high the panorama's camera was above its ground (m): its ground drawn at that depth under the eye
const NIGHT_PANORAMA_CAMERA_HEIGHT = 1.7;

/**
 * The model editor's night sky of a car projected onto a ground under the model (gg-web-engine's ground-projected sky:
 * a sphere whose lower half is flattened at the panorama camera's height), the model standing on the city's pavement
 * instead of floating over it; drawn over the scene's background (the cube, which still lights and is reflected by the
 * models), left alone by the view modes
 */
export class ViewerGroundedSky {
  private sky: GroundProjectedSky3dEntity<ThreeVisualTypeDocRepo> | null = null;
  private texture: Promise<Texture> | null = null;
  // the ground asked for last (null: hidden), taken by the sky once the panorama has loaded
  private ground: { position: Point3; radius: number } | null = null;
  private disposed = false;

  constructor(private readonly world: ThreeGgWorld) {}

  /** Shown or not, on the ground of `box` (the model's lowest point, centred under it) */
  update(shown: boolean, box: Box3) {
    if (!shown || box.isEmpty()) {
      this.ground = null;
    } else {
      const centre = box.getCenter(new Vector3());
      // the camera stays inside: far beyond how far it frames the model
      const radius = Math.max(200, box.getSize(new Vector3()).length() * 40);
      this.ground = { position: { x: centre.x, y: centre.y, z: box.min.z }, radius };
    }
    if (this.sky) {
      this.place(this.sky);
    } else if (this.ground && !this.texture) {
      this.texture = this.world.loader.loadTexture(VIEWER_NIGHT_PANORAMA, { mapping: 'equirectangular' });
      this.texture
        .then(texture => {
          if (this.disposed) {
            texture.dispose();
            return;
          }
          const radius = this.ground?.radius ?? 200;
          this.sky = this.world.addGroundProjectedSky({ texture, height: NIGHT_PANORAMA_CAMERA_HEIGHT, radius });
          this.sky.name = 'viewer_grounded_sky';
          this.sky.sky.nativeSky.userData[VIEW_MODE_IGNORE] = true;
          // the panorama's centre (+X of the sky) towards +Y as the cube's
          this.sky.rotation = Qtrn.fromEuler({ x: 0, y: 0, z: Math.PI / 2 });
          this.place(this.sky);
        })
        .catch(err => {
          // tried again by the next update showing it
          this.texture = null;
          console.error('Could not load the night panorama', err);
        });
    }
  }

  private place(sky: GroundProjectedSky3dEntity<ThreeVisualTypeDocRepo>) {
    sky.visible = !!this.ground;
    if (this.ground) {
      sky.position = this.ground.position;
      sky.sky.radius = this.ground.radius;
    }
  }

  dispose() {
    this.disposed = true;
    if (this.sky) {
      this.world.removeEntity(this.sky, true);
      this.sky = null;
      // the panorama was loaded here: the sky disposes its sphere only
      this.texture?.then(texture => texture.dispose());
    }
  }
}
