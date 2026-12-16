import {
  BoxGeometry,
  Camera,
  Group,
  Mesh,
  MeshBasicMaterial,
  PerspectiveCamera,
  Scene,
  Texture,
  WebGLRenderer,
} from 'three';
import {
  NFS2_CAR_HSVT,
  NFS2_SIM_TICK_MS,
  NFS2_STEER_RADIANS_PER_UNIT,
  Nfs2CarDrawState,
  Nfs2CarMeshController,
  nfs2HsvToRgb,
  nfs2PaintOfHsvt,
  nfs2RecolorPaletteEntry,
} from '../../../../../nfs-three-lib/nfs2-car-mesh-controller';

// the wheel parts' places: x right, y forward; the tyre quads (12, 14, 16, 18) outside their inner parts
const WHEEL_PLACES: { [part: number]: [number, number, number] } = {
  12: [0.9, 1.2, 0.3],
  13: [0.8, 1.2, 0.3],
  14: [-0.9, 1.2, 0.3],
  15: [-0.8, 1.2, 0.3],
  16: [0.9, -1.4, 0.32],
  17: [0.8, -1.4, 0.32],
  18: [-0.9, -1.4, 0.32],
  19: [-0.8, -1.4, 0.32],
};

export function carMesh(): Group {
  const car = new Group();
  for (const part of [1, 11, 12, 13, 14, 15, 16, 17, 18, 19]) {
    const material = new MeshBasicMaterial({ map: new Texture() });
    const texture = part === 11 ? 'l000' : part % 2 === 0 && part >= 12 ? 'm000' : 'b000';
    material.name = texture;
    const mesh = new Mesh(new BoxGeometry(part >= 12 ? 0.1 : 1, part >= 12 ? 0.6 : 1, part >= 12 ? 0.6 : 1), material);
    mesh.name = `part_hp_${part}__${texture}`;
    mesh.userData = { geo_part: part, frames: part === 11 ? 2 : part >= 12 && part % 2 === 0 ? 4 : 1 };
    if (part >= 12) {
      mesh.geometry.translate(...WHEEL_PLACES[part]);
    }
    car.add(mesh);
  }
  return car;
}

/** A draw state of the exe's fields: speed m/s (negative reversing), steer -128..127 (positive right), braking */
const drawState = (speed: number, steer: number, braking: boolean): Nfs2CarDrawState => ({
  steer,
  forwardSpeed: Math.round(speed * 0x10000),
  wheelspin: 0,
  frontWheelspin: 0,
  lockedWheels: 0,
  raceState: 0,
  horizontalSpeed: Math.round(Math.abs(speed) * 0x10000),
  brake: braking ? 0xff : 0,
});

/** What a car shows: the tyre and brake light frames' textures, the front wheels' turn, every wheel mesh's place */
function drawn(car: Group) {
  const map = (name: string) => ((car.getObjectByName(name) as Mesh).material as MeshBasicMaterial).map!.name;
  const wheels = [12, 13, 14, 15, 16, 17, 18, 19].map(part =>
    car.getObjectByName(`part_hp_${part}__${part % 2 ? 'b000' : 'm000'}`)!,
  );
  return {
    front: map('part_hp_12__m000'),
    rear: map('part_hp_16__m000'),
    brake: map('part_hp_11__l000'),
    steering: wheels.map(w => w.rotation.z),
    places: wheels.map(w => w.position.toArray()),
  };
}

/** Draws the car's meshes for a camera (the steering is set when the front wheels are drawn) */
function render(car: Group, camera: Camera, frame: number) {
  const renderer = { info: { render: { frame } } } as unknown as WebGLRenderer;
  car.traverse(o => {
    if (o instanceof Mesh) {
      o.onBeforeRender(renderer, null as any, camera, o.geometry, o.material, null as any);
    }
  });
}

