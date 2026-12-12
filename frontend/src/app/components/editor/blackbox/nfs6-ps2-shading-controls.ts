import { ProceduralSky3dOpts } from '@gg-web-engine/core';
import { EditorControl } from '../common/model-editor/model-editor.component';
import { Nfs6Ps2CarMeshController } from '../../../../nfs-three-lib/nfs6-ps2-car-mesh-controller';
import { proceduralSkySun } from '../../../../nfs-three-lib/scene-sky';

// lighting of the front end's car showroom (NFS6_PS2_FRONTEND_LIGHTING) or of the viewer's sky
const LIGHTING_SHOWROOM = 'Showroom';
const LIGHTING_SCENE = 'Scene';

// The preview controls of the game's shading of an NFS Hot Pursuit 2 (PS2) model (`Nfs6Ps2CarMeshController` with
// the export's lighting): its lights, the environment map pass, the race sets of the lighting materials. `sky`: the
// viewer's sky now (day or night), whose sun lights the model with "Scene"
export function nfs6Ps2ShadingControls(
  controller: Nfs6Ps2CarMeshController,
  sky: () => ProceduralSky3dOpts,
): EditorControl[] {
  return [
    {
      label: 'Lighting',
      type: 'radio',
      options: [LIGHTING_SHOWROOM, LIGHTING_SCENE],
      value: LIGHTING_SHOWROOM,
      change: v => (controller.sceneLighting = v === LIGHTING_SCENE ? proceduralSkySun(sky()) : null),
    },
    {
      // the viewer's sky: the game reflects a run time render of the surroundings
      label: 'Reflections',
      type: 'checkbox',
      value: controller.envEnabled,
      change: v => (controller.envEnabled = v),
    },
    {
      label: 'Race materials',
      type: 'checkbox',
      value: controller.raceMaterials,
      change: v => (controller.raceMaterials = v),
    },
  ];
}
