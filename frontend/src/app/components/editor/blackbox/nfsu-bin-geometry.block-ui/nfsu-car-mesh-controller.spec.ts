import {
  BoxGeometry,
  Group,
  Matrix4,
  Mesh,
  MeshBasicMaterial,
  PerspectiveCamera,
  ShaderLib,
  SRGBColorSpace,
  Texture,
  Vector3,
} from 'three';
import {
  nfsu2BrakeMatrix,
  nfsu2WheelMatrix,
  NfsuCarInfo,
  NfsuCarMeshController,
  nfsuExhaustMatrix,
  nfsuFlareIntensity,
  nfsuFlareLayer,
  nfsmwSirenIntensities,
  nfsuWheelMatrix,
} from '../../../../../nfs-three-lib/nfsu-car-mesh-controller';

function mesh(name: string, material = new MeshBasicMaterial()): Mesh {
  const result = new Mesh(new BoxGeometry(0.2, 0.2, 0.2), material);
  result.name = name;
  return result;
}

const part = (name: string, level: number, mesh: string, hides: string[] = []) => ({
  name,
  part: name,
  level,
  index: 0,
  meshes: [mesh, null, null, null],
  hides,
});

const object = {
  effect: 'car',
  alpha_test: false,
  blend: 'none' as const,
  light_material: 'DEFAULT',
  envmap: 'both' as const,
};

const WHEEL = {
  position: [1.355, 0.755, 0.2] as [number, number, number],
  radius: 0.328,
  width: 0.225,
  index: 0,
  outer_edge: 0.9,
  wide_body_outer_edge: 0.95,
};

// the matrix of a marker at a place, its axes the identity's
const at = (x: number, y: number, z: number) => [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, y, z, 1];

function info(): NfsuCarInfo {
  const names = [
    'TEST_KIT00_FRONT_BUMPER_A',
    'TEST_KIT01_FRONT_BUMPER_A',
    'TEST_KIT00_BODY_A',
    'TEST_KITW01_BODY_A',
    'TEST_KIT00_HOOD_A',
    'TEST_STYLE01_HOOD_A',
    'TEST_KIT00_ENGINE_A',
    'TEST_KIT00_EXHAUST_A',
    'TEST_KIT00_REAR_BUMPER_A',
    'TEST_DECAL_HOOD_RECT_MEDIUM_A',
    'TEST_KIT00_BRAKELIGHT_A',
  ];
  return {
    format_version: 1,
    game: 'nfsu',
    car: 'TEST',
    composited_skin: true,
    objects: Object.fromEntries(
      names.map(name => [
        `${name}__${name.includes('BRAKELIGHT') ? 'TEST_KIT00_BRAKELIGHT_OFF' : 'TEST_SKIN1'}__DEFAULT`,
        // the brake light glass in the second set of buckets (apply_alpha_sorting)
        name.includes('BRAKELIGHT') ? { ...object, blend: 'alpha' as const, render_order: 13 } : object,
      ]),
    ),
    light_materials: {
      DEFAULT: {
        diffuse_min: [1, 1, 1, 1],
        diffuse_range: [0, 0, 0, 0],
        specular_min: [1, 1, 1],
        specular_range: [0, 0, 0],
        envmap_min: [0, 0, 0],
        envmap_range: [0, 0, 0],
        specular_power: 1,
        envmap_power: 1,
      },
    },
    slots: [
      {
        slot: 'FRONT_BUMPER',
        stock: 0,
        parts: [part('STOCK', 0, 'TEST_KIT00_FRONT_BUMPER_A'), part('SNYPER', 1, 'TEST_KIT01_FRONT_BUMPER_A')],
      },
      { slot: 'REAR_BUMPER', stock: 0, parts: [part('STOCK', 0, 'TEST_KIT00_REAR_BUMPER_A')] },
      { slot: 'BODY', stock: 0, parts: [part('STOCK BODY', 0, 'TEST_KIT00_BODY_A')] },
      { slot: 'WIDE_BODY', stock: null, parts: [part('VAPOR', 4, 'TEST_KITW01_BODY_A')] },
      {
        slot: 'HOOD',
        stock: 0,
        parts: [part('STOCK', 0, 'TEST_KIT00_HOOD_A'), part('SPEED', 1, 'TEST_STYLE01_HOOD_A', ['DECAL_HOOD'])],
      },
      { slot: 'ENGINE', stock: null, parts: [part('ENGINE STOCK', 0, 'TEST_KIT00_ENGINE_A')] },
      { slot: 'EXHAUST', stock: 0, parts: [part('STOCK', 0, 'TEST_KIT00_EXHAUST_A')] },
      { slot: 'BRAKELIGHT', stock: 0, parts: [part('STOCK', 0, 'TEST_KIT00_BRAKELIGHT_A')] },
      { slot: 'DECAL_HOOD', stock: null, parts: [part('HOOD RECT MEDIUM', 0, 'TEST_DECAL_HOOD_RECT_MEDIUM_A')] },
    ],
    paints: [],
    default_paint: null,
    vinyls: [],
    wheels: [],
    markers: [
      { name: 'LEFT_EXHAUST', mesh: 'TEST_KIT00_REAR_BUMPER_A', matrix: at(-2, 0.4, 0.1) },
      { name: 'RIGHT_EXHAUST', mesh: 'TEST_KIT00_REAR_BUMPER_A', matrix: at(-2, -0.4, 0.1) },
      { name: 'LEFT_BRAKELIGHT', mesh: 'TEST_KIT00_BRAKELIGHT_A', matrix: at(-1.9, 0.6, 0.6) },
    ],
    light_textures: [{ kind: 'brakelight', off: 'TEST_KIT00_BRAKELIGHT_OFF', on: 'TEST_KIT00_BRAKELIGHT_ON' }],
    flares: {},
  };
}

