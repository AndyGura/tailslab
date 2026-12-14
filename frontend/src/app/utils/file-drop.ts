// Files dragged from the file manager onto the window. The desktop window's backend opens dropped files in tabs
// (actions/file_drops.py: pywebview gives it their paths, macOS and Windows); a browser (the Linux window, a tab of the
// dev server) gives the page no path, so nothing can open them there

// Whether a drag carries files (not text or an element of the page)
export function dragHasFiles(e: DragEvent): boolean {
  return !!e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files');
}

// Whether the backend gets the paths of files dropped on this window
export function backendOpensDroppedFiles(): boolean {
  return 'pywebview' in window;
}

// Whether files are dragged over the window: enter and leave fire for every element the pointer crosses, counted
export class FileDragTracker {
  private depth = 0;

  get over(): boolean {
    return this.depth > 0;
  }

  enter() {
    this.depth++;
  }

  leave() {
    this.depth = Math.max(0, this.depth - 1);
  }

  reset() {
    this.depth = 0;
  }
}
