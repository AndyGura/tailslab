import {
  AdditiveBlending,
  BufferAttribute,
  BufferGeometry,
  Camera,
  DoubleSide,
  Matrix4,
  Mesh,
  MeshBasicMaterial,
  NormalBlending,
  Object3D,
  Texture,
  Vector3,
} from 'three';

/**
 * A particle emitter of a car effect (car.json `effects`, `nos_purges`): NFSU's / NFSU2's emitter definition (GLOBALB
 * chunk 0x35021) with its instance (0x35020), as Speed1.exe spawns (0x402d30), moves (0x403a60) and draws (0x404110)
 * them, speed2.exe alike (0x491e50, 0x492e10, 0x48bdf0); NFSMW's `emitterdata` of the attrib database (speed.exe
 * 0x509b30, 0x508c30, 0x503d00). `texture` (in `NFSU_CAR_ASSETS`, `assets/`), `blend` (the texture's `alpha_blend_type`: none, alpha,
 * additive), `atlas` (columns, rows), `fps` (atlas frames per second, 0: the frame stays), `random_frame`, `rate` (a
 * fired effect makes 1 + rate x intensity particles per frame of 1/60 s; `per_second`: rate x intensity per second),
 * `life` / `speed` / `owner_velocity` ([min, max]: random between them; the share of the car's velocity a particle
 * takes), `spread` (degrees), `circle` (emitted in the emitter's XY plane in any direction, else along its Z),
 * `carried` (moves with the car by that share each update, else takes it at birth), `offset` / `box` (the spawn
 * place: offset + a random point of the box, emitter axes), `gravity` (m/s², down), `drag` (quadratic, per axis;
 * `drag_vector`: on the speed), `color` (cubic of the particle's age t = 1 - life left / the longest life: rows t³, t²,
 * t, 1; columns R, G, B, A, 0..255), `color_scale` (the shader's factors of the colour and the alpha: drawn
 * min(1, texel x colour / 255 x scale)), `min_alpha` (drawn from this alpha on), `alpha_test` (the texture's alpha
 * test: a pixel drawn only when its alpha x 255 exceeds it; NFSU's glass never does), `kill_alpha` (NFSMW: dies at
 * this alpha or less), `size` (cubic: the quad's side, m), `angle` / `angle_range` (NFSMW: the quad's rotation cubic and
 * the range of its random start angle, degrees), `axes` (rows 0..2 of the instance matrix: the emitter's axes in car
 * space), `marker_axes` (turned by the marker's axes too: NFSMW), `position` (the car's position list it is fired at:
 * 1 the midpoint of the front wheels, 10 the exhaust markers, 12..17 the windows, 20..23 the lights, 28 the NOS purge
 * markers, 29 the front wheels' front edges)
 */
export type NfsuCarEmitter = {
  name: string;
  texture: string;
  blend: 'none' | 'alpha' | 'additive';
  atlas: [number, number];
  fps: number;
  random_frame: boolean;
  rate: number;
  per_second?: boolean;
  life: [number, number];
  speed: [number, number];
  owner_velocity: [number, number];
  spread: number;
  circle: boolean;
  carried: boolean;
  offset: [number, number, number];
  box: [number, number, number];
  gravity: number;
  drag: number;
  drag_vector?: boolean;
  color: number[];
  color_scale?: [number, number];
  min_alpha?: number;
  alpha_test?: number | null;
  kill_alpha?: number | null;
  size: number[];
  angle?: number[];
  angle_range?: number;
  axes: number[];
  marker_axes?: boolean;
  position: number;
};

/** A place an emitter fires at (car space): the position, the marker's axes (`marker_axes` emitters), mirrored in Y */
export type NfsuEmitterPlace = { position: Vector3; axes?: Matrix4; mirrorY?: boolean };

