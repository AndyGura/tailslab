import { Group, Vector2 } from 'three';
import { LineMaterial } from 'three/examples/jsm/lines/LineMaterial.js';
import {
  clearTrackLines,
  polylinePositions,
  setTrackLineResolution,
  TRACK_LINE_RENDER_ORDER,
  TRACK_LINE_WIDTH,
  trackLineSegments,
} from './track-lines';

describe('track lines', () => {
  it('should cut a polyline into its segments', () => {
    const points = [
      { x: 0, y: 0, z: 0 },
      { x: 1, y: 0, z: 0 },
      { x: 1, y: 2, z: 3 },
    ];
    expect(polylinePositions(points)).toEqual([0, 0, 0, 1, 0, 0, 1, 0, 0, 1, 2, 3]);
    expect(polylinePositions(points.slice(0, 1))).toEqual([]);
  });

  it('should draw segments of a pixel width for the canvas size over everything, none without a segment', () => {
    const size = new Vector2(800, 600);
    expect(trackLineSegments([0, 0, 0], { color: 0xff0000 }, size)).toBeNull();
    const lines = trackLineSegments([0, 0, 0, 1, 1, 1], { color: 0xff0000 }, size)!;
    const material = lines.material as LineMaterial;
    expect(material.linewidth).toBe(TRACK_LINE_WIDTH);
    expect(material.worldUnits).toBeFalse();
    expect(material.depthTest).toBeFalse();
    expect(material.depthWrite).toBeFalse();
    expect(lines.renderOrder).toBe(TRACK_LINE_RENDER_ORDER);
    expect(material.color.getHex()).toBe(0xff0000);
    expect(material.resolution.toArray()).toEqual([800, 600]);
    const colored = trackLineSegments([0, 0, 0, 1, 1, 1], { colors: [1, 0, 0, 0, 1, 0] }, size)!;
    expect((colored.material as LineMaterial).vertexColors).toBeTrue();

    const group = new Group();
    group.add(lines, colored);
    setTrackLineResolution(group, new Vector2(1024, 768));
    expect(material.resolution.toArray()).toEqual([1024, 768]);
    expect((colored.material as LineMaterial).resolution.toArray()).toEqual([1024, 768]);
  });

  it('should remove and free the lines of a group', () => {
    const size = new Vector2(800, 600);
    const group = new Group();
    const lines = trackLineSegments([0, 0, 0, 1, 1, 1], { color: 0xff0000 }, size)!;
    group.add(lines);
    const geometry = spyOn(lines.geometry, 'dispose');
    const material = spyOn(lines.material as LineMaterial, 'dispose');
    clearTrackLines(group);
    expect(group.children).toEqual([]);
    expect(geometry).toHaveBeenCalled();
    expect(material).toHaveBeenCalled();
  });
});
