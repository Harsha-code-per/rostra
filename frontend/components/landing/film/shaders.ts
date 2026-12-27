export const VERTEX = `attribute vec2 corner;varying vec2 p;
void main(){p=vec2(corner.x,1.-corner.y);gl_Position=vec4(corner*2.-1.,0.,1.);}`;

/**
 * Composites two shots. Views and positions use the whole 16:9 picture; `cropA` and `cropB` (left edge, width)
 * convert them for the narrower files that phones get.
 */
export const FRAGMENT = `precision highp float;
varying vec2 p;
uniform sampler2D A,B;
uniform vec4 viewA,viewB;
uniform vec2 corners[4],spot,eye,resolution,cropA,cropB;
uniform float mixv,mode,exposure,saturation,grow,hot,rim,dark,gainA,gainB,blurA,blurB,samples,time;
const vec2 ASPECT=vec2(1.7778,1.);
const vec3 LUMA=vec3(.3,.59,.11);

vec2 inFile(vec2 u,vec2 crop){return vec2((u.x-crop.x)/crop.y,u.y);}
vec3 pictureB(vec2 q){return texture2D(B,inFile(viewB.xy+(q-.5)*viewB.zw,cropB)).rgb;}
vec3 pictureA(vec2 u){
  vec2 t=inFile(u,cropA);
  vec3 a=pow(texture2D(A,t).rgb,vec3(exposure));
  a=mix(vec3(dot(a,LUMA)),a,saturation);
  if(mode>3.5)a*=step(0.,t.x)*step(t.x,1.)*step(0.,t.y)*step(t.y,1.);
  return a;
}
vec3 compose(vec2 q,vec2 qb){
  vec2 u=viewA.xy+(q-.5)*viewA.zw;
  vec3 a=pictureA(u);
  if(mixv<=0.)return a;
  vec3 b=pictureB(qb);
  float edge=viewA.w*.004+.0006;
  if(mode<.5)return mix(a,b,mixv);
  if(mode<1.5){ // through a door or a window: four corners, tracked in the footage
    float d=9.;
    for(int i=0;i<4;i++){vec2 s=corners[i]*ASPECT,t=(i==3?corners[0]:corners[i+1])*ASPECT,g=normalize(t-s),r=u*ASPECT-s;d=min(d,g.x*r.y-g.y*r.x);}
    d+=grow;
    if(rim>0.)a+=texture2D(B,vec2(.5),6.).rgb*rim*exp(min(d,0.)/(viewA.w*.10));
    return mix(a,b,smoothstep(-edge,edge,d)*mixv);
  }
  if(mode<2.5){ // into the sun
    float d=length((u-spot)*ASPECT)-grow;
    b=b*(1.+hot*2.2)+hot*vec3(1.08,1.,.88);
    a+=vec3(1.,.60,.38)*rim*exp(-max(d,0.)/(viewA.w*.15));
    return mix(a,b,smoothstep(edge*2.,-edge*2.,d));
  }
  if(mode<3.5){ // into the silhouette: only its dark shape opens, a flame at the heart first, then the room around it
    vec2 r=(u-spot)*ASPECT;
    float body=smoothstep(.29,.17,dot(a,LUMA))*smoothstep(.36,.40,u.y)*smoothstep(.93,.86,u.y)*smoothstep(.075,.055,abs(u.x-spot.x));
    vec2 h=(viewB.xy+(qb-.5)*viewB.zw-vec2(.4915,.5))*ASPECT;
    float g=dot(h,h);
    b=b*mix(smoothstep(.35,.85,dot(b,LUMA))*exp(-g/.010),1.,hot)+(vec3(1.,.45,.15)*exp(-g/.03)*.42+a*.7)*(1.-hot);
    body=max(body,smoothstep(1.35,.65,length(r/vec2(.8,1.3))/max(grow,.0001)));
    return mix(a,b,body*mixv);
  }
  // the room goes dark around the flame, and the flame becomes one light in the city
  vec2 r=(u-spot)*ASPECT;
  a*=mix(1.,smoothstep(.45,.9,dot(a,LUMA))*exp(-dot(r,r)/.012),dark);
  a+=vec3(1.,.50,.18)*exp(-dot(r,r)/.02)*dark*.16;
  return a*gainA+b*gainB;
}
float dither(vec2 q){return fract(52.9829189*fract(dot(q,vec2(.06711056,.00583715))));}
void main(){
  vec3 c=vec3(0.);
  if(blurA+blurB<.004)c=compose(p,p);
  else{
    float j=dither(gl_FragCoord.xy);
    for(int i=0;i<10;i++){if(float(i)>=samples)break;float k=(float(i)+j)/samples;c+=compose(eye+(p-eye)*(1.-blurA*k),.5+(p-.5)*(1.-blurB*k));}
    c/=samples;
  }
  vec2 v=p-.5;
  c*=1.-dot(v,v)*.42;
  c+=(fract(sin(dot(p*resolution+fract(time)*61.,vec2(12.9898,78.233)))*43758.5453)-.5)*.026;
  gl_FragColor=vec4(c,1.);
}`;
