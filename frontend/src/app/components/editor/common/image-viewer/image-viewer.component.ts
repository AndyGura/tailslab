import {
  AfterViewInit,
  ChangeDetectionStrategy,
  ChangeDetectorRef,
  Component,
  ElementRef,
  EventEmitter,
  inject,
  Input,
  NgZone,
  OnDestroy,
  Output,
  ViewChild,
} from '@angular/core';
import { BehaviorSubject, debounceTime, filter, Subject, takeUntil } from 'rxjs';
import { MainService } from '../../../../services/main.service';
import { ChangesService } from '../../../../services/changes.service';
import { BlockData, BlockSchema } from '../../types';
import { MatLabel } from '@angular/material/select';
import { MatTooltip } from '@angular/material/tooltip';
import { MatIconButton, MatButton } from '@angular/material/button';
import { MatIcon } from '@angular/material/icon';
import { MatSlider, MatSliderThumb } from '@angular/material/slider';
import { FormsModule } from '@angular/forms';
import { MatProgressSpinner } from '@angular/material/progress-spinner';
import { BlockActionsComponent } from '../block-actions/block-actions.component';
import { AsyncPipe } from '@angular/common';
import { isIdWithin } from '../../../../utils/join-id';

// A point drawn over the main image, in image pixels from its top left corner
export interface ImageMarker {
  x: number;
  y: number;
  label: string;
  title?: string;
}

// A horizontal line drawn over the main image, at an image pixel row
export interface ImageRowLine {
  y: number;
  label: string;
}

// A group of markers (and row lines) the viewer's toolbar shows or hides. Markers of an `editable` overlay can be
// dragged: `markerMoved` tells the new pixel when one is dropped
export interface ImageOverlay {
  name: string;
  icon: string;
  markers: ImageMarker[];
  lines?: ImageRowLine[];
  editable?: boolean;
}

export interface ImageMarkerMove {
  overlay: string;
  index: number;
  x: number;
  y: number;
}

@Component({
  selector: 'app-image-viewer',
  templateUrl: './image-viewer.component.html',
  styleUrls: ['./image-viewer.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    MatLabel,
    MatTooltip,
    MatIconButton,
    MatIcon,
    MatSlider,
    MatSliderThumb,
    FormsModule,
    MatButton,
    MatProgressSpinner,
    BlockActionsComponent,
    AsyncPipe,
  ],
})
export class ImageViewerComponent implements AfterViewInit, OnDestroy {
  private readonly mainService = inject(MainService);
  private readonly changes = inject(ChangesService);
  private readonly cdr = inject(ChangeDetectorRef);
  private readonly ngZone = inject(NgZone);

  private _resourceId?: string;
  @Input()
  get resourceId(): string | undefined {
    return this._resourceId;
  }
  set resourceId(value: string | undefined) {
    if (this._resourceId === value) return;
    this._resourceId = value;
    this.imageNeedsUpdate$.next();
  }
  @Input() hideBlockActions = false;
  @Input() resourceName?: string;
  private _resourceData?: BlockData;
  @Input()
  get resourceData(): BlockData | undefined {
    return this._resourceData;
  }
  set resourceData(value: BlockData | undefined) {
    if (this._resourceData === value) return;
    this._resourceData = value;
    this.imageNeedsUpdate$.next();
  }
  @Input() resourceSchema?: BlockSchema;
  @Input() height = 'calc(60vh)';
  @Input() resourceDescription?: string;
  @Input() hideName = false;
  @Input() hideCustomActions = false;

  @Input() customStats?: { label: string; value: string }[];
  @Input() overlays: ImageOverlay[] = [];
  hiddenOverlays = new Set<string>();
  @Output() markerMoved = new EventEmitter<ImageMarkerMove>();
  // the marker being dragged and its pixel so far
  dragged: { overlay: string; index: number; x: number; y: number } | null = null;

  markerPosition(overlay: ImageOverlay, index: number): { x: number; y: number } {
    const d = this.dragged;
    if (d && d.overlay === overlay.name && d.index === index) return d;
    return overlay.markers[index];
  }

