import {
  BoxGeometry,
  BufferAttribute,
  BufferGeometry,
  Mesh,
  MeshBasicMaterial,
  Object3D,
  PerspectiveCamera,
  Scene,
  Sprite,
  Texture,
  Vector3,
  WebGLRenderer,
} from 'three';
import {
  FCE3_SIREN_COLORS,
  Fce3LightsState,
  fce3BeamAlpha,
  fce3BeamScrollStep,
  fce3BeamSegments,
  fce3HeadlightLit,
  fce3LightDim,
  fce3LightGlow,
  fce3SirenPhase,
} from '../../../../../nfs-three-lib/fce3-car-lights';
import { FceCarMeshController } from '../../../../../nfs-three-lib/fce-car-mesh-controller';

const OFF: Fce3LightsState = { headlights: 0, braking: false, siren: false };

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
    if (o.parent?.name === 'fce3_lights') {
      o.onBeforeRender(renderer, new Scene(), camera, (o as Mesh).geometry, (o as Mesh).material as any, null as any);
    }
  });
}

describe('Fce3CarLights', () => {
  it('dims the lights by the ambient colour as nfs3.exe, 0.7..1', () => {
    expect(fce3LightDim(0x7f7f7f)).toBeCloseTo(1 - (0.3 * 381) / 765, 6);
    expect(fce3LightDim(0)).toBe(1);
    expect(fce3LightDim(0xffffff)).toBeCloseTo(0.7, 6);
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
    expect(fce3BeamAlpha(30, 2)).toBe(0);
    expect(fce3BeamAlpha(45, 2)).toBe(114);
    expect(fce3BeamAlpha(80, 2)).toBe(228);
    expect(fce3BeamAlpha(80, 1)).toBe(114);
    expect(fce3BeamSegments(0)).toBe(12);
    expect(fce3BeamSegments(50)).toBe(6);
    expect(fce3BeamSegments(90)).toBe(3);
    // every tick adds trunc(speed + 1), wrapped at 2048
    expect(fce3BeamScrollStep(0, 3, 0)).toBe(3);
    expect(fce3BeamScrollStep(2040, 2, 9.5)).toBe((2040 + 20) & 0x7ff);
    expect(fce3BeamScrollStep(5, -4, 10)).toBe(5);
  });

  it('puts the lights on every body, hides the pop-up headlights with the headlights off', () => {
    const { car: root, meshes, shared } = car();
    const controller = new FceCarMeshController(root, 3, DUMMIES, [], () => null);
    const lights = controller.fce3Lights!;
    expect(lights.hasLights).toBeTrue();
    expect(lights.hasSiren).toBeTrue();
    expect(controller.hasLights).toBeFalse();
    for (const name of [
      'hp_0_high_body__car00',
      'mp_5_medium_body__car00',
      'lp_10_small_body__car00',
      'tp_11_tiny_body__car00_matte',
    ]) {
      const group = meshes[name].children.find(c => c.name === 'fce3_lights')!;
      expect(group.children.filter(c => c instanceof Sprite).map(c => c.name)).toEqual(DUMMIES.map(d => d.name));
      expect(group.children.filter(c => c instanceof Mesh).map(c => c.name)).toEqual(['HFLO_beam', 'HFRE_beam']);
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

  it('draws the light of a moved dummy at its new place', () => {
    const { car: root, meshes } = car();
    const controller = new FceCarMeshController(root, 3, DUMMIES, [], () => null);
    const lights = controller.fce3Lights!;
    lights.headlights = 2;
    lights.fogDensity = 60;
    // in front of the car, looking back along -y
    const camera = new PerspectiveCamera(60, 1, 0.1, 1000);
    camera.up.set(0, 0, 1);
    camera.position.set(0, 12, 0.5);
    camera.lookAt(0, 0, 0.5);
    // dummy 1: HFRE, its beam starts 0.1 m about the lamp
    controller.moveDummy(1, [0.9, 2.3, 0.4]);
    draw(root, camera, 1);
    const group = meshes['mp_5_medium_body__car00'].children.find(c => c.name === 'fce3_lights')!;
    const beam = group.children.find(c => c.name === 'HFRE_beam') as Mesh<BufferGeometry>;
    const lamp = new Vector3().fromBufferAttribute(beam.geometry.getAttribute('position') as BufferAttribute, 0);
    expect(lamp.y).toBeCloseTo(2.3, 6);
    expect(Math.hypot(lamp.x - 0.9, lamp.z - 0.4)).toBeCloseTo(0.1, 6);
    controller.dispose();
  });

  it('draws the glow at the depth of the nearest body vertex, turned by the place on screen', () => {
    const { car: root, meshes } = car();
    const controller = new FceCarMeshController(root, 3, DUMMIES, [], () => null);
    const lights = controller.fce3Lights!;
    lights.braking = true;
    // behind the car, looking forward along +y: the tail lights face it
    const camera = new PerspectiveCamera(60, 1, 0.1, 1000);
    camera.up.set(0, 0, 1);
    camera.position.set(0, -10, 0.27);
    camera.lookAt(0, 0, 0.27);
    draw(root, camera, 1);
    const group = meshes['hp_0_high_body__car00'].children.find(c => c.name === 'fce3_lights')!;
    const sprite = (name: string) => group.children.find(c => c instanceof Sprite && c.name === name) as Sprite;
    const tail = sprite('TRLN');
    expect(tail.material.opacity).toBeCloseTo(Math.round(198 * fce3LightDim(0x7f7f7f)) / 255, 6);
    expect(tail.material.color.getHex()).toBe(0xff0000);
    // the box's nearest vertices are 10 - 2.3 m away, the light 10 - 2.2 m: on its view ray, scaled by as much
    const view = tail.getWorldPosition(new Vector3()).applyMatrix4(camera.matrixWorldInverse);
    expect(-view.z).toBeCloseTo(7.7, 4);
    const share = 7.7 / 7.8;
    // size: its facing x 0.8 x dim, the facing the forward direction . the direction to the camera
    const facing = 7.8 / Math.hypot(0.67, 7.8);
    expect(tail.scale.x).toBeCloseTo(Math.SQRT2 * facing * 0.8 * fce3LightDim(0x7f7f7f) * share, 5);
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
