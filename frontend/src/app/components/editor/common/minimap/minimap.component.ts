import {
  AfterViewInit,
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  EventEmitter,
  Input,
  OnDestroy,
  Output,
} from '@angular/core';
import { BehaviorSubject, combineLatest, fromEvent, Subject } from 'rxjs';
import { takeUntil } from 'rxjs/operators';
import { Pnt2, Pnt3, Point2, Point3 } from '@gg-web-engine/core';
import { AsyncPipe } from '@angular/common';
import { MatIcon } from '@angular/material/icon';
import { MatTooltip } from '@angular/material/tooltip';

type Projection = 'x' | 'nx' | 'y' | 'ny' | 'z' | 'nz';

// A road drawn besides the main spline: alternative routes, branches, roads of junctions
export interface MinimapRoad {
  points: Point3[];
  closed: boolean;
}

// length of the camera's look direction line, px
const DIRECTION_LENGTH = 16;

// the road toggle as it was last switched, for the maps opened after it (this session)
let snapToRoadsDefault = false;

/**
 * The map of a track seen from above, in a 3D editor's sidebar: the road spline, the other roads, the selected area
 * (`highlight`, `marker`) and the camera (`pointer`, looking along `pointerDirection`). The track keeps its shape (one
 * scale for both axes). A click on the map picks the nearest spline point (`splinePick`, also while dragging along);
 * dragging the camera moves it (`pointerChange`), along the nearest road while the road toggle (in the map's corner) is
 * on or Shift is held
 */
@Component({
  selector: 'app-minimap',
  templateUrl: './minimap.component.html',
  styleUrls: ['./minimap.component.scss'],
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [AsyncPipe, MatIcon, MatTooltip],
})
export class MinimapComponent implements AfterViewInit, OnDestroy {
  _roadSpline$: BehaviorSubject<Point3[]> = new BehaviorSubject<Point3[]>([]);
  _roads$: BehaviorSubject<MinimapRoad[]> = new BehaviorSubject<MinimapRoad[]>([]);
  _pointer$: BehaviorSubject<Point3 | null> = new BehaviorSubject<Point3 | null>(null);
  _pointerDirection$: BehaviorSubject<Point3 | null> = new BehaviorSubject<Point3 | null>(null);
  _highlight$: BehaviorSubject<Point3[]> = new BehaviorSubject<Point3[]>([]);
  _marker$: BehaviorSubject<Point3 | null> = new BehaviorSubject<Point3 | null>(null);
  _projection$: BehaviorSubject<Projection> = new BehaviorSubject<Projection>('nz');

  // the polylines of the main spline (closing point included) and of the other roads, projected; with the 3D points
  private lines: { points: Point3[]; projected: Point2[] }[] = [];
  private splineProjected: Point2[] = [];

  @Input('roadSpline') set roadSpline(value: Point3[]) {
    this._roadSpline$.next(value);
  }

  // Other roads of the track, drawn thinner under the main spline. The camera snaps (road toggle, Shift) to them too
  @Input('roads') set roads(value: MinimapRoad[] | null) {
    this._roads$.next(value || []);
  }

  @Input('pointer') set pointer(value: Point3 | null) {
    this._pointer$.next(value);
  }

  // where the camera looks, a vector
  @Input() set pointerDirection(value: Point3 | null) {
    this._pointerDirection$.next(value);
  }

  // the selected part of the track (a chunk's spline points), drawn over it
  @Input() set highlight(value: Point3[] | null) {
    this._highlight$.next(value || []);
  }

  // the selected spline point
  @Input() set marker(value: Point3 | null) {
    this._marker$.next(value);
  }

  @Input('projection') set projection(value: Projection) {
    this._projection$.next(value);
  }

  _splineClosed$: BehaviorSubject<boolean> = new BehaviorSubject<boolean>(false);

  @Input('splineClosed') set splineClosed(value: boolean) {
    this._splineClosed$.next(value);
  }
  // Draw spline points as dots, without connecting them (e.g. chunk centers of a city instead of a road)
  _pointsOnly$: BehaviorSubject<boolean> = new BehaviorSubject<boolean>(false);

  @Input() set pointsOnly(value: boolean) {
    this._pointsOnly$.next(value);
  }