  startMarkerDrag(event: MouseEvent, overlay: ImageOverlay, index: number) {
    if (!overlay.editable || event.button !== 0) return;
    event.preventDefault();
    event.stopPropagation();
    const marker = overlay.markers[index];
    this.dragged = { overlay: overlay.name, index, x: marker.x, y: marker.y };
    const img = this.imageContainer?.nativeElement.querySelector('.image-frame img') as HTMLImageElement | null;
    const move = (e: MouseEvent) => {
      if (!this.dragged || !img || !this.imageWidth || !this.imageHeight) return;
      const rect = img.getBoundingClientRect();
      const scale = this.zoom / 100;
      this.dragged = {
        ...this.dragged,
        x: Math.min(this.imageWidth - 1, Math.max(0, Math.floor((e.clientX - rect.left) / scale))),
        y: Math.min(this.imageHeight - 1, Math.max(0, Math.floor((e.clientY - rect.top) / scale))),
      };
      this.cdr.markForCheck();
    };
    const up = () => {
      document.removeEventListener('mousemove', move);
      document.removeEventListener('mouseup', up);
      const d = this.dragged;
      this.dragged = null;
      this.cdr.markForCheck();
      if (d && (d.x !== marker.x || d.y !== marker.y)) {
        this.markerMoved.emit(d);
      }
    };
    document.addEventListener('mousemove', move);
    document.addEventListener('mouseup', up);
  }

  overlayCount(overlay: ImageOverlay): number {
    return overlay.markers.length + (overlay.lines?.length ?? 0);
  }

  // background behind the image: the checkerboard hides white and alpha-only (4Bit) sprites. One for all viewers
  static background: 'checker' | 'black' | 'white' = ImageViewerComponent.storedBackground();

  private static storedBackground(): 'checker' | 'black' | 'white' {
    try {
      const stored = localStorage.getItem('imageViewerBackground');
      return stored === 'black' || stored === 'white' ? stored : 'checker';
    } catch {
      return 'checker';
    }
  }

  get background() {
    return ImageViewerComponent.background;
  }

  cycleBackground() {
    const order = ['checker', 'black', 'white'] as const;
    ImageViewerComponent.background = order[(order.indexOf(ImageViewerComponent.background) + 1) % order.length];
    try {
      localStorage.setItem('imageViewerBackground', ImageViewerComponent.background);
    } catch {}
    this.cdr.markForCheck();
  }

  // the image this viewer shows: an edit of it re-renders it, keeping zoom and scroll when the size stays
  private loadedResourceId: string | undefined;
  private keptView: { width: number; height: number; zoom: number; left: number; top: number } | null = null;

  public imageNeedsUpdate$ = new Subject<void>();
  imageUrl$: BehaviorSubject<string | null> = new BehaviorSubject<string | null>(null);
  loading$: BehaviorSubject<boolean> = new BehaviorSubject<boolean>(false);
  imageWidth?: number;
  imageHeight?: number;

  mainImageUrl: string | null = null;
  mipmaps: { level: number; url: string }[] = [];
  currentMipmapLevel: number | null = null;

  @ViewChild('imageContainer') imageContainer?: ElementRef<HTMLDivElement>;

  private readonly destroyed$: Subject<void> = new Subject<void>();
  zoom = 100;

  isPanning = false;
  startX = 0;
  startY = 0;
  startScrollLeft = 0;
  startScrollTop = 0;

  get sliderValue(): number {
    return Math.log2(this.zoom / 100);
  }

  set sliderValue(value: number) {
    const oldZoom = this.zoom;
    this.zoom = Math.round(Math.pow(2, value) * 100);
    if (this.imageContainer) {
      const container = this.imageContainer.nativeElement;
      this.applyZoomAtAnchorDirect(this.zoom / oldZoom, container.clientWidth / 2, container.clientHeight / 2);
    } else {
      this.cdr.markForCheck();
    }
  }

  // markers keep their size on screen at any zoom
  get markerScale(): number {
    return 100 / this.zoom;
  }

  get showMarkers(): boolean {
    return this.overlays.length > 0 && this.currentMipmapLevel === null && !!this.imageWidth && !!this.imageHeight;
  }

  toggleOverlay(name: string) {
    if (!this.hiddenOverlays.delete(name)) {
      this.hiddenOverlays.add(name);
    }
    this.cdr.markForCheck();
  }

  minZoomLog = Math.log2(10 / 100);
  maxZoomLog = Math.log2(1500 / 100);

  minZoom = 10;
  maxZoom = 1500;

  // a fit asked for while the viewer had no size
  private fitPending = false;
  private resizeObserver?: ResizeObserver;

