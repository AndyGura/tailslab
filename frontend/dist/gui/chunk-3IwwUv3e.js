import{It as U}from"./chunk-C1ZAtSFy.js";import{Ct as lt,Nt as we,Pt as wt,V as Tt,W as Ve,_t as hn,c as C,f as Et,h as Ge,j as Ln,v as Gt,wt as ne}from"./chunk-6JW1Mug9.js";import{a as y,r as d}from"./chunk-DuYU3hRq.js";var le=(a,e,t)=>e>0?Math.trunc(a*t)%e:0;var S=class{animation;frames;constructor(e,t,i){this.animation=t,this.frames=t.frames.map((r,n)=>n===0?e:null),t.frames.forEach((r,n)=>{n===0||!r||i(r).then(o=>{let s=o.clone();s.colorSpace=e.colorSpace,s.wrapS=e.wrapS,s.wrapT=e.wrapT,s.flipY=e.flipY,s.anisotropy=e.anisotropy,s.magFilter=e.magFilter,s.minFilter=e.minFilter,s.needsUpdate=!0,this.frames[n]=s})})}at(e){return this.frames[le(this.animation.fps,this.frames.length,e)]}};var R={size:[0,64],color:[[0,0,0,0],[100,120,170,80]],power:1.45,offset:.8,scale:[.01,.015]};var F={size:[28,28],color:[[0,0,0,0],[100,120,140,20]],power:3,offset:.8,scale:[.01,.015]};var b=(a,e,t,i,r,n=1)=>({size:a,color:[e,t],power:n,offset:i,scale:r});var ce=[[R,F],[b([20,30],[0,0,0,0],[128,0,0,80],.2,[.01,.02])],[b([20,20],[0,0,0,0],[255,255,255,128],.2,[.005,.01],1.2)],[b([20,20],[0,0,0,0],[128,128,128,128],.2,[.005,.01])],[b([30,40],[128,64,64,48],[128,64,64,128],1,[.01,.02])],[b([30,40],[64,64,128,48],[64,64,128,128],1,[.01,.02])],[b([30,40],[128,128,128,32],[128,128,128,128],1,[.01,.02])],[R,F],[R,F]];var he=512;var pe={1:{siren_red:[1,1,0,0,0,0,0,0,1,1,0,0,0,0,0,0],siren_blue:[0,0,0,0,0,0,1,1,0,0,0,0,0,0,1,1],siren_white:[0,0,1,1,0,0,0,0,0,0,1,1,0,0,0,0]},2:{siren_red:[1,1,1,1,0,0,0,0],siren_blue:[0,0,1,1,1,1,0,0],siren_white:[1,1,1,1,0,0,0,0]}};var J=[1,1,1,1,1,1,1,1,0,0,0,0,0,0,0,0];var T={headlight_left:`headlight`,headlight_right:`headlight`,brakelight_left:`brakelight`,brakelight_right:`brakelight`};var fe=(a,e,t)=>{let i=0;if(a===`headlight_left`||a===`headlight_right`)i=(e.night&&!e.traffic?.75:0)+(e.headlights?1:0);else if(a.startsWith(`brakelight_`))i=(e.traffic?.7:0)+(e.braking?1:0);else if(a.startsWith(`reverse_`))i=e.reversing?1:0;else if(e.siren)if(a===`siren_headlight_left`||a===`siren_headlight_right`)i=J[t&15]!==0==(a===`siren_headlight_left`)?1:0;else{let r=pe[e.siren===2?2:1][a];i=r?.[(e.siren===2?t:t>>1)&r.length-1]?1:0}return Math.min(i,1)};var ue=(a,e)=>{let t=a.headlights||a.night,i=J[e&15]!==0;return{headlight_left:t||a.siren!==0&&i,headlight_right:t||a.siren!==0&&!i,brakelight_left:a.braking,brakelight_right:a.braking}};var ge=(a,e)=>(e=Math.fround(e),de(Math.max(Math.fround(a),Math.fround(.01)),e,Math.fround(1065353216-Math.fround(e*1065353216))));var me=(a,e,t,i,r)=>{let n=Math.fround(ge(t,a.power)*e),o=a.size[0]+(a.size[1]-a.size[0])*n,s=Math.min(Math.max(i/r,a.scale[0]),a.scale[1]),[l,u]=a.color;return{half:o>0?o*s:0,color:l.map((f,h)=>Math.trunc(f+(u[h]-f)*n)&255)}};var K={space:`camera`,directions:[[6.82,-6.1,-8.56],[-5,-1,0],[1.28,-1.17,1.28]],colors:[[80,80,80],[64,64,64],[128,128,180]],ambient:[32,32,32]};var z=new Float32Array(1);var Z=new Int32Array(z.buffer);var ee=a=>(z[0]=a,Z[0]);var te=a=>(Z[0]=a,z[0]);var de=(a,e,t)=>te(Math.trunc(Math.fround(Math.fround(Math.fround(ee(a))*e)+t)));var ve=(a,e)=>(a=Math.fround(a),[a,Math.fround(Math.fround(ee(Math.fround(e)))-Math.fround(a*1065353216))]);var X=ve(-.5,te(1064354972));var k=class{directions={value:[new C,new C,new C]};colors={value:[new C,new C,new C]};ambient={value:new Et};cameraSpace={value:1};cube={value:null};cubeMatrix={value:new Ge};envMode={value:1};sceneLight={value:0}};var O=class{vectors={value:[new Et,new Et,new Et,new Et]};lit={value:0};env={value:0};paint={value:0};alphaTest={value:1};blend={value:10};repeat={value:new we}};function _e(a,e,t,i,r){let n=a.onBeforeCompile,o=a.customProgramCacheKey;a.onBeforeCompile=(s,l)=>{n.call(a,s,l),Object.assign(s.uniforms,{ps2LightDirections:e.directions,ps2LightColors:e.colors,ps2Ambient:e.ambient,ps2CameraSpace:e.cameraSpace,ps2Cube:e.cube,ps2CubeMatrix:e.cubeMatrix,ps2EnvMode:e.envMode,ps2SceneLight:e.sceneLight,ps2Vectors:t.vectors,ps2Lit:t.lit,ps2Env:t.env,ps2Paint:t.paint,ps2AlphaTest:t.alphaTest,ps2Blend:t.blend,ps2Repeat:t.repeat}),s.uniforms.ps2MapSrgb={get value(){return a.map?.colorSpace===`srgb`?1:0}},s.vertexShader=s.vertexShader.replace(`#include <fog_pars_vertex>`,`#include <fog_pars_vertex>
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
        ${d}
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
          ps2R *= ps2Pow( dot( ps2R, ps2R ), vec2( ${X[0].toFixed(1)}, ${X[1].toFixed(1)} ) );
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
        }`),s.fragmentShader=s.fragmentShader.replace(`#include <fog_pars_fragment>`,`#include <fog_pars_fragment>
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
        }`)},a.customProgramCacheKey=()=>`${o.call(a)}|nfs6-ps2-car-${i?`game`:`normal`}-${r?`srgb`:`linear`}`,a.needsUpdate=!0}var xe=/^(?:hp|mp|lp|vlp)_(tire|brake|wheel_blur)_(fl|fr|rr|rl)(?:__|$)/;var Q=class{info;skins;baseUrl;wheels=[];spinAngle=0;materials={};originalMaps=new Map;textureLoader=new Ln;textures={};animationTimer=null;start=performance.now();lightingUniforms=new k;shaded=[];envEnabled=!0;_skin=null;get skin(){return this._skin}set skin(e){let t=this.skins.find(i=>i.name===e);t&&(this._skin=e,this.setMap(`skin`,t.texture),t.texture_b&&this.setMap(`skin_b`,t.texture_b),this.updateMaterials())}_raceMaterials=!1;get raceMaterials(){return this._raceMaterials}set raceMaterials(e){this._raceMaterials=e,this.updateMaterials()}_lighting=K;get lighting(){return this._lighting}set lighting(e){this._lighting=e,this.updateLights()}_sceneLighting=null;get sceneLighting(){return this._sceneLighting}set sceneLighting(e){this._sceneLighting=e,this.updateLights()}get hasGameShading(){return this.shaded.length>0}_lights={headlights:!1,night:!1,traffic:!1,braking:!1,reversing:!1,siren:0};get lights(){return U({},this._lights)}setLights(e){Object.assign(this._lights,e),this.updateLightSlots();for(let t of this.flares)t.mesh.visible=this.mayShow(t.flare)}get frame(){return Math.floor((performance.now()-this.start)*60/1e3)}slotsOn=new Map;updateLightSlots(){for(let[e,t]of Object.entries(ue(this._lights,this.frame)))if(this.slotsOn.get(e)!==t){this.slotsOn.set(e,t);let i=this.info.lights[T[e]],r=t?i?.on:i?.off;r&&this.setMap(e,r)}}get headlightsOn(){return this._lights.headlights}set headlightsOn(e){this.setLights({headlights:e})}get brakeLightsOn(){return this._lights.braking}set brakeLightsOn(e){this.setLights({braking:e})}hasFlare(e){return this.flareLights.some(t=>t.startsWith(e))}get hasHeadlights(){return this.hasLights||this.hasFlare(`headlight_`)}get hasBrakeLights(){return this.hasLights||this.hasFlare(`brakelight_`)}get hasReverseLights(){return this.hasFlare(`reverse_`)}get reverseLightsOn(){return this._lights.reversing}set reverseLightsOn(e){this.setLights({reversing:e})}get hasSiren(){return this.hasFlare(`siren_`)}get sirenActive(){return this._lights.siren!==0}set sirenActive(e){this.setLights({siren:e?this._lights.siren||1:0})}hasNitrous=!1;nitrous=!1;hasDamage=!1;damage=0;update(e){}get flareLights(){return[...new Set(this.flares.map(e=>e.flare.light))]}_speed=0;get speed(){return this._speed}set speed(e){let t=this._speed!==0;this._speed=e,t!==(e!==0)&&(this.animationTimer&&(clearInterval(this.animationTimer),this.animationTimer=null),e!==0&&(this.animationTimer=setInterval(()=>{this.spinAngle-=this._speed/this.wheelRadius/60,this.updateWheels()},1e3/60)))}_steeringAngle=0;get steeringAngle(){return this._steeringAngle}set steeringAngle(e){this._steeringAngle=e,this.updateWheels()}get hasWheels(){return this.wheels.length>0}get hasLights(){return Object.entries(T).some(([e,t])=>!!this.info.lights[t]&&!!this.materials[e])}get wheelRadius(){return this.info.wheels[0]?.radius||.33}constructor(e,t,i,r,n={}){this.info=t,this.skins=i,this.baseUrl=r,this.lighting=K;let o=[];e.traverse(s=>{if(!(s instanceof ne))return;let l=s.geometry,u=t.meshes?.[s.name]||t.meshes?.[s.parent?.name||``];u&&!(s.material instanceof Array)&&this.shade(s,u,!!n.srgbVertexColors);for(let c of s.material instanceof Array?s.material:[s.material]){!u&&l.getAttribute(`color`)&&!c.vertexColors&&(c.vertexColors=!0,c.needsUpdate=!0);let v=this.materials[c.name]||=[];v.includes(c)||(v.push(c),this.originalMaps.set(c,c.map||null)),T[c.name]&&!o.includes(s)&&o.push(s)}let f=xe.exec(s.name),h=f&&t.wheels.find(c=>c.name===f[2]);if(f&&h){let c=new C(...h.position);l.translate(-c.x,-c.y,-c.z),s.position.add(c),s.rotation.order=`ZXY`,this.wheels.push({mesh:s,isFront:f[2].startsWith(`f`),spins:f[1]!==`brake`})}}),this.skins.length>0&&this.materials.skin&&(this._skin=this.skins[0].name),this.updateMaterials(),this.setupFlares(e);for(let s of o){let l=s.onBeforeRender;s.onBeforeRender=(...u)=>{l.apply(s,u),this._lights.siren&&this.updateLightSlots()}}}flares=[];flareGeometry=null;setupFlares(e){if(!this.info.flares?.length)return;let t=new Ve;t.setAttribute(`position`,new wt(new Float32Array([-1,-1,0,1,-1,0,1,1,0,-1,1,0]),3)),t.setAttribute(`uv`,new wt(new Float32Array([0,0,1,0,1,1,0,1]),2)),t.setIndex([0,1,2,0,2,3]),this.flareGeometry=t;let i=this.info.textures?.HEADLIGHTFLAREINNER,r=this.info.flare_texture?this.texture(this.info.flare_texture):null,n=new C,o=new C,s=new C,l=new Et,u=new C,f=new C;for(let h of this.info.flares)ce[h.type]?.forEach((c,v)=>{let m=new Tt({transparent:!0,blending:(i?.alpha_blend??72)===68?1:2,depthWrite:!1,side:2,toneMapped:!1});m.onBeforeCompile=M=>{M.fragmentShader=M.fragmentShader.replace(`#include <opaque_fragment>`,`#include <opaque_fragment>
            gl_FragColor.rgb = sRGBTransferEOTF( vec4( clamp( gl_FragColor.rgb, 0.0, 1.0 ), 1.0 ) ).rgb;`)},m.customProgramCacheKey=()=>`nfs6-ps2-flare`,r?.then(M=>{m.map=M,m.needsUpdate=!0});let g=new ne(t,m);g.name=`flare_${h.light}_${v}`,g.matrixAutoUpdate=!1,g.frustumCulled=!1,g.renderOrder=3,g.visible=!1;let B=new C(...h.position),se=h.type===4||h.type===5;g.onBeforeRender=(M,be,d)=>{let re=this.frame,G=fe(h.light,this._lights,re);e.updateWorldMatrix(!0,!1);let x=B.clone().applyMatrix4(e.matrixWorld);l.set(x.x,x.y,x.z,1).applyMatrix4(d.matrixWorldInverse).applyMatrix4(d.projectionMatrix);let ae=Math.abs(l.x)<=l.w&&Math.abs(l.y)<=l.w&&Math.abs(l.z)<=l.w;n.setFromMatrixPosition(d.matrixWorld),o.subVectors(n,x).normalize(),s.set(...h.direction).transformDirection(e.matrixWorld);let ie=se?Math.abs(o.dot(s)):o.dot(s),ne=-x.clone().applyMatrix4(d.matrixWorldInverse).z,oe=d instanceof Gt?Math.tan(d.fov*Math.PI/360)*d.aspect:1,{half:P,color:w}=me(c,G,ie,ne,he/2/oe);m.opacity=ae&&G>0&&P>0?w[3]/128:0,m.color.setRGB(w[0]/128,w[1]/128,w[2]/128),u.setFromMatrixColumn(d.matrixWorld,0).normalize().multiplyScalar(P),f.setFromMatrixColumn(d.matrixWorld,1).normalize().multiplyScalar(P),g.matrixWorld.makeBasis(u,f,o).setPosition(x.addScaledVector(o,c.offset))},e.add(g),this.flares.push({flare:h,layer:v,mesh:g,position:B})})}moveDummy(e,t){let i=+e;for(let r of this.flares)r.flare.marker===i&&r.position.set(...t)}mayShow(e){let t=this._lights;return e.light.startsWith(`headlight_`)?t.headlights||t.night&&!t.traffic:e.light.startsWith(`brakelight_`)?t.braking||t.traffic:e.light.startsWith(`reverse_`)?t.reversing:t.siren!==0}shade(e,t,i){let r=e.material.clone();e.material=r;let n=this.info.textures?.[r.name],o=new O;o.lit.value=t.vu_flags&128?1:0,o.env.value=t.vu_flags&256?1:0,o.paint.value=n?.vertex_lit_env?1:0,o.alphaTest.value=n&&n.alpha_test?1:0,o.blend.value=n?.alpha_blend??10;let s=r.map;o.repeat.value.set(n?n.repeat[0]?1:0:s?.wrapS===1e3?1:0,n?n.repeat[1]?1:0:s?.wrapT===1e3?1:0),r.transparent=o.blend.value!==10,r.blending=o.blend.value===72?2:1,o.blend.value!==10&&(r.depthWrite=!1),r.alphaTest=0,r.toneMapped=!1;let l=e.geometry;l.getAttribute(`color`)&&(r.vertexColors=!0),_e(r,this.lightingUniforms,o,!!l.getAttribute(`_game_normal`),i),this.shaded.push({uniforms:o,lightingMaterial:t.lighting_material});let u=n?.animation&&s?new S(s,n.animation,h=>this.texture(`textures/${h}.png`)):null,f=e.onBeforeRender;e.onBeforeRender=(h,c,v,...m)=>{f.call(e,h,c,v,...m),this.updateEnvironment(c);let g=u?.at((performance.now()-this.start)/1e3);g&&(r.map=g)}}updateLights(){let e=this.lightingUniforms,t=this._sceneLighting,i=t?{space:`world`,directions:[t.direction,[0,0,1],[0,0,1]],colors:[t.color.map(r=>r*128),[0,0,0],[0,0,0]],ambient:this._lighting.ambient}:this._lighting;i.directions.forEach((r,n)=>e.directions.value[n].set(...r)),i.colors.forEach((r,n)=>e.colors.value[n].set(...r)),e.ambient.value.set(...i.ambient,128),e.cameraSpace.value=i.space===`camera`?1:0}updateMaterials(){let e=this.skins.find(t=>t.name===this._skin)?.lighting_material||null;for(let{uniforms:t,lightingMaterial:i}of this.shaded){let r=i===`CARSKIN`?e:i,n=r&&this.info.lighting_materials?.[r]||this.info.lighting_materials?.Default,o=n?this._raceMaterials?n.race:n.frontend:new Array(16).fill(0);t.vectors.value.forEach((s,l)=>s.fromArray(o,l*4))}}updateEnvironment(e){let t=this.lightingUniforms,i=y(e,t.cubeMatrix.value);t.cube.value=i,t.envMode.value=this.envEnabled&&i?this._raceMaterials?2:1:0,t.sceneLight.value=this._sceneLighting&&i?1:0}texture(e){return this.textures[e]||=this.textureLoader.loadAsync(this.baseUrl+e)}wantedMaps=new Map;mapCopies=new Map;setMap(e,t){for(let i of this.materials[e]||[]){let r=this.originalMaps.get(i);if(!t||!r||this.wantedMaps.get(i)===t)continue;this.wantedMaps.set(i,t);let n=`${r.uuid}
${t}`,o=this.mapCopies.get(n);o||(o=this.texture(t).then(s=>{let l=s.clone();return l.flipY=r.flipY,l.wrapS=r.wrapS,l.wrapT=r.wrapT,l.colorSpace=r.colorSpace,l.anisotropy=r.anisotropy,l.magFilter=r.magFilter,l.minFilter=r.minFilter,l.needsUpdate=!0,l}),this.mapCopies.set(n,o)),o.then(s=>{let l=i;this.wantedMaps.get(i)===t&&l.map!==s&&(l.map=s,l.needsUpdate=!0)})}}updateWheels(){for(let{mesh:e,isFront:t,spins:i}of this.wheels)e.rotation.set(i?this.spinAngle:0,0,t?this._steeringAngle:0)}dispose(){this.animationTimer&&(clearInterval(this.animationTimer),this.animationTimer=null);for(let{mesh:e}of this.flares)e.removeFromParent(),e.material.dispose();this.flareGeometry?.dispose();for(let e of this.mapCopies.values())e.then(t=>t.dispose())}};export{S as n,X as r,Q as t};