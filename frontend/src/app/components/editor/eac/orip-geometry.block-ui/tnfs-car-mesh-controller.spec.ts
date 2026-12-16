import { BoxGeometry, Mesh, MeshBasicMaterial, Object3D, Texture } from 'three';
import {
  TnfsCarColors,
  TnfsCarMeshController,
  TYRE_FRAME_MS,
  TYRE_SKID_LOCKED,
  TYRE_SKID_SPIN,
} from '../../../../../nfs-three-lib/tnfs-car-mesh-controller';

const CAR_COLORS: TnfsCarColors = {
  tail_lights: { texture_color: '#8cf818', textures: ['rsid'], off: '#3c0c0c', on: '#f81414' },
  light_bar: {
    texture_colors: ['#fc6454', '#fc0000', '#4c7cfc', '#0000fc'],
    textures: ['rear'],
    siren_colors: ['#fc0080', '#c00040', '#8000fc', '#4000c0'],
    siren_colors_swapped: ['#8000fc', '#4000c0', '#fc0080', '#c00040'],
    swap_interval_ms: 266.667,
  },
};

// the wheels' centres: the left side at -x
const WHEEL_CENTRES: { [name: string]: [number, number, number] } = {
  lbl__rt_frnt__tyr1: [0.8, 1.2, 0.3],
  lbl__lt_frnt__tyr1: [-0.8, 1.2, 0.3],
  lbl__rt_rear__tyr1: [0.8, -1.3, 0.32],
  lbl__lt_rear__tyr1: [-0.8, -1.3, 0.32],
};

function carMesh(): Object3D {
  const car = new Object3D();
  for (const [name, centre] of Object.entries(WHEEL_CENTRES)) {
    const wheel = new Mesh(new BoxGeometry(0.2, 0.6, 0.6).translate(...centre), new MeshBasicMaterial());
    wheel.name = name;
    car.add(wheel);
  }
  for (const name of ['rsid', 'rear']) {
    const material = new MeshBasicMaterial({ map: new Texture() });
    material.name = name;
    const body = new Mesh(new BoxGeometry(), material);
    body.name = name;
    car.add(body);
  }
  return car;
}

const replacements = (controller: TnfsCarMeshController, name: string): Map<number, number> =>
  (controller as any).replacementsOf([name]);

