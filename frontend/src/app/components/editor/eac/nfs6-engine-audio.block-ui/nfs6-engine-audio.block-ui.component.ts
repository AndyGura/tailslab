import { ChangeDetectionStrategy, Component } from '@angular/core';
import {
  CurveAxis,
  CurveMarker,
  CurveSeries,
  CurveSeriesChange,
  CurveEditorComponent,
} from '../../common/curve-editor/curve-editor.component';
import { CarSpecEditorBase, GEAR_COLORS } from '../player-car-physics.block-ui/car-specs';
import { MatTooltip } from '@angular/material/tooltip';
import { BlockActionsComponent } from '../../common/block-actions/block-actions.component';
import { CompoundBlockUiComponent } from '../../library/compound.block-ui/compound.block-ui.component';

// CRDl layout (Nfs6EngineAudioTable, resources/eac/nfs6_car_specs.py): the offsets at 0x128 / 0x148 count from their
// own entry, the tables start at 0x168, 512 bytes each
export const CRDL_TABLES_OFFSET = 0x168;
export const CRDL_TABLE_SIZE = 0x200;
// the volume-table entries the game reads: 32 + soundIndex x 408 / 128 for soundIndex 0..127 (0x51d224; the sound
// index of EngineAudio_RpmIndex 0x435430: 0 at MinRPM, 127 at RedLine), so 32 at MinRPM .. 436 at RedLine
export const crdlVolumeEntry = (soundIndex: number) => 32 + ((soundIndex * 0x198) >> 7);
export const CRDL_FIRST_READ_ENTRY = crdlVolumeEntry(0);
export const CRDL_LAST_READ_ENTRY = crdlVolumeEntry(127);

export const crdlTableIndex = (kind: 'volume' | 'pitch', slot: number, offset: number): number | null => {
  if (!offset) return null;
  const pos = (kind === 'volume' ? 0x128 : 0x148) + 4 * slot + offset - CRDL_TABLES_OFFSET;
  return pos >= 0 && pos % CRDL_TABLE_SIZE === 0 ? pos / CRDL_TABLE_SIZE : null;
};

export type CrdlSlot = { slot: number; patch: number; volumeTable: number | null; pitchTable: number | null };

// Engine sound tables of NFS HP2 PC (audio/sfx/cartable.viv items engine.ctb / engine.ltb / engine.rpm...): per slot
// its engine sample, its volume by table entry (32 = MinRPM .. 436 = RedLine) and its pitch table (not read by the
// game), editable charts
@Component({
  selector: 'app-nfs6-engine-audio-block-ui',
  templateUrl: './nfs6-engine-audio.block-ui.component.html',
  styleUrls: ['../player-car-physics.block-ui/player-car-physics.block-ui.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatTooltip, BlockActionsComponent, CurveEditorComponent, CompoundBlockUiComponent],
})
export class Nfs6EngineAudioBlockUiComponent extends CarSpecEditorBase {
  slots: CrdlSlot[] = [];
  volumeSeries: CurveSeries[] = [];
  pitchSeries: CurveSeries[] = [];
  readonly entryAxis: CurveAxis = { label: 'Volume table entry (32 = MinRPM, 436 = RedLine)', min: 0, max: 511 };
  readonly pitchEntryAxis: CurveAxis = { label: 'Table entry', min: 0, max: 511 };
  readonly volumeAxis: CurveAxis = { label: 'Volume (0..127)', min: 0, max: 127 };
  readonly pitchAxis: CurveAxis = { label: 'Value', min: 0, max: 127 };
  readonly readMarkers: CurveMarker[] = [
    { id: 'MinRPM', value: CRDL_FIRST_READ_ENTRY, label: 'MinRPM', color: '#009688' },
    { id: 'RedLine', value: CRDL_LAST_READ_ENTRY, label: 'RedLine', color: '#f44336' },
  ];

  protected refresh() {
    const d: any = this.resourceData || {};
    const slots: CrdlSlot[] = [];
    for (let i = 0; i < 8; i++) {
      const patch = d.slots?.[i] ?? -1;
      if (patch < 0) continue;
      slots.push({
        slot: i,
        patch,
        volumeTable: crdlTableIndex('volume', i, d.volume_table_offsets?.[i] ?? 0),
        pitchTable: crdlTableIndex('pitch', i, d.pitch_table_offsets?.[i] ?? 0),
      });
    }
    this.slots = slots;
    const series = (kind: 'volume' | 'pitch'): CurveSeries[] =>
      slots
        .map(s => ({ s, table: kind === 'volume' ? s.volumeTable : s.pitchTable }))
        .filter(x => x.table !== null && d.tables?.[x.table!])
        .map(({ s, table }) => ({
          id: `${table}`,
          label: `Slot ${s.slot} (patch ${s.patch})`,
          color: GEAR_COLORS[s.slot % GEAR_COLORS.length],
          points: (d.tables[table!] as number[]).map((y, x) => ({ x, y })),
          editable: 'y',
          y: { min: -128, max: 127, step: 1 },
        }));
    this.volumeSeries = series('volume');
    this.pitchSeries = series('pitch');
  }

  onTableChange(change: CurveSeriesChange) {
    const table = parseInt(change.seriesId, 10);
    const old: number[] = this.resourceData?.['tables']?.[table] || [];
    const next = old.map((v, i) =>
      change.changed.includes(i) ? Math.max(-128, Math.min(127, Math.round(change.points[i].y))) : v,
    );
    this.setValue(['tables', table], next);
  }
}
