import { nfs6AimMeaning } from './nfs6-aim-point.component';

describe('nfs6AimMeaning', () => {
  const point = (offset: number, left = 10, right = -10) => ({ name: 'AI', index: 0, offset, left, right, speed: 40 });

  it('tells the side and the distance to the edge', () => {
    expect(nfs6AimMeaning(point(2.5)).text).toBe('2.5 m left of the centre, 7.5 m to the left edge');
    expect(nfs6AimMeaning(point(-4)).text).toBe('4.0 m right of the centre, 6.0 m to the right edge');
    expect(nfs6AimMeaning(point(0)).text).toBe('on the centre, 10.0 m to the left edge');
    expect(nfs6AimMeaning(point(2.5)).warning).toBeNull();
  });

  it('warns when the AI aims off the road', () => {
    expect(nfs6AimMeaning(point(12)).warning).toBe("Aims 2.0 m off the road's edge");
    expect(nfs6AimMeaning(point(-11.5)).warning).toBe("Aims 1.5 m off the road's edge");
    // the game keeps 0 for a width of the wrong sign: any offset to that side is off the road
    expect(nfs6AimMeaning(point(1, -3, -6)).warning).toBe("Aims 1.0 m off the road's edge");
  });
});