/** The look of a particle of age `t`: RGBA 0..255 (clamped), the quad's side, its rotation (degrees) */
export function nfsuParticleLook(emitter: NfsuCarEmitter, t: number): { color: number[]; size: number; angle: number } {
  const powers = [t * t * t, t * t, t, 1];
  const cubic = (values: number[], columns: number, column: number) =>
    powers.reduce((sum, p, row) => sum + p * values[row * columns + column], 0);
  const color = [0, 1, 2, 3].map(c => Math.min(Math.max(cubic(emitter.color, 4, c), 0), 255));
  const size = cubic(emitter.size, 1, 0);
  const angle = emitter.angle ? cubic(emitter.angle, 1, 0) : 0;
  return { color, size, angle };
}

/** The particles a fired effect makes per place and frame: 1, then one per 1 / rate of the intensity left (0x402d30) */
export function nfsuSpawnCount(rate: number, intensity: number): number {
  const interval = 1 / (rate > 0 ? rate : 0.1);
  return 1 + Math.floor(intensity / interval + 1e-6);
}

type Particle = {
  emitter: NfsuCarEmitter;
  position: Vector3;
  velocity: Vector3;
  share: number;
  age: number;
  life: number;
  frame: number;
  angle: number;
  sign: number;
};

/** The effects fired continuously this frame: their emitters at the places of their position kinds */
export type NfsuParticleSource = {
  emitters: NfsuCarEmitter[];
  places: (kind: number) => NfsuEmitterPlace[];
  intensity: number;
};

const MAX_PARTICLES = 2048;
// the games fire their car effects once per frame: the viewer at 60 frames per second
const FRAME = 1 / 60;

const between = ([min, max]: [number, number]) => min + Math.random() * (max - min);

// the particles drawn by one mesh: one blend, texture and alpha test
const particlesKey = (emitter: NfsuCarEmitter) => `${emitter.blend}/${emitter.texture}/${emitter.alpha_test ?? -1}`;

/**
 * The particles of a car's effects in car space, drawn as camera-facing quads (a mesh per blend and texture under
 * `object`, added to the car's root). `tick(dt, velocity, sources)` spawns the continuous effects' particles, moves
 * them (the car going at `velocity`, car space m/s, while it stays in place); `burst` fires an effect once;
 * `draw(camera, root)` makes the quads
 */
export class NfsuCarParticles {
  readonly object = new Object3D();
  private readonly particles: Particle[] = [];
  private readonly meshes: { key: string; mesh: Mesh }[] = [];
  private readonly materials: MeshBasicMaterial[] = [];
  // NFSMW's per second emitters: the particle fractions left, per emitter and place
  private readonly fractions = new Map<string, number>();
  private pending = 0;

  /**
   * `moveFirst` (NFSMW): the frame's particles spawned where the car is after its move, the older ones moved by it
   * first (speed.exe: the sim moves the car, then RenderConn::UpdateServices 0x6e7a00 fires the car effects
   * (CarRender_Service 0x75c4b0 -> 0x7561c0 -> EmitterGroup::Update 0x50af90) and only then ages and moves every
   * particle (EmitterSystem::Update 0x50d320 -> 0x508c30), the new ones included: a new one is drawn at the pipe, not
   * a frame's travel behind it); NFSU / NFSU2 move every particle by the car's travel after the spawn
   */
  constructor(
    private readonly loadTexture: (name: string) => Texture,
    private readonly moveFirst = false,
  ) {
    this.object.name = 'nfsu_car_particles';
  }

  get count(): number {
    return this.particles.length;
  }

