import { BehaviorSubject } from 'rxjs';
import { AppComponent } from './app.component';

describe('AppComponent before unload', () => {
  let component: AppComponent;
  let event: { preventDefault: jasmine.Spy; returnValue: any };

  const create = (production: boolean, unsaved: string[]) => {
    const changes = { unsavedFiles$: new BehaviorSubject(new Set(unsaved)) };
    component = new AppComponent(
      null as any,
      null as any,
      changes as any,
      null as any,
      null as any,
      null as any,
      null as any,
      null as any,
    );
    (component as any).isProduction = production;
  };

  beforeEach(() => {
    event = { preventDefault: jasmine.createSpy('preventDefault'), returnValue: undefined };
  });

  afterEach(() => {
    delete (window as any).pywebview;
  });

  it('asks in the Linux window while a file is unsaved: closing or reloading it ends the app', () => {
    create(true, ['A.TRI']);
    component.onBeforeUnload(event as any);
    expect(event.preventDefault).toHaveBeenCalled();
    expect(event.returnValue).toBe('');
  });

  it('does not ask in the Linux window with every file saved', () => {
    create(true, []);
    component.onBeforeUnload(event as any);
    expect(event.preventDefault).not.toHaveBeenCalled();
  });

  it('does not ask in a desktop window: it asks before closing itself, a reload keeps the files', () => {
    create(true, ['A.TRI']);
    (window as any).pywebview = {};
    component.onBeforeUnload(event as any);
    expect(event.preventDefault).not.toHaveBeenCalled();
  });

  it("does not ask in the dev server's page: its live reload keeps the files", () => {
    create(false, ['A.TRI']);
    component.onBeforeUnload(event as any);
    expect(event.preventDefault).not.toHaveBeenCalled();
  });
});
