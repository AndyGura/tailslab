import { Subject } from 'rxjs';
import { MainService } from './main.service';
import { ApiDelegateService } from './api/api-delegate.service';
import { ChangesService } from './changes.service';
import { Resource } from '../components/editor/types';

const schema = (mro: string, extra: any = {}): any => ({ block_class_mro: `${mro}__DataBlock`, ...extra });

describe('MainService.childResource', () => {
  it('walks to a record in lazy chunks, loading them on the way', async () => {
    const record = schema('Nfs6Ps2TextureInfo__DeclarativeCompoundBlock__CompoundBlock');
    const infos = schema('Nfs6Ps2TextureInfos__ChunkBlock__CompoundBlock', {
      fields: [{ name: 'textures', schema: schema('ArrayBlock', { child_schema: record }) }],
    });
    const chunk = schema('DelegateBlock', { possible_resource_schemas: [schema('ZeroChunk__CompoundBlock'), infos] });
    const pack: Resource = {
      id: 'TEX__chunks/0/data',
      name: 'TRACK',
      schema: schema('Nfs6Ps2TexturePack__CompoundBlock', {
        fields: [{ name: 'sub_chunks', schema: schema('ArrayBlock', { child_schema: chunk }) }],
      }),
      data: {
        sub_chunks: [
          { choice_index: 0, data: {} },
          { choice_index: 1, data: { chunk_id: 1, __lazy__: true } },
        ],
      },
    };
    const loadLazyPart = jasmine
      .createSpy('loadLazyPart')
      .and.returnValue(Promise.resolve({ chunk_id: 1, textures: [{ name: 'A' }, { name: 'B' }] }));
    const api = {
      getGeneralConfig: () => new Promise(() => {}),
      openedResource$: new Subject(),
      loadLazyPart,
    } as unknown as ApiDelegateService;
    const service = new MainService(api, {} as ChangesService);
    const texture = await service.childResource(pack, 'sub_chunks/1/data/textures/1');
    expect(loadLazyPart).toHaveBeenCalledOnceWith('TEX__chunks/0/data/sub_chunks/1/data');
    expect(texture.id).toBe('TEX__chunks/0/data/sub_chunks/1/data/textures/1');
    expect(texture.data).toEqual({ name: 'B' });
    expect(texture.schema).toBe(record);
  });
});