function car(extra: Partial<NfsuCarInfo> = {}): { controller: NfsuCarMeshController; meshes: Map<string, Mesh> } {
  const root = new Group();
  const meshes = new Map<string, Mesh>();
  const materials = new Map<string, MeshBasicMaterial>();
  for (const name of Object.keys(info().objects)) {
    const texture = name.split('__')[1];
    if (!materials.has(texture)) {
      const material = new MeshBasicMaterial({ map: new Texture() });
      material.name = texture;
      materials.set(texture, material);
    }
    const m = mesh(name, materials.get(texture));
    root.add(m);
    meshes.set(name.split('__')[0], m);
  }
  return { controller: new NfsuCarMeshController(root, { ...info(), ...extra }), meshes };
}

describe('NfsuCarMeshController', () => {
  it('draws one level of detail when asked, the wheels at most C (Speed1.exe 0x56dc30)', () => {
    const lods = ['A', 'B', 'C', 'D'];
    const body = { ...part('STOCK BODY', 0, ''), meshes: lods.map(l => `TEST_KIT00_BODY_${l}`) };
    const wheel = { ...part('STOCK', 0, ''), meshes: [...lods.slice(0, 3).map(l => `TEST_KIT00_WHEEL_${l}`), null] };
    const root = new Group();
    const meshes = new Map<string, Mesh>();
    const objects: NfsuCarInfo['objects'] = {};
    for (const name of [...body.meshes, ...wheel.meshes].filter((x): x is string => !!x)) {
      objects[`${name}__TEST_SKIN1__DEFAULT`] = object;
      const m = mesh(`${name}__TEST_SKIN1__DEFAULT`);
      root.add(m);
      meshes.set(name, m);
    }
    const controller = new NfsuCarMeshController(root, {
      ...info(),
      objects,
      slots: [
        { slot: 'BODY', stock: 0, parts: [body] },
        { slot: 'WHEEL', stock: 0, parts: [wheel] },
      ],
      markers: [],
    });
    const shown = () => [...meshes.keys()].filter(name => meshes.get(name)!.visible);
    expect(shown().length).toBe(7);
    controller.lod = 1;
    expect(shown()).toEqual(['TEST_KIT00_BODY_B', 'TEST_KIT00_WHEEL_B']);
    controller.lod = 3;
    expect(shown()).toEqual(['TEST_KIT00_BODY_D', 'TEST_KIT00_WHEEL_C']);
    controller.lod = 'all';
    expect(shown().length).toBe(7);
  });

  it("picks the game's level of detail by the car's size on the screen (Speed1.exe 0x545180, 0x6b5dec)", () => {
    const camera = new PerspectiveCamera(90, 4 / 3, 0.1, 1000);
    camera.updateMatrixWorld();
    // K = 240 pixels: 3 x 240 / (d - 3) reaches 120 to d = 9, 45 to 19, 20 to 39, 4 to 183
    const at = (d: number) => NfsuCarMeshController.gameLod(new Vector3(0, 0, -d), camera, 480);
    expect([at(8), at(15), at(30), at(100), at(200)]).toEqual([0, 1, 2, 3, -1]);
    expect(NfsuCarMeshController.gameLod(new Vector3(0, 0, 10), camera, 480)).toBe(-1);
  });

  it('mirrors the car about the ground in its road reflection (Speed1.exe 0x570db0, 0x56dc30)', () => {
    const { controller, meshes } = car({ wheels: [WHEEL] });
    const reflection = controller.createReflection();
    const body = meshes.get('TEST_KIT00_BODY_A')!;
    const copy = reflection.children.find(x => x.name === `${body.name}_reflection`) as Mesh;
    // the reflection draws level D only: no D mesh in this car
    expect(copy.visible).toBeFalse();
    controller.reflectionLod = 0;
    controller.setPart('FRONT_BUMPER', 0);
    expect(copy.visible).toBeTrue();
    const root = body.parent!;
    root.position.set(10, 20, 1);
    root.updateMatrixWorld(true);
    controller.reflectionGround = () => 0.5;
    const renderer = { info: { render: { frame: 1 } } } as never;
    copy.onBeforeRender(renderer, null as never, null as never, null as never, null as never, null as never);
    const e = copy.matrixWorld.elements;
    // the car's up axis negated, its height mirrored about the ground: 2 x 0.5 - 1
    expect([e[10], e[12], e[13], +e[14].toFixed(3)]).toEqual([-1, 10, 20, 0]);
  });

  it('shows the parts of the stock car, then the ones picked', () => {
    const { controller, meshes } = car();
    const shown = () => [...meshes.keys()].filter(name => meshes.get(name)!.visible);
    expect(shown()).toEqual([
      'TEST_KIT00_FRONT_BUMPER_A',
      'TEST_KIT00_BODY_A',
      'TEST_KIT00_HOOD_A',
      'TEST_KIT00_EXHAUST_A',
      'TEST_KIT00_REAR_BUMPER_A',
      'TEST_KIT00_BRAKELIGHT_A',
    ]);
    expect(controller.doorLine).toBe('');
    controller.setPart('FRONT_BUMPER', 1);
    expect(meshes.get('TEST_KIT01_FRONT_BUMPER_A')!.visible).toBeTrue();
    expect(meshes.get('TEST_KIT00_FRONT_BUMPER_A')!.visible).toBeFalse();
    expect(controller.doorLine).toBe('kit');
  });

  it('hides the parts a wide body kit and an engine replace (Speed1.exe 0x57ea80), never the decals', () => {
    const { controller, meshes } = car();
    controller.setPart('WIDE_BODY', 0);
    expect(meshes.get('TEST_KITW01_BODY_A')!.visible).toBeTrue();
    expect(meshes.get('TEST_KIT00_BODY_A')!.visible).toBeFalse();
    expect(meshes.get('TEST_KIT00_FRONT_BUMPER_A')!.visible).toBeFalse();
    expect(controller.doorLine).toBe('wide_body');
    controller.setPart('ENGINE', 0);
    expect(meshes.get('TEST_KIT00_ENGINE_A')!.visible).toBeTrue();
    expect(meshes.get('TEST_KIT00_HOOD_A')!.visible).toBeFalse();
    expect(meshes.get('TEST_DECAL_HOOD_RECT_MEDIUM_A')!.visible).toBeFalse();
    expect(controller.slots.map(x => x.slot)).not.toContain('DECAL_HOOD');
  });

  it('draws the exhaust at the exhaust markers of the meshes drawn, following a moved one', () => {
    const { controller, meshes } = car();
    const exhaust = meshes.get('TEST_KIT00_EXHAUST_A')!;
    const places = () =>
      [exhaust, ...exhaust.children]
        .filter(x => x.visible)
        .map(x =>
          new Vector3().setFromMatrixPosition(x === exhaust ? x.matrix : exhaust.matrix.clone().multiply(x.matrix)),
        )
        .map(v => v.toArray().map(c => +c.toFixed(3)));
    expect(places()).toEqual([
      [-2, 0.4, 0.1],
      [-2, -0.4, 0.1],
    ]);
    controller.moveDummy('1', [-2.1, -0.5, 0.2]);
    expect(places()).toEqual([
      [-2, 0.4, 0.1],
      [-2.1, -0.5, 0.2],
    ]);
  });

  it("draws the objects in the game's buckets", () => {
    const { meshes } = car();
    expect(meshes.get('TEST_KIT00_BRAKELIGHT_A')!.renderOrder).toBe(13);
    expect(meshes.get('TEST_KIT00_BODY_A')!.renderOrder).toBe(0);
  });

  it("swaps the brake lights' textures while braking", () => {
    const { controller, meshes } = car();
    const material = meshes.get('TEST_KIT00_BRAKELIGHT_A')!.material as MeshBasicMaterial;
    const off = material.map;
    controller.brakeLightsOn = true;
    expect(material.map).not.toBe(off);
    controller.brakeLightsOn = false;
    expect(material.map).toBe(off);
    controller.dispose();
  });

  it('places the wheels as the game: scaled across by width / 0.184, the left ones turned around', () => {
    // the outer side of the wheel mesh (y 0) of the front left wheel
    const outer = new Vector3(0, 0, 0).applyMatrix4(nfsuWheelMatrix(WHEEL, 0));
    expect(outer.toArray().map(x => +x.toFixed(4))).toEqual([1.355, 0.755 + 0.1125, 0.2]);
    const right = new Vector3(0, 0, 0).applyMatrix4(nfsuWheelMatrix({ ...WHEEL, position: [1.355, -0.755, 0.2] }, 1));
    expect(right.toArray().map(x => +x.toFixed(4))).toEqual([1.355, -0.755 - 0.1125, 0.2]);
  });

  it('rolls the wheels forward and turns the front ones by the steering', () => {
    // the top of the tyre (the mesh's middle across, its radius up) moves forward (+X) on either side
    const top = (index: number, spin: number) =>
      new Vector3(0, 0.092, 0.318).applyMatrix4(nfsuWheelMatrix(WHEEL, index, spin)).x - WHEEL.position[0];
    expect(top(0, 0.1)).toBeGreaterThan(0.03);
    expect(top(1, 0.1)).toBeGreaterThan(0.03);
    // steered to the left: the front of the tyre (+X of the wheel) towards +Y
    const front = new Vector3(0.318, 0.092, 0).applyMatrix4(nfsuWheelMatrix(WHEEL, 1, 0, 0.3));
    expect(front.y - WHEEL.position[1]).toBeCloseTo(0.318 * Math.sin(0.3), 6);
  });

  it('turns the exhaust mesh by 90 degrees about Y before the marker', () => {
    const tip = new Vector3(1, 0, 0).applyMatrix4(nfsuExhaustMatrix(at(-2, 0.4, 0.1)));
    expect(tip.toArray().map(x => +x.toFixed(4))).toEqual([-2, 0.4, -0.9]);
    expect(nfsuExhaustMatrix(at(0, 0, 0)).equals(new Matrix4().makeRotationY(Math.PI / 2))).toBeTrue();
  });

  it('draws the flares by the light (Speed1.exe 0x56d8d0, 0x5447c0)', () => {
    expect(nfsuFlareIntensity('LEFT_HEADLIGHT', false)).toBe(1);
    expect(nfsuFlareIntensity('CENTRE_HEADLIGHT', false)).toBe(0);
    expect(nfsuFlareIntensity('RIGHT_BRAKELIGHT', false)).toBe(0.7);
    expect(nfsuFlareIntensity('RIGHT_BRAKELIGHT', true)).toBe(1);
    const glow = {
      texture: 'HEADLIGHTGLOW',
      size: [20, 30] as [number, number],
      color: [128, 0, 0, 80] as [number, number, number, number],
      exponent: 1,
      clamp: [0.01, 0.02] as [number, number],
    };
    // seen head-on at full intensity, far: 30 pixels x 0.02 m x 1.5
    expect(nfsuFlareLayer(glow, 1, 1, 0.5).size).toBeCloseTo(0.9, 6);
    // seen from the side: nothing; near: the smallest metres per pixel
    expect(nfsuFlareLayer(glow, 1, -0.5, 0.5).color[3]).toBe(0);
    expect(nfsuFlareLayer(glow, 0.7, 1, 0.001).size).toBeCloseTo(27 * 0.01 * 1.5, 6);
  });

  it("draws a flare in the game's colours: its RGB x t as the screen shows them (sRGB)", () => {
    const layer = {
      texture: 'BRAKELIGHTGLOW',
      size: [20, 30] as [number, number],
      color: [102, 102, 102, 255] as [number, number, number, number],
      exponent: 1,
      clamp: [0.01, 0.02] as [number, number],
    };
    const { meshes } = car({ flares: { brakelight: [layer] } });
    const flare = meshes.get('TEST_KIT00_BRAKELIGHT_A')!.parent!.children.find(o => o.name.startsWith('flare_LEFT'))!;
    // seen head-on, not braking: t = 0.7, the colour 102 / 255 x 0.7 = 0.28, doubled by NFSU's world effect (2 x the
    // texel x the vertex colour): 0.56, #8f8f8f on the screen
    const view = new PerspectiveCamera();
    view.position.set(-1.9, 0.6, 5.6);
    view.lookAt(-1.9, 0.6, 0.6);
    view.updateMatrixWorld();
    flare.onBeforeRender(null!, null!, view, null!, null!, null!);
    expect(((flare as Mesh).material as MeshBasicMaterial).color.getHexString(SRGBColorSpace)).toBe('8f8f8f');
  });

  it("alpha tests NFSU's car textures above 0xaa, NFSU2's above 0x5f (Speed1.exe 0x408b20, speed2.exe 0x5bcc30)", () => {
    const shaded = (game: 'nfsu' | 'nfsu2') => {
      const name = 'TEST_KIT00_BODY_A__TEST_SKIN1__DEFAULT';
      const root = new Group();
      const body = mesh(name, new MeshBasicMaterial({ map: new Texture() }));
      root.add(body);
      new NfsuCarMeshController(root, { ...info(), game, objects: { [name]: { ...object, alpha_test: true } } });
      const material = body.material as MeshBasicMaterial;
      const shader = {
        uniforms: {} as Record<string, { value: any }>,
        vertexShader: ShaderLib.basic.vertexShader,
        fragmentShader: ShaderLib.basic.fragmentShader,
      };
      material.onBeforeCompile(shader as any, null as any);
      return { code: shader.fragmentShader, key: material.customProgramCacheKey() };
    };
    const [nfsu, nfsu2] = [shaded('nfsu'), shaded('nfsu2')];
    expect(nfsu.code).toContain('<= 170.0');
    expect(nfsu2.code).toContain('<= 95.0');
    // a program of its own
    expect(nfsu2.key).not.toBe(nfsu.key);
  });

  it("places NFSU2's wheels with their outer face on the outer edge (speed2.exe 0x620ae0)", () => {
    const y = (index: number, width: number, edge: number, meshY: number) =>
      +new Vector3(0, meshY, 0).applyMatrix4(nfsu2WheelMatrix(WHEEL, index, width, edge)).y.toFixed(4);
    // the stock wheel (0.184 wide): its outer face at the edge, inwards across its width; the right ones mirrored
    expect([y(0, 0.184, 0.9, 0), y(0, 0.184, 0.9, 0.184)]).toEqual([0.9, 0.716]);
    expect([y(1, 0.184, -0.9, 0), y(1, 0.184, -0.9, 0.184)]).toEqual([-0.9, -0.716]);
    // an aftermarket rim scaled across to the car type's width
    expect(y(3, 0.225, 0.95, 0.184)).toBe(0.725);
    // rolling forward on either side
    const top = (index: number, edge: number) =>
      new Vector3(0, 0.092, 0.318).applyMatrix4(nfsu2WheelMatrix(WHEEL, index, 0.184, edge, 0.1)).x - WHEEL.position[0];
    expect(top(0, 0.9)).toBeGreaterThan(0.03);
    expect(top(1, -0.9)).toBeGreaterThan(0.03);
  });

  it("places NFSU2's brakes at the wheel mesh's brake depth, mirrored on the left", () => {
    const left = nfsu2BrakeMatrix(WHEEL, 0, 0.184, 0.9, 0.097);
    const right = nfsu2BrakeMatrix(WHEEL, 1, 0.184, -0.9, 0.097);
    expect(+new Vector3(0, 0.05, 0).applyMatrix4(left).y.toFixed(4)).toBe(0.753);
    expect(+new Vector3(0, 0.05, 0).applyMatrix4(right).y.toFixed(4)).toBe(-0.753);
  });

  it("draws NFSU2's flares (speed2.exe 0x615630, 0x490920)", () => {
    expect(nfsuFlareIntensity('LEFT_BRAKELIGHT', false, 'nfsu2')).toBe(0.85);
    expect(nfsuFlareIntensity('CENTRE_BRAKELIGHT', false, 'nfsu2')).toBe(0);
    expect(nfsuFlareIntensity('CENTRE_BRAKELIGHT', true, 'nfsu2')).toBe(1);
    const inner = {
      texture: 'HEADLIGHTFLAREINNER',
      size: [0, 64] as [number, number],
      color: [100, 120, 170, 80] as [number, number, number, number],
      exponent: 1.45,
      clamp: [0.01, 0.048] as [number, number],
      offset: 0.8,
      span: 2,
      alpha: 2,
      bulb: true,
    };
    const { size, color } = nfsuFlareLayer(inner, 1, 1, 0.02, [100, 95, 75]);
    // 64 pixels x 0.02 m, twice that wide; the bulb's colour, 2 x the alpha
    expect(size).toBeCloseTo(2.56, 6);
    expect(color.map(x => +x.toFixed(4))).toEqual([0.3922, 0.3725, 0.2941, +((2 * 80) / 255).toFixed(4)]);
  });

  it("draws NFSU2's parts as the game puts them together (speed2.exe 0x61bcd0, 0x620ae0)", () => {
    const names = [
      'T_KIT00_FRONT_BUMPER_A',
      'T_KITW01_BODY_A',
      'T_KIT00_DOOR_LEFT_A',
      'T_KITW01_DOOR_LEFT_A',
      'T_KIT00_ROOF_A',
      'T_KIT00_FULLROOF_A',
      'T_KIT00_HOOD_A',
      'T_KIT00_ENGINE_A',
    ];
    const nfsu2Part = (name: string, level: number, meshes: (string | null)[], extra = {}) => ({
      name,
      part: name,
      level,
      index: 0,
      meshes,
      hides: [],
      ...extra,
    });
    const nfsu2Info: NfsuCarInfo = {
      ...info(),
      game: 'nfsu2',
      car: 'T',
      full_roof: true,
      objects: Object.fromEntries(names.map(name => [`${name}__T_SKIN1__DEFAULT`, object])),
      markers: [],
      light_textures: [],
      slots: [
        { slot: 'FRONT_BUMPER', stock: 0, offered: true, parts: [nfsu2Part('STOCK', 0, ['T_KIT00_FRONT_BUMPER_A'])] },
        {
          slot: 'WIDE_BODY',
          stock: 0,
          offered: true,
          parts: [
            nfsu2Part('NO WIDEBODY', 0, [], { sets: { DOOR_LEFT: 0 }, hides: ['WIDE_BODY'] }),
            nfsu2Part('VAPOR', 4, ['T_KITW01_BODY_A'], { sets: { DOOR_LEFT: 1 }, hides: ['FRONT_BUMPER'] }),
          ],
        },
        {
          slot: 'ROOF',
          stock: 0,
          offered: true,
          parts: [
            nfsu2Part('NO ROOF SCOOP', 0, []),
            nfsu2Part('JETSTREAM', 1, ['ROOF_STYLE02_A'], { file: 'ROOF/GEOMETRY.BIN' }),
          ],
        },
        { slot: 'HOOD', stock: 0, offered: true, parts: [nfsu2Part('STOCK', 0, ['T_KIT00_HOOD_A'])] },
        { slot: 'ENGINE', stock: 0, offered: true, parts: [nfsu2Part('STOCK', 0, ['T_KIT00_ENGINE_A'])] },
        {
          slot: 'DOOR_LEFT',
          stock: 0,
          offered: false,
          parts: [nfsu2Part('KIT00', 0, ['T_KIT00_DOOR_LEFT_A']), nfsu2Part('KITW01', 1, ['T_KITW01_DOOR_LEFT_A'])],
        },
        {
          slot: 'TOP',
          stock: 0,
          offered: false,
          parts: [nfsu2Part('TOP', 0, ['T_KIT00_ROOF_A', null, null, null, 'T_KIT00_FULLROOF_A', null, null, null])],
        },
      ],
    };
    const root = new Group();
    const meshes = new Map(names.map(name => [name, mesh(`${name}__T_SKIN1__DEFAULT`)]));
    meshes.forEach(m => root.add(m));
    const controller = new NfsuCarMeshController(root, nfsu2Info);
    const shown = () => names.filter(name => meshes.get(name)!.visible);
    expect(controller.slots.map(x => x.slot)).toEqual(['FRONT_BUMPER', 'WIDE_BODY', 'ROOF', 'HOOD', 'ENGINE']);
    expect(shown()).toEqual(['T_KIT00_FRONT_BUMPER_A', 'T_KIT00_DOOR_LEFT_A', 'T_KIT00_ROOF_A', 'T_KIT00_HOOD_A']);
    // the wide body kit: its doors, no bumpers; a roof scoop: the full roof, a shared part to load
    controller.setPart('WIDE_BODY', 1);
    controller.setPart('ROOF', 1);
    expect(shown()).toEqual(['T_KITW01_BODY_A', 'T_KITW01_DOOR_LEFT_A', 'T_KIT00_FULLROOF_A', 'T_KIT00_HOOD_A']);
    expect(controller.doorLine).toBe('wide_body');
    expect(controller.sharedParts.map(x => x.name)).toEqual(['JETSTREAM']);
    // the hood off: the engine
    controller.hoodOpen = true;
    expect(shown()).toEqual(['T_KITW01_BODY_A', 'T_KITW01_DOOR_LEFT_A', 'T_KIT00_FULLROOF_A', 'T_KIT00_ENGINE_A']);
    controller.dispose();
  });

  it("places NFSMW's wheels by the attributes (speed.exe 0x74d780 / 0x74e160)", () => {
    // a rim 0.25 wide and 0.3 in radius drawn 0.275 wide, 0.33 in radius, outer face at the edge
    const shape = { meshWidth: 0.25, radiusScale: 0.33 / 0.3 };
    const point = (index: number, edge: number, p: [number, number, number], extra = {}) =>
      new Vector3(...p)
        .applyMatrix4(nfsu2WheelMatrix(WHEEL, index, 0.275, edge, 0, 0, { ...shape, ...extra }))
        .toArray()
        .map(x => +x.toFixed(4));
    expect(point(1, -0.91, [0, 0, 0])[1]).toBe(-0.91);
    expect(point(1, -0.91, [0, 0.25, 0])[1]).toBe(-0.635);
    expect(point(1, -0.91, [0, 0, 0.3])[2]).toBe(+(WHEEL.position[2] + 0.33).toFixed(4));
    // the left wheels turned around, or mirrored (911TURBO); the camber lowers the wheel
    expect(point(0, 0.91, [0.3, 0, 0])[0]).toBe(+(WHEEL.position[0] - 0.33).toFixed(4));
    expect(point(0, 0.91, [0.3, 0, 0], { mirrorLeft: true })[0]).toBe(+(WHEEL.position[0] + 0.33).toFixed(4));
    expect(point(1, -0.91, [0, 0.1375, 0], { drop: 0.03 })[2]).toBe(+(WHEEL.position[2] - 0.03).toFixed(4));
  });

  it("rolls NFSMW's wheels by update, the shown wheels and brakes only, the rim measured once", () => {
    const names = ['W_BASE_A', 'W_RIM_A', 'W_RIM_B', 'W_FRONT_BRAKE_A', 'W_REAR_BRAKE_A'];
    const slot = (name: string, meshes: (string | null)[]) => ({
      slot: name,
      stock: 0,
      offered: false,
      parts: [{ name, part: name, level: 0, index: 0, meshes, hides: [] }],
    });
    const wheel = (x: number, y: number) => ({ ...WHEEL, position: [x, y, 0.2] as [number, number, number] });
    const root = new Group();
    const meshes = new Map(names.map(name => [name, mesh(`${name}__W_SKIN1__DEFAULT`)]));
    meshes.forEach(m => root.add(m));
    const controller = new NfsuCarMeshController(root, {
      ...info(),
      game: 'nfsmw',
      car: 'W',
      objects: Object.fromEntries(names.map(name => [`${name}__W_SKIN1__DEFAULT`, object])),
      light_textures: [],
      markers: [],
      wheels: [wheel(1.3, 0.75), wheel(1.3, -0.75), wheel(-1.3, 0.75), wheel(-1.3, -0.75)],
      slots: [
        slot('BASE', ['W_BASE_A']),
        slot('FRONT_WHEEL', ['W_RIM_A', 'W_RIM_B']),
        slot('FRONT_BRAKE', ['W_FRONT_BRAKE_A']),
        slot('REAR_BRAKE', ['W_REAR_BRAKE_A']),
      ],
    });
    const rim = meshes.get('W_RIM_A')!;
    // the viewer shows level of detail A
    const hidden = meshes.get('W_RIM_B')!;
    controller.setHiddenMeshes(new Set([hidden]));
    expect(hidden.visible).toBeFalse();
    const measured = spyOn(rim.geometry, 'computeBoundingBox').and.callThrough();
    const interval = spyOn(window, 'setInterval').and.callThrough();
    const placed = rim.matrix.clone();
    controller.speed = 10;
    // drawn without an update: not rolled
    const draws = ['W_RIM_A', 'W_FRONT_BRAKE_A', 'W_REAR_BRAKE_A'].map(name => meshes.get(name)!);
    for (const m of draws) {
      const renderer = { info: { render: { frame: 1 } } };
      m.onBeforeRender(
        renderer as any,
        null as any,
        new PerspectiveCamera(),
        m.geometry,
        m.material as any,
        null as any,
      );
    }
    expect(rim.matrix.equals(placed)).toBeTrue();
    const hiddenMatrix = hidden.matrix.clone();
    controller.update(16);
    const rolled = rim.matrix.clone();
    expect(rolled.equals(placed)).toBeFalse();
    // no time passed: not rolled on
    controller.update(0);
    expect(rim.matrix.equals(rolled)).toBeTrue();
    controller.update(16);
    expect(rim.matrix.equals(rolled)).toBeFalse();
    expect(interval).not.toHaveBeenCalled();
    // the hidden level of detail is placed when it is shown
    expect(hidden.matrix.equals(hiddenMatrix)).toBeTrue();
    expect(measured.calls.count()).toBeLessThanOrEqual(1);
    controller.dispose();
  });

  for (const game of ['nfsu', 'nfsu2'] as const) {
    it(`has ${game}'s wheels at their tyres' centres and lifts each with its copy of the rim`, () => {
      const wheel = (x: number, y: number) => ({
        ...WHEEL,
        position: [x, y, 0.2] as [number, number, number],
        outer_edge: Math.sign(y) * 0.9,
      });
      const slot = game === 'nfsu' ? 'WHEEL' : 'FRONT_WHEEL';
      const root = new Group();
      const rim = mesh('W_RIM_A__W_SKIN1__DEFAULT');
      root.add(rim);
      const controller = new NfsuCarMeshController(root, {
        ...info(),
        game,
        car: 'W',
        objects: { W_RIM_A__W_SKIN1__DEFAULT: object },
        light_textures: [],
        markers: [],
        // the car type's order: front left, front right, rear right, rear left (Y left)
        wheels: [wheel(1.3, 0.75), wheel(1.3, -0.75), wheel(-1.3, -0.75), wheel(-1.3, 0.75)],
        slots: [{ slot, stock: 0, parts: [part('STOCK', 0, 'W_RIM_A')] }],
      });
      expect(controller.hasWheels).toBeTrue();
      expect(controller.hasWheelSlip).toBeFalse();
      // NFSU2: the stock rim's outer face on the outer edge, its centre half its 0.184 inside
      const y = game === 'nfsu' ? 0.75 : 0.9 - 0.092;
      expect(controller.wheelPositions.map(p => p.map(x => +x.toFixed(4)))).toEqual([
        [1.3, y, 0.2],
        [1.3, -y, 0.2],
        [-1.3, y, 0.2],
        [-1.3, -y, 0.2],
      ]);
      // the middle of the rim mesh (its outer face at y 0, 0.184 wide) at each of the car type's wheels
      const centres = () => {
        const middle = new Vector3(0, 0.092, 0);
        const copies = rim.children as Mesh[];
        return [rim.matrix, ...copies.map(c => rim.matrix.clone().multiply(c.matrix))].map(m =>
          middle
            .clone()
            .applyMatrix4(m)
            .toArray()
            .map(x => +x.toFixed(4)),
        );
      };
      const rest = centres();
      controller.setWheelLift(0, 0.05);
      controller.setWheelLift(2, -0.03);
      const lifted = centres().map((c, i) => c.map((x, j) => +(x - rest[i][j]).toFixed(4) + 0));
      // front left, front right, rear right, rear left
      expect(lifted).toEqual([
        [0, 0, 0.05],
        [0, 0, 0],
        [0, 0, 0],
        [0, 0, -0.03],
      ]);
      controller.dispose();
    });
  }

  it("flashes NFSMW's sirens (speed.exe 0x742950)", () => {
    const markers = [
      { name: 'COPLIGHTRED' },
      { name: 'COPLIGHTRED' },
      { name: 'COPLIGHTBLUE' },
      { name: 'COPLIGHTORANGE' },
    ];
    // t = 0: cos(8 t) = 1, red on (the second red the first's value squared in), blue off
    const { flares, wigwag } = nfsmwSirenIntensities(markers, 0, true);
    expect([flares.get(0), flares.get(1), flares.get(2), flares.get(3)]).toEqual([1, 1, 0, 1]);
    expect(wigwag).toEqual([1, 0]);
    // a quarter period of the red / blue switch later: blue on
    expect(nfsmwSirenIntensities(markers, Math.PI / 8, true).flares.get(2)).toBeGreaterThan(0.9);
    expect(nfsmwSirenIntensities(markers, 0, false).flares.get(0)).toBe(0);
    // NFSMW's tail lights at half, the cop flares not weighted by facing
    expect(nfsuFlareIntensity('LEFT_BRAKELIGHT', false, 'nfsmw')).toBe(0.5);
    expect(nfsuFlareIntensity('LEFT_REVERSE', false, 'nfsmw', true)).toBe(1);
    const cop = {
      texture: 'X',
      size: [40, 50] as [number, number],
      color: [100, 20, 20, 150] as [number, number, number, number],
      exponent: 1,
      clamp: [0.02, 0.04] as [number, number],
      facing: false,
    };
    expect(nfsuFlareLayer(cop, 1, -1, 0.03).color[3]).toBeGreaterThan(0);
  });

  it("draws NFSMW's parts as the game (speed.exe 0x755800)", () => {
    const names = [
      'M_BASE_A',
      'M_KIT00_BODY_A',
      'M_KIT00_DAMAGE0_FRONT_A',
      'M_KIT00_UNIVERSAL_SPOILER_BASE_A',
      'SPOILER_STYLE01_A',
    ];
    const mwPart = (name: string, level: number, meshes: (string | null)[], extra = {}) => ({
      name,
      part: name,
      level,
      index: 0,
      meshes,
      hides: [],
      ...extra,
    });
    const mwInfo: NfsuCarInfo = {
      ...info(),
      game: 'nfsmw',
      car: 'M',
      objects: Object.fromEntries(names.map(name => [`${name}__M_SKIN1__DEFAULT`, object])),
      light_textures: [],
      markers: [
        { name: 'SPOILER', mesh: 'M_BASE_A', matrix: at(-2, 0, 1) },
        { name: 'SPOILER2', mesh: 'M_BASE_A', matrix: at(-2.1, 0, 1.2) },
      ],
      slots: [
        { slot: 'BODY', stock: 0, offered: true, parts: [mwPart('BODY_00', 0, ['M_KIT00_BODY_A'], { kit: 0 })] },
        {
          slot: 'SPOILER',
          stock: 0,
          offered: true,
          parts: [
            mwPart('SPOILER', 0, [null]),
            mwPart('SPOILER 01', 1, ['SPOILER_STYLE01_A'], { file: 'SPOILER/GEOMETRY.BIN' }),
            mwPart('SPOILER 01 2', 1, ['SPOILER_STYLE01_A'], { file: 'SPOILER/GEOMETRY.BIN', marker2: true }),
          ],
        },
        { slot: 'BASE', stock: 0, offered: false, parts: [mwPart('BASE', 0, ['M_BASE_A'])] },
        { slot: 'DAMAGE0_FRONT', stock: 0, offered: false, parts: [mwPart('D', 0, ['M_KIT00_DAMAGE0_FRONT_A'])] },
        {
          slot: 'UNIVERSAL_SPOILER_BASE',
          stock: 0,
          offered: false,
          parts: [mwPart('U', 0, ['M_KIT00_UNIVERSAL_SPOILER_BASE_A'])],
        },
      ],
    };
    const root = new Group();
    const meshes = new Map(names.map(name => [name, mesh(`${name}__M_SKIN1__DEFAULT`)]));
    meshes.forEach(m => root.add(m));
    const controller = new NfsuCarMeshController(root, mwInfo);
    const shown = () => names.filter(name => meshes.get(name)!.visible);
    // the damage zones hidden, the universal spoiler base with an aftermarket spoiler only
    expect(shown()).toEqual(['M_BASE_A', 'M_KIT00_BODY_A']);
    controller.setPart('SPOILER', 1);
    expect(shown()).toEqual(['M_BASE_A', 'M_KIT00_BODY_A', 'M_KIT00_UNIVERSAL_SPOILER_BASE_A', 'SPOILER_STYLE01_A']);
    const spoiler = meshes.get('SPOILER_STYLE01_A')!;
    expect(new Vector3().setFromMatrixPosition(spoiler.matrix).toArray()).toEqual([-2, 0, 1]);
    // USEMARKER2: at SPOILER2
    controller.setPart('SPOILER', 2);
    expect(
      new Vector3()
        .setFromMatrixPosition(spoiler.matrix)
        .toArray()
        .map(x => +x.toFixed(4)),
    ).toEqual([-2.1, 0, 1.2]);
    controller.dispose();
  });

  it("tints NFSMW's windows by the window tint's light material (speed.exe 0x501640)", () => {
    const lightMaterial = (diffuse: number) => ({
      ...info().light_materials['DEFAULT'],
      diffuse_min: [diffuse, diffuse, diffuse, 0.3] as [number, number, number, number],
    });
    const name = 'M_KIT00_FRONT_WINDOW_A';
    const mwInfo: NfsuCarInfo = {
      ...info(),
      game: 'nfsmw',
      car: 'M',
      objects: { [`${name}__WINDOW_FRONT__WINDSHIELD`]: { ...object, blend: 'alpha', light_material: 'WINDSHIELD' } },
      light_materials: { WINDSHIELD: lightMaterial(1), WINDSHIELD_TINT_L2_BLACK: lightMaterial(0.25) },
      light_textures: [],
      markers: [],
      slots: [{ slot: 'FRONT_WINDOW', stock: 0, offered: false, parts: [part('STOCK', 0, name)] }],
      window_tints: [
        { name: 'STOCK WINDOW TINT', part: 'A', light_material: 'WINDSHIELD' },
        { name: 'DARK BLACK', part: 'B', light_material: 'WINDSHIELD_TINT_L2_BLACK' },
      ],
    };
    const root = new Group();
    const window = mesh(`${name}__WINDOW_FRONT__WINDSHIELD`);
    root.add(window);
    const controller = new NfsuCarMeshController(root, mwInfo);
    const diffuse = () => {
      const shader = { uniforms: {} as Record<string, { value: any }>, vertexShader: '', fragmentShader: '' };
      (window.material as MeshBasicMaterial).onBeforeCompile(shader as any, null as any);
      return shader.uniforms['nfsuDiffuseMin'].value.x;
    };
    expect(diffuse()).toBe(1);
    controller.setWindowTint(mwInfo.window_tints![1]);
    expect(diffuse()).toBe(0.25);
    controller.dispose();
  });
});