  /** Spawns `count` particles of `emitter` at `place` */
  spawn(emitter: NfsuCarEmitter, place: NfsuEmitterPlace, count: number, velocity: Vector3) {
    const a = emitter.axes;
    const axes = new Matrix4().set(a[0], a[3], a[6], 0, a[1], a[4], a[7], 0, a[2], a[5], a[8], 0, 0, 0, 0, 1);
    if (place.mirrorY) {
      axes.premultiply(new Matrix4().makeScale(1, -1, 1));
    }
    if (emitter.marker_axes && place.axes) {
      axes.premultiply(new Matrix4().extractRotation(place.axes));
    }
    const half = (emitter.spread * Math.PI) / 360;
    for (let n = count; n > 0 && this.particles.length < MAX_PARTICLES; n--) {
      const local = new Vector3(
        emitter.offset[0] + (Math.random() - 0.5) * emitter.box[0],
        emitter.offset[1] + (Math.random() - 0.5) * emitter.box[1],
        emitter.offset[2] + (Math.random() - 0.5) * emitter.box[2],
      );
      const direction = new Vector3();
      if (emitter.circle) {
        const angle = Math.random() * 2 * Math.PI;
        direction.set(Math.cos(angle), Math.sin(angle), 0);
      } else {
        direction.set(0, 0, 1).applyAxisAngle(new Vector3(1, 0, 0), (Math.random() * 2 - 1) * half);
      }
      direction.applyAxisAngle(new Vector3(0, 1, 0), (Math.random() * 2 - 1) * half);
      const share = Math.min(Math.max(between(emitter.owner_velocity), 0), 1);
      const range = emitter.angle_range ?? 0;
      const particle: Particle = {
        emitter,
        position: local.applyMatrix4(axes).add(place.position),
        velocity: direction.applyMatrix4(axes).normalize().multiplyScalar(between(emitter.speed)),
        share,
        age: 0,
        life: Math.min(between(emitter.life), 60),
        frame: emitter.random_frame ? Math.floor(Math.random() * emitter.atlas[0] * emitter.atlas[1]) : 0,
        angle: (Math.random() - 0.5) * range,
        sign: Math.random() < 0.5 ? -1 : 1,
      };
      if (!emitter.carried) {
        particle.velocity.addScaledVector(velocity, share);
      }
      this.particles.push(particle);
    }
  }

  /** Fires the emitters once with `intensity` at the places of their position kinds (a glass burst) */
  burst(
    emitters: NfsuCarEmitter[],
    places: (kind: number) => NfsuEmitterPlace[],
    intensity: number,
    velocity: Vector3,
  ) {
    for (const emitter of emitters) {
      for (const place of places(emitter.position)) {
        this.spawn(emitter, place, nfsuSpawnCount(emitter.rate, intensity), velocity);
      }
    }
  }

  /** Fires the continuous effects for `dt` s, then moves every particle (0x403a60, 0x508c30) */
  tick(dt: number, velocity: Vector3, sources: NfsuParticleSource[]) {
    if (this.moveFirst) {
      this.travel(dt, velocity);
    }
    this.pending = Math.min(this.pending + dt, 0.25);
    const frames = Math.floor(this.pending / FRAME);
    this.pending -= frames * FRAME;
    const used = new Set<string>();
    for (const source of sources) {
      for (const emitter of source.emitters) {
        source.places(emitter.position).forEach((place, index) => {
          if (emitter.per_second) {
            const key = `${emitter.name}/${emitter.texture}/${index}`;
            used.add(key);
            const due = (this.fractions.get(key) ?? 0) + emitter.rate * source.intensity * dt;
            const count = Math.floor(due);
            this.fractions.set(key, due - count);
            this.spawn(emitter, place, count, velocity);
          } else {
            for (let f = 0; f < frames; f++) {
              this.spawn(emitter, place, nfsuSpawnCount(emitter.rate, source.intensity), velocity);
            }
          }
        });
      }
    }
    [...this.fractions.keys()].filter(key => !used.has(key)).forEach(key => this.fractions.delete(key));
    this.update(dt, velocity, !this.moveFirst);
  }

  // the particles left behind by the car going at `velocity` for `dt` s (a carried one goes along by its share)
  private travel(dt: number, velocity: Vector3) {
    for (const p of this.particles) {
      p.position.addScaledVector(velocity, (p.emitter.carried ? p.share : 0) * dt - dt);
    }
  }

