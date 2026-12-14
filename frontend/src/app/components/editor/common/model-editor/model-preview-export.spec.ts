import { Subject } from 'rxjs';
import { ModelPreviewExport } from './model-preview-export';
import { MainService } from '../../../../services/main.service';
import { ChangesService } from '../../../../services/changes.service';

describe('ModelPreviewExport', () => {
  let change$: Subject<string>;
  let api: { serializeResource: jasmine.Spy; linkedFiles: jasmine.Spy };
  let preview: ModelPreviewExport;

  // past the debounce of the changes and the export they start
  const settle = () => new Promise(resolve => setTimeout(resolve, 250));

  beforeEach(async () => {
    change$ = new Subject<string>();
    api = {
      serializeResource: jasmine.createSpy('serializeResource').and.resolveTo(['/o/CAR.obj', '/o/CAR.mtl']),
      linkedFiles: jasmine.createSpy('linkedFiles').and.resolveTo([{ path: '/g/CAR.QFS' }, { path: null }]),
    };
    spyOn(window, 'fetch').and.callFake(() => Promise.resolve(new Response('newmtl A\n')));
    preview = new ModelPreviewExport(
      { api } as unknown as MainService,
      { change$, settled: () => Promise.resolve() } as unknown as ChangesService,
      () => '/g/CAR.GEO',
      () => {},
    );
    await preview.load(true);
    await settle();
    api.serializeResource.calls.reset();
    api.linkedFiles.calls.reset();
  });

  afterEach(() => preview.destroy());

  it('should export the model again after a change of its file or of a linked file', async () => {
    change$.next('/g/CAR.GEO__parts/0');
    await settle();
    change$.next('/g/CAR.QFS__children/0');
    await settle();
    expect(api.serializeResource).toHaveBeenCalledTimes(2);
  });

  it('should ask the backend nothing after a change of another file', async () => {
    change$.next('/g/OTHER.FSH__children/0');
    await settle();
    expect(api.linkedFiles).not.toHaveBeenCalled();
    expect(api.serializeResource).not.toHaveBeenCalled();
  });

  it('should export nothing once destroyed, after a change made just before', async () => {
    change$.next('/g/CAR.GEO__parts/0');
    preview.destroy();
    await settle();
    expect(api.serializeResource).not.toHaveBeenCalled();
  });
});