  ngAfterViewInit() {
    this.imageNeedsUpdate$.pipe(takeUntil(this.destroyed$), debounceTime(20)).subscribe(() => {
      this.reload();
    });
    if (this.imageContainer && typeof ResizeObserver !== 'undefined') {
      this.resizeObserver = new ResizeObserver(() => {
        if (this.fitPending) this.ngZone.run(() => this.fitZoom());
      });
      this.resizeObserver.observe(this.imageContainer.nativeElement);
    }
    this.changes.change$
      .pipe(
        takeUntil(this.destroyed$),
        filter(x => !!this.resourceId && isIdWithin(x, this.resourceId)),
      )
      .subscribe(() => {
        this.imageNeedsUpdate$.next();
      });
    this.imageNeedsUpdate$.next();
  }

  ngOnDestroy(): void {
    this.resizeObserver?.disconnect();
    this.destroyed$.next();
    this.destroyed$.complete();
    this.imageNeedsUpdate$.complete();
  }

  reload() {
    const sameImage =
      !!this.resourceId && this.resourceId === this.loadedResourceId && !!this.imageWidth && !!this.imageHeight;
    const container = this.imageContainer?.nativeElement;
    this.keptView =
      sameImage && container && this.currentMipmapLevel === null
        ? {
            width: this.imageWidth!,
            height: this.imageHeight!,
            zoom: this.zoom,
            left: container.scrollLeft,
            top: container.scrollTop,
          }
        : null;
    if (!this.keptView) {
      this.imageUrl$.next(null);
      this.imageWidth = undefined;
      this.imageHeight = undefined;
    }
    this.mainImageUrl = null;
    this.mipmaps = [];
    this.currentMipmapLevel = null;
    this.loadedResourceId = this.resourceId;
    if (this.resourceId) {
      if (!this.keptView) {
        setTimeout(() => this.fitZoom(), 0);
      }
      this.loading$.next(true);
      this.mainService.api
        .serializeResource(this.resourceId, null, {
          images__save_mipmaps: true,
          images__save_embedded_palette: false,
          images__save_texts: false,
        })
        .then(paths => {
          const mipmapRegex = /_mm_(\d+)\.png$/;
          this.mipmaps = paths
            .filter(x => mipmapRegex.test(x))
            .map(x => {
              const res = mipmapRegex.exec(x)!;
              return { level: parseInt(res[1]), url: x };
            })
            .sort((a, b) => a.level - b.level);
          let url = paths.find(x => !mipmapRegex.test(x) && x.endsWith('.png'));
          if (!url) {
            this.mainImageUrl = null;
            this.imageUrl$.next(null);
          } else {
            this.mainImageUrl = url + '?ts=' + Date.now();
            this.imageUrl$.next(this.mainImageUrl);
          }
        })
        .catch(() => this.imageUrl$.next(null))
        .finally(() => {
          this.loading$.next(false);
          this.cdr.markForCheck();
        });
    }
  }

  setMipmapLevel(level: number | null) {
    this.currentMipmapLevel = level;
    if (level === null) {
      this.imageUrl$.next(this.mainImageUrl);
    } else {
      const mipmap = this.mipmaps.find(m => m.level === level);
      if (mipmap) {
        this.imageUrl$.next(mipmap.url + '?ts=' + Date.now());
      }
    }
    this.cdr.markForCheck();
  }

  onImageLoad(event: Event) {
    const img = event.target as HTMLImageElement;
    this.imageWidth = img.naturalWidth;
    this.imageHeight = img.naturalHeight;
    const view = this.keptView;
    this.keptView = null;
    if (view && view.width === this.imageWidth && view.height === this.imageHeight && this.imageContainer) {
      this.zoom = view.zoom;
      this.cdr.markForCheck();
      const container = this.imageContainer.nativeElement;
      requestAnimationFrame(() => {
        container.scrollLeft = view.left;
        container.scrollTop = view.top;
      });
      return;
    }
    this.fitZoom();
    this.cdr.markForCheck();
  }

  zoomIn() {
    if (!this.imageContainer) {
      if (this.zoom < this.maxZoom) {
        this.zoom = Math.min(Math.ceil(this.zoom * 1.2), this.maxZoom);
        this.cdr.markForCheck();
      }
      return;
    }
    const container = this.imageContainer.nativeElement;
    this.applyZoomAtAnchor('in', container.clientWidth / 2, container.clientHeight / 2);
  }

  zoomOut() {
    if (!this.imageContainer) {
      if (this.zoom > this.minZoom) {
        this.zoom = Math.max(Math.floor(this.zoom / 1.2), this.minZoom);
        this.cdr.markForCheck();
      }
      return;
    }
    const container = this.imageContainer.nativeElement;
    this.applyZoomAtAnchor('out', container.clientWidth / 2, container.clientHeight / 2);
  }

