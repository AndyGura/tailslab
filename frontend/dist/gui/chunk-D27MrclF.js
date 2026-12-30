import{di as u$1,ui as t}from"./chunk-d13HUdO_.js";import{At as pt,Rt as ve$1,pt as ee,qt as ze,r as A,tt as Zx,ut as ct}from"./chunk-DQQzE2rl.js";import{a as y,r as b}from"./chunk-DiN6nlAl.js";import{a as ee$1,s as w}from"./chunk-K2ai6ScN.js";var re=[-.74,0,.55];var oe=(t,s)=>{if(t.type===3)return t.offset;let e=t.type===2&&t.step>0?Math.trunc(s/t.step):s;return t.speed.map(n=>{let r=e*n;return r-Math.trunc(r)})};var ae=t=>t===`nfsu2`||t===`nfsmw`?{alphaFactor:1,alphaReference:95}:t===`nfs6_ps2`?{alphaFactor:2,alphaReference:95}:{alphaFactor:2,alphaReference:170};var p={diffuse:[1,.8,.3],ambient:[.76,.96,1.28],specular:[.32,.28,.22],specularPower:11,wetness:0,sunDirection:[.09,-.46,.88]};var Y=[.27,.46,1].map(t=>t*199e-6);var j=[.18,.24,.37].map(t=>t*1099e-7);var X=0;var J=10;var ce=4;var le=[`d8a80c6d`,`4a31e2a4`,`d8a80c6e`];var _=[1/3,.02,.01];var fe=.02;var ie=45;var ve=`
  uniform float nfsmwSwayOn;
  mat3 nfsmwAxisRotation( vec3 u, float a ) {
    float c = cos( a );
    float s = sin( a );
    float t = 1.0 - c;
    return mat3(
      t * u.x * u.x + c, t * u.x * u.y + s * u.z, t * u.x * u.z - s * u.y,
      t * u.x * u.y - s * u.z, t * u.y * u.y + c, t * u.y * u.z + s * u.x,
      t * u.x * u.z + s * u.y, t * u.y * u.z - s * u.x, t * u.z * u.z + c
    );
  }
  mat3 nfsmwSway( mat4 instance, float windClock ) {
    float i = trunc( instance[3].x * 60.0 );
    float phase = sign( i ) * mod( abs( i ), 360.0 );
    float a = nfsmwSwayOn * radians( ${1.5.toFixed(1)} * sin( radians( phase + windClock ) ) );
    vec3 u = transpose( mat3( instance ) ) * vec3( 1.0, 0.0, 0.0 );
    u = length( u ) > 0.0 ? normalize( u ) : vec3( 1.0, 0.0, 0.0 );
    return nfsmwAxisRotation( vec3( 0.0, 0.0, 1.0 ), a ) * nfsmwAxisRotation( u, -a );
  }`;var me=()=>({nfsuCube:{value:null},nfsuCubeMatrix:{value:new ze},nfsuHasSky:{value:0}});function pe(t,s){let e=y(s,t.nfsuCubeMatrix.value);return t.nfsuCube.value=e,t.nfsuHasSky.value=e?1:0,e}var Q=`
uniform samplerCube nfsuCube;
uniform mat3 nfsuCubeMatrix;
uniform float nfsuHasSky;`;var de=t=>({get value(){return t.map?.colorSpace===`srgb`?1:0}});var xe=`
uniform float nfsuMapSrgb;
#ifdef USE_MAP
vec4 nfsuMapTexel( vec2 uv ) {
  vec4 texel = texture2D( map, uv );
  return nfsuMapSrgb > 0.5 ? vec4( sRGBTransferOETF( texel ).rgb, texel.a ) : texel;
}
#endif`;var T=class{sky=me();sunDirection={value:new A(...p.sunDirection).normalize()}};var u=t=>`vec3( ${t.map(s=>s.toFixed(4)).join(`, `)} )`;var ge=t=>{let s=`vNfsmwLight`;switch(t){case`worldnormalmap`:case`worldreflect`:{let e=t===`worldreflect`;return`
          vec3 N = normalize( vNfsmwNormal );
          // the tangent frame from the screen derivatives; the game's bitangent runs along its v, the export's opposite
          vec3 q0 = dFdx( vNfsuWorld );
          vec3 q1 = dFdy( vNfsuWorld );
          vec2 st0 = dFdx( uv );
          vec2 st1 = dFdy( uv );
          vec3 q1perp = cross( q1, N );
          vec3 q0perp = cross( N, q0 );
          vec3 T = q1perp * st0.x + q0perp * st1.x;
          vec3 B = q1perp * st0.y + q0perp * st1.y;
          float det = max( dot( T, T ), dot( B, B ) );
          float scale = det == 0.0 ? 0.0 : inversesqrt( det );
          vec3 m = texture2D( nfsmwNormalMap, uv ).rgb * 2.0 - 1.0;
          vec3 n = normalize( T * scale * m.x - B * scale * m.y + N * m.z );
          vec3 L = nfsmwSunDirection;
          vec3 E = normalize( cameraPosition - vNfsuWorld );
          float nl = dot( n, L );
          vec3 R = 2.0 * nl * n - L;
          vec4 specularTexel = texture2D( nfsmwSpecularMap, uv );
          vec3 specular = pow( clamp( dot( R, E ), 0.0, 1.0 ), ${p.specularPower.toFixed(1)} )
            * ${u(p.specular)} * specularTexel.rgb${e?` * 2.0`:``};
          vec3 rgb = texel.rgb * c.rgb * ${u(p.ambient)} * vNfsmwExtinction
            + texel.rgb * clamp( nl, 0.0, 1.0 ) * ${u(p.diffuse)} + specular;
          ${e?`vec3 reflected = nfsuHasSky > 0.5
            ? sRGBTransferOETF( vec4( textureCube( nfsuCube, nfsuCubeMatrix * reflect( -E, n ) ).rgb, 1.0 ) ).rgb
            : vec3( 0.0 );
          rgb += reflected * texel.a * c.a * specularTexel.r * ${p.wetness.toFixed(1)};
          nfsuOut = vec4( clamp( rgb * 2.0, 0.0, 1.0 ), 1.0 );`:`nfsuOut = vec4( clamp( rgb * 2.0, 0.0, 1.0 ), clamp( texel.a * c.a, 0.0, 1.0 ) );`}`}case`glossywindow`:return`
          vec3 N = normalize( vNfsmwNormal );
          vec3 E = normalize( cameraPosition - vNfsuWorld );
          vec3 reflected = nfsuHasSky > 0.5
            ? sRGBTransferOETF( vec4( textureCube( nfsuCube, nfsuCubeMatrix * reflect( -E, N ) ).rgb, 1.0 ) ).rgb
            : vec3( 0.0 );
          vec3 rgb = 2.0 * ( texel.rgb * ${s} + 2.0 * texel.a * vec3( vNfsmwSpecular ) ) + texel.a * reflected;
          nfsuOut = vec4( clamp( rgb, 0.0, 1.0 ), texel.a );`;case`sky`:return`
          #ifdef USE_MAP
          float cloudScroll = nfsmwClock * ${fe.toFixed(3)};
          vec4 t0 = nfsuMapTexel( vec2( vMapUv.x - 0.4 * cloudScroll, vMapUv.y ) );
          vec4 t2 = nfsuMapTexel( vec2( vMapUv.x - ( 0.2 * cloudScroll + 0.3 ), vMapUv.y ) );
          vec4 t1 = texture2D( nfsmwSkyMisc1, vNfsmwUv1 );
          float a = clamp( t0.a * t2.a * 2.0 * ${_[0].toFixed(6)}, 0.0, 1.0 );
          vec3 rgb = ( t1.rgb + t0.rgb ) * 0.5 * a + ( 1.0 - a ) * ${s};
          vec4 m2 = texture2D( nfsmwSkyMisc2, vec2( vMapUv.x - cloudScroll, vMapUv.y ) );
          rgb = mix( rgb, m2.rgb, m2.a * ${_[1].toFixed(6)} );
          vec4 m3 = texture2D( nfsmwSkyMisc3, vNfsmwUv1 );
          rgb = mix( rgb, m3.rgb, m3.a * ${_[2].toFixed(6)} );
          nfsuOut = vec4( clamp( rgb, 0.0, 1.0 ), 1.0 );
          #else
          nfsuOut = vec4( ${s}, 1.0 );
          #endif`;default:return`nfsuOut = clamp( vec4( texel.rgb * ${s} * 2.0, texel.a${t===`tree`?``:` * c.a`} ), 0.0, 1.0 );`}};function we(t,s){let e=new A(...re).normalize();return`{
            vec3 ps2N = mat3( nfsuModel ) * normal;
            ps2N = length( ps2N ) > 0.0 ? normalize( ps2N ) * length( normal ) : vec3( 0.0 );
            vec3 ps2V = vNfsuWorld - ${t?`ps2Eye`:`cameraPosition`};
            vec3 ps2R = ps2V - 2.0 * dot( ps2N, ps2V ) * ps2N;
            ps2R *= ps2Pow( dot( ps2R, ps2R ), vec2( ${ee$1[0].toFixed(1)}, ${ee$1[1].toFixed(1)} ) );
            vPs2Reflect = ps2R;
            ${t?`if ( ps2SpecularOn > 0.5 ) {
              vec3 l0 = vec3( ${e.x.toFixed(6)}, ${e.y.toFixed(6)}, ${e.z.toFixed(6)} );
              float s = ps2Pow( max( dot( ps2R, l0 ), ps2Vectors[ 0 ].z ), ps2Vectors[ 3 ].xy );
              vNfsuColor.a = floor( clamp( ps2Vectors[ 3 ].z + ps2Vectors[ 3 ].w * s, 0.0, 255.0 ) ) / 255.0;
            }`:``}
            ${s?`vPs2EnvAlpha = mod( trunc( ps2Vectors[ 1 ].w
              + ps2Vectors[ 2 ].w * dot( ps2R, vec3( viewMatrix[ 0 ][ 2 ], viewMatrix[ 1 ][ 2 ], viewMatrix[ 2 ][ 2 ] ) ) ), 256.0 );`:`vPs2EnvAlpha = 0.0;`}
          }`}function he(t,s,e){return`{
            vec3 ps2Add = vec3( 0.0 );
            ${t?`if ( ps2SpecularOn > 0.5 ) {
              #ifdef USE_MAP
              vec3 falloff = floor( texture2D( ps2SpecularMap, vMapUv ).rgb * 255.0 + 0.5 ) / 255.0;
              ps2Add += falloff * c.rgb * 2.0 * ( texel.a * c.a * 2.0 );
              #endif
            }`:``}
            ${s?`if ( ps2EnvironmentOn > 0.5 ) {
              vec3 envTexel = sRGBTransferOETF( vec4( textureCube( ps2Environment, normalize( vPs2Reflect ) ).rgb, 1.0 ) ).rgb;
              ps2Add += envTexel * vPs2EnvAlpha / 128.0;
            }`:``}
            nfsuOut.rgb = ${e?`clamp( nfsuOut.rgb + ps2Add, 0.0, 1.0 )`:`nfsuOut.rgb + ps2Add / max( nfsuOut.a, 1.0 / 255.0 )`};
          }`}function be(t$1,s,e,n){let{effect:r,alphaTest:v,srgb:a,clamp:o,opaque:h}=n,{alphaFactor:x,alphaReference:g}=ae(n.game),l=n.game===`nfsmw`,m=!l&&(r===`worldbone`||r===`car`),f=l&&r===`sky`,b$1=!!n.fog&&!l&&(r===`world`||r===`worldreflect`||r===`runwaylight`),w=!!n.fog&&l&&r!==`sky`,d=!!n.reflection&&!l&&r===`worldreflect`,c=n.game===`nfs6_ps2`&&n.ps2&&n.ps2Passes?n.ps2:null,M=!!c?.specular&&!!n.ps2SpecularMap,F=!!c?.environment,ee=t$1.onBeforeCompile,te=t$1.customProgramCacheKey;t$1.onBeforeCompile=(i,se)=>{if(ee.call(t$1,i,se),Object.assign(i.uniforms,u$1(t({},s.sky),{nfsuUvOffset:e,nfsmwSunDirection:s.sunDirection,nfsmwNormalMap:{value:n.normalMap},nfsmwSpecularMap:{value:n.specularMap},nfsmwSkyMisc1:{value:n.skyTextures?.[0]??null},nfsmwSkyMisc2:{value:n.skyTextures?.[1]??null},nfsmwSkyMisc3:{value:n.skyTextures?.[2]??null},nfsuFog:n.fog?{get value(){return n.fog.value}}:{value:new ct},nfsuFogColor:n.fog?{get value(){return n.fog.color}}:{value:new A},nfsmwSwayOn:n.windSway??{value:1},nfsuReflected:n.reflection?{get value(){return n.reflection.texture.value}}:{value:null},nfsuReflectedViewport:n.reflection?{get value(){return n.reflection.viewport.value}}:{value:new ct(0,0,1,1)}})),c){let S=n.ps2Passes;Object.assign(i.uniforms,{ps2Vectors:{value:[0,4,8,12].map(C=>new ct(...c.vectors.slice(C,C+4)))},ps2Eye:S.eye,ps2Environment:S.environment,ps2SpecularOn:S.specular,ps2EnvironmentOn:S.environmentShown,ps2SpecularMap:{value:n.ps2SpecularMap??null}})}let ne=performance.now();i.uniforms.nfsmwClock={get value(){return n.clock?n.clock():(performance.now()-ne)/1e3}},i.uniforms.nfsuMapSrgb=de(t$1),i.vertexShader=i.vertexShader.replace(`#include <fog_pars_vertex>`,`#include <fog_pars_vertex>
        ${Q}
        uniform vec3 nfsmwSunDirection;
        varying vec4 vNfsuColor;
        varying vec3 vNfsuWorld;
        varying vec3 vNfsmwNormal;
        varying vec3 vNfsmwLight;
        varying float vNfsmwSpecular;
        uniform float nfsmwClock;
        varying vec2 vNfsmwUv1;
        varying float vNfsuFogDepth;
        varying vec3 vNfsmwExtinction;
        varying vec3 vNfsmwInscatter;
        uniform vec4 nfsuFog;
        mat3 nfsmwSwayRotation = mat3( 1.0 );
        ${f?`#ifndef USE_UV1
        attribute vec2 uv1;
        #endif`:``}
        ${n.sway?ve:``}
        ${c?`uniform vec4 ps2Vectors[ 4 ];
        uniform vec3 ps2Eye;
        uniform float ps2SpecularOn;
        varying vec3 vPs2Reflect;
        varying float vPs2EnvAlpha;
        // the VU1's power of a float bit pattern (nfs6Ps2Pow)
        float ps2Pow( float x, vec2 q ) {
          return intBitsToFloat( int( float( floatBitsToInt( x ) ) * q.x + q.y ) );
        }`:``}
        ${b}`).replace(`#include <begin_vertex>`,`#include <begin_vertex>
        ${n.sway?`#ifdef USE_INSTANCING
        nfsmwSwayRotation = nfsmwSway( instanceMatrix, mod( nfsmwClock * ${ie.toFixed(1)}, 360.0 ) );
        transformed = nfsmwSwayRotation * transformed;
        #endif`:``}`).replace(`#include <fog_vertex>`,`#include <fog_vertex>
        {
          // an instance of an InstancedMesh (NFSMW's world objects) placed by its instance matrix
          #ifdef USE_INSTANCING
          mat4 nfsuModel = modelMatrix * instanceMatrix;
          #else
          mat4 nfsuModel = modelMatrix;
          #endif
          vNfsuWorld = ( nfsuModel * vec4( transformed, 1.0 ) ).xyz;
          vNfsuFogDepth = -mvPosition.z;
          // the vertex colour as stored, 0..1 (OBJ colours are sRGB to three.js)
          #if defined( USE_COLOR_ALPHA )
          vec4 c = color;
          #elif defined( USE_COLOR )
          vec4 c = vec4( color.rgb, 1.0 );
          #else
          vec4 c = vec4( 0.5 );
          #endif
          ${a?`c.rgb = mix( c.rgb * 12.92, pow( max( c.rgb, 0.0 ), vec3( 1.0 / 2.4 ) ) * 1.055 - 0.055, step( 0.0031308, c.rgb ) );`:``}
          ${m?`{
            // lit: the sky above and below the horizon by the normal's height, 0.5 without a sky
            vec3 n = mat3( nfsuModel ) * normal;
            float up = length( n ) > 0.0 ? normalize( n ).z * 0.5 + 0.5 : 0.5;
            vec3 light = nfsuHasSky > 0.5
              ? mix( sceneSkyMean( nfsuCube, nfsuCubeMatrix, -1.0 ), sceneSkyMean( nfsuCube, nfsuCubeMatrix, 1.0 ), up )
              : vec3( 0.5 );
            // the texel alpha passes as it is (NFSU2's worldbone writes the focal range instead: SKIPPED)
            c = vec4( light, ${(1/x).toFixed(1)} );
          }`:``}
          vNfsuColor = floor( c * 255.0 + 0.5 ) / 255.0;
          ${c?we(M,F):``}
          vNfsmwExtinction = vec3( 1.0 );
          vNfsmwInscatter = vec3( 0.0 );
          ${f?`vNfsmwUv1 = uv1;`:``}
          ${f?`{
            // NFSMW's sky: the light scattered into the view at the vertex
            vec3 eye = normalize( cameraPosition - vNfsuWorld );
            float cosT = dot( normalize( nfsmwSunDirection ), eye );
            vec3 br = ${u(Y)};
            vec3 bm = ${u(j)};
            float g = ${X.toFixed(2)};
            float hg = ( 1.0 - g ) * ( 1.0 - g ) * pow( max( 1.0 + g * g - 2.0 * g * cosT, 1e-6 ), -1.5 );
            vec3 scattered = ( br * ${(3/(16*Math.PI)).toFixed(6)} * ( 1.0 + cosT * cosT ) + bm * ${(1/(4*Math.PI)).toFixed(6)} * hg )
              / ( br + bm ) * ( 1.0 - exp2( -21640.4 * ( br + bm ) ) ) * ${J.toFixed(1)};
            vNfsmwLight = clamp( scattered, 0.0, 1.0 );
            vNfsmwNormal = vec3( 0.0, 0.0, 1.0 );
            vNfsmwSpecular = 0.0;
          }`:l?`{
            // NFSMW's lighting per vertex: the vertex colour x the ambient, the sun by the normal
            vec3 n = mat3( nfsuModel ) * ( nfsmwSwayRotation * normal );
            vNfsmwNormal = length( n ) > 0.0 ? normalize( n ) : vec3( 0.0, 0.0, 1.0 );
            vec3 L = nfsmwSunDirection;
            float nl = dot( vNfsmwNormal, L );
            ${w?`if ( nfsuFog.w > 0.5 ) {
              // the fog of the world effects' vertex shaders: the ambient light dimmed by the extinction over the eye's
              // distance x FOGVALUE (at most 2500), the light the sunny sky scatters into the view added
              vec3 toEye = cameraPosition - vNfsuWorld;
              float s = clamp( length( toEye ) * ${ce.toFixed(1)}, 0.0, 2500.0 );
              vec3 br = ${u(Y)};
              vec3 bm = ${u(j)};
              vNfsmwExtinction = exp( -s * ( br + bm ) );
              float cosT = dot( L, normalize( toEye ) );
              float g = ${X.toFixed(2)};
              float hg = ( 1.0 - g ) * ( 1.0 - g ) * pow( max( 1.0 + g * g - 2.0 * g * cosT, 1e-6 ), -1.5 );
              vNfsmwInscatter = clamp(
                ( br * ${(3/(16*Math.PI)).toFixed(6)} * ( 1.0 + cosT * cosT ) + bm * ${(1/(4*Math.PI)).toFixed(6)} * hg )
                  / ( br + bm ) * ( 1.0 - vNfsmwExtinction ) * ${J.toFixed(1)},
                0.0,
                1.0
              );
            }`:``}
            vNfsmwLight = vNfsuColor.rgb * ${u(p.ambient)} * vNfsmwExtinction
              + clamp( nl, 0.0, 1.0 ) * ${u(p.diffuse)};
            vec3 E = normalize( cameraPosition - vNfsuWorld );
            float re = clamp( dot( 2.0 * nl * vNfsmwNormal - L, E ), 0.0, 1.0 );
            vNfsmwSpecular = pow( re, 10.0 );
          }`:``}
        }`),i.fragmentShader=i.fragmentShader.replace(`#include <fog_pars_fragment>`,`#include <fog_pars_fragment>
        ${Q}
        uniform vec2 nfsuUvOffset;
        uniform vec3 nfsmwSunDirection;
        uniform sampler2D nfsmwNormalMap;
        uniform sampler2D nfsmwSpecularMap;
        uniform sampler2D nfsmwSkyMisc1;
        uniform sampler2D nfsmwSkyMisc2;
        uniform sampler2D nfsmwSkyMisc3;
        uniform float nfsmwClock;
        varying vec2 vNfsmwUv1;
        uniform vec4 nfsuFog;
        uniform vec3 nfsuFogColor;
        ${d?`uniform sampler2D nfsuReflected;
        uniform vec4 nfsuReflectedViewport;`:``}
        ${c?`uniform samplerCube ps2Environment;
        uniform float ps2EnvironmentOn;
        uniform float ps2SpecularOn;
        uniform sampler2D ps2SpecularMap;
        varying vec3 vPs2Reflect;
        varying float vPs2EnvAlpha;`:``}
        varying float vNfsuFogDepth;
        varying vec3 vNfsmwExtinction;
        varying vec3 vNfsmwInscatter;
        ${xe}
        varying vec4 vNfsuColor;
        varying vec3 vNfsuWorld;
        varying vec3 vNfsmwNormal;
        varying vec3 vNfsmwLight;
        varying float vNfsmwSpecular;`).replace(`#include <opaque_fragment>`,`#include <opaque_fragment>
        {
          #ifdef USE_MAP
          vec2 uv = vMapUv + nfsuUvOffset;
          ${o[0]||o[1]?`{
            // D3D's CLAMP addressing on a repeating texture: kept within the outer texel centres
            vec2 halfTexel = 0.5 / vec2( textureSize( map, 0 ) );
            ${o[0]?`uv.x = clamp( uv.x, halfTexel.x, 1.0 - halfTexel.x );`:``}
            ${o[1]?`uv.y = clamp( uv.y, halfTexel.y, 1.0 - halfTexel.y );`:``}
          }`:``}
          vec4 texel = nfsuMapTexel( uv );
          #else
          vec2 uv = vec2( 0.0 );
          vec4 texel = vec4( 1.0 );
          #endif
          texel = floor( texel * 255.0 + 0.5 ) / 255.0;
          vec4 c = vNfsuColor;
          vec4 nfsuOut;
          ${l?ge(r):`nfsuOut = clamp( vec4( texel.rgb * c.rgb * 2.0, texel.a * c.a * ${x.toFixed(1)} ), 0.0, 1.0 );`}
          ${w?`// the light scattered into the view (2 x the lit colour + the in-scatter)
          nfsuOut.rgb = clamp( nfsuOut.rgb + vNfsmwInscatter, 0.0, 1.0 );`:``}
          if ( ${v?`1`:`0`} == 1 && floor( nfsuOut.a * 255.0 + 0.5 ) <= ${g.toFixed(1)} ) {
            discard;
          }
          ${c?he(M,F,h):``}
          ${d?`{
            // the reflection view's render at the pixel's place on the screen (display values: an sRGB target), by the
            // vertex and texel alphas
            vec2 screen = ( gl_FragCoord.xy - nfsuReflectedViewport.xy ) / nfsuReflectedViewport.zw;
            vec3 reflected = sRGBTransferOETF( texture2D( nfsuReflected, screen ) ).rgb;
            nfsuOut = vec4( clamp( nfsuOut.rgb + c.a * texel.a * reflected, 0.0, 1.0 ), 1.0 );
          }`:!l&&r===`worldreflect`?`{
            // the scene mirrored about the triangle, by the vertex and texel alphas
            vec3 n = normalize( cross( dFdx( vNfsuWorld ), dFdy( vNfsuWorld ) ) );
            vec3 v = normalize( vNfsuWorld - cameraPosition );
            vec3 reflected = nfsuHasSky > 0.5
              ? sRGBTransferOETF( vec4( textureCube( nfsuCube, nfsuCubeMatrix * reflect( v, n ) ).rgb, 1.0 ) ).rgb
              : vec3( 0.0 );
            nfsuOut = vec4( clamp( nfsuOut.rgb + c.a * texel.a * reflected, 0.0, 1.0 ), 1.0 );
          }`:``}
          ${b$1?`if ( nfsuFog.w > 0.5 ) {
            // D3D's vertex fog: the pixel blended towards the fog colour
            float f = clamp( ( nfsuFog.x - vNfsuFogDepth ) * nfsuFog.y, nfsuFog.z, 1.0 );
            nfsuOut.rgb = mix( nfsuFogColor, nfsuOut.rgb, f );
          }`:``}
          // without blending the game's alpha tests only: a pixel written opaque (the vertex alpha of NFSMW's terrain and
          // walls is a mask, 0..127 on many)
          gl_FragColor = vec4( sRGBTransferEOTF( vec4( nfsuOut.rgb, 1.0 ) ).rgb, ${n.opaque?`1.0`:`nfsuOut.a`} );
        }`)},t$1.customProgramCacheKey=()=>`${te.call(t$1)}|nfsu-${n.game??`nfsu`}-${r}-${v?`test`:`none`}-${a?`srgb`:`linear`}-${o[0]?`u`:``}${o[1]?`v`:``}-${h?`opaque`:`alpha`}${n.sway?`-sway`:``}${b$1||w?`-fog`:``}${d?`-reflected`:``}${M?`-ps2specular`:``}${F?`-ps2environment`:``}`,t$1.needsUpdate=!0}var Z=class{info;baseUrl;options;scene=new T;materials=[];textures=[];animations=[];textureLoader=new Zx;start=performance.now();hasGameShading;constructor(s,e,n=``,r={}){this.info=e,this.baseUrl=n,this.options=r,r.sunDirection&&this.scene.sunDirection.value.set(...r.sunDirection).normalize();let v=!1;s.traverse(a=>{if(!(a instanceof ee)||a.material instanceof Array)return;let o=e.objects?.[a.name]||e.objects?.[a.parent?.name||``];o&&(v=!0,this.shade(a,o,!!r.srgbVertexColors))}),this.hasGameShading=v}texture(s){if(!s)return null;if(this.options.texture)return this.options.texture(s);let e=this.textureLoader.load(`${this.baseUrl}textures/${s}.png`);return this.textures.push(e),e}shade(s,e,n){let r=s.material.clone();s.material=r,this.materials.push(r),r.side=e.cull?0:2,r.transparent=e.blend!==`none`,e.blend===`inverse_multiply`?(r.blending=5,r.blendSrc=200,r.blendDst=203,r.blendSrcAlpha=200,r.blendDstAlpha=201):r.blending=e.blend===`additive`?2:1,r.depthWrite=e.blend===`none`,r.alphaTest=0,r.toneMapped=!1,s.geometry.getAttribute(`color`)&&(r.vertexColors=!0);let v={value:new ve$1},a=this.texture(e.normal_map),o=this.texture(e.specular_map),h=e.effect===`worldnormalmap`||e.effect===`worldreflect`;be(r,this.scene,v,{effect:this.info.game===`nfsmw`&&h&&!(a&&o)?`world`:e.effect,game:this.info.game,alphaTest:e.alpha_test,srgb:n,clamp:e.clamp??[e.effect===`runwaylight`,!1],normalMap:a,specularMap:o,opaque:e.blend===`none`,sway:this.info.game===`nfsmw`&&!!((this.info.flags??0)&128),windSway:this.options.windSway,clock:this.options.clock,fog:this.options.fog,reflection:this.options.reflection,ps2:e.ps2,ps2Passes:this.options.ps2Passes,ps2SpecularMap:e.ps2?.specular_texture?this.texture(e.ps2.specular_texture):null,skyTextures:this.info.game===`nfsmw`&&e.effect===`sky`?le.map(m=>this.texture(m)):void 0});let x=r.map,g=e.animation&&x?new w(x,e.animation,m=>this.options.frameTexture?this.options.frameTexture(m):this.textureLoader.loadAsync(`${this.baseUrl}textures/${m}.png`).then(f=>(this.textures.push(f),f))):null;g&&this.animations.push(g);let l=s.onBeforeRender;s.onBeforeRender=(m,f,b,...w)=>{l.call(s,m,f,b,...w),this.updateScene(f);let d=this.options.clock?this.options.clock():(performance.now()-this.start)/1e3;e.scroll&&v.value.set(...oe(e.scroll,d));let c=g?.at(d);c&&(r.map=c)}}set sunDirection(s){this.scene.sunDirection.value.set(...s).normalize()}updateScene(s){pe(this.scene.sky,s)}dispose(){this.materials.forEach(s=>s.dispose()),this.textures.forEach(s=>s.dispose()),this.animations.forEach(s=>s.dispose())}};export{me as a,de as i,Z as n,pe as o,ae as r,xe as s,Q as t};