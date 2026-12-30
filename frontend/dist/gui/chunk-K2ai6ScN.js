import{ui as t}from"./chunk-d13HUdO_.js";import{At as pt,Bt as vt,Rt as ve$1,Wt as xt,h as Ht,jt as qi,p as Ge,pt as ee$1,qt as ze,r as A$1,tt as Zx,ut as ct}from"./chunk-DQQzE2rl.js";import{a as y,r as b}from"./chunk-DiN6nlAl.js";function K(){let s=new Ge;return s.setAttribute(`position`,new vt(new Float32Array([-1,-1,0,1,-1,0,1,1,0,-1,1,0]),3)),s.setAttribute(`uv`,new vt(new Float32Array([0,0,1,0,1,1,0,1]),2)),s.setIndex([0,1,2,0,2,3]),s}var j=new A$1;var Y=new A$1;var pe=new A$1;var Q=(s,e)=>-pe.copy(e).applyMatrix4(s.matrixWorldInverse).z;var X=s=>s instanceof Ht?Math.tan(s.fov*Math.PI/360)*s.aspect:1;function J(s,e,t,a,r){return j.setFromMatrixColumn(e.matrixWorld,0).normalize().multiplyScalar(t),Y.setFromMatrixColumn(e.matrixWorld,1).normalize().multiplyScalar(t),s.makeBasis(j,Y,a).setPosition(r)}var fe=(s,e,t)=>e>0?Math.trunc(s*t)%e:0;var w=class{animation;frames;disposed=!1;constructor(e,t,a){this.animation=t,this.frames=t.frames.map((r,n)=>n===0?e:null),t.frames.forEach((r,n)=>{n===0||!r||a(r).then(o=>{if(this.disposed)return;let i=o.clone();i.colorSpace=e.colorSpace,i.wrapS=e.wrapS,i.wrapT=e.wrapT,i.flipY=e.flipY,i.anisotropy=e.anisotropy,i.magFilter=e.magFilter,i.minFilter=e.minFilter,i.needsUpdate=!0,this.frames[n]=i}).catch(o=>console.warn(`Could not load the animation frame ${r}`,o))})}dispose(){this.disposed=!0,this.frames.forEach((e,t)=>t>0&&e?.dispose()),this.frames.fill(null,1)}at(e){return this.frames[fe(this.animation.fps,this.frames.length,e)]}};var A={size:[0,64],color:[[0,0,0,0],[100,120,170,80]],power:1.45,offset:.8,scale:[.01,.015]};var E={size:[28,28],color:[[0,0,0,0],[100,120,140,20]],power:3,offset:.8,scale:[.01,.015]};var _=(s,e,t,a,r,n=1)=>({size:s,color:[e,t],power:n,offset:a,scale:r});var ue=[[A,E],[_([20,30],[0,0,0,0],[128,0,0,80],.2,[.01,.02])],[_([20,20],[0,0,0,0],[255,255,255,128],.2,[.005,.01],1.2)],[_([20,20],[0,0,0,0],[128,128,128,128],.2,[.005,.01])],[_([30,40],[128,64,64,48],[128,64,64,128],1,[.01,.02])],[_([30,40],[64,64,128,48],[64,64,128,128],1,[.01,.02])],[_([30,40],[128,128,128,32],[128,128,128,128],1,[.01,.02])],[A,E],[A,E]];var de=512;var ge={1:{siren_red:[1,1,0,0,0,0,0,0,1,1,0,0,0,0,0,0],siren_blue:[0,0,0,0,0,0,1,1,0,0,0,0,0,0,1,1],siren_white:[0,0,1,1,0,0,0,0,0,0,1,1,0,0,0,0]},2:{siren_red:[1,1,1,1,0,0,0,0],siren_blue:[0,0,1,1,1,1,0,0],siren_white:[1,1,1,1,0,0,0,0]}};var re=[1,1,1,1,1,1,1,1,0,0,0,0,0,0,0,0];var R={headlight_left:`headlight`,headlight_right:`headlight`,brakelight_left:`brakelight`,brakelight_right:`brakelight`};var me=(s,e,t)=>{let a=0;if(s===`headlight_left`||s===`headlight_right`)a=(e.night&&!e.traffic?.75:0)+(e.headlights?1:0);else if(s.startsWith(`brakelight_`))a=(e.traffic?.7:0)+(e.braking?1:0);else if(s.startsWith(`reverse_`))a=e.reversing?1:0;else if(e.siren)if(s===`siren_headlight_left`||s===`siren_headlight_right`)a=re[t&15]!==0==(s===`siren_headlight_left`)?1:0;else{let r=ge[e.siren===2?2:1][s];a=r?.[(e.siren===2?t:t>>1)&r.length-1]?1:0}return Math.min(a,1)};var ve=(s,e)=>{let t=s.headlights||s.night,a=re[e&15]!==0;return{headlight_left:t||s.siren!==0&&a,headlight_right:t||s.siren!==0&&!a,brakelight_left:s.braking,brakelight_right:s.braking}};var xe=(s,e)=>(e=Math.fround(e),be(Math.max(Math.fround(s),Math.fround(.01)),e,Math.fround(1065353216-Math.fround(e*1065353216))));var _e=(s,e,t,a,r)=>{let n=Math.fround(xe(t,s.power)*e),o=s.size[0]+(s.size[1]-s.size[0])*n,i=Math.min(Math.max(a/r,s.scale[0]),s.scale[1]),[l,p]=s.color;return{half:o>0?o*i:0,color:l.map((c,d)=>Math.trunc(c+(p[d]-c)*n)&255)}};var Z={space:`camera`,directions:[[6.82,-6.1,-8.56],[-5,-1,0],[1.28,-1.17,1.28]],colors:[[80,80,80],[64,64,64],[128,128,180]],ambient:[32,32,32]};var T=new Float32Array(1);var ae=new Int32Array(T.buffer);var ie=s=>(T[0]=s,ae[0]);var ne=s=>(ae[0]=s,T[0]);var be=(s,e,t)=>ne(Math.trunc(Math.fround(Math.fround(Math.fround(ie(s))*e)+t)));var Me=(s,e)=>(s=Math.fround(s),[s,Math.fround(Math.fround(ie(Math.fround(e)))-Math.fround(s*1065353216))]);var ee=Me(-.5,ne(1064354972));var F=class{directions={value:[new A$1,new A$1,new A$1]};colors={value:[new A$1,new A$1,new A$1]};ambient={value:new ct};cameraSpace={value:1};cube={value:null};cubeMatrix={value:new ze};envMode={value:1};sceneLight={value:0}};var k=class{vectors={value:[new ct,new ct,new ct,new ct]};lit={value:0};env={value:0};paint={value:0};alphaTest={value:1};blend={value:10};repeat={value:new ve$1}};function we(s,e,t,a,r){let n=s.onBeforeCompile,o=s.customProgramCacheKey;s.onBeforeCompile=(i,l)=>{n.call(s,i,l),Object.assign(i.uniforms,{ps2LightDirections:e.directions,ps2LightColors:e.colors,ps2Ambient:e.ambient,ps2CameraSpace:e.cameraSpace,ps2Cube:e.cube,ps2CubeMatrix:e.cubeMatrix,ps2EnvMode:e.envMode,ps2SceneLight:e.sceneLight,ps2Vectors:t.vectors,ps2Lit:t.lit,ps2Env:t.env,ps2Paint:t.paint,ps2AlphaTest:t.alphaTest,ps2Blend:t.blend,ps2Repeat:t.repeat}),i.uniforms.ps2MapSrgb={get value(){return s.map?.colorSpace===`srgb`?1:0}},i.vertexShader=i.vertexShader.replace(`#include <fog_pars_vertex>`,`#include <fog_pars_vertex>
        ${a?`attribute vec3 _game_normal;`:``}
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
          vec3 n = ${a?`_game_normal`:`normal`};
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
        }`),i.fragmentShader=i.fragmentShader.replace(`#include <fog_pars_fragment>`,`#include <fog_pars_fragment>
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
        }`)},s.customProgramCacheKey=()=>`${o.call(s)}|nfs6-ps2-car-${a?`game`:`normal`}-${r?`srgb`:`linear`}`,s.needsUpdate=!0}var Se=/^(?:hp|mp|lp|vlp)_(tire|brake|wheel_blur)_(fl|fr|rr|rl)(?:__|$)/;var te=[`fl`,`fr`,`rl`,`rr`];var se=class{info;skins;baseUrl;wheels=[];spinAngle=0;materials={};originalMaps=new Map;textureLoader=new Zx;textures={};animations=[];start=performance.now();lightingUniforms=new F;shaded=[];envEnabled=!0;_skin=null;get skin(){return this._skin}set skin(e){let t=this.skins.find(a=>a.name===e);t&&(this._skin=e,this.setMap(`skin`,t.texture),t.texture_b&&this.setMap(`skin_b`,t.texture_b),this.updateMaterials())}_raceMaterials=!1;get raceMaterials(){return this._raceMaterials}set raceMaterials(e){this._raceMaterials=e,this.updateMaterials()}_lighting=Z;get lighting(){return this._lighting}set lighting(e){this._lighting=e,this.updateLights()}_sceneLighting=null;get sceneLighting(){return this._sceneLighting}set sceneLighting(e){this._sceneLighting=e,this.updateLights()}get hasGameShading(){return this.shaded.length>0}_lights={headlights:!1,night:!1,traffic:!1,braking:!1,reversing:!1,siren:0};get lights(){return t({},this._lights)}setLights(e){Object.assign(this._lights,e),this.updateLightSlots();for(let t of this.flares)t.mesh.visible=this.mayShow(t.flare)}get frame(){return Math.floor((performance.now()-this.start)*60/1e3)}slotsOn=new Map;updateLightSlots(){for(let[e,t]of Object.entries(ve(this._lights,this.frame)))if(this.slotsOn.get(e)!==t){this.slotsOn.set(e,t);let a=this.info.lights[R[e]],r=t?a?.on:a?.off;r&&this.setMap(e,r)}}get headlightsOn(){return this._lights.headlights}set headlightsOn(e){this.setLights({headlights:e})}get brakeLightsOn(){return this._lights.braking}set brakeLightsOn(e){this.setLights({braking:e})}hasFlare(e){return this.flareLights.some(t=>t.startsWith(e))}get hasHeadlights(){return this.hasLights||this.hasFlare(`headlight_`)}get hasBrakeLights(){return this.hasLights||this.hasFlare(`brakelight_`)}get hasReverseLights(){return this.hasFlare(`reverse_`)}get reverseLightsOn(){return this._lights.reversing}set reverseLightsOn(e){this.setLights({reversing:e})}get hasSiren(){return this.hasFlare(`siren_`)}get sirenActive(){return this._lights.siren!==0}set sirenActive(e){this.setLights({siren:e?this._lights.siren||1:0})}hasNitrous=!1;nitrous=!1;hasDamage=!1;damage=0;update(e){this.speed!==0&&(this.spinAngle-=this.speed/this.wheelRadius*(e/1e3),this.updateWheels())}hasWheelSlip=!1;frontWheelspin=!1;rearWheelspin=!1;frontWheelsLocked=!1;rearWheelsLocked=!1;groundSpeed=0;get wheelPositions(){let e=te.map((t,a)=>this.wheels.find(r=>r.wheel===a&&r.tyre));return e.every(t=>!!t)?e.map(t=>t.rest.toArray()):[]}setWheelLift(e,t){for(let{mesh:a,wheel:r,rest:n}of this.wheels)r===e&&a.position.set(n.x,n.y,n.z+t)}get flareLights(){return[...new Set(this.flares.map(e=>e.flare.light))]}speed=0;_steeringAngle=0;get steeringAngle(){return this._steeringAngle}set steeringAngle(e){this._steeringAngle=e,this.updateWheels()}get hasWheels(){return this.wheels.length>0}get hasLights(){return Object.entries(R).some(([e,t])=>!!this.info.lights[t]&&!!this.materials[e])}get wheelRadius(){return this.info.wheels[0]?.radius||.33}constructor(e,t,a,r,n={}){this.info=t,this.skins=a,this.baseUrl=r,this.lighting=Z;let o=[];e.traverse(i=>{if(!(i instanceof ee$1))return;let l=i.geometry,p=t.meshes?.[i.name]||t.meshes?.[i.parent?.name||``];p&&!(i.material instanceof Array)&&this.shade(i,p,!!n.srgbVertexColors);for(let h of i.material instanceof Array?i.material:[i.material]){!p&&l.getAttribute(`color`)&&!h.vertexColors&&(h.vertexColors=!0,h.needsUpdate=!0);let u=this.materials[h.name]||=[];u.includes(h)||(u.push(h),this.originalMaps.set(h,h.map||null)),R[h.name]&&!o.includes(i)&&o.push(i)}let c=Se.exec(i.name),d=c&&t.wheels.find(h=>h.name===c[2]);if(c&&d){let h=new A$1(...d.position);l.translate(-h.x,-h.y,-h.z),i.position.add(h),i.rotation.order=`ZXY`,this.wheels.push({mesh:i,isFront:c[2].startsWith(`f`),spins:c[1]!==`brake`,wheel:te.indexOf(c[2]),tyre:c[1]===`tire`,rest:i.position.clone()})}}),this.skins.length>0&&this.materials.skin&&(this._skin=this.skins[0].name),this.updateMaterials(),this.setupFlares(e);for(let i of o){let l=i.onBeforeRender;i.onBeforeRender=(...p)=>{l.apply(i,p),this._lights.siren&&this.updateLightSlots()}}}flares=[];flareGeometry=null;setupFlares(e){if(!this.info.flares?.length)return;let t=K();this.flareGeometry=t;let a=this.info.textures?.HEADLIGHTFLAREINNER,r=this.info.flare_texture?this.texture(this.info.flare_texture):null,n=new A$1,o=new A$1,i=new A$1,l=new ct,p=new A$1;for(let c of this.info.flares)ue[c.type]?.forEach((d,h)=>{let u=new xt({transparent:!0,blending:(a?.alpha_blend??72)===68?1:2,depthWrite:!1,side:2,toneMapped:!1});u.onBeforeCompile=m=>{m.fragmentShader=m.fragmentShader.replace(`#include <opaque_fragment>`,`#include <opaque_fragment>
            gl_FragColor.rgb = sRGBTransferEOTF( vec4( clamp( gl_FragColor.rgb, 0.0, 1.0 ), 1.0 ) ).rgb;`)},u.customProgramCacheKey=()=>`nfs6-ps2-flare`,r?.then(m=>{u.map=m,u.needsUpdate=!0},m=>console.warn(`Could not load the flare texture ${this.info.flare_texture}`,m));let g=new ee$1(t,u);g.name=`flare_${c.light}_${h}`,g.matrixAutoUpdate=!1,g.frustumCulled=!1,g.renderOrder=3,g.visible=!1;let b=new A$1(...c.position),oe=c.type===4||c.type===5;g.onBeforeRender=(m,ye,x)=>{let le=this.frame,O=me(c.light,this._lights,le);e.updateWorldMatrix(!0,!1),p.copy(b).applyMatrix4(e.matrixWorld),l.set(p.x,p.y,p.z,1).applyMatrix4(x.matrixWorldInverse).applyMatrix4(x.projectionMatrix);let he=Math.abs(l.x)<=l.w&&Math.abs(l.y)<=l.w&&Math.abs(l.z)<=l.w;n.setFromMatrixPosition(x.matrixWorld),o.subVectors(n,p).normalize(),i.set(...c.direction).transformDirection(e.matrixWorld);let{half:W,color:M}=_e(d,O,oe?Math.abs(o.dot(i)):o.dot(i),Q(x,p),de/2/X(x));u.opacity=he&&O>0&&W>0?M[3]/128:0,u.color.setRGB(M[0]/128,M[1]/128,M[2]/128),J(g.matrixWorld,x,W,o,p.addScaledVector(o,d.offset))},e.add(g),this.flares.push({flare:c,layer:h,mesh:g,position:b})})}moveDummy(e,t){let a=+e;for(let r of this.flares)r.flare.marker===a&&r.position.set(...t)}mayShow(e){let t=this._lights;return e.light.startsWith(`headlight_`)?t.headlights||t.night&&!t.traffic:e.light.startsWith(`brakelight_`)?t.braking||t.traffic:e.light.startsWith(`reverse_`)?t.reversing:t.siren!==0}shade(e,t,a){let r=e.material.clone();e.material=r;let n=this.info.textures?.[r.name],o=new k;o.lit.value=t.vu_flags&128?1:0,o.env.value=t.vu_flags&256?1:0,o.paint.value=n?.vertex_lit_env?1:0,o.alphaTest.value=n&&n.alpha_test?1:0,o.blend.value=n?.alpha_blend??10;let i=r.map;o.repeat.value.set(n?n.repeat[0]?1:0:i?.wrapS===1e3?1:0,n?n.repeat[1]?1:0:i?.wrapT===1e3?1:0),r.transparent=o.blend.value!==10,r.blending=o.blend.value===72?2:1,o.blend.value!==10&&(r.depthWrite=!1),r.alphaTest=0,r.toneMapped=!1;let l=e.geometry;l.getAttribute(`color`)&&(r.vertexColors=!0),we(r,this.lightingUniforms,o,!!l.getAttribute(`_game_normal`),a),this.shaded.push({uniforms:o,lightingMaterial:t.lighting_material});let p=n?.animation&&i?new w(i,n.animation,d=>this.texture(`textures/${d}.png`)):null;p&&this.animations.push(p);let c=e.onBeforeRender;e.onBeforeRender=(d,h,u,...g)=>{c.call(e,d,h,u,...g),this.updateEnvironment(h);let b=p?.at((performance.now()-this.start)/1e3);b&&(r.map=b)}}updateLights(){let e=this.lightingUniforms,t=this._sceneLighting,a=t?{space:`world`,directions:[t.direction,[0,0,1],[0,0,1]],colors:[t.color.map(r=>r*128),[0,0,0],[0,0,0]],ambient:this._lighting.ambient}:this._lighting;a.directions.forEach((r,n)=>e.directions.value[n].set(...r)),a.colors.forEach((r,n)=>e.colors.value[n].set(...r)),e.ambient.value.set(...a.ambient,128),e.cameraSpace.value=a.space===`camera`?1:0}updateMaterials(){let e=this.skins.find(t=>t.name===this._skin)?.lighting_material||null;for(let{uniforms:t,lightingMaterial:a}of this.shaded){let r=a===`CARSKIN`?e:a,n=r&&this.info.lighting_materials?.[r]||this.info.lighting_materials?.Default,o=n?this._raceMaterials?n.race:n.frontend:new Array(16).fill(0);t.vectors.value.forEach((i,l)=>i.fromArray(o,l*4))}}updateEnvironment(e){let t=this.lightingUniforms,a=y(e,t.cubeMatrix.value);t.cube.value=a,t.envMode.value=this.envEnabled&&a?this._raceMaterials?2:1:0,t.sceneLight.value=this._sceneLighting&&a?1:0}texture(e){let t=this.textures[e];return t||(t=this.textures[e]=this.textureLoader.loadAsync(this.baseUrl+e),t.catch(()=>{this.textures[e]===t&&delete this.textures[e]})),t}wantedMaps=new Map;mapCopies=new Map;setMap(e,t){for(let a of this.materials[e]||[]){let r=this.originalMaps.get(a);if(!t||!r||this.wantedMaps.get(a)===t)continue;this.wantedMaps.set(a,t);let n=`${r.uuid}
${t}`,o=this.mapCopies.get(n);o||(o=this.texture(t).then(i=>{let l=i.clone();return l.flipY=r.flipY,l.wrapS=r.wrapS,l.wrapT=r.wrapT,l.colorSpace=r.colorSpace,l.anisotropy=r.anisotropy,l.magFilter=r.magFilter,l.minFilter=r.minFilter,l.needsUpdate=!0,l}),this.mapCopies.set(n,o)),o.then(i=>{let l=a;this.wantedMaps.get(a)===t&&l.map!==i&&(l.map=i,l.needsUpdate=!0)},i=>{this.mapCopies.get(n)===o&&this.mapCopies.delete(n),this.wantedMaps.get(a)===t&&this.wantedMaps.delete(a),console.warn(`Could not load ${t}`,i)})}}updateWheels(){for(let{mesh:e,isFront:t,spins:a}of this.wheels)e.rotation.set(a?this.spinAngle:0,0,t?this._steeringAngle:0)}dispose(){for(let{mesh:e}of this.flares)e.removeFromParent(),e.material.dispose();this.flareGeometry?.dispose();for(let e of this.mapCopies.values())e.then(t=>t.dispose()).catch(()=>{});this.animations.forEach(e=>e.dispose());for(let e of Object.values(this.textures))e.then(t=>t.dispose()).catch(()=>{})}};export{ee as a,X as i,K as n,se as o,Q as r,w as s,J as t};