  get pointsOnly(): boolean {
    return this._pointsOnly$.value;
  }
  @Output() pointerChange = new EventEmitter<Point3>();
  // the index of the spline point picked on the map
  @Output() splinePick = new EventEmitter<number>();

  svgSize$: BehaviorSubject<Point2> = new BehaviorSubject({ x: 100, y: 100 });
  scalingSquare$: BehaviorSubject<{ x: number; y: number; width: number; height: number }> = new BehaviorSubject<{
    x: number;
    y: number;
    width: number;
    height: number;
  }>({ x: 0, y: 0, width: 100, height: 100 });
  mapPolyline$: BehaviorSubject<string> = new BehaviorSubject<string>('');
  mapRoadPolylines$: BehaviorSubject<string[]> = new BehaviorSubject<string[]>([]);
  mapPoints$: BehaviorSubject<Point2[]> = new BehaviorSubject<Point2[]>([]);
  mapHighlight$: BehaviorSubject<string> = new BehaviorSubject<string>('');
  mapMarker$: BehaviorSubject<Point2 | null> = new BehaviorSubject<Point2 | null>(null);
  mapPointer$: BehaviorSubject<Point2 | null> = new BehaviorSubject<Point2 | null>(null);
  // the end of the camera's direction line
  mapPointerLook$: BehaviorSubject<Point2 | null> = new BehaviorSubject<Point2 | null>(null);

  private isShiftPressed = false;
  // the road toggle: the camera dragged along the nearest road
  snapToRoads = snapToRoadsDefault;
  // whether there is a road to drag the camera along (the toggle shown)
  canSnap$: BehaviorSubject<boolean> = new BehaviorSubject<boolean>(false);

  private readonly destroyed$: Subject<void> = new Subject<void>();
  // dragging the camera, or picking spline points along the track
  private isDragging = false;
  private isPicking = false;

  constructor(private readonly ref: ElementRef) {}

  private projectionKeys(): ['x' | 'y' | 'z', 'x' | 'y' | 'z', 'x' | 'y' | 'z', boolean] {
    switch (this._projection$.getValue()) {
      case 'nz':
        return ['x', 'y', 'z', false];
      case 'z':
        return ['x', 'y', 'z', true];
      case 'ny':
        return ['x', 'z', 'y', false];
      case 'y':
        return ['x', 'z', 'y', true];
      case 'nx':
        return ['y', 'z', 'x', false];
      case 'x':
        return ['y', 'z', 'x', true];
    }
  }

  private unproject(point: Point2, z: number): Point3 {
    let [xKey, yKey, zKey, invert] = this.projectionKeys();
    let out = { x: 0, y: 0, z: 0 };
    out[xKey] = point.x;
    out[yKey] = invert ? -point.y : point.y;
    out[zKey] = invert ? -z : z;
    return out;
  }

  private projectionZ(point: Point3): number {
    let [_, __, zKey, invert] = this.projectionKeys();
    return invert ? -point[zKey] : point[zKey];
  }

  private project(point: Point3): Point2 {
    let [xKey, yKey, _, invertY] = this.projectionKeys();
    return { x: point[xKey], y: invertY ? -point[yKey] : point[yKey] };
  }

  // The scale of the map (the same for both axes) and the margins centring it in the svg
  private fit(): { scale: number; left: number; bottom: number } {
    const square = this.scalingSquare$.value;
    const size = this.svgSize$.value;
    const scale = Math.min(size.x / (square.width || 1), size.y / (square.height || 1));
    return {
      scale,
      left: (size.x - square.width * scale) / 2,
      bottom: (size.y - square.height * scale) / 2,
    };
  }

  // svg coordinates (y down) of a projected point
  private toSvg(p: Point2): Point2 {
    const square = this.scalingSquare$.value;
    const { scale, left, bottom } = this.fit();
    return { x: left + (p.x - square.x) * scale, y: this.svgSize$.value.y - bottom - (p.y - square.y) * scale };
  }

  private fromSvg(p: Point2): Point2 {
    const square = this.scalingSquare$.value;
    const { scale, left, bottom } = this.fit();
    return { x: (p.x - left) / scale + square.x, y: (this.svgSize$.value.y - bottom - p.y) / scale + square.y };
  }

