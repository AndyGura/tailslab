import{It as U}from"./chunk-C1ZAtSFy.js";import{B as Tt,C as Ht,Et as ne,H as Ve,M as Mt,St as lt,Vt as wv,h as Et,j as Me$1,l as C,mt as hn,v as Ge}from"./chunk-BbCK1T5C.js";import{a as y,r as b}from"./chunk-CZNUxzBc.js";function K(){let s=new Ve;return s.setAttribute(`position`,new Mt(new Float32Array([-1,-1,0,1,-1,0,1,1,0,-1,1,0]),3)),s.setAttribute(`uv`,new Mt(new Float32Array([0,0,1,0,1,1,0,1]),2)),s.setIndex([0,1,2,0,2,3]),s}var j=new C;var Y=new C;var ce=new C;var Q=(s,e)=>-ce.copy(e).applyMatrix4(s.matrixWorldInverse).z;var X=s=>s instanceof Ht?Math.tan(s.fov*Math.PI/360)*s.aspect:1;function J(s,e,t,i,r){return j.setFromMatrixColumn(e.matrixWorld,0).normalize().multiplyScalar(t),Y.setFromMatrixColumn(e.matrixWorld,1).normalize().multiplyScalar(t),s.makeBasis(j,Y,i).setPosition(r)}var pe=(s,e,t)=>e>0?Math.trunc(s*t)%e:0;var w=class{animation;frames;disposed=!1;constructor(e,t,i){this.animation=t,this.frames=t.frames.map((r,n)=>n===0?e:null),t.frames.forEach((r,n)=>{n===0||!r||i(r).then(o=>{if(this.disposed)return;let a=o.clone();a.colorSpace=e.colorSpace,a.wrapS=e.wrapS,a.wrapT=e.wrapT,a.flipY=e.flipY,a.anisotropy=e.anisotropy,a.magFilter=e.magFilter,a.minFilter=e.minFilter,a.needsUpdate=!0,this.frames[n]=a}).catch(o=>console.warn(`Could not load the animation frame ${r}`,o))})}dispose(){this.disposed=!0,this.frames.forEach((e,t)=>t>0&&e?.dispose()),this.frames.fill(null,1)}at(e){return this.frames[pe(this.animation.fps,this.frames.length,e)]}};var A={size:[0,64],color:[[0,0,0,0],[100,120,170,80]],power:1.45,offset:.8,scale:[.01,.015]};var E={size:[28,28],color:[[0,0,0,0],[100,120,140,20]],power:3,offset:.8,scale:[.01,.015]};var _=(s,e,t,i,r,n=1)=>({size:s,color:[e,t],power:n,offset:i,scale:r});var fe=[[A,E],[_([20,30],[0,0,0,0],[128,0,0,80],.2,[.01,.02])],[_([20,20],[0,0,0,0],[255,255,255,128],.2,[.005,.01],1.2)],[_([20,20],[0,0,0,0],[128,128,128,128],.2,[.005,.01])],[_([30,40],[128,64,64,48],[128,64,64,128],1,[.01,.02])],[_([30,40],[64,64,128,48],[64,64,128,128],1,[.01,.02])],[_([30,40],[128,128,128,32],[128,128,128,128],1,[.01,.02])],[A,E],[A,E]];var ue=512;var de={1:{siren_red:[1,1,0,0,0,0,0,0,1,1,0,0,0,0,0,0],siren_blue:[0,0,0,0,0,0,1,1,0,0,0,0,0,0,1,1],siren_white:[0,0,1,1,0,0,0,0,0,0,1,1,0,0,0,0]},2:{siren_red:[1,1,1,1,0,0,0,0],siren_blue:[0,0,1,1,1,1,0,0],siren_white:[1,1,1,1,0,0,0,0]}};var se=[1,1,1,1,1,1,1,1,0,0,0,0,0,0,0,0];var R={headlight_left:`headlight`,headlight_right:`headlight`,brakelight_left:`brakelight`,brakelight_right:`brakelight`};var me=(s,e,t)=>{let i=0;if(s===`headlight_left`||s===`headlight_right`)i=(e.night&&!e.traffic?.75:0)+(e.headlights?1:0);else if(s.startsWith(`brakelight_`))i=(e.traffic?.7:0)+(e.braking?1:0);else if(s.startsWith(`reverse_`))i=e.reversing?1:0;else if(e.siren)if(s===`siren_headlight_left`||s===`siren_headlight_right`)i=se[t&15]!==0==(s===`siren_headlight_left`)?1:0;else{let r=de[e.siren===2?2:1][s];i=r?.[(e.siren===2?t:t>>1)&r.length-1]?1:0}return Math.min(i,1)};var ge=(s,e)=>{let t=s.headlights||s.night,i=se[e&15]!==0;return{headlight_left:t||s.siren!==0&&i,headlight_right:t||s.siren!==0&&!i,brakelight_left:s.braking,brakelight_right:s.braking}};var ve=(s,e)=>(e=Math.fround(e),_e(Math.max(Math.fround(s),Math.fround(.01)),e,Math.fround(1065353216-Math.fround(e*1065353216))));var xe=(s,e,t,i,r)=>{let n=Math.fround(ve(t,s.power)*e),o=s.size[0]+(s.size[1]-s.size[0])*n,a=Math.min(Math.max(i/r,s.scale[0]),s.scale[1]),[l,c]=s.color;return{half:o>0?o*a:0,color:l.map((p,d)=>Math.trunc(p+(c[d]-p)*n)&255)}};var Z={space:`camera`,directions:[[6.82,-6.1,-8.56],[-5,-1,0],[1.28,-1.17,1.28]],colors:[[80,80,80],[64,64,64],[128,128,180]],ambient:[32,32,32]};var k=new Float32Array(1);var re=new Int32Array(k.buffer);var ae=s=>(k[0]=s,re[0]);var ie=s=>(re[0]=s,k[0]);var _e=(s,e,t)=>ie(Math.trunc(Math.fround(Math.fround(Math.fround(ae(s))*e)+t)));var be=(s,e)=>(s=Math.fround(s),[s,Math.fround(Math.fround(ae(Math.fround(e)))-Math.fround(s*1065353216))]);var ee=be(-.5,ie(1064354972));var F=class{directions={value:[new C,new C,new C]};colors={value:[new C,new C,new C]};ambient={value:new Et};cameraSpace={value:1};cube={value:null};cubeMatrix={value:new Ge};envMode={value:1};sceneLight={value:0}};var T=class{vectors={value:[new Et,new Et,new Et,new Et]};lit={value:0};env={value:0};paint={value:0};alphaTest={value:1};blend={value:10};repeat={value:new Me$1}};function Me(s,e,t,i,r){let n=s.onBeforeCompile,o=s.customProgramCacheKey;s.onBeforeCompile=(a,l)=>{n.call(s,a,l),Object.assign(a.uniforms,{ps2LightDirections:e.directions,ps2LightColors:e.colors,ps2Ambient:e.ambient,ps2CameraSpace:e.cameraSpace,ps2Cube:e.cube,ps2CubeMatrix:e.cubeMatrix,ps2EnvMode:e.envMode,ps2SceneLight:e.sceneLight,ps2Vectors:t.vectors,ps2Lit:t.lit,ps2Env:t.env,ps2Paint:t.paint,ps2AlphaTest:t.alphaTest,ps2Blend:t.blend,ps2Repeat:t.repeat}),a.uniforms.ps2MapSrgb={get value(){return s.map?.colorSpace===`srgb`?1:0}},a.vertexShader=a.vertexShader.replace(`#include <fog_pars_vertex>`,`#include <fog_pars_vertex>
        ${i?`attribute vec3 _game_normal;`:``}
        uniform vec3 ps2LightDirections[ 3 ];
        uniform vec3 ps2LightColors[ 3 ];
        uniform vec4 ps2Ambient;
        uniform float ps2CameraSpace;
        uniform vec4 ps2Vectors[ 4 ];
        uniform float ps2Lit;
        uniform float ps2Paint;
        uniform float ps2EnvMode;
        uniform float ps2Env;
        uniform float ps2SceneLight;
        uniform samplerCube ps2Cube;
        uniform mat3 ps2CubeMatrix;
        varying vec4 vPs2Color;
        varying vec4 vPs2EnvColor;
        varying vec3 vPs2Reflect;
        ${b}
        // nfs6Ps2Pow
        float ps2Pow( float x, vec2 q ) {
          return intBitsToFloat( int( float( floatBitsToInt( x ) ) * q.x + q.y ) );
        }`).replace(`#include <fog_vertex>`,`#include <fog_vertex>
        {
          vec3 n = ${i?`_game_normal`:`normal`};
          vec3 ps2N = length( n ) > 0.0 ? normalize( mat3( modelMatrix ) * n ) * length( n ) : vec3( 0.0 );
          vec3 ps2V = ( modelMatrix * vec4( transformed, 1.0 ) ).xyz - cameraPosition;
          vec3 ps2R = ps2V - 2.0 * dot( ps2N, ps2V ) * ps2N;
          // nfs6Ps2Reflect, NFS6_PS2_RSQRT
          ps2R *= ps2Pow( dot( ps2R, ps2R ), vec2( ${ee[0].toFixed(1)}, ${ee[1].toFixed(1)} ) );
          vPs2Reflect = ps2R;
          // the raw vertex colour, 0..255 (OBJ colours are sRGB to three.js, GLB COLOR_0 alpha is / 128)
          #if defined( USE_COLOR_ALPHA )
          vec4 c = vec4( color.rgb, color.a * 128.0 / 255.0 );
          #elif defined( USE_COLOR )
          vec4 c = vec4( color.rgb, 128.0 / 255.0 );
          #else
          vec4 c = vec4( 128.0 / 255.0 );
          #endif
          ${r?`c.rgb = mix( c.rgb * 12.92, pow( max( c.rgb, 0.0 ), vec3( 1.0 / 2.4 ) ) * 1.055 - 0.055, step( 0.0031308, c.rgb ) );`:``}
          c = floor( c * 255.0 + 0.5 );
          vec4 q0 = ps2Vectors[ 0 ];
          vec4 q3 = ps2Vectors[ 3 ];
          if ( ps2Lit > 0.5 ) {
            // nfs6Ps2VertexLight
            vec2 q = ps2Paint > 0.5 ? q3.xy : q0.xy;
            vec3 rgb = ps2Ambient.rgb;
            if ( ps2SceneLight > 0.5 ) {
              // the hemisphere ambient of the scene's sky, 128 = 1
              float up = length( ps2N ) > 0.0 ? normalize( ps2N ).z * 0.5 + 0.5 : 0.5;
              rgb = mix( sceneSkyMean( ps2Cube, ps2CubeMatrix, -1.0 ), sceneSkyMean( ps2Cube, ps2CubeMatrix, 1.0 ), up )
                * 128.0;
            }
            float alpha = ps2Paint > 0.5 ? q3.z : ps2Ambient.w;
            float s0 = 0.0;
            for ( int i = 0; i < 3; i++ ) {
              vec3 l = ps2CameraSpace > 0.5
                ? transpose( mat3( viewMatrix ) ) * ( ps2LightDirections[ i ] * vec3( 1.0, -1.0, -1.0 ) )
                : ps2LightDirections[ i ];
              l = normalize( l );
              float s = ps2Pow( max( dot( ps2R, l ), q0.z ), q );
              s0 = i == 0 ? s : s0;
              rgb += ps2LightColors[ i ] * ( ps2Vectors[ 1 ].rgb * max( dot( ps2N, l ), 0.0 ) + ps2Vectors[ 2 ].rgb * s );
            }
            alpha += q3.w * s0 * ps2Paint;
            rgb *= 1.0 + ( c.rgb - 255.0 ) * q0.w;
            vPs2Color = floor( clamp( vec4( rgb, alpha ), 0.0, 255.0 ) );
          } else {
            vPs2Color = c;
          }
          // nfs6Ps2EnvAlpha: R'z of the environment map view, the camera's (forward = -z of the view matrix rows)
          vec3 forward = -vec3( viewMatrix[ 0 ][ 2 ], viewMatrix[ 1 ][ 2 ], viewMatrix[ 2 ][ 2 ] );
          float envAlpha = mod( trunc( ps2Vectors[ 1 ].w + ps2Vectors[ 2 ].w * -dot( ps2R, forward ) ), 256.0 );
          vPs2EnvColor = vec4( ps2Paint > 0.5 ? vPs2Color.rgb : vec3( 128.0 ), envAlpha );
        }`),a.fragmentShader=a.fragmentShader.replace(`#include <fog_pars_fragment>`,`#include <fog_pars_fragment>
        uniform samplerCube ps2Cube;
        uniform mat3 ps2CubeMatrix;
        uniform float ps2EnvMode;
        uniform float ps2Env;
        uniform float ps2Paint;
        uniform float ps2AlphaTest;
        uniform float ps2Blend;
        uniform float ps2MapSrgb;
        uniform vec2 ps2Repeat;
        varying vec4 vPs2Color;
        varying vec4 vPs2EnvColor;
        varying vec3 vPs2Reflect;
        #ifdef USE_MAP
        // a texel as stored, 0..255 RGB, alpha 0..128 (the PNG alpha is doubled)
        vec4 ps2Texel( ivec2 p ) {
          ivec2 size = textureSize( map, 0 );
          p = ivec2(
            ps2Repeat.x > 0.5 ? ( p.x % size.x + size.x ) % size.x : clamp( p.x, 0, size.x - 1 ),
            ps2Repeat.y > 0.5 ? ( p.y % size.y + size.y ) % size.y : clamp( p.y, 0, size.y - 1 ) );
          vec4 t = texelFetch( map, p, 0 );
          if ( ps2MapSrgb > 0.5 ) {
            t = vec4( sRGBTransferOETF( t ).rgb, t.a );
          }
          t = floor( t * 255.0 + 0.5 );
          return vec4( t.rgb, t.a >= 255.0 ? 128.0 : floor( t.a / 2.0 ) );
        }
        #endif`).replace(`#include <opaque_fragment>`,`#include <opaque_fragment>
        {
          #ifdef USE_MAP
          // bilinear (GS TEX1 MMAG 1)
          vec2 p = vMapUv * vec2( textureSize( map, 0 ) ) - 0.5;
          ivec2 i0 = ivec2( floor( p ) );
          vec2 f = p - floor( p );
          vec4 texel = mix(
            mix( ps2Texel( i0 ), ps2Texel( i0 + ivec2( 1, 0 ) ), f.x ),
            mix( ps2Texel( i0 + ivec2( 0, 1 ) ), ps2Texel( i0 + ivec2( 1, 1 ) ), f.x ),
            f.y );
          texel = floor( texel );
          #else
          vec4 texel = vec4( 128.0 );
          #endif
          // nfs6Ps2Modulate
          vec4 ps2Out = min( floor( texel * vPs2Color / 128.0 ), 255.0 );
          if ( ps2AlphaTest > 0.5 && ps2Out.a < 48.0 ) {
            discard;
          }
          vec3 ps2Add = vec3( 0.0 );
          if ( ps2Env > 0.5 && ps2EnvMode > 0.5 ) {
            vec3 d = normalize( vPs2Reflect );
            vec3 envTexel = floor(
              sRGBTransferOETF( vec4( textureCube( ps2Cube, ps2CubeMatrix * d ).rgb, 1.0 ) ).rgb * 255.0 + 0.5 );
            vec3 cs = min( floor( envTexel * vPs2EnvColor.rgb / 128.0 ), 255.0 );
            // front end: the vertex alpha (environment texel alpha 0x80); race paints: the main pass alpha
            float a = ps2EnvMode > 1.5 && ps2Paint > 0.5 ? ps2Out.a : vPs2EnvColor.a;
            ps2Add = floor( cs * a / 128.0 );
          }
          float alpha = ps2Blend == 10.0 ? 1.0 : min( ps2Out.a / 128.0, 1.0 );
          // blending adds the environment pass whole
          vec3 rgb = ps2Blend == 10.0
            ? min( ps2Out.rgb + ps2Add, 255.0 )
            : ps2Out.rgb + ps2Add / max( alpha, 1.0 / 255.0 );
          gl_FragColor = vec4( sRGBTransferEOTF( vec4( clamp( rgb / 255.0, 0.0, 1.0 ), 1.0 ) ).rgb, alpha );
        }`)},s.customProgramCacheKey=()=>`${o.call(s)}|nfs6-ps2-car-${i?`game`:`normal`}-${r?`srgb`:`linear`}`,s.needsUpdate=!0}var we=/^(?:hp|mp|lp|vlp)_(tire|brake|wheel_blur)_(fl|fr|rr|rl)(?:__|$)/;var te=class{info;skins;baseUrl;wheels=[];spinAngle=0;materials={};originalMaps=new Map;textureLoader=new wv;textures={};animations=[];animationTimer=null;start=performance.now();lightingUniforms=new F;shaded=[];envEnabled=!0;_skin=null;get skin(){return this._skin}set skin(e){let t=this.skins.find(i=>i.name===e);t&&(this._skin=e,this.setMap(`skin`,t.texture),t.texture_b&&this.setMap(`skin_b`,t.texture_b),this.updateMaterials())}_raceMaterials=!1;get raceMaterials(){return this._raceMaterials}set raceMaterials(e){this._raceMaterials=e,this.updateMaterials()}_lighting=Z;get lighting(){return this._lighting}set lighting(e){this._lighting=e,this.updateLights()}_sceneLighting=null;get sceneLighting(){return this._sceneLighting}set sceneLighting(e){this._sceneLighting=e,this.updateLights()}get hasGameShading(){return this.shaded.length>0}_lights={headlights:!1,night:!1,traffic:!1,braking:!1,reversing:!1,siren:0};get lights(){return U({},this._lights)}setLights(e){Object.assign(this._lights,e),this.updateLightSlots();for(let t of this.flares)t.mesh.visible=this.mayShow(t.flare)}get frame(){return Math.floor((performance.now()-this.start)*60/1e3)}slotsOn=new Map;updateLightSlots(){for(let[e,t]of Object.entries(ge(this._lights,this.frame)))if(this.slotsOn.get(e)!==t){this.slotsOn.set(e,t);let i=this.info.lights[R[e]],r=t?i?.on:i?.off;r&&this.setMap(e,r)}}get headlightsOn(){return this._lights.headlights}set headlightsOn(e){this.setLights({headlights:e})}get brakeLightsOn(){return this._lights.braking}set brakeLightsOn(e){this.setLights({braking:e})}hasFlare(e){return this.flareLights.some(t=>t.startsWith(e))}get hasHeadlights(){return this.hasLights||this.hasFlare(`headlight_`)}get hasBrakeLights(){return this.hasLights||this.hasFlare(`brakelight_`)}get hasReverseLights(){return this.hasFlare(`reverse_`)}get reverseLightsOn(){return this._lights.reversing}set reverseLightsOn(e){this.setLights({reversing:e})}get hasSiren(){return this.hasFlare(`siren_`)}get sirenActive(){return this._lights.siren!==0}set sirenActive(e){this.setLights({siren:e?this._lights.siren||1:0})}hasNitrous=!1;nitrous=!1;hasDamage=!1;damage=0;update(e){}get flareLights(){return[...new Set(this.flares.map(e=>e.flare.light))]}_speed=0;get speed(){return this._speed}set speed(e){let t=this._speed!==0;this._speed=e,t!==(e!==0)&&(this.animationTimer&&(clearInterval(this.animationTimer),this.animationTimer=null),e!==0&&(this.animationTimer=setInterval(()=>{this.spinAngle-=this._speed/this.wheelRadius/60,this.updateWheels()},1e3/60)))}_steeringAngle=0;get steeringAngle(){return this._steeringAngle}set steeringAngle(e){this._steeringAngle=e,this.updateWheels()}get hasWheels(){return this.wheels.length>0}get hasLights(){return Object.entries(R).some(([e,t])=>!!this.info.lights[t]&&!!this.materials[e])}get wheelRadius(){return this.info.wheels[0]?.radius||.33}constructor(e,t,i,r,n={}){this.info=t,this.skins=i,this.baseUrl=r,this.lighting=Z;let o=[];e.traverse(a=>{if(!(a instanceof ne))return;let l=a.geometry,c=t.meshes?.[a.name]||t.meshes?.[a.parent?.name||``];c&&!(a.material instanceof Array)&&this.shade(a,c,!!n.srgbVertexColors);for(let h of a.material instanceof Array?a.material:[a.material]){!c&&l.getAttribute(`color`)&&!h.vertexColors&&(h.vertexColors=!0,h.needsUpdate=!0);let u=this.materials[h.name]||=[];u.includes(h)||(u.push(h),this.originalMaps.set(h,h.map||null)),R[h.name]&&!o.includes(a)&&o.push(a)}let p=we.exec(a.name),d=p&&t.wheels.find(h=>h.name===p[2]);if(p&&d){let h=new C(...d.position);l.translate(-h.x,-h.y,-h.z),a.position.add(h),a.rotation.order=`ZXY`,this.wheels.push({mesh:a,isFront:p[2].startsWith(`f`),spins:p[1]!==`brake`})}}),this.skins.length>0&&this.materials.skin&&(this._skin=this.skins[0].name),this.updateMaterials(),this.setupFlares(e);for(let a of o){let l=a.onBeforeRender;a.onBeforeRender=(...c)=>{l.apply(a,c),this._lights.siren&&this.updateLightSlots()}}}flares=[];flareGeometry=null;setupFlares(e){if(!this.info.flares?.length)return;let t=K();this.flareGeometry=t;let i=this.info.textures?.HEADLIGHTFLAREINNER,r=this.info.flare_texture?this.texture(this.info.flare_texture):null,n=new C,o=new C,a=new C,l=new Et,c=new C;for(let p of this.info.flares)fe[p.type]?.forEach((d,h)=>{let u=new Tt({transparent:!0,blending:(i?.alpha_blend??72)===68?1:2,depthWrite:!1,side:2,toneMapped:!1});u.onBeforeCompile=g=>{g.fragmentShader=g.fragmentShader.replace(`#include <opaque_fragment>`,`#include <opaque_fragment>
            gl_FragColor.rgb = sRGBTransferEOTF( vec4( clamp( gl_FragColor.rgb, 0.0, 1.0 ), 1.0 ) ).rgb;`)},u.customProgramCacheKey=()=>`nfs6-ps2-flare`,r?.then(g=>{u.map=g,u.needsUpdate=!0},g=>console.warn(`Could not load the flare texture ${this.info.flare_texture}`,g));let m=new ne(t,u);m.name=`flare_${p.light}_${h}`,m.matrixAutoUpdate=!1,m.frustumCulled=!1,m.renderOrder=3,m.visible=!1;let b=new C(...p.position),ne$1=p.type===4||p.type===5;m.onBeforeRender=(g,Se,x)=>{let oe=this.frame,O=me(p.light,this._lights,oe);e.updateWorldMatrix(!0,!1),c.copy(b).applyMatrix4(e.matrixWorld),l.set(c.x,c.y,c.z,1).applyMatrix4(x.matrixWorldInverse).applyMatrix4(x.projectionMatrix);let le=Math.abs(l.x)<=l.w&&Math.abs(l.y)<=l.w&&Math.abs(l.z)<=l.w;n.setFromMatrixPosition(x.matrixWorld),o.subVectors(n,c).normalize(),a.set(...p.direction).transformDirection(e.matrixWorld);let{half:z,color:M}=xe(d,O,ne$1?Math.abs(o.dot(a)):o.dot(a),Q(x,c),ue/2/X(x));u.opacity=le&&O>0&&z>0?M[3]/128:0,u.color.setRGB(M[0]/128,M[1]/128,M[2]/128),J(m.matrixWorld,x,z,o,c.addScaledVector(o,d.offset))},e.add(m),this.flares.push({flare:p,layer:h,mesh:m,position:b})})}moveDummy(e,t){let i=+e;for(let r of this.flares)r.flare.marker===i&&r.position.set(...t)}mayShow(e){let t=this._lights;return e.light.startsWith(`headlight_`)?t.headlights||t.night&&!t.traffic:e.light.startsWith(`brakelight_`)?t.braking||t.traffic:e.light.startsWith(`reverse_`)?t.reversing:t.siren!==0}shade(e,t,i){let r=e.material.clone();e.material=r;let n=this.info.textures?.[r.name],o=new T;o.lit.value=t.vu_flags&128?1:0,o.env.value=t.vu_flags&256?1:0,o.paint.value=n?.vertex_lit_env?1:0,o.alphaTest.value=n&&n.alpha_test?1:0,o.blend.value=n?.alpha_blend??10;let a=r.map;o.repeat.value.set(n?n.repeat[0]?1:0:a?.wrapS===1e3?1:0,n?n.repeat[1]?1:0:a?.wrapT===1e3?1:0),r.transparent=o.blend.value!==10,r.blending=o.blend.value===72?2:1,o.blend.value!==10&&(r.depthWrite=!1),r.alphaTest=0,r.toneMapped=!1;let l=e.geometry;l.getAttribute(`color`)&&(r.vertexColors=!0),Me(r,this.lightingUniforms,o,!!l.getAttribute(`_game_normal`),i),this.shaded.push({uniforms:o,lightingMaterial:t.lighting_material});let c=n?.animation&&a?new w(a,n.animation,d=>this.texture(`textures/${d}.png`)):null;c&&this.animations.push(c);let p=e.onBeforeRender;e.onBeforeRender=(d,h,u,...m)=>{p.call(e,d,h,u,...m),this.updateEnvironment(h);let b=c?.at((performance.now()-this.start)/1e3);b&&(r.map=b)}}updateLights(){let e=this.lightingUniforms,t=this._sceneLighting,i=t?{space:`world`,directions:[t.direction,[0,0,1],[0,0,1]],colors:[t.color.map(r=>r*128),[0,0,0],[0,0,0]],ambient:this._lighting.ambient}:this._lighting;i.directions.forEach((r,n)=>e.directions.value[n].set(...r)),i.colors.forEach((r,n)=>e.colors.value[n].set(...r)),e.ambient.value.set(...i.ambient,128),e.cameraSpace.value=i.space===`camera`?1:0}updateMaterials(){let e=this.skins.find(t=>t.name===this._skin)?.lighting_material||null;for(let{uniforms:t,lightingMaterial:i}of this.shaded){let r=i===`CARSKIN`?e:i,n=r&&this.info.lighting_materials?.[r]||this.info.lighting_materials?.Default,o=n?this._raceMaterials?n.race:n.frontend:new Array(16).fill(0);t.vectors.value.forEach((a,l)=>a.fromArray(o,l*4))}}updateEnvironment(e){let t=this.lightingUniforms,i=y(e,t.cubeMatrix.value);t.cube.value=i,t.envMode.value=this.envEnabled&&i?this._raceMaterials?2:1:0,t.sceneLight.value=this._sceneLighting&&i?1:0}texture(e){let t=this.textures[e];return t||(t=this.textures[e]=this.textureLoader.loadAsync(this.baseUrl+e),t.catch(()=>{this.textures[e]===t&&delete this.textures[e]})),t}wantedMaps=new Map;mapCopies=new Map;setMap(e,t){for(let i of this.materials[e]||[]){let r=this.originalMaps.get(i);if(!t||!r||this.wantedMaps.get(i)===t)continue;this.wantedMaps.set(i,t);let n=`${r.uuid}
${t}`,o=this.mapCopies.get(n);o||(o=this.texture(t).then(a=>{let l=a.clone();return l.flipY=r.flipY,l.wrapS=r.wrapS,l.wrapT=r.wrapT,l.colorSpace=r.colorSpace,l.anisotropy=r.anisotropy,l.magFilter=r.magFilter,l.minFilter=r.minFilter,l.needsUpdate=!0,l}),this.mapCopies.set(n,o)),o.then(a=>{let l=i;this.wantedMaps.get(i)===t&&l.map!==a&&(l.map=a,l.needsUpdate=!0)},a=>{this.mapCopies.get(n)===o&&this.mapCopies.delete(n),this.wantedMaps.get(i)===t&&this.wantedMaps.delete(i),console.warn(`Could not load ${t}`,a)})}}updateWheels(){for(let{mesh:e,isFront:t,spins:i}of this.wheels)e.rotation.set(i?this.spinAngle:0,0,t?this._steeringAngle:0)}dispose(){this.animationTimer&&(clearInterval(this.animationTimer),this.animationTimer=null);for(let{mesh:e}of this.flares)e.removeFromParent(),e.material.dispose();this.flareGeometry?.dispose();for(let e of this.mapCopies.values())e.then(t=>t.dispose()).catch(()=>{});this.animations.forEach(e=>e.dispose());for(let e of Object.values(this.textures))e.then(t=>t.dispose()).catch(()=>{})}};export{ee as a,X as i,K as n,te as o,Q as r,w as s,J as t};