  onWheel(event: WheelEvent) {
    if (!this.imageContainer) return;
    const container = this.imageContainer.nativeElement;
    const rect = container.getBoundingClientRect();
    const anchorX = event.clientX - rect.left;
    const anchorY = event.clientY - rect.top;
    this.applyZoomAtAnchor(event.deltaY < 0 ? 'in' : 'out', anchorX, anchorY);
    event.preventDefault();
  }

  private applyZoomAtAnchor(direction: 'in' | 'out', anchorX: number, anchorY: number) {
    const oldZoom = this.zoom;
    if (direction === 'in') {
      if (this.zoom < this.maxZoom) {
        this.zoom = Math.min(Math.ceil(this.zoom * 1.2), this.maxZoom);
      } else {
        return;
      }
    } else {
      if (this.zoom > this.minZoom) {
        this.zoom = Math.max(Math.floor(this.zoom / 1.2), this.minZoom);
      } else {
        return;
      }
    }
    this.applyZoomAtAnchorDirect(this.zoom / oldZoom, anchorX, anchorY);
  }

  private applyZoomAtAnchorDirect(zoomRatio: number, anchorX: number, anchorY: number) {
    if (!this.imageContainer || !this.resourceData) return;

    const container = this.imageContainer.nativeElement;
    const imgElement = container.querySelector('img, .image-placeholder');
    if (!imgElement) return;

    const scrollLeft = container.scrollLeft;
    const scrollTop = container.scrollTop;

    const imgRect = imgElement.getBoundingClientRect();
    const containerRect = container.getBoundingClientRect();

    const relativeX = anchorX + scrollLeft - (imgRect.left - containerRect.left + scrollLeft);
    const relativeY = anchorY + scrollTop - (imgRect.top - containerRect.top + scrollTop);

    const newRelativeX = relativeX * zoomRatio;
    const newRelativeY = relativeY * zoomRatio;

    this.cdr.markForCheck();

    requestAnimationFrame(() => {
      const newImgRect = imgElement.getBoundingClientRect();
      const newContainerRect = container.getBoundingClientRect();

      const imgOffsetLeft = newImgRect.left - newContainerRect.left + container.scrollLeft;
      const imgOffsetTop = newImgRect.top - newContainerRect.top + container.scrollTop;

      container.scrollLeft = newRelativeX + imgOffsetLeft - anchorX;
      container.scrollTop = newRelativeY + imgOffsetTop - anchorY;
    });
  }

  onMouseDown(event: MouseEvent) {
    if (!this.imageContainer) return;
    this.isPanning = true;
    this.startX = event.pageX - this.imageContainer.nativeElement.offsetLeft;
    this.startY = event.pageY - this.imageContainer.nativeElement.offsetTop;
    this.startScrollLeft = this.imageContainer.nativeElement.scrollLeft;
    this.startScrollTop = this.imageContainer.nativeElement.scrollTop;
    this.cdr.markForCheck();
  }

  onMouseMove(event: MouseEvent) {
    if (!this.isPanning || !this.imageContainer) return;
    event.preventDefault();
    const x = event.pageX - this.imageContainer.nativeElement.offsetLeft;
    const y = event.pageY - this.imageContainer.nativeElement.offsetTop;
    const walkX = x - this.startX;
    const walkY = y - this.startY;
    this.imageContainer.nativeElement.scrollLeft = this.startScrollLeft - walkX;
    this.imageContainer.nativeElement.scrollTop = this.startScrollTop - walkY;
  }

  onMouseUp() {
    this.isPanning = false;
    this.cdr.markForCheck();
  }

  onMouseLeave() {
    this.isPanning = false;
    this.cdr.markForCheck();
  }

  resetZoom() {
    this.zoom = 100;
    this.cdr.markForCheck();
  }

  fitZoom() {
    if (this.imageWidth && this.imageHeight && this.imageContainer) {
      const container = this.imageContainer.nativeElement;
      const availableWidth = container.clientWidth - 32;
      const availableHeight = container.clientHeight - 32;
      if (availableWidth <= 0 || availableHeight <= 0) {
        // hidden (a tab not shown yet, as the FFN Bitmap tab): fitted once the viewer gets its size
        this.fitPending = true;
        return;
      }
      this.fitPending = false;
      const zoomX = availableWidth / this.imageWidth;
      const zoomY = availableHeight / this.imageHeight;
      const idealZoom = Math.min(zoomX, zoomY);

      this.zoom = Math.min(this.maxZoom, Math.max(this.minZoom, Math.floor(idealZoom * 100)));
      this.cdr.markForCheck();
    }
  }
}
