import { dragHasFiles, FileDragTracker } from './file-drop';

describe('file drop', () => {
  it('should tell a drag of files from other drags', () => {
    const drag = (types: string[]) => ({ dataTransfer: { types } }) as unknown as DragEvent;
    expect(dragHasFiles(drag(['Files']))).toBeTrue();
    expect(dragHasFiles(drag(['text/plain']))).toBeFalse();
    expect(dragHasFiles({ dataTransfer: null } as unknown as DragEvent)).toBeFalse();
  });

  it('should count the elements entered until the drag leaves the window or drops', () => {
    const tracker = new FileDragTracker();
    tracker.enter();
    tracker.enter();
    tracker.leave();
    expect(tracker.over).toBeTrue();
    tracker.leave();
    expect(tracker.over).toBeFalse();
    tracker.leave();
    tracker.enter();
    expect(tracker.over).toBeTrue();
    tracker.reset();
    expect(tracker.over).toBeFalse();
  });
});
