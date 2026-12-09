"""Build original vector illustrations for the style atlas (no remote assets)."""
from pathlib import Path
import math,random

ROOT=Path(__file__).resolve().parents[1]/'app/static/style-previews'
PALETTES={
 'cinema':('#f5d6a0','#dba069','#374d46','#f7ebca'), 'noir':('#162d3c','#1c485b','#10212e','#e4b984'),
 'portrait':('#d7c8b5','#ad9780','#473e36','#eee6d8'), 'anime':('#9dceea','#edf2de','#45827f','#faf1d5'),
 'comic':('#e6a87d','#eddbc3','#294548','#f5ecd5'), 'storybook':('#e9dcc1','#b6c6a3','#4c7061','#f4dfb0'),
 'ink':('#eee9dc','#d4d4c5','#47534c','#f8f5e9'), 'guofeng':('#e6debd','#99beb1','#236d68','#efe5b6'),
 'heritage':('#d9c9a9','#b99977','#625746','#f0dbc1'), 'clay':('#f1e2d2','#d4c1a9','#9a9b7e','#fbecd4'),
 'isometric':('#dde2d6','#afbfb6','#556d66','#f5e6c4'), 'fantasy':('#cabed9','#9bb2d2','#4b6483','#faf0da'),
 'product':('#f5f1e8','#e1dbce','#a4a294','#fffdf6'), 'fashion':('#cec9c1','#aaa396','#494a46','#e7dac4'),
 'food':('#e5d3b6','#c59e73','#6d7250','#f6dfb2'), 'watercolor':('#efe3d3','#b6c8bc','#7c9b9a','#f8eddb'),
 'retro':('#edddbd','#d38a60','#36564a','#f6e6c2'), 'neon':('#18283a','#354564','#182439','#94d3cb')}

