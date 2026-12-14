import {
  BoxGeometry,
  BufferAttribute,
  BufferGeometry,
  Color,
  Mesh,
  MeshBasicMaterial,
  Object3D,
  PerspectiveCamera,
  Scene,
  Sprite,
  SRGBColorSpace,
  Texture,
  Vector3,
  WebGLRenderer,
} from 'three';
import {
  FCE3_SIREN_COLORS,
  FceLightsState,
  FCE4_LIGHT_COLORS,
  fceBeamAlpha,
  fceBeamScrollStep,
  fceBeamSegments,
  fceGlowRotation,
  fce3HeadlightLit,
  fceLightDim,
  fce3LightGlow,
  fce3SirenPhase,
  fce4BlinkPhase,
  fce4HeadlightLevel,
  fce4LightGlow,
} from '../../../../../nfs-three-lib/fce-car-lights';
import { FceCarMeshController } from '../../../../../nfs-three-lib/fce-car-mesh-controller';

const OFF: FceLightsState = { headlights: 0, braking: false, reversing: false, siren: false };

// the Diablo's light dummies (export axes: x right, y forward, z up)
const DUMMIES: { name: string; position: [number, number, number] }[] = [
  { name: 'HFLO', position: [-0.57, 2.12, 0.04] },
  { name: 'HFRE', position: [0.57, 2.12, 0.04] },
  { name: 'TRLN', position: [-0.67, -2.2, 0.27] },
  { name: 'TRRN', position: [0.67, -2.2, 0.27] },
  { name: 'SMLN', position: [-0.3, 0, 0.7] },
  { name: 'SMRN', position: [0.3, 0, 0.7] },
];

/** A car of FCE3 meshes of one material: bodies of the four levels of detail, a wheel, the pop-up headlights (part 12) */
function car(): { car: Object3D; meshes: { [name: string]: Mesh }; shared: MeshBasicMaterial } {
  const root = new Object3D();
  const meshes: { [name: string]: Mesh } = {};
  const shared = new MeshBasicMaterial({ map: new Texture() });
  for (const name of [
    'hp_0_high_body__car00',
    'hp_0_high_body__car00_matte',
    'hp_1_left_front_wheel__car00_matte',
    'mp_5_medium_body__car00',
    'lp_10_small_body__car00',
    'tp_11_tiny_body__car00_matte',
    'hp_12_high_headlights__car00',
    'hp_12_high_headlights__car00_matte',
  ]) {
    // the body from -2.3 to 2.3 m along y
    meshes[name] = new Mesh(new BoxGeometry(2, 4.6, 1.2), shared);
    meshes[name].name = name;
    root.add(meshes[name]);
  }
  return { car: root, meshes, shared };
}

/** Calls the lights' updates before a draw (the meshes' onBeforeRender), as a renderer drawing frame `frame` would */
function draw(root: Object3D, camera: PerspectiveCamera, frame: number) {
  root.updateMatrixWorld(true);
  camera.updateMatrixWorld();
  const renderer = { info: { render: { frame } } } as WebGLRenderer;
  root.traverse(o => {
    if (o.parent?.name === 'fce_lights') {
      o.onBeforeRender(renderer, new Scene(), camera, (o as Mesh).geometry, (o as Mesh).material as any, null as any);
    }
  });
}

