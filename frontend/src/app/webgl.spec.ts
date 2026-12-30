import { WebGLRenderer } from 'three';

// The specs drawing with WebGL skip themselves (pending) where the browser gives no WebGL context. A run requiring
// WebGL (CI: KARMA_REQUIRE_WEBGL=1 with the launcher ChromeHeadlessGL, karma.conf.js) fails here instead.
describe('WebGL', () => {
  it('should give a context where the test run requires one', () => {
    const required = (window as any).__karma__?.config?.requireWebgl === true;
    let renderer: WebGLRenderer | null = null;
    try {
      renderer = new WebGLRenderer({ canvas: document.createElement('canvas') });
    } catch {
      renderer = null;
    }
    renderer?.dispose();
    if (!renderer && !required) {
      pending('no WebGL');
      return;
    }
    expect(renderer).withContext('a WebGL context: the launcher ChromeHeadlessGL (karma.conf.js)').not.toBeNull();
  });
});