  ngAfterViewInit() {
    fromEvent(window, 'keydown')
      .pipe(takeUntil(this.destroyed$))
      .subscribe(event => {
        if ((event as KeyboardEvent).key === 'Shift') {
          this.isShiftPressed = true;
        }
      });
    fromEvent(window, 'keyup')
      .pipe(takeUntil(this.destroyed$))
      .subscribe(event => {
        if ((event as KeyboardEvent).key === 'Shift') {
          this.isShiftPressed = false;
        }
      });
    combineLatest([this._roadSpline$, this._roads$, this._splineClosed$, this._pointsOnly$, this._projection$])
      .pipe(takeUntil(this.destroyed$))
      .subscribe(([roadSpline, roads, splineClosed, pointsOnly]) => {
        const closedPoints = (points: Point3[], closed: boolean) =>
          closed && points.length > 1 ? [...points, points[0]] : points;
        this.lines = [
          ...(pointsOnly ? [] : [closedPoints(roadSpline, splineClosed)]),
          ...roads.map(road => closedPoints(road.points, road.closed)),
        ].map(points => ({ points, projected: points.map(p => this.project(p)) }));
        this.canSnap$.next(this.lines.some(line => line.points.length > 1));
        this.splineProjected = roadSpline.map(p => this.project(p));
        const points = [...this.splineProjected, ...this.lines.flatMap(line => line.projected)];
        let minPoint: Point2 = { x: Number.MAX_SAFE_INTEGER, y: Number.MAX_SAFE_INTEGER };
        let maxPoint: Point2 = { x: Number.MIN_SAFE_INTEGER, y: Number.MIN_SAFE_INTEGER };
        points.forEach(p => {
          minPoint = { x: Math.min(minPoint.x, p.x), y: Math.min(minPoint.y, p.y) };
          maxPoint = { x: Math.max(maxPoint.x, p.x), y: Math.max(maxPoint.y, p.y) };
        });
        const size: Point2 = { x: maxPoint.x - minPoint.x, y: maxPoint.y - minPoint.y };
        // +10% margins
        this.scalingSquare$.next({
          x: minPoint.x - size.x * 0.1,
          y: minPoint.y - size.y * 0.1,
          width: size.x * 1.2,
          height: size.y * 1.2,
        });
      });
    const polyline = (line: Point3[]) =>
      line
        .map(p => this.toSvg(this.project(p)))
        .map(v => Math.round(v.x) + ',' + Math.round(v.y))
        .join(' ');
    combineLatest([this.scalingSquare$, this.svgSize$])
      .pipe(takeUntil(this.destroyed$))
      .subscribe(() => {
        this.mapPoints$.next(this.pointsOnly ? this.splineProjected.map(p => this.toSvg(p)) : []);
        this.mapRoadPolylines$.next(this.lines.slice(this.pointsOnly ? 0 : 1).map(line => polyline(line.points)));
        this.mapPolyline$.next(this.pointsOnly || !this.lines.length ? '' : polyline(this.lines[0].points));
      });
    combineLatest([this._highlight$, this._marker$, this.scalingSquare$, this.svgSize$])
      .pipe(takeUntil(this.destroyed$))
      .subscribe(([highlight, marker]) => {
        this.mapHighlight$.next(polyline(highlight));
        this.mapMarker$.next(marker ? this.toSvg(this.project(marker)) : null);
      });
    combineLatest([this._pointer$, this._pointerDirection$, this.scalingSquare$, this.svgSize$])
      .pipe(takeUntil(this.destroyed$))
      .subscribe(([pointer, direction]) => {
        const at = pointer ? this.toSvg(this.project(pointer)) : null;
        this.mapPointer$.next(at);
        // the direction on the map: towards where a point ahead of the camera is drawn
        const ahead = at && direction ? Pnt2.sub(this.toSvg(this.project(Pnt3.add(pointer!, direction))), at) : null;
        const length = ahead ? Pnt2.len(ahead) : 0;
        this.mapPointerLook$.next(
          at && ahead && length > 1e-6 ? Pnt2.add(at, Pnt2.scalarMult(ahead, DIRECTION_LENGTH / length)) : null,
        );
      });

    const updateSize = () => {
      this.svgSize$.next({ x: this.ref.nativeElement.clientWidth, y: this.ref.nativeElement.clientHeight });
    };
    new ResizeObserver(updateSize).observe(this.ref.nativeElement);
    updateSize();
  }

