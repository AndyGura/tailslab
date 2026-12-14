import { ChangeDetectionStrategy, ChangeDetectorRef, Component, inject, Input, OnChanges } from '@angular/core';
import { MatTooltip } from '@angular/material/tooltip';
import { BlockData, BlockSchema, Resource } from '../../../types';
import { CompactFieldsComponent } from '../../../common/compact-fields/compact-fields.component';
import { dataPathResource, ensureDataPath } from '../../../common/spatial-edit/spatial-edit.types';
import { MainService } from '../../../../../services/main.service';
import { TrackLayout } from '../track-map-adapters';
import { BlackBoxLayoutExtra } from '../blackbox-world';
import {
  BlackBoxWorldChunkInfo,
  BlackBoxWorldGame,
  BlackBoxWorldLayout,
} from '../../../../../../nfs-three-lib/blackbox-world-map-entity';

// the streaming sections table of the bundle (`NfsuStreamingSections`; `Nfsu2StreamingSections`,
// `NfsmwStreamingSections`: NFSU2 keeps its scenery overrides under NFSU's id); NFS HP2 PS2's tracks have none (its
// area is a route point, not this component's)
const STREAMING_SECTIONS_CHUNKS: { [game in BlackBoxWorldGame]: number | null } = {
  nfsu: 0x34107,
  nfsu2: 0x34110,
  nfsmw: 0x34110,
  nfs6_ps2: null,
};

// The fields of a record the game fills at run time (described "Run time slot...", 0 in the files): shown apart,
// read-only (a streaming record's state and memory, an NFSU instance's frame flags)
export function runTimeFieldNames(schema: BlockSchema | undefined): string[] {
  return (schema?.fields || [])
    .filter((f: any) => /^run time slot/i.test(f.description || ''))
    .map((f: any) => f.name as string);
}

/**
 * The area of an NFSU, NFSU2 or NFSMW world (the selected chunk: a section holding sceneries): its kind, objects, node,
 * the sections of its visible list, its boundary, and its record of the streaming sections table
 * (`NfsuStreamingSection`, `Nfsu2StreamingSection`, `NfsmwStreamingSection`: where the stream file holds it, NFSU2's and
 * NFSMW's centre and radius), a value typed one change of the bundle; its run time slots read-only under them
 */
@Component({
  selector: 'app-blackbox-world-area',
  templateUrl: './blackbox-world-area.component.html',
  styleUrls: ['./blackbox-world-area.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatTooltip, CompactFieldsComponent],
})
export class BlackBoxWorldAreaComponent implements OnChanges {
  @Input() resourceId?: string;
  @Input() resourceSchema?: BlockSchema;
  @Input() data?: BlockData;
  // the chunk
  @Input() splineIndex = 0;
  @Input() disabled?: boolean;
  @Input() layout?: TrackLayout | null;

  chunk: BlackBoxWorldChunkInfo | null = null;
  kind = '';
  visibleNames: string[] = [];
  sectionResource: Resource | null = null;
  // the fields of its streaming record shown (the name: the section's title; NFSU's, NFSU2's and NFSMW's records), the
  // run time slots of the record's game apart
  private readonly recordFields = [
    'number',
    'center',
    'radius',
    'offset',
    'size',
    'size2',
    'size3',
    'unk1',
    'unk2',
    'hash',
  ];
  sectionFields: string[] = [];
  runTimeFields: string[] = [];

  private readonly main = inject(MainService);
  private readonly cdr = inject(ChangeDetectorRef);
  private token = 0;

  ngOnChanges(): void {
    const extra = this.layout?.extra as BlackBoxLayoutExtra | undefined;
    const chunks = extra?.world.chunks || [];
    this.chunk = chunks[this.splineIndex] || null;
    this.kind = this.chunk && extra ? blackBoxSectionKind(this.chunk, extra.world, this.splineIndex) : '';
    this.visibleNames = (this.chunk?.visible || []).map(k => chunks[k]?.name || `${k}`);
    this.loadSectionRecord();
  }

  // the record of the streaming sections table, its chunk loaded (the GUI gets unloaded chunks as stubs)
  private async loadSectionRecord() {
    const token = ++this.token;
    const game = (this.layout?.extra as BlackBoxLayoutExtra | undefined)?.world.game || 'nfsu2';
    const table = (this.data?.['chunks'] || []).findIndex(
      (x: any) => x?.data?.chunk_id === STREAMING_SECTIONS_CHUNKS[game],
    );
    const { chunk, resourceId, data, resourceSchema } = this;
    let resource: Resource | null = null;
    if (chunk && table >= 0 && resourceId && data && resourceSchema) {
      const path = `chunks/${table}/data/sections/${chunk.section}`;
      try {
        await ensureDataPath(this.main, resourceId, data, path);
        resource = dataPathResource(resourceId, data, resourceSchema, path);
      } catch (err) {
        console.warn('Could not load the streaming sections table', err);
      }
    }
    if (token === this.token) {
      this.sectionResource = resource;
      this.runTimeFields = runTimeFieldNames(resource?.schema);
      this.sectionFields = this.recordFields.filter(x => !this.runTimeFields.includes(x));
      this.cdr.markForCheck();
    }
  }

  get position(): string {
    return this.chunk ? this.chunk.position.map(x => x.toFixed(1)).join(', ') : '';
  }
}

// What a section (chunk `k` of a world) is (resources/blackbox/maps/nfsu.py `NfsuStreamingSection`,
// `Nfsu2StreamingSection`, `NfsmwStreamingSection`): drivable (with a boundary and visible list: A..T, number % 100 in
// 1..9 of NFSU, 20..39 of NFSU2 with its props scenery, 40..79 of NFSMW), Z always drawn (NFSU: Z0 and those the race
// loads; the city's Z1..Z17 the barriers of a race each), NFSU2's extras and panoramas (number % 100 from 40), the
// others props (NFSU's X99 holding those of 85 numbers)
export function blackBoxSectionKind(chunk: BlackBoxWorldChunkInfo, world: BlackBoxWorldLayout, k: number): string {
  if (chunk.drivable) {
    return 'Drivable section';
  }
  if (Math.floor(chunk.number / 100) === 26) {
    if (world.game === 'nfsu' && chunk.number !== 2600) {
      return world.always.includes(k) ? 'Always drawn (Z), loaded by the race' : 'Z section of other races, not loaded';
    }
    return 'Always drawn (Z)';
  }
  if (chunk.holder) {
    return `Props section, held by ${chunk.holder} (always loaded)`;
  }
  if (world.game === 'nfsu2' && chunk.number % 100 >= 40) {
    return 'Extras and panoramas';
  }
  return 'Props section';
}
