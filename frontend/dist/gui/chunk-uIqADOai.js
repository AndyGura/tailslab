import{Kt as ze,mt as ke,xt as mv}from"./chunk-CfGaq56V.js";var C=t=>{let{sunDirection:o,sunLight:e}=mv(t),r=e.color;return{direction:[o.x,o.y,o.z],color:[r>>16&255,r>>8&255,r&255].map(a=>a/255*e.intensity)}};var u=new ze().set(-1,0,0,0,1,0,0,0,1);var f=new ke;var l=`skyCube`;var p=`skyTopColor`;var S=t=>{let o=t?.userData[p];return typeof o==`number`?o&16777215:16777215};var x=`trackLight`;var d=t=>{let o=t?.userData[x];return typeof o==`function`?o:null};var i=t=>t&&t.isCubeTexture?t:null;var y=(t,o)=>{let e=t?i(t.userData[l])??i(t.background):null;return e&&t&&(o.setFromMatrix4(f.makeRotationFromEuler(t.backgroundRotation)).transpose(),e.isRenderTargetTexture||o.premultiply(u)),e};var b=`
vec3 sceneSkyMean( samplerCube cube, mat3 matrix, float side ) {
  vec3 sum = vec3( 0.0 );
  float weight = 0.0;
  for ( int i = 0; i < 3; i++ ) {
    float e = ( float( i ) + 0.5 ) * 0.5235988;
    for ( int j = 0; j < 8; j++ ) {
      float a = float( j ) * 0.7853982;
      vec3 d = vec3( cos( e ) * cos( a ), cos( e ) * sin( a ), side * sin( e ) );
      sum += textureLod( cube, matrix * d, 0.0 ).rgb * sin( e );
      weight += sin( e );
    }
  }
  vec3 c = clamp( sum / weight, 0.0, 1.0 );
  return mix( c * 12.92, pow( c, vec3( 1.0 / 2.4 ) ) * 1.055 - 0.055, step( 0.0031308, c ) );
}`;export{y as a,d as i,S as n,b as r,C as t};