def build(key,colors,index):
 a,b,c,d=colors;rng=random.Random(index)
 common=f'''<svg xmlns="http://www.w3.org/2000/svg" width="720" height="440" viewBox="0 0 720 440"><defs>
 <linearGradient id="sky" x2="0" y2="1"><stop stop-color="{a}"/><stop offset="1" stop-color="{b}"/></linearGradient>
 <linearGradient id="hill" x2="0" y2="1"><stop stop-color="{c}" stop-opacity=".5"/><stop offset="1" stop-color="{c}"/></linearGradient>
 <radialGradient id="orb" cx=".28" cy=".22" r=".8"><stop stop-color="{d}"/><stop offset=".6" stop-color="{b}"/><stop offset="1" stop-color="{c}"/></radialGradient>
 <filter id="soft"><feGaussianBlur stdDeviation="14"/></filter>
 <filter id="grain"><feTurbulence type="fractalNoise" baseFrequency=".65" numOctaves="3" stitchTiles="stitch"/><feColorMatrix type="saturate" values="0"/><feComponentTransfer><feFuncA type="linear" slope=".09"/></feComponentTransfer><feBlend in="SourceGraphic" mode="multiply"/></filter>
 </defs><rect width="720" height="440" fill="url(#sky)"/>'''
 parts=[]
 if key in ('portrait','fashion'):
  parts += [f'<path d="M0 0H310L105 440H0Z" fill="{d}" opacity=".35"/>',f'<ellipse cx="430" cy="420" rx="140" ry="16" fill="{c}" opacity=".2"/>',f'<path d="M307 440L325 294Q370 264 425 291L485 440Z" fill="{c}"/>',f'<path d="M341 300L353 247L396 243L411 301Q375 332 341 300" fill="{b}"/>',f'<path d="M316 220Q298 116 353 89Q420 62 443 150L430 272L401 276L378 168L340 267Z" fill="{c}"/>',f'<path d="M339 175Q338 115 378 117Q421 130 410 196Q404 242 374 246Q345 237 339 175Z" fill="{d}"/>',f'<path d="M329 166Q330 94 383 105Q417 111 426 161Q379 142 373 132Q363 165 329 179Z" fill="{c}"/>',f'<path d="M353 187L361 185M389 185L396 187M373 213Q380 216 386 211" fill="none" stroke="{c}" stroke-width="2" opacity=".6"/>',f'<path d="M459 440Q458 345 430 334" stroke="{b}" stroke-width="20" fill="none" stroke-linecap="round"/>']
 elif key in ('product','clay','food','isometric'):
  parts += [f'<ellipse cx="373" cy="366" rx="200" ry="24" fill="{c}" opacity=".16" filter="url(#soft)"/>']
  if key=='product':
   parts += [f'<path d="M390 314L530 228L640 281L502 369Z" fill="{d}"/>',f'<path d="M502 369V414L640 326V281Z" fill="{b}"/>',f'<path d="M390 314V359L502 414V369Z" fill="{a}"/>',f'<rect x="230" y="167" width="132" height="181" rx="39" fill="url(#orb)"/>',f'<rect x="266" y="125" width="60" height="55" rx="14" fill="{c}" opacity=".55"/>',f'<circle cx="494" cy="236" r="64" fill="url(#orb)"/>',f'<path d="M125 313Q96 236 135 198Q168 268 125 313" fill="{c}" opacity=".75"/>',f'<path d="M130 340V249" stroke="{c}" stroke-width="3"/>']
  elif key=='food':
   parts += [f'<path d="M0 285L720 230V440H0" fill="{b}"/>',f'<ellipse cx="359" cy="312" rx="167" ry="56" fill="{d}"/>',f'<ellipse cx="359" cy="304" rx="137" ry="42" fill="{a}"/>',f'<path d="M274 287Q276 224 330 220Q372 226 375 293Z" fill="{b}"/>',f'<path d="M344 294Q352 233 405 238Q452 256 442 302Z" fill="{c}" opacity=".7"/>',f'<path d="M288 250L334 288M307 234L353 279" stroke="{d}" stroke-width="5" stroke-linecap="round"/>',f'<path d="M520 288V209H581V280Q552 304 520 288" fill="{d}"/>',f'<path d="M581 223Q621 216 607 254Q598 267 581 262" stroke="{d}" stroke-width="9" fill="none"/>',f'<path d="M538 184Q522 166 540 144M558 181Q578 160 557 138" stroke="{d}" stroke-width="3" fill="none" opacity=".6"/>']
  elif key=='isometric':
   parts += [f'<path d="M130 291L348 166L597 304L380 428Z" fill="{d}"/>']
   for x,y,h in [(225,246,110),(340,212,145),(449,273,86)]:
    parts += [f'<path d="M{x} {y}l55 -32l55 32l-55 32Z" fill="{d}"/>',f'<path d="M{x} {y}v{h}l55 32v-{h}Z" fill="{b}"/>',f'<path d="M{x+55} {y+32}l55 -32v{h}l-55 32Z" fill="{c}"/>']
    for yy in range(y+48,y+h,22):parts.append(f'<path d="M{x+65} {yy}l32 -19v8l-32 19Z" fill="{d}" opacity=".6"/>')
  else:
   parts += [f'<path d="M160 356Q171 283 245 283H450Q490 284 508 355Z" fill="{d}"/>',f'<circle cx="340" cy="212" r="88" fill="url(#orb)"/>',f'<ellipse cx="292" cy="151" rx="22" ry="42" fill="url(#orb)" transform="rotate(-25 292 151)"/>',f'<ellipse cx="389" cy="151" rx="22" ry="42" fill="url(#orb)" transform="rotate(25 389 151)"/>',f'<circle cx="312" cy="210" r="6" fill="{c}"/><circle cx="367" cy="210" r="6" fill="{c}"/>',f'<path d="M330 236Q341 247 353 235" fill="none" stroke="{c}" stroke-width="4" stroke-linecap="round"/>',f'<circle cx="512" cy="263" r="48" fill="url(#orb)"/>']
 elif key in ('noir','neon','comic','heritage'):
  parts += [f'<circle cx="535" cy="115" r="55" fill="{d}" opacity=".7"/>',f'<path d="M300 440L345 237H385L477 440Z" fill="{d}" opacity=".25"/>']
  for side in [0,1]:
   for j in range(5):
    x=j*62 if not side else 440+j*65;y=rng.randrange(110,240);w=rng.randrange(49,73)
    parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{450-y}" fill="{c}" opacity="{.45+j*.1}"/>')
    if key=='heritage':parts.append(f'<path d="M{x-12} {y+5}L{x+w/2} {y-25}L{x+w+12} {y+5}Z" fill="{c}"/>')
    for yy in range(y+20,380,31):
     for xx in range(x+12,x+w-8,18):parts.append(f'<rect x="{xx}" y="{yy}" width="7" height="12" fill="{d}" opacity="{rng.choice([.15,.3,.6])}"/>')
  parts += [f'<path d="M360 333v50M350 354l10 -22l14 21M360 383l-9 36M360 383l13 33" stroke="{c}" stroke-width="8" stroke-linecap="round"/>',f'<circle cx="360" cy="323" r="10" fill="{c}"/>']
  if key in ('noir','neon'):
   for _ in range(45):
    x=rng.randrange(720);y=rng.randrange(440);parts.append(f'<path d="M{x} {y}l-12 36" stroke="{d}" opacity=".13"/>')
   parts.append(f'<path d="M100 271H260M510 231H637" stroke="{d}" stroke-width="6" opacity=".8"/>')
 else:
  parts += [f'<circle cx="535" cy="119" r="62" fill="{d}" opacity=".9"/>']
  for k in range(3):
   yy=200+k*64
   parts.append(f'<path d="M-20 {yy+50}Q80 {yy-70} 169 {yy+6}Q260 {yy+80} 350 {yy-5}Q460 {yy-110} 555 {yy+15}Q650 {yy+56} 750 {yy-10}V460H-20Z" fill="{c}" opacity="{.15+k*.2}"/>')
  parts.append(f'<path d="M390 270Q270 315 368 350Q430 389 270 440H410Q520 367 421 331Q341 298 440 265Z" fill="{d}" opacity=".7"/>')
  if key in ('anime','cinema','storybook','watercolor'):
   for x,y,s in [(80,320,1),(630,305,.9),(125,250,.5),(573,266,.45)]:
    parts.append(f'<path d="M{x} {y+70*s}v-{105*s}" stroke="{c}" stroke-width="{6*s}"/><circle cx="{x}" cy="{y-18*s}" r="{39*s}" fill="{c}" opacity=".8"/><circle cx="{x+15*s}" cy="{y-42*s}" r="{25*s}" fill="{c}" opacity=".7"/>')
   parts.append(f'<path d="M277 178L400 138L347 197L333 172Z" fill="{d}"/><path d="M333 172L400 138" stroke="{b}" stroke-width="2"/>')
  if key in ('guofeng','ink'):
   parts.append(f'<path d="M430 344L472 317L510 344Z" fill="{c}"/><path d="M442 344V368M498 344V368" stroke="{c}" stroke-width="3"/>')
   parts.append(f'<path d="M73 58Q92 47 103 59Q116 45 130 58" stroke="{c}" stroke-width="2" fill="none"/>')
  if key=='fantasy':
   for x,y in [(200,160),(380,112),(465,202)]:parts.append(f'<path d="M{x} {y}l50 -16l42 20l-48 49Z" fill="{c}"/><path d="M{x-6} {y}q50 -40 99 3" fill="{d}"/>')
  if key=='retro':parts.append(f'<path d="M0 0L720 440M-180 0L540 440M180 0L900 440" stroke="{d}" stroke-width="65" opacity=".11"/>')
 noise=key in ('cinema','ink','storybook','watercolor','retro','heritage')
 return common+('<g filter="url(#grain)">' if noise else '<g>')+''.join(parts)+'</g></svg>'

if __name__=='__main__':
 ROOT.mkdir(parents=True,exist_ok=True)
 for i,(key,palette) in enumerate(PALETTES.items()):(ROOT/(key+'.svg')).write_text(build(key,palette,i),encoding='utf-8')
 print('STYLE_PREVIEWS_BUILT',len(PALETTES))
