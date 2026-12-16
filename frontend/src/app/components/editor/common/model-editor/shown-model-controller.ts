/**
 * The controller a model component makes for the model the editor shows (a car mesh controller...): one at a time,
 * disposed when the next model loads (`start`) and when the component is destroyed (`dispose`), with the timers of
 * its controls (`debounce`: a paint picked, `every`, `everyFrame`: a car's `update`). A load awaiting the export's
 * files makes its controller with `make`, which makes none for a load overtaken by the next one or by the destroy;
 * `isCurrent` after any other await
 */
export class ShownModelController<T extends { dispose(): void }> {
  private load = 0;
  private controller: T | null = null;
  private debounceTimer: ReturnType<typeof setTimeout> | undefined;
  private readonly intervals: ReturnType<typeof setInterval>[] = [];

  // the controller of the model shown, null while it loads
  get value(): T | null {
    return this.controller;
  }

  // a model shown: the last one's controller disposed; the load's number
  start(): number {
    this.release();
    return ++this.load;
  }

  // whether `load` is the last one started, the component not destroyed
  isCurrent(load: number): boolean {
    return load === this.load;
  }

  // the controller of `load`'s model, made while the load is current
  make(load: number, make: () => T): T | null {
    if (!this.isCurrent(load)) {
      return null;
    }
    this.controller = make();
    return this.controller;
  }

  // `func` 50 ms after the last call (a colour dragged on a picker), dropped with the controller
  debounce(func: () => void) {
    clearTimeout(this.debounceTimer);
    this.debounceTimer = setTimeout(func, 50);
  }

  // `func` every `ms` while the controller is shown
  every(func: () => void, ms: number) {
    this.intervals.push(setInterval(func, ms));
  }

  // `update` 60 times a second while the controller is shown, with the time since the last call (ms): a car mesh
  // controller's frames (CarMeshController.update)
  everyFrame(update: (deltaMs: number) => void) {
    let last = performance.now();
    this.every(() => {
      const now = performance.now();
      update(now - last);
      last = now;
    }, 1000 / 60);
  }

  // the component destroyed: no controller from then on
  dispose() {
    this.load++;
    this.release();
  }

  private release() {
    clearTimeout(this.debounceTimer);
    this.intervals.splice(0).forEach(interval => clearInterval(interval));
    this.controller?.dispose();
    this.controller = null;
  }
}
