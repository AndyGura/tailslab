import{B as lt,D as U_,K as qi,P as cs,Q as xt,a as C,d as Fe,n as Ae,q as se}from"./chunk-w304jYey.js";import{a as y,i as k$1,r as d$1}from"./chunk-DjDUQRL9.js";import{t as c}from"./chunk-BwVfUUym.js";var k={space:`camera`,directions:[[6.82,-6.1,-8.56],[-5,-1,0],[1.28,-1.17,1.28]],colors:[[80,80,80],[64,64,64],[128,128,180]],ambient:[32,32,32]};var x=new Float32Array(1);var B=new Int32Array(x.buffer);var I=n=>(x[0]=n,B[0]);var U=n=>(B[0]=n,x[0]);var $=(n,e)=>(n=Math.fround(n),[n,Math.fround(Math.fround(I(Math.fround(e)))-Math.fround(n*1065353216))]);var O=$(-.5,U(1064354972));var g=class{directions={value:[new C,new C,new C]};colors={value:[new C,new C,new C]};ambient={value:new xt};cameraSpace={value:1};cube={value:null};cubeMatrix={value:new Fe};envMode={value:1};sceneLight={value:0}};var d=class{vectors={value:[new xt,new xt,new xt,new xt]};lit={value:0};env={value:0};paint={value:0};alphaTest={value:1};blend={value:10};repeat={value:new Ae}};function W(n,e,t,i,a){let r=n.onBeforeCompile,s=n.customProgramCacheKey;n.onBeforeCompile=(l,c)=>{r.call(n,l,c),Object.assign(l.uniforms,{ps2LightDirections:e.directions,ps2LightColors:e.colors,ps2Ambient:e.ambient,ps2CameraSpace:e.cameraSpace,ps2Cube:e.cube,ps2CubeMatrix:e.cubeMatrix,ps2EnvMode:e.envMode,ps2SceneLight:e.sceneLight,ps2Vectors:t.vectors,ps2Lit:t.lit,ps2Env:t.env,ps2Paint:t.paint,ps2AlphaTest:t.alphaTest,ps2Blend:t.blend,ps2Repeat:t.repeat}),l.uniforms.ps2MapSrgb={get value(){return n.map?.colorSpace===`srgb`?1:0}},l.vertexShader=l.vertexShader.replace(`#include <fog_pars_vertex>`,`#include <fog_pars_vertex>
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
        ${d$1}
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
          ps2R *= ps2Pow( dot( ps2R, ps2R ), vec2( ${O[0].toFixed(1)}, ${O[1].toFixed(1)} ) );
          vPs2Reflect = ps2R;
          // the raw vertex colour, 0..255 (OBJ colours are sRGB to three.js, GLB COLOR_0 alpha is / 128)
          #if defined( USE_COLOR_ALPHA )
          vec4 c = vec4( color.rgb, color.a * 128.0 / 255.0 );
          #elif defined( USE_COLOR )
          vec4 c = vec4( color.rgb, 128.0 / 255.0 );
          #else
          vec4 c = vec4( 128.0 / 255.0 );
          #endif
          ${a?`c.rgb = mix( c.rgb * 12.92, pow( max( c.rgb, 0.0 ), vec3( 1.0 / 2.4 ) ) * 1.055 - 0.055, step( 0.0031308, c.rgb ) );`:``}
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
        }`),l.fragmentShader=l.fragmentShader.replace(`#include <fog_pars_fragment>`,`#include <fog_pars_fragment>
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
        }`)},n.customProgramCacheKey=()=>`${s.call(n)}|nfs6-ps2-car-${i?`game`:`normal`}-${a?`srgb`:`linear`}`,n.needsUpdate=!0}var q=/^(?:hp|mp|lp|vlp)_(tire|brake|wheel_blur)_(fl|fr|rr|rl)(?:__|$)/;var z=class{info;skins;baseUrl;wheels=[];spinAngle=0;materials={};originalMaps=new Map;textureLoader=new cs;textures={};animationTimer=null;start=performance.now();lightingUniforms=new g;shaded=[];envEnabled=!0;_skin=null;get skin(){return this._skin}set skin(e){let t=this.skins.find(i=>i.name===e);t&&(this._skin=e,this.setMap(`skin`,t.texture),t.texture_b&&this.setMap(`skin_b`,t.texture_b),this.updateMaterials())}_raceMaterials=!1;get raceMaterials(){return this._raceMaterials}set raceMaterials(e){this._raceMaterials=e,this.updateMaterials()}_lighting=k;get lighting(){return this._lighting}set lighting(e){this._lighting=e,this.updateLights()}_sceneLighting=null;get sceneLighting(){return this._sceneLighting}set sceneLighting(e){this._sceneLighting=e,this.updateLights()}get hasGameShading(){return this.shaded.length>0}_headlightsOn=!1;get headlightsOn(){return this._headlightsOn}set headlightsOn(e){this._headlightsOn=e,this.setLight(`headlight`,e)}_brakeLightsOn=!1;get brakeLightsOn(){return this._brakeLightsOn}set brakeLightsOn(e){this._brakeLightsOn=e,this.setLight(`brakelight`,e)}_speed=0;get speed(){return this._speed}set speed(e){let t=this._speed!==0;this._speed=e,t!==(e!==0)&&(this.animationTimer&&(clearInterval(this.animationTimer),this.animationTimer=null),e!==0&&(this.animationTimer=setInterval(()=>{this.spinAngle-=this._speed/this.wheelRadius/60,this.updateWheels()},1e3/60)))}_steeringAngle=0;get steeringAngle(){return this._steeringAngle}set steeringAngle(e){this._steeringAngle=e,this.updateWheels()}get hasWheels(){return this.wheels.length>0}get hasLights(){return Object.keys(this.info.lights).some(e=>!!this.materials[e])}get wheelRadius(){return this.info.wheels[0]?.radius||.33}constructor(e,t,i,a,r={}){this.info=t,this.skins=i,this.baseUrl=a,this.lighting=k,e.traverse(s=>{if(!(s instanceof se))return;let l=s.geometry,c=t.meshes?.[s.name]||t.meshes?.[s.parent?.name||``];c&&!(s.material instanceof Array)&&this.shade(s,c,!!r.srgbVertexColors);for(let o of s.material instanceof Array?s.material:[s.material]){!c&&l.getAttribute(`color`)&&!o.vertexColors&&(o.vertexColors=!0,o.needsUpdate=!0);let f=this.materials[o.name]||=[];f.includes(o)||(f.push(o),this.originalMaps.set(o,o.map||null))}let h=q.exec(s.name),v=h&&t.wheels.find(o=>o.name===h[2]);if(h&&v){let o=new C(...v.position);l.translate(-o.x,-o.y,-o.z),s.position.add(o),s.rotation.order=`ZXY`,this.wheels.push({mesh:s,isFront:h[2].startsWith(`f`),spins:h[1]!==`brake`})}}),this.skins.length>0&&this.materials.skin&&(this._skin=this.skins[0].name),this.updateMaterials()}shade(e,t,i){let a=e.material.clone();e.material=a;let r=this.info.textures?.[a.name],s=new d;s.lit.value=t.vu_flags&128?1:0,s.env.value=t.vu_flags&256?1:0,s.paint.value=r?.vertex_lit_env?1:0,s.alphaTest.value=r&&r.alpha_test?1:0,s.blend.value=r?.alpha_blend??10;let l=a.map;s.repeat.value.set(r?r.repeat[0]?1:0:l?.wrapS===1e3?1:0,r?r.repeat[1]?1:0:l?.wrapT===1e3?1:0),a.transparent=s.blend.value!==10,a.blending=s.blend.value===72?2:1,s.blend.value!==10&&(a.depthWrite=!1),a.alphaTest=0,a.toneMapped=!1;let c$1=e.geometry;c$1.getAttribute(`color`)&&(a.vertexColors=!0),W(a,this.lightingUniforms,s,!!c$1.getAttribute(`_game_normal`),i),this.shaded.push({uniforms:s,lightingMaterial:t.lighting_material});let h=r?.animation&&l?new c(l,r.animation,o=>this.texture(`textures/${o}.png`)):null,v=e.onBeforeRender;e.onBeforeRender=(o,f,N,...V)=>{v.call(e,o,f,N,...V),this.updateEnvironment(f);let b=h?.at((performance.now()-this.start)/1e3);b&&(a.map=b)}}updateLights(){let e=this.lightingUniforms,t=this._sceneLighting,i=t?{space:`world`,directions:[t.direction,[0,0,1],[0,0,1]],colors:[t.color.map(a=>a*128),[0,0,0],[0,0,0]],ambient:this._lighting.ambient}:this._lighting;i.directions.forEach((a,r)=>e.directions.value[r].set(...a)),i.colors.forEach((a,r)=>e.colors.value[r].set(...a)),e.ambient.value.set(...i.ambient,128),e.cameraSpace.value=i.space===`camera`?1:0}updateMaterials(){let e=this.skins.find(t=>t.name===this._skin)?.lighting_material||null;for(let{uniforms:t,lightingMaterial:i}of this.shaded){let a=i===`CARSKIN`?e:i,r=a&&this.info.lighting_materials?.[a]||this.info.lighting_materials?.Default,s=r?this._raceMaterials?r.race:r.frontend:new Array(16).fill(0);t.vectors.value.forEach((l,c)=>l.fromArray(s,c*4))}}updateEnvironment(e){let t=this.lightingUniforms,i=y(e,t.cubeMatrix.value);t.cube.value=i,t.envMode.value=this.envEnabled&&i?this._raceMaterials?2:1:0,t.sceneLight.value=this._sceneLighting&&i?1:0}texture(e){return this.textures[e]||=this.textureLoader.loadAsync(this.baseUrl+e)}setMap(e,t){for(let i of this.materials[e]||[]){let a=this.originalMaps.get(i);!t||!a||this.texture(t).then(r=>{let s=r.clone();s.flipY=a.flipY,s.wrapS=a.wrapS,s.wrapT=a.wrapT,s.colorSpace=a.colorSpace,s.anisotropy=a.anisotropy,s.magFilter=a.magFilter,s.minFilter=a.minFilter,s.needsUpdate=!0,i.map=s,i.needsUpdate=!0})}}setLight(e,t){let i=this.info.lights[e],a=t?i?.on:i?.off;a&&this.setMap(e,a)}updateWheels(){for(let{mesh:e,isFront:t,spins:i}of this.wheels)e.rotation.set(i?this.spinAngle:0,0,t?this._steeringAngle:0)}dispose(){this.animationTimer&&(clearInterval(this.animationTimer),this.animationTimer=null)}};var F=`Showroom`;var G=`Scene`;function Q(n){return[{label:`Lighting`,type:`radio`,options:[F,G],value:F,change:e=>n.sceneLighting=e===G?k$1(U_):null},{label:`Reflections`,type:`checkbox`,value:n.envEnabled,change:e=>n.envEnabled=e},{label:`Race materials`,type:`checkbox`,value:n.raceMaterials,change:e=>n.raceMaterials=e}]}export{z as n,Q as t};