describe('FceCarLights', () => {
  it('dims the lights by the ambient colour as nfs3.exe, 0.7..1', () => {
    expect(fceLightDim(0x7f7f7f)).toBeCloseTo(1 - (0.3 * 381) / 765, 6);
    expect(fceLightDim(0)).toBe(1);
    expect(fceLightDim(0xffffff)).toBeCloseTo(0.7, 6);
  });

  it('draws the tail lights with the headlights or the brakes, brighter braking, by the facing', () => {
    expect(fce3LightGlow('TRLN', -1, OFF, 0, 1)).toBeNull();
    expect(fce3LightGlow('TRLN', -1, { ...OFF, headlights: 1 }, 0, 1)).toEqual({
      color: 0xff0000,
      alpha: 128,
      size: 0.8,
    });
    expect(fce3LightGlow('TRLN', -1, { ...OFF, braking: true }, 0, 0.8)).toEqual({
      color: 0xff0000,
      alpha: Math.round(198 * 0.8),
      size: 0.8 * 0.8,
    });
    // facing 0.1: alpha 4 x 0.1, size at least 0.25 x 0.8
    const side = fce3LightGlow('TRLN', -0.1, { ...OFF, braking: true }, 0, 1)!;
    expect(side.alpha).toBe(Math.round(198 * 0.4));
    expect(side.size).toBeCloseTo(0.2, 6);
    // turned away from the camera
    expect(fce3LightGlow('TRLN', 0.5, { ...OFF, braking: true }, 0, 1)).toBeNull();
  });

  it('draws the headlights by the facing, 1.5 x larger with the high beams', () => {
    expect(fce3LightGlow('HFLO', 1, OFF, 0, 1)).toBeNull();
    expect(fce3LightGlow('HFLO', 1, { ...OFF, headlights: 1 }, 0, 1)).toEqual({
      color: 0xffffff,
      alpha: 255,
      size: 0.8,
    });
    expect(fce3LightGlow('HFLO', 0.5, { ...OFF, headlights: 2 }, 0, 1)!.size).toBeCloseTo(0.5 * 0.8 * 1.5, 6);
    expect(fce3LightGlow('HFLO', 0.2, { ...OFF, headlights: 1 }, 0, 1)!.alpha).toBe(Math.round(0.8 * 255));
    expect(fce3LightGlow('HFLO', -0.5, { ...OFF, headlights: 1 }, 0, 1)).toBeNull();
    // braking lights no headlight
    expect(fce3LightGlow('HFLO', 1, { ...OFF, braking: true }, 0, 1)).toBeNull();
  });

  it('flashes the sirens by the phase of 32 ticks, the headlights of the phase letter', () => {
    const siren = { ...OFF, siren: true };
    expect(fce3SirenPhase(40)).toBe(8 / 32);
    // tick 8: phase 0.25, wave 0.5
    expect(fce3LightGlow('SMLN', 0, siren, 8, 1)).toEqual({ color: FCE3_SIREN_COLORS.left, alpha: 128, size: 0.75 });
    expect(fce3LightGlow('SMRN', 0, siren, 8, 1)).toEqual({ color: FCE3_SIREN_COLORS.right, alpha: 128, size: 0.75 });
    // tick 16: wave 1, the right siren off (size at least 0.25 x 1.5)
    expect(fce3LightGlow('SMLN', 0, siren, 16, 1)!.alpha).toBe(255);
    expect(fce3LightGlow('SMRN', 0, siren, 16, 1)).toEqual({ color: FCE3_SIREN_COLORS.right, alpha: 0, size: 0.375 });
    expect(fce3LightGlow('SMLN', 0, OFF, 16, 1)).toBeNull();
    // the headlights take turns: 'O' in the first half, 'E' in the second, beams too
    expect(fce3HeadlightLit('HFLO', siren, 16)).toBeTrue();
    expect(fce3HeadlightLit('HFRE', siren, 16)).toBeFalse();
    expect(fce3HeadlightLit('HFRE', siren, 17)).toBeTrue();
    expect(fce3HeadlightLit('HFLO', OFF, 16)).toBeFalse();
    expect(fce3LightGlow('HFRE', 1, siren, 20, 1)).not.toBeNull();
  });

  it('draws the beams in fog above 30, half as bright with the low beams', () => {
    expect(fceBeamAlpha(30, 2)).toBe(0);
    expect(fceBeamAlpha(45, 2)).toBe(114);
    expect(fceBeamAlpha(80, 2)).toBe(228);
    expect(fceBeamAlpha(80, 1)).toBe(114);
    expect(fceBeamSegments(0)).toBe(12);
    expect(fceBeamSegments(50)).toBe(6);
    expect(fceBeamSegments(90)).toBe(3);
    // every tick adds the speed + 1, truncated (nfs3) or rounded (nfs4), wrapped at 2048
    expect(fceBeamScrollStep(3, 0, 3, 0)).toBe(3);
    expect(fceBeamScrollStep(3, 2040, 2, 9.5)).toBe((2040 + 20) & 0x7ff);
    expect(fceBeamScrollStep(4, 2040, 2, 9.5)).toBe((2040 + 22) & 0x7ff);
    expect(fceBeamScrollStep(3, 5, -4, 10)).toBe(5);
  });

  it('puts the lights on every body, hides the pop-up headlights with the headlights off', () => {
    const { car: root, meshes, shared } = car();
    const controller = new FceCarMeshController(root, 3, DUMMIES, [], () => null);
    const lights = controller.lights!;
    expect(lights.hasLights).toBeTrue();
    expect(lights.hasSiren).toBeTrue();
    expect(lights.hasReverse).toBeFalse();
    for (const name of [
      'hp_0_high_body__car00',
      'mp_5_medium_body__car00',
      'lp_10_small_body__car00',
      'tp_11_tiny_body__car00_matte',
    ]) {
      const group = meshes[name].children.find(c => c.name === 'fce_lights')!;
      expect(group.children.filter(c => c instanceof Sprite).map(c => c.name)).toEqual(DUMMIES.map(d => d.name));
      expect(group.children.filter(c => c instanceof Mesh).map(c => c.name)).toEqual([
        'fce_lights_shown',
        'HFLO_beam',
        'HFRE_beam',
      ]);
    }
    // part 12 has materials of its own (the chrome copies too) and is drawn with the headlights on
    const popUpMaterials = () =>
      ['hp_12_high_headlights__car00', 'hp_12_high_headlights__car00_matte'].map(
        name => meshes[name].material as MeshBasicMaterial,
      );
    expect(popUpMaterials()[1]).not.toBe(shared);
    expect(popUpMaterials()[0].customProgramCacheKey()).toContain('fce-chrome-normal');
    expect(popUpMaterials().map(m => m.visible)).toEqual([false, false]);
    lights.headlights = 1;
    expect(popUpMaterials().map(m => m.visible)).toEqual([true, true]);
    expect(meshes['hp_0_high_body__car00_matte'].material).toBe(shared);
    controller.dispose();
    expect(meshes['hp_0_high_body__car00'].children.length).toBe(0);
  });

  it('draws the NFS4 lights by kind: colour letter, size digit, parking, reverse, brake lights', () => {
    const lit = { ...OFF, headlights: 1 as const };
    // tail: red by its letter, the size digit 5 (as without one)
    expect(fce4LightGlow('TRYN5', -1, OFF, 0, 1, true)).toBeNull();
    expect(fce4LightGlow('TRYN5', -1, lit, 0, 1, true)).toEqual({ color: 0xff0000, alpha: 128, size: 0.8 });
    expect(fce4LightGlow('TRYN5', -1, { ...OFF, braking: true }, 0, 1, true)!.alpha).toBe(198);
    expect(fce4LightGlow('TRYN5', 1, lit, 0, 1, true)).toBeNull();
    // brake, reverse (white, x 0.3, digit 3: x 3 / 5)
    expect(fce4LightGlow('BRYN', -1, lit, 0, 1, true)).toBeNull();
    expect(fce4LightGlow('BRYN', -1, { ...OFF, braking: true }, 0, 0.8, true)).toEqual({
      color: 0xff0000,
      alpha: Math.round(198 * 0.8),
      size: 0.8 * 0.8,
    });
    const reverse = fce4LightGlow('RWYN3', -1, { ...OFF, reversing: true }, 0, 1, true)!;
    expect([reverse.color, reverse.alpha]).toEqual([0xffffff, 255]);
    expect(reverse.size).toBeCloseTo(0.3 * 0.6, 6);
    // parking: orange, facing forward at the front, backward at the rear
    const parking = fce4LightGlow('POYN3', 1, lit, 0, 1, false)!;
    expect([parking.color, parking.alpha]).toEqual([FCE4_LIGHT_COLORS['O'], 128]);
    expect(parking.size).toBeCloseTo(0.8 * 0.6, 6);
    expect(fce4LightGlow('POYN3', 1, lit, 0, 1, true)).toBeNull();
    expect(fce4LightGlow('POYN3', -1, lit, 0, 1, true)).not.toBeNull();
    // head: alpha 198, 1.5 x larger with the high beams; another colour letter is white
    expect(fce4LightGlow('HWYN350', 1, { ...OFF, headlights: 2 }, 0, 1, false)!.size).toBeCloseTo(0.8 * 1.5 * 0.6, 6);
    expect(fce4LightGlow('HXYN', 1, lit, 0, 1, false)).toEqual({ color: 0xffffff, alpha: 198, size: 0.8 });
    // ":LICENSE" is no light
    expect(fce4LightGlow(':LICENSE', 1, lit, 0, 1, false)).toBeNull();
    // the turn of the (round) glow
    expect(fceGlowRotation(4, 1, 2, 10)).toBeCloseTo(45 + 45 * 0.3, 6);
  });

  it('blinks the NFS4 police lights by their own period and phase', () => {
    const siren = { ...OFF, siren: true };
    // period 2^5 ticks, phase 3 x 0: tick 8 in the first half
    expect(fce4BlinkPhase('HWYO450', 8)).toBe(0.25);
    expect(fce4BlinkPhase('HWYO431', 0)).toBe(3 / 8);
    expect([fce4HeadlightLevel('HWYO450', siren, 8), fce4HeadlightLevel('HWYE450', siren, 8)]).toEqual([2, 0]);
    expect([fce4HeadlightLevel('HWYO450', siren, 20), fce4HeadlightLevel('HWYE450', siren, 20)]).toEqual([0, 2]);
    // without a blink letter, or without the siren: the headlights
    expect(fce4HeadlightLevel('HWYN350', { ...siren, headlights: 1 }, 8)).toBe(1);
    expect(fce4HeadlightLevel('HWYO450', { ...OFF, headlights: 1 }, 8)).toBe(1);
    // sirens: the triangle wave, 1 - it for 'E'; their colour letters
    expect(fce4LightGlow('SBYO', 0, siren, 8, 1, false)).toEqual({ color: 0x0000ff, alpha: 128, size: 0.75 });
    expect(fce4LightGlow('SRYE', 0, siren, 16, 1, false)).toEqual({ color: 0xff0000, alpha: 0, size: 0.375 });
    expect(fce4LightGlow('SBYO', 0, OFF, 8, 1, false)).toBeNull();
  });

  it('puts the NFS4 lights on the bodies, the headlights showing the pop-ups, broken lights not drawn', () => {
    const root = new Object3D();
    const meshes: { [name: string]: Mesh } = {};
    for (const name of ['hp_0_HB__car00', 'mp_1_MB__car00', 'hp_2_OL__car00']) {
      meshes[name] = new Mesh(new BoxGeometry(2, 4.6, 1.2), new MeshBasicMaterial({ map: new Texture() }));
      meshes[name].name = name;
      root.add(meshes[name]);
    }
    const dummies: { name: string; position: [number, number, number] }[] = [
      { name: 'HWYN', position: [-0.6, 2.2, 0] },
      { name: 'TRYN5', position: [-0.6, -2.2, 0.2] },
      { name: 'RWYN3', position: [0.6, -2.2, 0.2] },
      { name: ':LICENSE', position: [0, -2.3, 0] },
    ];
    const controller = new FceCarMeshController(root, 4, dummies, [], () => null);
    const lights = controller.lights!;
    const parts = controller.parts!;
    expect(lights.hasReverse).toBeTrue();
    expect(lights.hasSiren).toBeFalse();
    for (const name of ['hp_0_HB__car00', 'mp_1_MB__car00']) {
      const group = meshes[name].children.find(c => c.name === 'fce_lights')!;
      expect(group.children.filter(c => c instanceof Sprite).map(c => c.name)).toEqual(['HWYN', 'TRYN5', 'RWYN3']);
    }
    expect(parts.headlights).toBeFalse();
    lights.headlights = 1;
    expect(parts.headlights).toBeTrue();
    lights.headlights = 0;
    lights.siren = true;
    expect([parts.headlights, parts.siren]).toEqual([false, true]);
    // behind the car: the reverse light, then broken off
    lights.reversing = true;
    const camera = new PerspectiveCamera(60, 1, 0.1, 1000);
    camera.up.set(0, 0, 1);
    camera.position.set(0, -10, 0.2);
    camera.lookAt(0, 0, 0.2);
    const group = meshes['hp_0_HB__car00'].children.find(c => c.name === 'fce_lights')!;
    const reverse = group.children.find(c => c.name === 'RWYN3') as Sprite;
    draw(root, camera, 1);
    expect(reverse.material.opacity).toBeGreaterThan(0);
    lights.setBroken(2, true);
    draw(root, camera, 2);
    expect(reverse.material.opacity).toBe(0);
    controller.dispose();
  });

  it('shows only the glows of lit lights: an unlit glow is no draw', () => {
    const { car: root, meshes } = car();
    const controller = new FceCarMeshController(root, 3, DUMMIES, [], () => null);
    const lights = controller.lights!;
    const camera = new PerspectiveCamera(60, 1, 0.1, 1000);
    camera.up.set(0, 0, 1);
    camera.position.set(0, -10, 0.27);
    camera.lookAt(0, 0, 0.27);
    const group = meshes['hp_0_high_body__car00'].children.find(c => c.name === 'fce_lights')!;
    const shown = () =>
      group.children
        .filter(c => c instanceof Sprite && c.visible)
        .map(c => c.name)
        .sort();
    draw(root, camera, 1);
    expect(shown()).toEqual([]);
    // the headlights on: head and tail lights shown whichever way they face, the sirens off
    lights.headlights = 1;
    draw(root, camera, 2);
    expect(shown()).toEqual(['HFLO', 'HFRE', 'TRLN', 'TRRN']);
    lights.headlights = 0;
    lights.braking = true;
    draw(root, camera, 3);
    expect(shown()).toEqual(['TRLN', 'TRRN']);
    controller.dispose();
  });

  it("updates the beams of two cars of one scene by the scene's hook, the scene's own kept whatever goes first", () => {
    const scene = new Scene();
    const own = jasmine.createSpy('own hook');
    scene.onBeforeRender = own;
    // beside the cars: their beams unfaded
    const camera = new PerspectiveCamera(60, 1, 0.1, 1000);
    camera.up.set(0, 0, 1);
    camera.position.set(8, 3, 0.5);
    camera.lookAt(0, 3, 0);
    const renderer = { info: { render: { frame: 1 } } } as WebGLRenderer;
    const cars = [0, 1].map(() => {
      const root = new Object3D();
      const body = new Mesh(new BoxGeometry(2, 4.6, 1.2), new MeshBasicMaterial({ map: new Texture() }));
      body.name = 'hp_0_HB__car00';
      root.add(body);
      const controller = new FceCarMeshController(
        root,
        4,
        [{ name: 'HOYN', position: [-0.6, 2.2, 0] }],
        [],
        () => null,
      );
      controller.lights!.headlights = 2;
      // beams are drawn in fog
      controller.lights!.fogDensity = 60;
      draw(root, camera, 1);
      const beam = body.children.find(c => c.name === 'fce_lights')!.children.find(c => c.name === 'HOYN_beam')!;
      // drawn once: the scene hooked
      beam.onBeforeRender(renderer, scene, camera, (beam as Mesh).geometry, null as any, null as any);
      return { controller, beam: beam as Mesh<BufferGeometry> };
    });
    const render = () => scene.onBeforeRender(renderer, scene, camera, null as any, null as any, null as any);
    cars[0].controller.dispose();
    cars[1].beam.geometry.setDrawRange(0, 0);
    render();
    expect(own).toHaveBeenCalledTimes(1);
    expect(cars[1].beam.geometry.drawRange.count).toBeGreaterThan(0);
    cars[1].controller.dispose();
    expect(scene.onBeforeRender).toBe(own);
  });

  it('draws the NFS4 beams in the light colour as the screen shows it', () => {
    const root = new Object3D();
    const body = new Mesh(new BoxGeometry(2, 4.6, 1.2), new MeshBasicMaterial({ map: new Texture() }));
    body.name = 'hp_0_HB__car00';
    root.add(body);
    const controller = new FceCarMeshController(root, 4, [{ name: 'HOYN', position: [-0.6, 2.2, 0] }], [], () => null);
    const lights = controller.lights!;
    lights.headlights = 2;
    lights.fogDensity = 60;
    // beside the car: the beam unfaded
    const camera = new PerspectiveCamera(60, 1, 0.1, 1000);
    camera.up.set(0, 0, 1);
    camera.position.set(8, 3, 0.5);
    camera.lookAt(0, 3, 0);
    draw(root, camera, 1);
    const group = body.children.find(c => c.name === 'fce_lights')!;
    const beam = group.children.find(c => c.name === 'HOYN_beam') as Mesh<BufferGeometry>;
    const colors = beam.geometry.getAttribute('color') as BufferAttribute;
    // the orange 0xe4a400 in the linear working space: drawn as the game's value
    const orange = new Color().setRGB(0xe4 / 255, 0xa4 / 255, 0, SRGBColorSpace);
    expect(colors.getX(0)).toBeCloseTo(orange.r, 5);
    expect(colors.getY(0)).toBeCloseTo(orange.g, 5);
    expect(colors.getZ(0)).toBe(0);
    controller.dispose();
  });

  it('draws the light of a moved dummy at its new place', () => {
    const { car: root, meshes } = car();
    const controller = new FceCarMeshController(root, 3, DUMMIES, [], () => null);
    const lights = controller.lights!;
    lights.headlights = 2;
    lights.fogDensity = 60;
    // in front of the car, looking back along -y
    const camera = new PerspectiveCamera(60, 1, 0.1, 1000);
    camera.up.set(0, 0, 1);
    camera.position.set(0, 12, 0.5);
    camera.lookAt(0, 0, 0.5);
    // dummy 1: HFRE, its beam starts 0.1 m about the lamp
    controller.moveDummy('1', [0.9, 2.3, 0.4]);
    draw(root, camera, 1);
    const group = meshes['mp_5_medium_body__car00'].children.find(c => c.name === 'fce_lights')!;
    const beam = group.children.find(c => c.name === 'HFRE_beam') as Mesh<BufferGeometry>;
    const lamp = new Vector3().fromBufferAttribute(beam.geometry.getAttribute('position') as BufferAttribute, 0);
    expect(lamp.y).toBeCloseTo(2.3, 6);
    expect(Math.hypot(lamp.x - 0.9, lamp.z - 0.4)).toBeCloseTo(0.1, 6);
    controller.dispose();
  });

  it('draws the glow at the depth of the nearest body vertex, turned by the place on screen', () => {
    const { car: root, meshes } = car();
    const controller = new FceCarMeshController(root, 3, DUMMIES, [], () => null);
    const lights = controller.lights!;
    lights.braking = true;
    // behind the car, looking forward along +y: the tail lights face it
    const camera = new PerspectiveCamera(60, 1, 0.1, 1000);
    camera.up.set(0, 0, 1);
    camera.position.set(0, -10, 0.27);
    camera.lookAt(0, 0, 0.27);
    draw(root, camera, 1);
    const group = meshes['hp_0_high_body__car00'].children.find(c => c.name === 'fce_lights')!;
    const sprite = (name: string) => group.children.find(c => c instanceof Sprite && c.name === name) as Sprite;
    const tail = sprite('TRLN');
    expect(tail.material.opacity).toBeCloseTo(Math.round(198 * fceLightDim(0x7f7f7f)) / 255, 6);
    expect(tail.material.color.getHex()).toBe(0xff0000);
    // the box's nearest vertices are 10 - 2.3 m away, the light 10 - 2.2 m: on its view ray, scaled by as much
    const view = tail.getWorldPosition(new Vector3()).applyMatrix4(camera.matrixWorldInverse);
    expect(-view.z).toBeCloseTo(7.7, 4);
    const share = 7.7 / 7.8;
    // size: its facing x 0.8 x dim, the facing the forward direction . the direction to the camera
    const facing = 7.8 / Math.hypot(0.67, 7.8);
    expect(tail.scale.x).toBeCloseTo(Math.SQRT2 * facing * 0.8 * fceLightDim(0x7f7f7f) * share, 5);
    // left of the screen's centre: x / z = -0.67 / 7.8
    expect(tail.material.rotation).toBeCloseTo(((135 + (90 * -0.67) / 7.8) * Math.PI) / 180, 5);
    // the headlights face away
    expect(sprite('HFLO').material.opacity).toBe(0);
    // no fog: no beams
    const beam = group.children.find(c => c.name === 'HFLO_beam') as Mesh<BufferGeometry>;
    lights.headlights = 2;
    draw(root, camera, 2);
    expect(beam.geometry.drawRange.count).toBe(0);
    lights.fogDensity = 60;
    draw(root, camera, 3);
    // 12 x (1 - 12.3 / 100) segments of two triangles, white and the beam alpha at the lamp, nothing at the far end
    expect(beam.geometry.drawRange.count).toBe(10 * 6);
    const colors = beam.geometry.getAttribute('color') as BufferAttribute;
    expect(colors.getW(0)).toBeCloseTo(228 / 255, 6);
    expect([colors.getX(1), colors.getW(1)]).toEqual([0, 0]);
    controller.dispose();
  });
});
