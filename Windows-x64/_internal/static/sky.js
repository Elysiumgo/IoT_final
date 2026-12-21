// Draw the dusk skyline on an integer grid, then enlarge without smoothing.
(() => {
  const sky = document.querySelector('#sky');
  const ctx = sky.getContext('2d');
  const sign = document.querySelector('#sign');
  const ink = sign.getContext('2d', {willReadFrequently:true});
  ink.font = '23px "Microsoft YaHei",sans-serif';
  ink.textAlign = 'center';
  ink.textBaseline = 'middle';
  Array.from('知候气象站').forEach((ch,i)=>ink.fillText(ch, 23+i*26, 13));
  const mask=ink.getImageData(0,0,150,30).data;
  ink.clearRect(0,0,150,30);
  ['#101934','#8c393a','#ed7750','#fff5cc'].forEach((color,i)=>{
    ink.fillStyle=color;
    for(let n=0;n<mask.length;n+=4) if(mask[n+3]>108)
      ink.fillRect((n/4)%150,Math.floor(n/600)+3-i,1,1);
  });

  function paint() {
    let seed=131;
    const rand = n => Math.floor(((seed=seed*16807%2147483647)/2147483647)*n);
    const w=sky.width=Math.max(240,Math.round(innerWidth/3));
    sky.height=210;
    const box=(x,y,width,height,c)=>{
      ctx.fillStyle=c; ctx.fillRect(Math.round(x),Math.round(y),width,height);
    };
    const disc=(x,y,r,c)=>{
      for(let j=-r;j<=r;j++){
        const a=Math.floor(Math.sqrt(r*r-j*j));
        box(x-a,y+j,2*a+1,1,c);
      }
    };
    const grad=ctx.createLinearGradient(0,0,0,143);
    ['#142d68','#28529a','#5389c1','#8589bc','#f4a08b','#ef8566'].forEach((c,i)=>grad.addColorStop(i/5,c));
    box(0,0,w,210,grad);
    for(let i=0;i<w/4;i++){
      const x=rand(w),y=rand(80);
      box(x,y,1,1,'#ffeac492');
      if(i%11===0){box(x-1,y,3,1,'#ffedca');box(x,y-2,1,5,'#fff0bf');}
    }
    disc(w*.72,87,13,'#ffbe92');
    disc(w*.72,86,11,'#ffe3ab');
    for(let i=0;i<34;i++){
      const x=rand(w+80)-60,y=rand(100)+9;
      const c=y<55?'#193976':y<86?'#3f63a3':'#a37494';
      for(let j=0;j<9;j++){
        const a=x+j*6,b=y-Math.floor(j/2)-rand(3);
        box(a,b,rand(15)+9,rand(4)+1,c);
        if(j%3===0)box(a,b+4,13,1,y<75?'#699bd0':'#ffa98c');
      }
    }
    for(let i=0;i<2;i++){
      for(let x=0;x<w;){
        const width=rand(13)+5, y=103+rand(27)+i*7;
        const c=i?'#2e447c':'#575e95';
        box(x,y,width,70,c);box(x+2,y-3,4,4,c);box(x+4,y-rand(10),1,11,c);
        x+=width+rand(3);
      }
    }
    const x=Math.round(w*.19);
    for(let j=0;j<54;j++){
      const k=Math.round(j*.21);
      box(x-k-1,73+j,3,1,'#142952');box(x+k,73+j,3,1,'#192f61');
    }
    box(x-2,50,5,83,'#152d59');box(x,26,1,60,'#112247');
    box(x-1,37,3,18,'#233563');box(x,26,1,2,'#ff836a');
    for(const [y,r] of [[49,3],[67,7],[95,10]]){
      disc(x,y,r,'#16264d');disc(x+1,y-1,r-2,'#365087');
      box(x-r,y,2*r+1,2,'#ed8277');box(x-r+2,y+3,2*r-3,1,'#ffc086');
    }
    function tower(x,y,width){
      box(x,y,width,210-y,'#101d43');
      box(x+1,y+1,width-5,210-y,'#203969');
      box(x+2,y-3,width-9,3,'#162650');
      box(x+5,y-8,6,6,'#162650');
      box(x+9,y-16,1,9,'#172347'); box(x+9,y-16,1,1,'#ff8061');
      for(let j=y+4;j<188;j+=5)
        for(let k=x+3;k<x+width-7;k+=4){
          box(k,j,2,3,['#162a56','#172853','#37558a','#142956','#ffb27b','#38598f','#142657'][rand(7)]);
        }
    }
    tower(-8,52,Math.round(w*.085)+8);
    tower(w*.081,88,Math.round(w*.06)+6);
    tower(w*.81,72,Math.round(w*.087));
    tower(w*.89,47,Math.round(w*.066));
    tower(w*.95,82,Math.round(w*.09));
    for(let k=0;k<w;k+=22+rand(21))tower(k,128+rand(25),28+rand(17));
    const shade=ctx.createLinearGradient(0,103,0,195);
    shade.addColorStop(0,'#0a142e00');shade.addColorStop(1,'#0b142d');
    box(0,103,w,107,shade);
  }
  paint();
  window.addEventListener('resize',paint);
})();
