import { LinkedFile } from '../../../../services/api/api-types';
import { MainService } from '../../../../services/main.service';
import { pathToId } from '../../../../utils/join-id';

// The linked files of an NFS4 track the editor's sections read and change (serializers/maps.py)
export const NFS4_HEIGHTS_FILE = 'nfs4_track_heights';
export const NFS4_INI_FILE = 'nfs4_track_ini';
export const NFS4_SOUNDS_FILE = 'nfs4_track_sounds';

// A linked file of the track: its resource id, name and data, null when the track has none
export interface Nfs4LinkedData {
  id: string;
  name: string;
  data: any;
}

// The linked file `key` of the track `resourceId` (as picked: `linkedFiles`, else as the backend reads it), loaded
export async function nfs4LinkedData(
  main: MainService,
  resourceId: string,
  linkedFiles: LinkedFile[] | undefined,
  key: string,
): Promise<Nfs4LinkedData | null> {
  const files = linkedFiles?.length ? linkedFiles : await main.api.linkedFiles(resourceId);
  const path = files.find(x => x.key === key)?.path;
  if (!path) {
    return null;
  }
  const id = pathToId(path);
  return { id, name: path.split('/').pop()!, data: await main.api.retrieveValue(id) };
}

// A glow of `[track glows]` (`parse_nfs4_track_glow` of resources/eac/maps/nfs4.py, nfs4.exe 0x4e1a40 / 0x4e1db0)
export interface Nfs4Glow {
  alpha: number;
  red: number;
  green: number;
  blue: number;
  blinks: number;
  blink_shift: number;
  blink_phase: number;
  size: number;
  on_seconds: number;
  off_seconds: number;
  start_stage: number;
}

const GLOW_KEYS: (keyof Nfs4Glow)[] = [
  'alpha',
  'red',
  'green',
  'blue',
  'blinks',
  'blink_shift',
  'blink_phase',
  'size',
  'on_seconds',
  'off_seconds',
  'start_stage',
];

// nfs4.exe's glows before the ini's (0x5bcaf8, `NFS4_DEFAULT_TRACK_GLOWS`)
const BASE_GLOWS: number[][] = [
  [255, 222, 234, 235, 0, 0, 0, 5.0, 0, 0, 0],
  [185, 255, 255, 255, 0, 0, 0, 4.5, 0, 0, 0],
  [255, 255, 255, 210, 0, 0, 0, 5.0, 0, 0, 0],
  [255, 128, 229, 240, 0, 0, 0, 4.5, 0, 0, 0],
  [255, 217, 196, 94, 0, 0, 0, 5.0, 0, 0, 0],
  [255, 223, 22, 22, 1, 6, 0, 5.0, 0, 0, 0],
  [255, 223, 22, 22, 1, 5, 27, 5.0, 0, 0, 0],
  [255, 255, 0, 0, 1, 6, 0, 3.125, 0, 0, 0],
  [255, 163, 177, 190, 0, 0, 0, 3.75, 0, 0, 0],
  [255, 223, 22, 22, 0, 0, 0, 3.125, 0, 0, 0],
  [186, 223, 22, 22, 0, 0, 0, 2.5, 0, 0, 0],
  [255, 30, 149, 227, 0, 0, 0, 2.5, 0, 0, 0],
  [255, 30, 149, 227, 1, 6, 0, 3.125, 0, 0, 0],
  [255, 224, 224, 39, 0, 0, 0, 3.75, 0, 0, 0],
];
const WHITE = [255, 222, 234, 235, 0, 0, 0, 5.0, 0, 0, 0];
export const NFS4_DEFAULT_GLOWS: number[][] = [
  ...BASE_GLOWS,
  WHITE,
  WHITE,
  WHITE,
  ...BASE_GLOWS.slice(1),
  WHITE,
  WHITE,
];