describe('Nfs2CarMeshController', () => {
  it('converts HSV like Color_HsvToRgb', () => {
    expect(nfs2HsvToRgb(0, 0, 210)).toEqual([210, 210, 210]);
    expect(nfs2HsvToRgb(0, 255, 0)).toEqual([0, 0, 0]);
    // pure red / green / blue at full saturation and value
    expect(nfs2HsvToRgb(0, 256, 256)).toEqual([256, 0, 0]);
    expect(NFS2_CAR_HSVT.length).toBe(88);
  });

  it('recolors only the green paint ramp, exactly the paint at the shade knee', () => {
    const paint = nfs2PaintOfHsvt(2);
    expect(nfs2RecolorPaletteEntry(0, 0x80 + paint.mid, 0, paint)).toEqual([...paint.color]);
    expect(nfs2RecolorPaletteEntry(0x56, 0xff, 0, paint)).toBeNull();
    expect(nfs2RecolorPaletteEntry(0, 0x7f, 0, paint)).toBeNull();
    // darker below the knee, toward 4 x the color above it
    const dark = nfs2RecolorPaletteEntry(0, 0x80, 0, paint)!;
    expect(dark).toEqual([0, 0, 0]);
    const light = nfs2RecolorPaletteEntry(0, 0xff, 0, paint)!;
    light.forEach((c, i) => expect(c).toBeGreaterThanOrEqual(paint.color[i]));
  });

  it('animates tyres by speed and brake lights by the brake', () => {
    const car = carMesh();
    const controller = new Nfs2CarMeshController(car, 'assets', { model: 'CALA' });
    expect(controller.hasWheels).toBeTrue();
    // the viewer lists and hides the model's children: the wheels stay among them
    expect(car.getObjectByName('part_hp_12__m000')!.parent).toBe(car);
    expect(car.children.every(c => c instanceof Mesh)).toBeTrue();
    const tyreMap = () => ((car.getObjectByName('part_hp_12__m000') as Mesh).material as MeshBasicMaterial).map!;
    const lightMap = () => ((car.getObjectByName('part_hp_11__l000') as Mesh).material as MeshBasicMaterial).map!;
    const standing = tyreMap();
    const lightsOff = lightMap();
    controller.applyDrawState(drawState(25, 0, false), 1);
    expect(tyreMap()).not.toBe(standing);
    expect(tyreMap().name).toBe('m300');
    controller.applyDrawState(drawState(0, 0, true), 2);
    expect(tyreMap()).toBe(standing);
    expect(lightMap()).not.toBe(lightsOff);
    expect(lightMap().name).toBe('l100');
    controller.dispose();
  });

  it('takes the frames from the parsed GEO without extras (OBJ) and previews the brake lights', () => {
    const car = carMesh();
    car.traverse(o => (o.userData = {}));
    const controller = new Nfs2CarMeshController(car, 'assets', {
      model: 'CALA',
      frames: (part, texture) => (part === 11 && texture === 'l000' ? 2 : texture === 'm000' ? 4 : 1),
    });
    expect(controller.hasBrakeLights).toBeTrue();
    const lightMap = () => ((car.getObjectByName('part_hp_11__l000') as Mesh).material as MeshBasicMaterial).map!;
    controller.applyDrawState(drawState(0, 0, true), 1);
    expect(lightMap().name).toBe('l100');
    controller.applyDrawState(drawState(0, 0, false), 2);
    expect(lightMap().name).not.toBe('l100');
    controller.dispose();
  });

  // TailsLab's GLB attribute `_GAME_NORMAL` (three.js `_game_normal`) on the given parts' meshes
  const withGameNormals = (car: Group, parts: number[]): Group => {
    car.traverse(o => {
      if (o instanceof Mesh && parts.includes(o.userData['geo_part'])) {
        o.geometry.setAttribute('_game_normal', o.geometry.getAttribute('normal').clone());
      }
    });
    return car;
  };

  it('draws the 3Dfx reflections of the parts with a reflection and the game normals', () => {
    const car = withGameNormals(carMesh(), [1, 11, 12]);
    const body = car.getObjectByName('part_hp_1__b000') as Mesh;
    const plain = body.material;
    const controller = new Nfs2CarMeshController(car, 'assets', {
      model: 'CALA',
      voodooReflections: true,
      voodooEnvMap: 'chr0.png',
    });
    expect(controller.hasVoodooReflections).toBeTrue();
    expect(controller.voodooReflections).toBeTrue();
    expect(body.material).not.toBe(plain);
    const env = body.getObjectByName('part_hp_1__b000__reflection') as Mesh;
    expect(env.visible).toBeTrue();
    expect(env.renderOrder).toBe(body.renderOrder + 0.5);
    // the paint's HSV value sets the alpha (R3DCar_ReflectionAlpha): (0xff >> 2) + 0x40
    controller.color = 0xff0000;
    expect((env.material as MeshBasicMaterial).opacity).toBeCloseTo(0x7f / 255);
    // CALA's wheels have no reflection (layout 0)
    expect(car.getObjectByName('part_hp_12__m000__reflection')).toBeUndefined();
    // the shaded brake lights follow the frames
    const lights = car.getObjectByName('part_hp_11__l000') as Mesh;
    controller.applyDrawState(drawState(0, 0, true), 1);
    expect((lights.material as MeshBasicMaterial).map!.name).toBe('l100');
    controller.voodooReflections = false;
    expect(body.material).toBe(plain);
    expect(env.visible).toBeFalse();
    expect((lights.material as MeshBasicMaterial).map!.name).toBe('l100');
    controller.dispose();
  });

  it('compiles the 3Dfx reflection shaders', () => {
    let renderer: WebGLRenderer;
    try {
      renderer = new WebGLRenderer({ canvas: document.createElement('canvas') });
    } catch {
      pending('no WebGL');
      return;
    }
    const errors: string[] = [];
    renderer.debug.onShaderError = (gl, program) => errors.push(gl.getProgramInfoLog(program) ?? 'shader error');
    const car = withGameNormals(carMesh(), [1, 11]);
    const controller = new Nfs2CarMeshController(car, 'assets', {
      model: 'CHEV',
      voodooReflections: true,
      voodooEnvMap: 'chr0.png',
    });
    controller.color = 0x2040ff;
    const scene = new Scene();
    scene.add(car);
    const camera = new PerspectiveCamera();
    camera.up.set(0, 0, 1);
    camera.position.set(0, -5, 1);
    camera.lookAt(0, 0, 0);
    renderer.render(scene, camera);
    expect(errors).toEqual([]);
    // CHEV's reflection 2: the shaded copies and the chr0 pass
    expect(renderer.info.programs!.length).toBeGreaterThan(2);
    controller.dispose();
    renderer.dispose();
  });

  it('has no 3Dfx reflections without the game normals, on traffic cars or without the texture', () => {
    expect(new Nfs2CarMeshController(carMesh(), 'assets', { model: 'CALA' }).hasVoodooReflections).toBeFalse();
    const traffic = new Nfs2CarMeshController(withGameNormals(carMesh(), [1]), 'assets', { model: 'TRAF' });
    expect(traffic.hasVoodooReflections).toBeFalse();
    const noTexture = new Nfs2CarMeshController(withGameNormals(carMesh(), [1]), 'assets', {
      model: 'CALA',
      voodooReflections: true,
    });
    expect(noTexture.voodooReflections).toBeFalse();
  });

  it("turns the exe's steer into the angle and back exactly", () => {
    for (let steer = -128; steer <= 127; steer++) {
      const controller = new Nfs2CarMeshController(new Group(), 'assets', { model: 'CALA' });
      controller.steeringAngle = -steer * NFS2_STEER_RADIANS_PER_UNIT;
      controller.update(NFS2_SIM_TICK_MS);
      expect((controller as any).state.steer).toBe(steer);
    }
    // the full factor's angle: 0x2a x steer, 0x10000 per turn
    expect(NFS2_STEER_RADIANS_PER_UNIT * 0x10000).toBeCloseTo(0x2a * 2 * Math.PI, 9);
  });

  it('draws the inputs as applyDrawState draws the same fields, a sim tick at a time', () => {
    // a deterministic sequence 0..1, the same for both cars' bounces
    let seed = 11;
    const next = () => {
      seed = (seed * 1103515245 + 12345) % 0x80000000;
      return seed / 0x80000000;
    };
    let shakes: number[] = [];
    let shake = 0;
    spyOn(Math, 'random').and.callFake(() => shakes[shake++ % shakes.length]);
    const byFields = carMesh();
    const byInputs = carMesh();
    const fields = new Nfs2CarMeshController(byFields, 'assets', { model: 'CALA' });
    const inputs = new Nfs2CarMeshController(byInputs, 'assets', { model: 'CALA' });
    const camera = new PerspectiveCamera();
    // forward speeds around the frames' thresholds (0x3333, 0x28000, 0x70000, 0x140000)
    const speeds = [0, 0x3000, 0x3400, 0x27000, 0x29000, 0x6f000, 0x71000, 0x13f000, 0x141000, 0x300000];
    for (let tick = 1; tick <= 1500; tick++) {
      const forwardSpeed = speeds[Math.floor(next() * speeds.length)] * (next() < 0.2 ? -1 : 1);
      const state: Nfs2CarDrawState = {
        steer: Math.floor(next() * 256) - 128,
        forwardSpeed,
        wheelspin: next() < 0.3 ? 1 : 0,
        frontWheelspin: next() < 0.3 ? 1 : 0,
        lockedWheels: next() < 0.4 ? Math.floor(next() * 4) : 0,
        raceState: 0,
        horizontalSpeed: Math.abs(forwardSpeed) + Math.floor(next() * 0x10000),
        brake: next() < 0.5 ? 0xff : 0,
        heightAboveGround: 0x1000,
        vibration: 0,
        vibrationSpeed: 0,
      };
      // the camera somewhere around the car: the steering's factor by the view
      const yaw = next() * 2 * Math.PI;
      camera.position.set(6 * Math.sin(yaw), 6 * Math.cos(yaw), 1.5);
      camera.updateMatrixWorld();
      shakes = Array.from({ length: 16 }, next);
      shake = 0;
      fields.applyDrawState(state, tick);
      render(byFields, camera, tick);
      shake = 0;
      inputs.speed = forwardSpeed / 0x10000;
      inputs.steeringAngle = -state.steer * NFS2_STEER_RADIANS_PER_UNIT;
      inputs.groundSpeed = state.horizontalSpeed / 0x10000;
      inputs.brakeLightsOn = state.brake !== 0;
      inputs.rearWheelspin = state.wheelspin !== 0;
      inputs.frontWheelspin = state.frontWheelspin !== 0;
      inputs.frontWheelsLocked = !!(state.lockedWheels & 1);
      inputs.rearWheelsLocked = !!(state.lockedWheels & 2);
      inputs.update(NFS2_SIM_TICK_MS);
      render(byInputs, camera, tick);
      expect(drawn(byInputs)).withContext(`tick ${tick}`).toEqual(drawn(byFields));
      // a drawn frame without a sim tick: the frame counter and the bounce stay
      if (next() < 0.3) {
        fields.applyDrawState(state, tick);
        inputs.update(0);
        expect(drawn(byInputs)).withContext(`tick ${tick} again`).toEqual(drawn(byFields));
      }
    }
    fields.dispose();
    inputs.dispose();
  });

  it('lifts each wheel, the bounce on top, and has the tyres at their centres', () => {
    spyOn(Math, 'random').and.returnValue(0.75);
    const car = carMesh();
    const controller = new Nfs2CarMeshController(car, 'assets', { model: 'CALA' });
    expect(controller.hasWheelSlip).toBeTrue();
    // front left, front right, rear left, rear right: the boxes of the tyre quad and inner part, the race car's rear
    // tyre quads 5/256 m outward (Fixing Wheels)
    const rearX = 0.85 + 5 / 512;
    const expected = [
      [-0.85, 1.2, 0.3],
      [0.85, 1.2, 0.3],
      [-rearX, -1.4, 0.32],
      [rearX, -1.4, 0.32],
    ];
    controller.wheelPositions.forEach((p, i) => p.forEach((c, j) => expect(c).toBeCloseTo(expected[i][j], 6)));
    const z = (part: number) => car.getObjectByName(`part_hp_${part}__${part % 2 ? 'b000' : 'm000'}`)!.position.z;
    const rest = [12, 13, 14, 15, 16, 17, 18, 19].map(z);
    // front left: parts 14 and 15
    controller.setWheelLift(0, 0.05);
    expect(z(14) - rest[2]).toBeCloseTo(0.05, 9);
    expect(z(15) - rest[3]).toBeCloseTo(0.05, 9);
    expect(z(12)).toBe(rest[0]);
    // rear right: parts 16, 17
    controller.setWheelLift(3, -0.03);
    expect(z(16) - rest[4]).toBeCloseTo(-0.03, 9);
    // front wheelspin shakes the front wheels by the bounce (R3DCar_WheelBounce), over the lift
    controller.frontWheelspin = true;
    controller.update(NFS2_SIM_TICK_MS);
    const shake = Math.trunc(Math.floor((Math.floor(0.75 * 0x1000000) * 0xb333 + 0x8000) / 0x10000) / 0x1000);
    expect(shake).toBe(2150);
    expect(z(14) - rest[2]).toBeCloseTo(0.05 - shake / 0x10000, 9);
    expect(z(12) - rest[0]).toBeCloseTo(-shake / 0x10000, 9);
    // the rear wheels don't spin: no shake, the lift stays
    expect(z(16) - rest[4]).toBeCloseTo(-0.03, 9);
    controller.setWheelLift(0, 0);
    expect(z(14) - rest[2]).toBeCloseTo(-shake / 0x10000, 9);
    controller.dispose();
  });

  it('draws the inputs only in update, with no timer of its own', () => {
    const interval = spyOn(window, 'setInterval').and.callThrough();
    const car = carMesh();
    const controller = new Nfs2CarMeshController(car, 'assets', { model: 'CALA' });
    const tyreMap = () => ((car.getObjectByName('part_hp_12__m000') as Mesh).material as MeshBasicMaterial).map!;
    const lightMap = () => ((car.getObjectByName('part_hp_11__l000') as Mesh).material as MeshBasicMaterial).map!;
    const standing = tyreMap();
    const lightsOff = lightMap();
    controller.speed = 25;
    controller.groundSpeed = 25;
    controller.brakeLightsOn = true;
    controller.steeringAngle = 0.3;
    expect(interval).not.toHaveBeenCalled();
    expect(tyreMap()).toBe(standing);
    expect(lightMap()).toBe(lightsOff);
    // less than a sim tick: drawn, the frame counter unchanged
    controller.update(NFS2_SIM_TICK_MS / 2);
    expect(tyreMap().name).toBe('m300');
    expect(lightMap().name).toBe('l100');
    controller.dispose();
  });
});