describe('TnfsCarMeshController lights', () => {
  let controller: TnfsCarMeshController;

  beforeEach(() => {
    controller = new TnfsCarMeshController(carMesh(), CAR_COLORS, 'assets', true);
  });

  afterEach(() => controller.dispose());

  it('replaces the tail light color by the unlit or lit one', () => {
    expect(replacements(controller, 'rsid').get(0x8cf818)).toBe(0x3c0c0c);
    controller.tailLightsOn = true;
    expect(replacements(controller, 'rsid').get(0x8cf818)).toBe(0xf81414);
    expect(replacements(controller, 'rear').has(0x8cf818)).toBeFalse();
  });

  it('draws the light bar black, as the siren or as the texture', () => {
    expect(replacements(controller, 'rear').get(0xfc6454)).toBe(0);
    controller.lightBar = 'siren';
    expect(replacements(controller, 'rear').get(0xfc6454)).toBe(0xfc0080);
    controller.lightBar = 'texture';
    expect(replacements(controller, 'rear').has(0xfc6454)).toBeFalse();
    expect(replacements(controller, 'rsid').has(0xfc6454)).toBeFalse();
  });

  it('draws the light bar as the texture instead of black without blackLightBar', () => {
    const asTexture = new TnfsCarMeshController(carMesh(), CAR_COLORS, 'assets', false);
    expect(replacements(asTexture, 'rear').has(0xfc6454)).toBeFalse();
    asTexture.lightBar = 'siren';
    expect(replacements(asTexture, 'rear').get(0xfc6454)).toBe(0xfc0080);
    asTexture.dispose();
  });

  it('flashes only as the siren', () => {
    controller.sirenActive = true;
    controller.updateLights(300);
    expect(replacements(controller, 'rear').get(0xfc6454)).toBe(0);
    controller.lightBar = 'siren';
    expect(replacements(controller, 'rear').get(0xfc6454)).toBe(0xfc0080);
  });

  it('swaps the siren colors only while active', () => {
    controller.lightBar = 'siren';
    expect(replacements(controller, 'rear').get(0xfc6454)).toBe(0xfc0080);
    controller.updateLights(1000);
    expect(replacements(controller, 'rear').get(0xfc6454)).toBe(0xfc0080);
    controller.sirenActive = true;
    controller.updateLights(200);
    expect(replacements(controller, 'rear').get(0xfc6454)).toBe(0xfc0080);
    controller.updateLights(100);
    expect(replacements(controller, 'rear').get(0xfc6454)).toBe(0x8000fc);
    // two swaps in one update are no swap
    controller.updateLights(2 * 266.667);
    expect(replacements(controller, 'rear').get(0xfc6454)).toBe(0x8000fc);
    controller.sirenActive = false;
    controller.updateLights(1000);
    expect(replacements(controller, 'rear').get(0xfc6454)).toBe(0x8000fc);
  });

  it('recolors the materials of a texture used with and without the colour key', () => {
    // the converter's OBJ materials "<texture>__cutout" / "<texture>__opaque", without a texture name
    const car = new Object3D();
    for (const name of ['rsid__cutout', 'rsid__opaque']) {
      const material = new MeshBasicMaterial({ map: new Texture() });
      material.name = name;
      car.add(new Mesh(new BoxGeometry(), material));
    }
    const suffixed = new TnfsCarMeshController(car, CAR_COLORS, 'assets', true);
    const recolored: { names: string[] }[] = (suffixed as any).recolored;
    expect(recolored.map(x => x.names)).toEqual([['rsid']]);
    suffixed.dispose();
  });

  it('changes the shader of a material shared by several meshes once', () => {
    // the OBJ loader gives the meshes of a material one material object
    const car = new Object3D();
    const material = new MeshBasicMaterial({ map: new Texture() });
    material.name = 'rsid';
    car.add(new Mesh(new BoxGeometry(), material), new Mesh(new BoxGeometry(), material));
    const shared = new TnfsCarMeshController(car, CAR_COLORS, 'assets', true);
    const shader = { uniforms: {}, fragmentShader: '#include <common>\n#include <map_fragment>' } as any;
    material.onBeforeCompile(shader, undefined as any);
    expect(shader.fragmentShader.split('uniform int tnfsRecolorCount').length - 1).toBe(1);
    shared.dispose();
  });

  it('has the lights of a model without wheels', () => {
    const noWheels = new TnfsCarMeshController(new Object3D(), CAR_COLORS, 'assets', true);
    expect(noWheels.hasWheels).toBeFalse();
    noWheels.tailLightsOn = true;
    noWheels.speed = 20;
    noWheels.groundSpeed = 20;
    noWheels.frontWheelsLocked = true;
    noWheels.update(1000);
    expect(noWheels.hasWheelSlip).toBeFalse();
    expect(noWheels.wheelPositions).toEqual([]);
    noWheels.setWheelLift(0, 0.1);
    noWheels.steeringAngle = 0.3;
    expect(replacements(noWheels, 'rsid').get(0x8cf818)).toBe(0xf81414);
    noWheels.dispose();
  });
});

/**
 * The tyre textures as updateTyres animated them from the speed, the skid bits and the car's position (`moved`: the
 * position change over the frames of an update), for comparing with the controller's inputs. `position` gives the
 * car's position after the update's frames
 */
class PositionTyres {
  private frameTime = 0;
  private phase = 1;
  private phaseSlow = 1;
  private prev: { x: number; y: number };

  constructor(
    start: { x: number; y: number },
    private readonly ignoreMotion: boolean,
  ) {
    this.prev = start;
  }

  update(
    deltaMs: number,
    speed: number,
    skidFront: number,
    skidRear: number,
    positionAfter: (frames: number) => { x: number; y: number },
  ) {
    this.frameTime += deltaMs;
    let frames = Math.floor(this.frameTime / TYRE_FRAME_MS);
    if (frames < 1) {
      return null;
    }
    this.frameTime -= frames * TYRE_FRAME_MS;
    if (frames > 4) {
      frames = 4;
      this.frameTime = 0;
    }
    const position = positionAfter(frames);
    const s = Math.abs(speed);
    let index: number;
    if (s > 30) {
      index = 3;
    } else if (s < 0x1999 / 0x10000) {
      index = 0;
    } else {
      for (let i = 0; i < frames; i++) {
        this.phase = 1 - this.phase;
        if (this.phase) {
          this.phaseSlow = 1 - this.phaseSlow;
        }
      }
      index = (s >= 10 ? this.phase : this.phaseSlow) + 1;
    }
    const prev = this.prev;
    this.prev = { ...position };
    const moved = (Math.abs(position.x - prev.x) + Math.abs(position.y - prev.y)) / frames;
    const axle = (skid: number, i: number) => (skid & TYRE_SKID_LOCKED ? 0 : skid & TYRE_SKID_SPIN ? 3 : i);
    const front =
      skidFront & TYRE_SKID_LOCKED || (!this.ignoreMotion && moved < 0x1999 / 0x10000) ? 0 : axle(skidFront, index);
    return [front, axle(skidRear, index)];
  }
}

