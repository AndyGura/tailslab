import { ChangeDetectionStrategy, ChangeDetectorRef, Component, inject, Input, OnChanges } from '@angular/core';
import { MatTooltip } from '@angular/material/tooltip';
import { BlockData, BlockSchema, Resource } from '../../../types';
import { CompactFieldsComponent } from '../../../common/compact-fields/compact-fields.component';
import { dataPathResource, ensureDataPath } from '../../../common/spatial-edit/spatial-edit.types';
import { MainService } from '../../../../../services/main.service';
import { TrackLayout } from '../track-map-adapters';
import { NfsmwLayoutExtra } from '../nfsmw-world';
import { NfsmwWorldChunkInfo } from '../../../../../../nfs-three-lib/nfsmw-world-map-entity';

// the streaming sections table of the location bundle (`NfsmwStreamingSections`)
const STREAMING_SECTIONS_CHUNK = 0x34110;

/**
 * The area of an NFSMW world (the selected chunk: a section holding sceneries): its kind, objects, node, the sections
 * of its visible list, its boundary, and its record of the streaming sections table (`NfsmwStreamingSection`: where
 * the stream file holds it, its centre and radius), a value typed one change of the location bundle
 */
@Component({
  selector: 'app-nfsmw-world-area',
  templateUrl: './nfsmw-world-area.component.html',
  styleUrls: ['./nfsmw-world-area.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatTooltip, CompactFieldsComponent],
})
export class NfsmwWorldAreaComponent implements OnChanges {
  @Input() resourceId?: string;
  @Input() resourceSchema?: BlockSchema;
  @Input() data?: BlockData;
  // the chunk
  @Input() splineIndex = 0;
  @Input() disabled?: boolean;
  @Input() layout?: TrackLayout | null;

  chunk: NfsmwWorldChunkInfo | null = null;
  kind = '';
  visibleNames: string[] = [];
  sectionResource: Resource | null = null;
  // the fields of its streaming record shown (the name: the section's title; the run time slots left out)
  readonly sectionFields = ['number', 'center', 'radius', 'offset', 'size', 'size2', 'size3', 'unk1', 'unk2'];

  private readonly main = inject(MainService);
  private readonly cdr = inject(ChangeDetectorRef);
  private token = 0;

  ngOnChanges(): void {
    const extra = this.layout?.extra as NfsmwLayoutExtra | undefined;
    const chunks = extra?.world.chunks || [];
    this.chunk = chunks[this.splineIndex] || null;
    this.kind = this.chunk ? nfsmwSectionKind(this.chunk) : '';
    this.visibleNames = (this.chunk?.visible || []).map(k => chunks[k]?.name || `${k}`);
    this.loadSectionRecord();
  }

  // the record of the streaming sections table, its chunk loaded (the GUI gets unloaded chunks as stubs)
  private async loadSectionRecord() {
    const token = ++this.token;
    const table = (this.data?.['chunks'] || []).findIndex((x: any) => x?.data?.chunk_id === STREAMING_SECTIONS_CHUNK);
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
      this.cdr.markForCheck();
    }
  }

  get position(): string {
    return this.chunk ? this.chunk.position.map(x => x.toFixed(1)).join(', ') : '';
  }
}

// What a section is (resources/blackbox/maps/nfsu.py `NfsmwStreamingSection`): A..T 40..79 drivable (terrain, roads,
// its props scenery number - 40), Z always drawn, the others props
export function nfsmwSectionKind(chunk: NfsmwWorldChunkInfo): string {
  if (chunk.drivable) {
    return 'Drivable section';
  }
  if (Math.floor(chunk.number / 100) === 26) {
    return 'Always drawn (Z)';
  }
  return 'Props section';
}
