import {useId} from 'react';
import './courtroom-scene.css';

export const seats:Record<string,string>={judge:'法官',prosecutor:'公诉人',defender:'辩护人',witness:'证人'};
const positions:Record<string,[number,number,number]>={judge:[450,105,.82],witness:[702,175,.86],prosecutor:[215,225,1],defender:[570,253,1]};

function Figure({seat}:{seat:string}){
 const color={judge:'#272b35',prosecutor:'#29465f',defender:'#37443f',witness:'#b4a895'}[seat];
 return <g stroke="#30353a" strokeWidth="3.3" strokeLinecap="round" strokeLinejoin="round">
 <path d="M-19 56 -21 83 M14 56 18 83" fill="none"/>
 <path d="M-14 12 Q0 8 14 12 L23 56 Q0 63 -23 56Z" fill={color}/>
 <path d="M-15 17 -28 38 -10 45 M15 17 27 34 16 44" fill="none" strokeWidth="6"/>
 {seat==='judge'?<><path fill="#a04742" stroke="none" d="m-10 12 10 7 10-7-5 32H-5Z"/><path d="m-9 12 9 7 9-7" fill="none" stroke="#e5c992" strokeWidth="2"/></>:
 seat==='witness'?<path d="m-10 13 9 9 11-9 M0 22v29" fill="none" stroke="#e9e1cc" strokeWidth="2"/>:
 <><path fill="#faf4e6" stroke="none" d="m-10 12 10 28 10-28Z"/><path fill={seat==='prosecutor'?'#a6504c':'#4d625c'} stroke="none" d="m0 15 3 4-1 4 2 8-4 6-3-6 2-8-2-4Z"/><path d="m-13 14-3 9 6 2-3 4 12 13 M13 14l3 9-6 2 3 4-12 13" fill="none" stroke="#83918a" strokeWidth="1.2"/></>}
 <path d="M0 3v8" /><circle cy="-10" r="15" fill="#f6e6cf"/>
 <path d="M-14-13q1-18 19-12l8 8-10-1-7-3-8 9Z" fill="#30353a" strokeWidth="1.4"/>
 <path d="M-5-9h.4 M6-9h.4" strokeWidth="2.6"/><path d="M-3-3q3 2 6-1" fill="none" strokeWidth="1.4"/>
 </g>;
}

export function CourtScene({active,mine,stage,last}:{active?:string;mine?:string|null;stage:string;last?:{role:string;text:string}}){
 const id=useId().replace(/:/g,'');const paint=(name:string)=>'url(#'+id+name+')';
 return <figure className="court-scene"><figcaption><strong>庭审现场</strong><span>{stage}</span></figcaption>
 <svg viewBox="0 0 900 357" role="img" aria-label={'法庭内景：法官居中，公诉人和辩护人分席，证人在侧。'+(active?'当前席位：'+seats[active]:'')}>
 <defs>
 <linearGradient id={id+'wall'} x2="0" y2="1" gradientUnits="objectBoundingBox"><stop stopColor="#f4eee0"/><stop offset="1" stopColor="#d2c1a8"/></linearGradient>
 <linearGradient id={id+'wood'} x2="0" y2="1"><stop stopColor="#91634e"/><stop offset="1" stopColor="#563c34"/></linearGradient>
 <pattern id={id+'slats'} width="12" height="9" patternUnits="userSpaceOnUse"><rect width="12" height="9" fill="#966b53"/><path d="M0 0v9m8-9v9" stroke="#775440" strokeWidth="2"/></pattern>
 </defs>
 <path fill={paint('wall')} d="M0 0h900v230H0z"/><path fill="#ded4c1" d="m0 0 130 34v145L0 237z"/><path fill="#d2c6b4" d="M900 0 770 34v145l130 58z"/>
 <path d="M0 0h900L770 34H130Z" fill="#f8f4e9"/><path d="M110 6h680l-18 6H128z" fill="#e4dac6"/>
 <path d="M130 153h640v32H130z" fill={paint('slats')}/><path d="M0 237 130 179h640l130 58v120H0z" fill="#ccbaa2"/>
 {[0,1,2,3,4,5,6].map(i=><path key={i} d={'M'+(150+i*100)+' 183 '+(i*175-88)+' 357'} stroke="#baa98f" fill="none"/>)}
 <path d="M0 268h900M0 320h900" stroke="#b8a58c" fill="none"/>
 <path d="M310 34h280v120H310z" fill={paint('slats')}/><path d="M381 34h138v115H381z" fill="#dfd0b7"/>
 <g transform="translate(450 55)" stroke="#70543f" strokeWidth="2" fill="none"><circle r="17"/><path d="M0-11v21m-8 1H8M-12-6h24m-22 1-4 8h8l-4-8m20 0-4 8h8l-4-8"/></g>
 {[170,665].map(x=><g key={x} transform={'translate('+x+' 56)'}><rect width="64" height="77" fill="#c1ad92"/><rect x="4" y="4" width="56" height="69" fill="#e9eee8"/><path d="M32 4v69M4 37h55" stroke="#b3a48c" strokeWidth="3"/></g>)}
 {Object.entries(positions).map(([role,[x,y,scale]])=><g key={role} transform={'translate('+x+' '+y+') scale('+scale+')'}>
 <ellipse cy="75" rx={role==='judge'?137:65} ry="9" fill="#635342" opacity=".16"/>
 {role===active&&<ellipse cy="18" rx="38" ry="44" fill="#f9df9c" opacity=".56"/>}
 <Figure seat={role}/>
 <path d={role==='judge'?'M-135 40h270l11 8h-292Z':'M-64 40H64l9 8H-73Z'} fill="#bc9173"/>
 <rect x={role==='judge'?-146:-73} y="48" width={role==='judge'?292:146} height="34" rx="2" fill={paint('wood')}/>
 <path d={'M-'+(role==='judge'?135:64)+' 75h'+(role==='judge'?270:128)} stroke="#bd9374" strokeWidth="1"/>
 <rect x="-34" y="50" width="68" height="22" rx="3" fill={role===active?'#ffe8a7':'#eee0c8'}/><text y="66" textAnchor="middle" fill="#463930" fontSize="14" fontWeight="600">{seats[role]}</text>
 {mine===role&&<text x="48" y="66" textAnchor="middle" fill="#fff1d5" fontSize="12">我</text>}
 {role===last?.role&&<g transform="translate(18 -50)"><rect width="132" height="25" rx="10" fill="white"/><path d="m9 22-3 10 14-10" fill="white"/><text x="10" y="17" fontSize="12" fill="#344047">{Array.from(last.text).slice(0,8).join('')}{Array.from(last.text).length>8?'…':''}</text></g>}
 </g>)}</svg></figure>;
}