describe('TnfsCarMeshController wheels', () => {
  // a deterministic sequence 0..1
  const random = (seed: number) => () => {
    seed = (seed * 1103515245 + 12345) % 0x80000000;
    return seed / 0x80000000;
  };

  for (const assetsPath of ['assets', 'LDIABL.CFM/assets']) {
    it(`animates the tyres from the slip flags and the ground speed as by the skid bits and the position (${assetsPath})`, () => {
      const controller = new TnfsCarMeshController(carMesh(), CAR_COLORS, assetsPath, true);
      const shown = () => [
        controller.tyreTextures.indexOf(controller.frontTyreMaterial!.map!),
        controller.tyreTextures.indexOf(controller.rearTyreMaterial!.map!),
      ];
      const next = random(7);
      const reference = new PositionTyres({ x: 0, y: 0 }, assetsPath.includes('LDIABL'));
      const position = { x: 0, y: 0 };
      // around every threshold: standing, slow, flickering, fast; the front tyres' 0.1 m per frame (3 m/s)
      const speeds = [0, 0.05, 0.11, 2, 2.9, 3.1, 5, 9.9, 10.1, 20, 29.9, 30.1, 45];
      let frames = 0;
      for (let i = 0; i < 2000; i++) {
        const speed = speeds[Math.floor(next() * speeds.length)] * (next() < 0.2 ? -1 : 1);
        const groundSpeed = next() < 0.8 ? Math.abs(speed) : speeds[Math.floor(next() * speeds.length)];
        const [skidFront, skidRear] = [Math.floor(next() * 4), Math.floor(next() * 4)].map(skid =>
          next() < 0.6 ? 0 : skid,
        );
        // one frame per update, or a stall of several
        const deltaMs = next() < 0.9 ? TYRE_FRAME_MS : TYRE_FRAME_MS * (2 + Math.floor(next() * 5));
        // the car moving the ground speed's distance in the frames drawn, |dx| + |dy| as the original measures it
        const share = next();
        const expected = reference.update(deltaMs, speed, skidFront, skidRear, frames => {
          const distance = (groundSpeed * frames * TYRE_FRAME_MS) / 1000;
          position.x += distance * share;
          position.y -= distance * (1 - share);
          return position;
        });
        controller.speed = speed;
        controller.groundSpeed = groundSpeed;
        controller.frontWheelsLocked = !!(skidFront & TYRE_SKID_LOCKED);
        controller.frontWheelspin = !!(skidFront & TYRE_SKID_SPIN);
        controller.rearWheelsLocked = !!(skidRear & TYRE_SKID_LOCKED);
        controller.rearWheelspin = !!(skidRear & TYRE_SKID_SPIN);
        controller.update(deltaMs);
        if (expected) {
          frames++;
          expect(shown()).withContext(`update ${i}`).toEqual(expected);
        }
      }
      expect(frames).toBeGreaterThan(1500);
      controller.dispose();
    });
  }

  it('has the wheel slip and the wheels at their centres, front left, front right, rear left, rear right', () => {
    const car = carMesh();
    const controller = new TnfsCarMeshController(car, CAR_COLORS, 'assets', true);
    expect(controller.hasWheelSlip).toBeTrue();
    const names = ['lbl__lt_frnt__tyr1', 'lbl__rt_frnt__tyr1', 'lbl__lt_rear__tyr1', 'lbl__rt_rear__tyr1'];
    controller.wheelPositions.forEach((p, i) =>
      p.forEach((c, j) => expect(c).withContext(names[i]).toBeCloseTo(WHEEL_CENTRES[names[i]][j], 6)),
    );
    controller.setWheelLift(2, 0.05);
    controller.steeringAngle = 0.2;
    const wheel = (name: string) => car.getObjectByName(name)!;
    expect(wheel('lbl__lt_rear__tyr1').position.z).toBeCloseTo(0.37, 6);
    expect(wheel('lbl__lt_rear__tyr1').position.x).toBeCloseTo(-0.8, 6);
    expect(wheel('lbl__rt_rear__tyr1').position.z).toBeCloseTo(0.32, 6);
    expect(wheel('lbl__lt_frnt__tyr1').position.z).toBeCloseTo(0.3, 6);
    controller.setWheelLift(1, -0.02);
    // steered (turned: no steering morphs) and lifted
    expect(wheel('lbl__rt_frnt__tyr1').position.z).toBeCloseTo(0.28, 6);
    expect(wheel('lbl__rt_frnt__tyr1').rotation.z).toBeCloseTo(0.2, 6);
    controller.setWheelLift(2, 0);
    expect(wheel('lbl__lt_rear__tyr1').position.z).toBeCloseTo(0.32, 6);
    controller.dispose();
  });
});