// `glow<n>=[a,r,g,b], blinks, shift, phase, size, (on, off), T<stage>` as sscanf reads it: the values before the
// first one not matching, the rest the defaults
const GLOW_PARTS = [
  /\s*\[\s*([-+]?\d+)/y,
  /\s*,\s*([-+]?\d+)/y,
  /\s*,\s*([-+]?\d+)/y,
  /\s*,\s*([-+]?\d+)/y,
  /\s*\]\s*,\s*([-+]?\d+)/y,
  /\s*,\s*([-+]?\d+)/y,
  /\s*,\s*([-+]?\d+)/y,
  /\s*,\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)/y,
  /\s*,\s*\(\s*([-+]?\d+)/y,
  /\s*,\s*([-+]?\d+)/y,
  /\s*\)\s*,\s*T([-+]?\d+)/y,
];

function glowOf(values: number[]): Nfs4Glow {
  return Object.fromEntries(GLOW_KEYS.map((key, i) => [key, values[i]])) as unknown as Nfs4Glow;
}

export function parseNfs4Glow(value: string, defaults: number[]): Nfs4Glow {
  const values = [...defaults];
  let position = 0;
  for (let i = 0; i < GLOW_PARTS.length; i++) {
    const part = GLOW_PARTS[i];
    part.lastIndex = position;
    const match = part.exec(value);
    if (!match) {
      break;
    }
    values[i] = i === 7 ? parseFloat(match[1]) : parseInt(match[1], 10);
    position = part.lastIndex;
  }
  return glowOf(values);
}

// The lines of `[track glows]` of an ini text: (key in lower case -> its first line's index), the section's last line
function glowLines(lines: string[]): { keys: Map<string, number>; header: number; last: number } {
  const keys = new Map<string, number>();
  let header = -1;
  let last = -1;
  let inSection = false;
  lines.forEach((line, i) => {
    const section = /^\s*\[([^\]]*)\]/.exec(line);
    if (section) {
      inSection = section[1].trim().toLowerCase() === 'track glows';
      if (inSection && header < 0) {
        header = last = i;
      }
      return;
    }
    if (inSection && line.includes('=')) {
      const key = line.split('=')[0].trim().toLowerCase();
      if (!keys.has(key)) {
        keys.set(key, i);
      }
      last = i;
    }
  });
  return { keys, header, last };
}

// The 32 glows of an ini text (`parse_nfs4_track_glows`)
export function parseNfs4Glows(text: string | null | undefined): Nfs4Glow[] {
  const lines = (text || '').split(/\r?\n/);
  const { keys } = glowLines(lines);
  return NFS4_DEFAULT_GLOWS.map((defaults, i) => {
    const line = keys.get(`glow${i}`);
    return line === undefined ? glowOf(defaults) : parseNfs4Glow(lines[line].split('=').slice(1).join('='), defaults);
  });
}

// The value of a glow line as the NFS4 ini files write it
export function formatNfs4Glow(glow: Nfs4Glow): string {
  return (
    `[${glow.alpha},${glow.red},${glow.green},${glow.blue}], ${glow.blinks}, ${glow.blink_shift}, ` +
    `${glow.blink_phase}, ${glow.size.toFixed(2)}, (${glow.on_seconds}, ${glow.off_seconds}), T${glow.start_stage}`
  );
}

// The ini text with glow `index` set: its line's value replaced (the key's first line, as the game reads it), else a
// line added to the end of `[track glows]`, else the section added to the end of the file
export function setNfs4Glow(text: string, index: number, glow: Nfs4Glow): string {
  const eol = text.includes('\r\n') ? '\r\n' : '\n';
  const lines = text.split(/\r?\n/);
  const { keys, header, last } = glowLines(lines);
  const line = keys.get(`glow${index}`);
  const value = formatNfs4Glow(glow);
  if (line !== undefined) {
    const key = lines[line].split('=')[0];
    lines[line] = `${key}=${value}`;
  } else if (header >= 0) {
    lines.splice(last + 1, 0, `glow${index}=${value}`);
  } else {
    if (lines.length && lines[lines.length - 1] !== '') {
      lines.push('');
    }
    lines.push('[track glows]', `glow${index}=${value}`, '');
  }
  return lines.join(eol);
}