  /**
   * Ages and moves the particles by `dt` s, in car space: the car goes at `velocity` (`travel` false: its move already
   * applied, `moveFirst`)
   */
  update(dt: number, velocity: Vector3, travel = true) {
    for (let i = this.particles.length - 1; i >= 0; i--) {
      const p = this.particles[i];
      const e = p.emitter;
      p.age += dt;
      if (p.age >= p.life) {
        this.particles.splice(i, 1);
        continue;
      }
      const v = p.velocity;
      if (e.drag_vector) {
        v.multiplyScalar(1 - Math.min(v.length() * e.drag * dt, 1));
      } else {
        const drag = e.drag * dt;
        v.set(
          v.x - Math.sign(v.x) * drag * v.x * v.x,
          v.y - Math.sign(v.y) * drag * v.y * v.y,
          v.z - Math.sign(v.z) * drag * v.z * v.z,
        );
      }
      v.z -= e.gravity * dt;
      p.position.addScaledVector(v, dt);
      // the world moving by the car's velocity; a carried particle goes along by its share
      if (travel) {
        p.position.addScaledVector(velocity, (e.carried ? p.share : 0) * dt - dt);
      }
      if (e.kill_alpha !== undefined && e.kill_alpha !== null) {
        const t = 1 - (p.life - p.age) / e.life[1];
        // NFSMW: the alpha as the vertex colour's byte (0x508c30: truncated, clamped to 0..255)
        if (Math.trunc(nfsuParticleLook(e, t).color[3]) <= e.kill_alpha) {
          this.particles.splice(i, 1);
        }
      }
    }
  }

  /** Builds the quads facing `camera` (0x404110, 0x503d00): drawn min(1, texel x colour / 255 x `color_scale`) */
  draw(camera: Camera, root: Object3D) {
    const right = new Vector3().setFromMatrixColumn(camera.matrixWorld, 0);
    const up = new Vector3().setFromMatrixColumn(camera.matrixWorld, 1);
    const inverse = new Matrix4().copy(root.matrixWorld).invert();
    right.transformDirection(inverse);
    up.transformDirection(inverse);
    const groups = new Map<string, Particle[]>();
    for (const p of this.particles) {
      const key = particlesKey(p.emitter);
      const group = groups.get(key);
      if (group) {
        group.push(p);
      } else {
        groups.set(key, [p]);
      }
    }
    this.meshes.forEach(entry => (entry.mesh.visible = false));
    const r = new Vector3();
    const u = new Vector3();
    for (const particles of groups.values()) {
      const entry = this.mesh(particles[0].emitter);
      const geometry = entry.mesh.geometry;
      const positions = geometry.getAttribute('position') as BufferAttribute;
      const uvs = geometry.getAttribute('uv') as BufferAttribute;
      const colors = geometry.getAttribute('color') as BufferAttribute;
      let quads = 0;
      for (const p of particles) {
        const e = p.emitter;
        const t = 1 - (p.life - p.age) / e.life[1];
        const { color, size, angle } = nfsuParticleLook(e, t);
        if (color[3] < (e.min_alpha ?? 0) || size <= 0) {
          continue;
        }
        const cells = e.atlas[0] * e.atlas[1];
        const frame = (p.frame + (e.fps ? Math.floor(p.age * e.fps) : 0)) % cells;
        const u0 = (frame % e.atlas[0]) / e.atlas[0];
        const v0 = 1 - Math.floor(frame / e.atlas[0]) / e.atlas[1];
        const u1 = u0 + 1 / e.atlas[0];
        const v1 = v0 - 1 / e.atlas[1];
        // NFSMW: rolled about the view axis by the start angle +- the angle cubic
        const roll = ((p.angle + p.sign * angle) * Math.PI) / 180;
        const [c, s] = [Math.cos(roll), Math.sin(roll)];
        r.copy(right)
          .multiplyScalar(c)
          .addScaledVector(up, s)
          .multiplyScalar(size / 2);
        u.copy(up)
          .multiplyScalar(c)
          .addScaledVector(right, -s)
          .multiplyScalar(size / 2);
        const [scale, alphaScale] = e.color_scale ?? [1, 1];
        const corners = [
          [1, 1, u0, v0],
          [1, -1, u1, v0],
          [-1, -1, u1, v1],
          [-1, 1, u0, v1],
        ];
        corners.forEach(([sr, su, cu, cv], k) => {
          const i = quads * 4 + k;
          positions.setXYZ(
            i,
            p.position.x + sr * r.x + su * u.x,
            p.position.y + sr * r.y + su * u.y,
            p.position.z + sr * r.z + su * u.z,
          );
          uvs.setXY(i, cu, cv);
          colors.setXYZW(
            i,
            (color[0] / 255) * scale,
            (color[1] / 255) * scale,
            (color[2] / 255) * scale,
            (color[3] / 255) * alphaScale,
          );
        });
        quads++;
      }
      // the quads drawn uploaded only
      for (const attribute of [positions, uvs, colors]) {
        attribute.clearUpdateRanges();
        attribute.addUpdateRange(0, quads * 4 * attribute.itemSize);
        attribute.needsUpdate = true;
      }
      geometry.setDrawRange(0, quads * 6);
      entry.mesh.visible = quads > 0;
    }
  }