  ngOnDestroy(): void {
    this.destroyed$.next();
    this.destroyed$.complete();
  }

  toggleSnapToRoads() {
    this.snapToRoads = !this.snapToRoads;
    snapToRoadsDefault = this.snapToRoads;
  }

  startDrag(event: MouseEvent) {
    event.stopPropagation();
    this.isDragging = true;
    this.updatePointer(event);
  }

  startPick(event: MouseEvent) {
    if (event.button !== 0) {
      return;
    }
    this.isPicking = true;
    this.pick(event);
  }

  drag(event: MouseEvent) {
    if (this.isDragging) {
      this.updatePointer(event);
    } else if (this.isPicking) {
      this.pick(event);
    }
  }

  endDrag() {
    this.isDragging = false;
    this.isPicking = false;
  }

  // The svg point under the mouse, projected
  private eventPoint(event: MouseEvent): Point2 | null {
    const rect = this.ref.nativeElement.querySelector('svg')?.getBoundingClientRect();
    return rect ? this.fromSvg({ x: event.clientX - rect.left, y: event.clientY - rect.top }) : null;
  }

  // The spline point nearest to the mouse
  private pick(event: MouseEvent) {
    const at = this.eventPoint(event);
    if (!at || !this.splineProjected.length) {
      return;
    }
    let nearest = 0;
    this.splineProjected.forEach((p, i) => {
      if (Pnt2.dist(p, at) < Pnt2.dist(this.splineProjected[nearest], at)) {
        nearest = i;
      }
    });
    this.splinePick.emit(nearest);
  }

  // The nearest point of the drawn lines: line, segment index in it and position along the segment; line -1 for none
  private getClosestProjectedLineIndex(pos: Point2): [number, number, number] {
    let closest: [number, number, number] = [-1, -1, 0];
    let minDistance = Number.MAX_SAFE_INTEGER;
    this.lines.forEach(({ projected }, line) => {
      for (let i = 1; i < projected.length; i++) {
        const p = projected[i - 1];
        const d = Pnt2.sub(projected[i], p);
        const lenSq = Pnt2.lenSq(d);
        const t = lenSq ? Math.max(0, Math.min(1, ((pos.x - p.x) * d.x + (pos.y - p.y) * d.y) / lenSq)) : 0;
        const distance = Math.hypot(pos.x - (p.x + t * d.x), pos.y - (p.y + t * d.y));
        if (distance < minDistance) {
          minDistance = distance;
          closest = [line, i - 1, t];
        }
      }
    });
    return closest;
  }

  private closestProjectedPoint(pos: Point2): Point2 | null {
    const [line, i, t] = this.getClosestProjectedLineIndex(pos);
    if (line == -1) {
      return null;
    }
    const projected = this.lines[line].projected;
    return Pnt2.lerp(projected[i], projected[i + 1], t);
  }

  private getRoadSplineProjectionZ(pos: Point2): number {
    const [line, i, t] = this.getClosestProjectedLineIndex(pos);
    if (line == -1) {
      return 0;
    }
    const points = this.lines[line].points;
    return this.projectionZ(points[i]) + t * (this.projectionZ(points[i + 1]) - this.projectionZ(points[i]));
  }

  private updatePointer(event: MouseEvent) {
    let newPtr = this.eventPoint(event);
    if (!newPtr) {
      return;
    }
    const pointer = this._pointer$.getValue() || Pnt3.O;
    const oldPtr = this.project(pointer);
    if (this.snapToRoads || this.isShiftPressed) {
      const oldClosest = this.closestProjectedPoint(oldPtr);
      const newClosest = this.closestProjectedPoint(newPtr);
      if (oldClosest && newClosest) {
        newPtr = Pnt2.add(Pnt2.sub(oldPtr, oldClosest), newClosest);
      }
    }
    const elevation = this.projectionZ(pointer) - this.getRoadSplineProjectionZ(oldPtr);
    this.pointerChange.emit(this.unproject(newPtr, elevation + this.getRoadSplineProjectionZ(newPtr)));
  }
}
