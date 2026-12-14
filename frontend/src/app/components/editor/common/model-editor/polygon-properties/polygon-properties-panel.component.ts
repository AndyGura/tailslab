import { ChangeDetectionStrategy, Component, EventEmitter, Input, Output } from '@angular/core';
import { MatIcon } from '@angular/material/icon';
import { MatTooltip } from '@angular/material/tooltip';
import { Resource } from '../../../types';
import { CompactFieldsComponent } from '../../compact-fields/compact-fields.component';
import { PolygonFlag, PolygonUv, TextureImage } from './polygon-properties';

/**
 * The layout of a format's polygon properties (`PolygonPropertiesBase`) in the model editor's sidebar: a section of
 * the selected polygons (title, information lines, the format's properties projected in, its checkboxes), the
 * texture of one polygon with its corners on it (corners with texture coordinates of the data are dragged on it or
 * typed), the format's other sections (`[sections]` content), the fields of one polygon
 */
@Component({
  selector: 'app-polygon-properties-panel',
  templateUrl: './polygon-properties-panel.component.html',
  styleUrls: ['./polygon-properties-panel.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatIcon, MatTooltip, CompactFieldsComponent],
})
export class PolygonPropertiesPanelComponent {
  @Input() title = '';
  @Input() info: string[] = [];
  @Input() flags: PolygonFlag[] = [];
  @Input() texture: TextureImage | null = null;
  @Input() uvs: PolygonUv[] = [];
  // under the texture: how its corners are mapped
  @Input() uvHint = '';
  // decimals of the texture coordinates in texels the data holds (dragged and typed values are rounded to them): 0
  // for whole texels
  @Input() uvDecimals = 0;
  @Input() fieldsResource: Resource | null = null;
  @Input() disabled?: boolean;

  @Output() flagChange = new EventEmitter<{ key: string; on: boolean }>();

  // the flag asked for; the box shows what the data holds, ticked once the change is made (an edit refused or waiting,
  // texture coordinates added once the bitmap is loaded, leaves it as it was)
  setFlag(flag: PolygonFlag, input: HTMLInputElement) {
    this.flagChange.emit({ key: flag.key, on: input.checked });
    input.checked = flag.state === true;
    input.indeterminate = flag.state === null;
  }
  @Output() uvChange = new EventEmitter<{ corner: number; u: number; v: number }>();

  // the corner being dragged on the texture and where it is
  dragCorner: number | null = null;
  dragUv: [number, number] | null = null;

  get editableUvs(): boolean {
    return this.uvs.some(uv => uv.editable);
  }

  // the corners, the dragged one where it is
  get shownUvs(): PolygonUv[] {
    return this.uvs.map((uv, k) =>
      this.dragCorner === k && this.dragUv ? { ...uv, u: this.dragUv[0], v: this.dragUv[1] } : uv,
    );
  }

  get uvPoints(): string {
    return this.shownUvs.map(uv => `${uv.u},${uv.v}`).join(' ');
  }

  get handleRadius(): number {
    return this.texture ? Math.max(this.texture.width, this.texture.height) * 0.035 : 1;
  }

  // the texture with room around it for the corner handles
  get uvViewBox(): string {
    const pad = this.handleRadius * 1.3;
    return `${-pad} ${-pad} ${this.texture!.width + 2 * pad} ${this.texture!.height + 2 * pad}`;
  }

  // the step of the U / V inputs
  get uvStep(): number {
    return 10 ** -this.uvDecimals;
  }

  setUv(corner: number, u: number, v: number) {
    const uv = this.uvs[corner];
    [u, v] = [this.roundUv(u), this.roundUv(v)];
    if (uv?.editable && (u !== uv.u || v !== uv.v)) {
      this.uvChange.emit({ corner, u, v });
    }
  }

  private roundUv(texels: number): number {
    const scale = 10 ** this.uvDecimals;
    return Math.round(texels * scale) / scale;
  }

  startDrag(corner: number, e: PointerEvent) {
    if (this.disabled || !this.uvs[corner]?.editable) {
      return;
    }
    e.preventDefault();
    (e.target as Element).setPointerCapture(e.pointerId);
    this.dragCorner = corner;
    this.dragUv = [this.uvs[corner].u, this.uvs[corner].v];
  }

  drag(e: PointerEvent, svg: Element) {
    if (this.dragCorner === null || !this.texture) {
      return;
    }
    // screen -> viewBox units (texels)
    const matrix = (svg as SVGGraphicsElement).getScreenCTM()?.inverse();
    if (!matrix) {
      return;
    }
    const point = new DOMPoint(e.clientX, e.clientY).matrixTransform(matrix);
    this.dragUv = [
      this.roundUv(Math.min(Math.max(point.x, 0), this.texture.width)),
      this.roundUv(Math.min(Math.max(point.y, 0), this.texture.height)),
    ];
  }

  endDrag() {
    if (this.dragCorner === null || !this.dragUv) {
      return;
    }
    const [corner, [u, v]] = [this.dragCorner, this.dragUv];
    this.dragCorner = null;
    this.dragUv = null;
    this.setUv(corner, u, v);
  }
}