  clear() {
    this.particles.length = 0;
    this.fractions.clear();
    this.meshes.forEach(entry => (entry.mesh.visible = false));
  }

  dispose() {
    this.clear();
    this.meshes.forEach(entry => entry.mesh.geometry.dispose());
    this.materials.forEach(material => material.dispose());
    this.object.removeFromParent();
  }

  // the mesh of the quads of a blend and texture
  private mesh(emitter: NfsuCarEmitter): { mesh: Mesh } {
    const key = particlesKey(emitter);
    const found = this.meshes.find(x => x.key === key);
    if (found) {
      return found;
    }
    const alphaTest = emitter.alpha_test ?? -1;
    const geometry = new BufferGeometry();
    geometry.setAttribute('position', new BufferAttribute(new Float32Array(MAX_PARTICLES * 12), 3));
    geometry.setAttribute('uv', new BufferAttribute(new Float32Array(MAX_PARTICLES * 8), 2));
    geometry.setAttribute('color', new BufferAttribute(new Float32Array(MAX_PARTICLES * 16), 4));
    const index = new Uint32Array(MAX_PARTICLES * 6);
    for (let q = 0; q < MAX_PARTICLES; q++) {
      index.set([q * 4, q * 4 + 1, q * 4 + 2, q * 4, q * 4 + 2, q * 4 + 3], q * 6);
    }
    geometry.setIndex(new BufferAttribute(index, 1));
    const material = new MeshBasicMaterial({
      map: this.loadTexture(emitter.texture),
      vertexColors: true,
      transparent: emitter.blend !== 'none',
      blending: emitter.blend === 'additive' ? AdditiveBlending : NormalBlending,
      depthWrite: false,
      side: DoubleSide,
      toneMapped: false,
    });
    // the game's colours (texel x vertex colour x the emitter's scale, saturated) in sRGB, written back linear
    material.onBeforeCompile = shader => {
      shader.fragmentShader = shader.fragmentShader.replace(
        '#include <opaque_fragment>',
        `#include <opaque_fragment>
        {
          vec4 texel = texture2D( map, vMapUv );
          vec3 rgb = min( sRGBTransferOETF( vec4( texel.rgb, 1.0 ) ).rgb * vColor.rgb, vec3( 1.0 ) );
          float alpha = min( texel.a * vColor.a, 1.0 );
          if ( ${alphaTest.toFixed(1)} >= 0.0 && floor( alpha * 255.0 + 0.5 ) <= ${alphaTest.toFixed(1)} ) {
            discard;
          }
          gl_FragColor = vec4( sRGBTransferEOTF( vec4( rgb, 1.0 ) ).rgb, alpha );
        }`,
      );
    };
    material.customProgramCacheKey = () => `nfsu-car-particles-${alphaTest}`;
    this.materials.push(material);
    const mesh = new Mesh(geometry, material);
    mesh.name = `particles_${emitter.texture}_${emitter.blend}`;
    mesh.frustumCulled = false;
    mesh.renderOrder = 17;
    mesh.visible = false;
    this.object.add(mesh);
    const entry = { key, mesh };
    this.meshes.push(entry);
    return entry;
  }
}
