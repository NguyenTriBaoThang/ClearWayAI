'use strict';

// Oblique orthographic projection. Distances along the corridor preserve SUMO
// chainage. Cross-street distances are compressed beyond the intersection.
function drawCorridor(ctx, run, tick, data, tr) {
  const [signals, , ambulance, cars] = run.frames[tick];
  const centers = [180, 450, 720, 990];
  const east = m => 180 + .9 * m;
  const south = m => -Math.sign(m) * Math.min(Math.abs(m) * 9, 30 + Math.abs(m) * .84);
  const project = (x, y, z) => [x - y * .38, 170 + .59 * y - z];
  function face(color, points) {
    ctx.fillStyle = color;
    ctx.beginPath();
    for (const p of points) ctx.lineTo(...p);
    ctx.closePath();
    ctx.fill();
  }
  function plane(x,y,w,d,z,color) {
    face(color,[project(x,y,z),project(x+w,y,z),project(x+w,y+d,z),project(x,y+d,z)]);
  }
  function block(x,y,w,d,h,roof,front,side,base=0) {
    face(front,[project(x,y+d,base),project(x+w,y+d,base),
      project(x+w,y+d,h+base),project(x,y+d,h+base)]);
    face(side,[project(x+w,y,base),project(x+w,y+d,base),
      project(x+w,y+d,h+base),project(x+w,y,h+base)]);
    plane(x,y,w,d,h+base,roof);
  }
  function text(value,x,y,color,size=23) {
    ctx.font = 'bold '+size+'px Segoe UI, Arial';
    ctx.fillStyle = color;
    ctx.textAlign = 'center';
    ctx.fillText(value,x,y);
  }
  function badge(value,x,y,w,color) {
    ctx.fillStyle = '#07131ff5';
    ctx.beginPath();
    ctx.roundRect(x-w/2, y-28,w,40,10);
    ctx.fill();
    text(value,x,y,color);
  }
  const scene = east(run.frames[(run.ev.scene-data.start)/data.step][2][0]);
  ctx.fillStyle = '#132d38';
  ctx.fillRect(0,0,1200,340);
  for (const x of centers) {
    plane(x-35,-350,70,700,0,'#45586a');
    plane(x-30,-350,60,700,0,'#243547');
    for (let y=-300;y<300;y+=24) plane(x-1,y,2,12,0,'#8293a2');
  }
  plane(-150,-42,1500,84,0,'#536a7d');
  plane(-150,-36,1500,72,0,'#203144');
  for (let x=-80;x<1280;x+=22) plane(x,0,12,2,0,'#a1b3c5');
  for (const x of centers) {
    plane(x-30,-42,60,84,0,'#243547');
    for (const dx of [-44,35]) {
      for (let y=-32;y<36;y+=9) plane(x+dx,y,8,4,0,'#a6bbc5');
    }
  }
  for (const row of [-250,-152,118,215]) {
    for (let i=-1;i<4;i++) {
      const start = 222 + i*270;
      for (let j=0;j<3;j++) {
        const x=start + j*62;
        const h=18+Math.abs(i*17+row+j*29)%40;
        block(x,row,53,65,h,'#33546a','#203c52','#162d42');
        block(x+10,row+12,31,32,6,'#416177','#254359','#1b3345',h);
        for(let floor=6;floor<h-3;floor+=11) {
          for(let col=6;col<48;col+=12) {
            const [u,v]=project(x+col,row+65,floor);
            ctx.fillStyle=(floor+col+j)%4 ? '#51809a' : '#d2b680';
            ctx.fillRect(u,v,6,4);
          }
        }
      }
    }
  }
  plane(180,28,scene-180,6,1,'#56c1ff');
  plane(scene,28,1165-scene,6,1,'#5de5bf');
  const traffic = [];
  for(let i=0;i<cars.length;i+=2) traffic.push([east(cars[i]),south(cars[i+1])]);
  traffic.sort((a,b)=>a[1]-b[1]);
  if (ambulance) traffic.push([east(ambulance[0]),south(ambulance[1]),true]);
  for(const [x,y,ev] of traffic) {
    const along = Math.abs(y)<35;
    const w=ev?36:along?10:7, d=ev?23:along?7:12, h=ev?13:5;
    plane(x-w/2-2,y-d/2+3,w+2,d,0,'#0006');
    block(x-w/2,y-d/2,w,d,h,ev?'#f1ffff':'#ffda93',ev?'#82d6ea':'#a66c44','#43516c');
    if (ev) {
      plane(x-8,y-2,16,4,h,'#ee3857');
      plane(x-2,y-8,4,16,h,'#ee3857');
      const [u,v]=project(x,y,h);
      ctx.strokeStyle='#a6fffa';
      ctx.lineWidth=3;
      ctx.beginPath();
      ctx.ellipse(u,v+6,32,25,0,0,Math.PI*2);
      ctx.stroke();
    } else plane(x-w*.28,y-d*.28,w*.56,d*.56,h,'#574d49');
  }
  const colors = {G:'#58f2ac',y:'#ffd17f',r:'#ff707a'};
  centers.forEach((x,i)=>{
    block(x-4,-46,5,5,62,'#a1bacd','#a1bacd','#66879d');
    const [u,v] = project(x,-44,62);
    badge('ABCD'[i]+'  ●',u,v,88,colors[signals[i]]);
  });
  badge(tr('Rẽ A','Turn A')+'  ●',156,258,140,colors[signals[4]]);
  badge('◆ '+tr('Hiện trường','Scene'),scene-30,258,197,'#93dafc');
  badge('✚ '+tr('Bệnh viện','Hospital'),1070,258,182,'#80f5ca');
  ctx.canvas.dataset.tick=String(tick);
  ctx.canvas.dataset.signals=signals;
}
