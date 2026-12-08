import{$t as TD,Et as Nw,Gr as w0,Hn as fD,Kr as wD,R as Fc,Rr as uD,Sn as Yt,Yt as Su,Z as I,_n as Xp,ct as LI,en as Ty,j as Cw,jr as sE,ri as yi,rr as iy,rt as Jp,tr as ih,un as Vp,vt as Mu}from"./chunk-3Pl7U4DG.js";import{Mt as km,it as Wm}from"./chunk-DRvtmbum.js";import"./chunk-DieTDo9j.js";import"./main-FNRB77NS.js";import{B as lt,P as cs,d as Fe,n as Ae,q as se$1}from"./chunk-w304jYey.js";import{a as y$1,r as d}from"./chunk-DjDUQRL9.js";import{t as c}from"./chunk-BwVfUUym.js";import"./chunk-CRYxyas2.js";import{n as Le,r as le,t as Ee}from"./chunk-BxmM5K66.js";import{t as an}from"./chunk-qTiKpcCM.js";var se=(r,s)=>{if(r.type===3)return r.offset;let t=r.type===2&&r.step>0?Math.trunc(s/r.step):s;return r.speed.map(o=>{let e=t*o;return e-Math.trunc(e)})};var ie={world:0,worldreflect:1,worldbone:2,car:2};var y=class{cube={value:null};cubeMatrix={value:new Fe};hasSky={value:0}};function ae(r,s,t,o,e,a){let i=r.onBeforeCompile,l=r.customProgramCacheKey;r.onBeforeCompile=(n,u)=>{i.call(r,n,u),Object.assign(n.uniforms,{nfsuCube:s.cube,nfsuCubeMatrix:s.cubeMatrix,nfsuHasSky:s.hasSky,nfsuUvOffset:t}),n.uniforms.nfsuMapSrgb={get value(){return r.map?.colorSpace===`srgb`?1:0}},n.vertexShader=n.vertexShader.replace(`#include <fog_pars_vertex>`,`#include <fog_pars_vertex>
        uniform samplerCube nfsuCube;
        uniform mat3 nfsuCubeMatrix;
        uniform float nfsuHasSky;
        varying vec4 vNfsuColor;
        varying vec3 vNfsuWorld;
        ${d}`).replace(`#include <fog_vertex>`,`#include <fog_vertex>
        {
          vNfsuWorld = ( modelMatrix * vec4( transformed, 1.0 ) ).xyz;
          // the vertex colour as stored, 0..1 (OBJ colours are sRGB to three.js)
          #if defined( USE_COLOR_ALPHA )
          vec4 c = color;
          #elif defined( USE_COLOR )
          vec4 c = vec4( color.rgb, 1.0 );
          #else
          vec4 c = vec4( 0.5 );
          #endif
          ${a?`c.rgb = mix( c.rgb * 12.92, pow( max( c.rgb, 0.0 ), vec3( 1.0 / 2.4 ) ) * 1.055 - 0.055, step( 0.0031308, c.rgb ) );`:``}
          ${o===2?`{
            // lit: the sky above and below the horizon by the normal's height, 0.5 without a sky
            vec3 n = mat3( modelMatrix ) * normal;
            float up = length( n ) > 0.0 ? normalize( n ).z * 0.5 + 0.5 : 0.5;
            vec3 light = nfsuHasSky > 0.5
              ? mix( sceneSkyMean( nfsuCube, nfsuCubeMatrix, -1.0 ), sceneSkyMean( nfsuCube, nfsuCubeMatrix, 1.0 ), up )
              : vec3( 0.5 );
            c = vec4( light, 0.5 );
          }`:``}
          vNfsuColor = floor( c * 255.0 + 0.5 ) / 255.0;
        }`),n.fragmentShader=n.fragmentShader.replace(`#include <fog_pars_fragment>`,`#include <fog_pars_fragment>
        uniform samplerCube nfsuCube;
        uniform mat3 nfsuCubeMatrix;
        uniform float nfsuHasSky;
        uniform float nfsuMapSrgb;
        uniform vec2 nfsuUvOffset;
        varying vec4 vNfsuColor;
        varying vec3 vNfsuWorld;`).replace(`#include <opaque_fragment>`,`#include <opaque_fragment>
        {
          #ifdef USE_MAP
          vec4 texel = texture2D( map, vMapUv + nfsuUvOffset );
          if ( nfsuMapSrgb > 0.5 ) {
            texel = vec4( sRGBTransferOETF( texel ).rgb, texel.a );
          }
          #else
          vec4 texel = vec4( 1.0 );
          #endif
          texel = floor( texel * 255.0 + 0.5 ) / 255.0;
          vec4 c = vNfsuColor;
          vec4 nfsuOut = clamp( texel * c * 2.0, 0.0, 1.0 );
          if ( ${e?`1`:`0`} == 1 && floor( nfsuOut.a * 255.0 + 0.5 ) <= 170.0 ) {
            discard;
          }
          ${o===1?`{
            // the scene mirrored about the triangle, by the vertex and texel alphas
            vec3 n = normalize( cross( dFdx( vNfsuWorld ), dFdy( vNfsuWorld ) ) );
            vec3 v = normalize( vNfsuWorld - cameraPosition );
            vec3 reflected = nfsuHasSky > 0.5
              ? sRGBTransferOETF( vec4( textureCube( nfsuCube, nfsuCubeMatrix * reflect( v, n ) ).rgb, 1.0 ) ).rgb
              : vec3( 0.0 );
            nfsuOut = vec4( clamp( nfsuOut.rgb + c.a * texel.a * reflected, 0.0, 1.0 ), 1.0 );
          }`:``}
          gl_FragColor = vec4( sRGBTransferEOTF( vec4( nfsuOut.rgb, 1.0 ) ).rgb, nfsuOut.a );
        }`)},r.customProgramCacheKey=()=>`${l.call(r)}|nfsu-${o}-${e?`test`:`none`}-${a?`srgb`:`linear`}`,r.needsUpdate=!0}var x=class{info;baseUrl;scene=new y;materials=[];textureLoader=new cs;start=performance.now();hasGameShading;constructor(s,t,o=``,e={}){this.info=t,this.baseUrl=o;let a=!1;s.traverse(i=>{if(!(i instanceof se$1)||i.material instanceof Array)return;let l=t.objects?.[i.name]||t.objects?.[i.parent?.name||``];l&&(a=!0,this.shade(i,l,!!e.srgbVertexColors))}),this.hasGameShading=a}shade(s,t,o){let e=s.material.clone();s.material=e,this.materials.push(e),e.side=2,e.transparent=t.blend!==`none`,e.blending=t.blend===`additive`?2:1,e.depthWrite=t.blend===`none`,e.alphaTest=0,e.toneMapped=!1,s.geometry.getAttribute(`color`)&&(e.vertexColors=!0);let a={value:new Ae};ae(e,this.scene,a,ie[t.effect]??0,t.alpha_test,o);let i=e.map,l=t.animation&&i?new c(i,t.animation,u=>this.textureLoader.loadAsync(`${this.baseUrl}textures/${u}.png`)):null,n=s.onBeforeRender;s.onBeforeRender=(u,_,oe,...ne)=>{n.call(s,u,_,oe,...ne),this.updateScene(_);let S=(performance.now()-this.start)/1e3;t.scroll&&a.value.set(...se(t.scroll,S));let N=l?.at(S);N&&(e.map=N)}}updateScene(s){let t=y$1(s,this.scene.cubeMatrix.value);this.scene.cube.value=t,this.scene.hasSky.value=t?1:0}dispose(){this.materials.forEach(s=>s.dispose())}};function ue(r,s){if(r&1){let t=wD();yi(0,`app-polygon-properties-panel`,1),ih(`uvChange`,function(e){Mu(t);let a=TD();return Su(a.setUv(e.corner,e.u,e.v))}),Fc()}if(r&2){let t=TD();Jp(`title`,t.title)(`info`,t.info)(`texture`,t.texture)(`uvs`,t.uvs)(`uvDecimals`,t.uvDecimals)(`disabled`,t.disabled)}}var te=2;var p=r=>[...new Set(r)].sort();var b=r=>`0x${r.toString(16)}`;var re=(()=>{class r extends Ee{exportedTextures=[];textureNames={};uvDecimals=te;texture=null;info=[];uvs=[];setUv(t,o,e){this.setTexelUv(t,this.uvs,o,e,this.texture)}refresh(){let t=this.selected.map(n=>n.data),o=p(t.map(n=>n.material)),e=n=>n.texture_hash===null?`none`:this.textureNames[n.texture_hash]??b(n.texture_hash),a=n=>n.light_material_hash===null?`none`:b(n.light_material_hash);this.info=[`Material${o.length>1?`s`:``} ${o.slice(0,4).join(`, `)}${o.length>4?`...`:``}`,`Texture ${p(t.map(e)).join(`, `)}`,`Effect ${p(t.map(n=>n.effect)).join(`, `)}`,`Light material ${p(t.map(a)).join(`, `)}`,`Flags ${p(t.map(n=>b(n.flags))).join(`, `)}`];let i=this.single?.data,l=i&&i.texture_hash!==null?this.textureNames[i.texture_hash]:void 0;this.texture=l&&this.texturesPath&&this.exportedTextures.includes(l)?this.textureImage(`${this.texturesPath}/${l}.png`):null,this.uvs=this.texelUvs(this.texture,te)}static ɵfac=(()=>{let t;return function(e){return(t||(t=Ty(r)))(e||r)}})();static ɵcmp=LI({type:r,selectors:[[`app-nfsu-polygon-properties`]],inputs:{exportedTextures:`exportedTextures`,textureNames:`textureNames`},features:[Vp],decls:1,vars:1,consts:[[`uvHint`,`The vertex records of the mesh hold the texture coordinates as shares of the texture size, V from the top; a record is a corner of every triangle using it`,3,`title`,`info`,`texture`,`uvs`,`uvDecimals`,`disabled`],[`uvHint`,`The vertex records of the mesh hold the texture coordinates as shares of the texture size, V from the top; a record is a corner of every triangle using it`,3,`uvChange`,`title`,`info`,`texture`,`uvs`,`uvDecimals`,`disabled`]],template:function(o,e){o&1&&uD(0,ue,1,6,`app-polygon-properties-panel`,0),o&2&&fD(e.selected.length?0:-1)},dependencies:[Le],styles:[`[_nghost-%COMP%]{display:block;font-size:12px}`]})}return r})();var we=(()=>{class r extends km{cdr=I(w0);preview=new le(this.mainService,this.changes,()=>this.resourceId,()=>this.cdr.markForCheck(),`textures`);selectedPolygons=[];textureNames={};meshController=null;ngOnChanges(t){t.hasOwnProperty(`resourceId`)?this.preview.load(!0).then():t.hasOwnProperty(`resourceData`)&&this.preview.load(!1).then()}onObjectLoaded(t){return Yt(this,null,function*(){this.meshController?.dispose(),this.meshController=null;let o=this.preview.files.find(e=>e.endsWith(`/model.json`));if(o){try{let e=yield(yield fetch(`${o}?v=${Date.now()}`)).json();this.textureNames=e.texture_names??{};let a=o.substring(0,o.lastIndexOf(`/`)+1);this.meshController=new x(t,e,a,{srgbVertexColors:!0})}catch(e){console.error(e)}this.cdr.markForCheck()}})}ngOnDestroy(){this.preview.destroy(),this.meshController?.dispose()}static ɵfac=(()=>{let t;return function(e){return(t||(t=Ty(r)))(e||r)}})();static ɵcmp=LI({type:r,selectors:[[`app-nfsu-solid-block-ui`]],hostAttrs:[1,`full-screen-editor`],features:[Vp,iy],decls:3,vars:21,consts:[[3,`onObjectLoaded`,`polygonSelectionChange`,`linkedFilesChange`,`fill`,`paths`,`resourceId`,`resourceName`,`resourceSchema`,`resourceData`,`resourceDescription`,`hideName`,`hideBlockActions`,`disabled`,`customSelectionProperties`],[`editorSelection`,``,3,`resourceId`,`resourceSchema`,`data`,`polygons`,`texturesPath`,`exportedTextures`,`textureNames`,`disabled`]],template:function(o,e){o&1&&(yi(0,`app-model-editor`,0),Cw(1,`async`),ih(`onObjectLoaded`,function(i){return e.onObjectLoaded(i)})(`polygonSelectionChange`,function(i){return e.selectedPolygons=i})(`linkedFilesChange`,function(){return e.preview.load(!1)}),Xp(2,`app-nfsu-polygon-properties`,1),Fc()),o&2&&(Jp(`fill`,!0)(`paths`,Nw(1,19,e.preview.paths$))(`resourceId`,e.resourceId)(`resourceName`,e.resourceName)(`resourceSchema`,e.resourceSchema)(`resourceData`,e.resourceData)(`resourceDescription`,e.resourceDescription)(`hideName`,e.hideName)(`hideBlockActions`,e.hideBlockActions)(`disabled`,e.disabled)(`customSelectionProperties`,!0),sE(2),Jp(`resourceId`,e.resourceId)(`resourceSchema`,e.resourceSchema)(`data`,e.resourceData)(`polygons`,e.selectedPolygons)(`texturesPath`,e.preview.texturesPath)(`exportedTextures`,e.preview.materialNames)(`textureNames`,e.textureNames)(`disabled`,e.disabled))},dependencies:[an,re,Wm],encapsulation:2})}return r})();export{we as NfsuSolidBlockUiComponent};