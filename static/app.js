const $ = selector => document.querySelector(selector);
const all = selector => document.querySelectorAll(selector);
const names = ['温度','相对湿度','气压'];
const units = ['°C','%','hPa'];
const colors = ['#d46330','#097eaa','#087f73'];
const format = value => value == null ? '—' : value.toFixed(1);
let page, chart, data, index = 0, source = 'raw', queryId = 0;

function error(text = '') {
  $('#error').hidden = !text;
  $('#error').textContent = text;
}

async function api(url, body) {
  const response = await fetch(url, body && {
    method:'POST', headers:{'Content-Type':'application/json','X-Console':'1'},
    body:JSON.stringify(body)
  });
  if (!response.ok && !response.headers.get('content-type')?.includes('json'))
    throw Error('请求失败，请检查控制台服务');
  const result = await response.json();
  if (!response.ok) throw Error(result.error);
  return result;
}

function displayJob(kind, state) {
  const root = $('#'+kind);
  const get = selector => root.querySelector(selector);
  get('.status').textContent = state.status;
  get('.status').classList.toggle('idle', !state.active);
  get('fieldset').disabled = state.active;
  if (state.active) {
    for (const [key,value] of Object.entries(state.settings))
      if (get('form').elements.namedItem(key)) get('form').elements.namedItem(key).value = value;
  }
  const visible = {start:!state.active, stop:state.active,
                   pause:state.status==='发布中', resume:state.status==='已暂停'};
  root.querySelectorAll('[data-action]').forEach(b => b.hidden = !visible[b.dataset.action]);
  if (kind === 'pub') {
    get('progress').value = state.total ? state.count/state.total : 0;
    get('.count').textContent = 'Broker 已确认 '+state.count+' / '+state.total+' 条 · '+(get('progress').value*100).toFixed(1)+'%';
  } else {
    get('.count').textContent = '本次写入 '+state.count+' 条 · 无效 '+state.rejected+' 条';
  }
  const latest = state.logs[0];
  get('.values').innerHTML = names.map((name,i) =>
    `<div><small>${name}</small><b style="color:${colors[i]}">${format(latest?.[i+1])}<small>${units[i]}</small></b></div>`).join('');
  const body = get('tbody');
  body.replaceChildren();
  for (const [stamp,...values] of state.logs) {
    const row = body.insertRow();
    for (const item of [stamp.replace('T',' '), ...values.map(format)]) row.insertCell().textContent = item;
  }
  if (!latest) body.insertRow().insertCell().textContent = '暂无记录';
}

for (const kind of ['pub','sub']) {
  const form = $('#'+kind+' form');
  async function control(action) {
    error();
    try {
      displayJob(kind, await api('/api/'+kind+'/'+action, Object.fromEntries(new FormData(form))));
    } catch (e) { error(e.message); }
  }
  form.onsubmit = e => { e.preventDefault(); control('start'); };
  form.querySelectorAll('[type=button]').forEach(b => b.onclick = () => control(b.dataset.action));
}

async function poll() {
  try {
    const state = await api('/api/state');
    for (const kind of ['pub','sub']) displayJob(kind,state[kind]);
    $('#health').textContent = '控制台在线';
    $('#health').classList.remove('off');
  } catch {
    $('#health').textContent = '控制台离线';
    $('#health').classList.add('off');
  }
  setTimeout(poll,800);
}

function draw() {
  $('#cards').innerHTML = names.map((name,i) => {
    const [low,mean,high] = data.stats[i].map(format);
    return `<button style="--ink:${colors[i]}" class="${i===index?'selected':''}">
      <span>${i===index?'查看中':'查看曲线'}</span>${name} · 最新
      <b>${format(data.last[i+1])}<small>${units[i]}</small></b>
      <small>均值 ${mean}　范围 ${low} ~ ${high}</small></button>`;
  }).join('');
  all('#cards button').forEach((b,i) => b.onclick = () => {index=i; draw();});
  const points = data.points.map(([t,a,b])=>[t,a?.[index]??null,b?.[index]??null]);
  const errors = points.filter(p=>p[2]!=null).map(p=>Math.abs(p[1]-p[2]));
  $('#chartTitle').textContent = names[index]+'趋势 · '+units[index];
  $('#metric').textContent = errors.length ? '平均绝对误差 '+format(errors.reduce((a,b)=>a+b,0)/errors.length)+' '+units[index]+' · '+errors.length+' 个对照时段' : '暂无可对照时段';
  $('#note').textContent = '实测线按小时取平均值。预测线使用所选范围内前一天同一小时的均值，缺少对应数据时留空。默认展示最近约 168 个小时点，拖动底部滑块调整范围。';
  chart ??= echarts.init($('#chart'));
  chart.resize();
  chart.setOption({
    animation:false, color:[colors[index],'#8165d4'],
    tooltip:{trigger:'axis',valueFormatter:v=>v==null?'—':format(v)+' '+units[index]},
    legend:{right:0,top:0}, grid:{left:12,right:22,top:48,bottom:55,containLabel:true},
    xAxis:{type:'time',axisLine:{show:false},axisLabel:{color:'#637b86',hideOverlap:true}},
    yAxis:{type:'value',scale:true,splitLine:{lineStyle:{color:'#e7edef',type:'dashed'}}},
    dataZoom:[{type:'slider',start:Math.max(0,100-16800/points.length),end:100,bottom:4,height:22,borderColor:'transparent',brushSelect:false}],
    series:['实测均值','预测值'].map((name,i)=>({
      name,type:'line',symbol:'circle',symbolSize:5,showSymbol:points.length<50,
      lineStyle:{width:2,type:i?'dashed':'solid'},sampling:'lttb',
      data:points.map(p=>[p[0],p[i+1]]),
      areaStyle:i?undefined:{color:new echarts.graphic.LinearGradient(0,0,0,1,[
        {offset:0,color:colors[index]+'30'},{offset:1,color:colors[index]+'02'}])}
    }))
  },true);
}

async function analyze() {
  const id = ++queryId;
  error();
  const params = new URLSearchParams(new FormData($('.filters')));
  params.set('source',source);
  $('#results').hidden = $('#empty').hidden = true;
  $('#summary').textContent = '查询中…';
  try {
    const result = await api('/api/analysis?'+params);
    if (id !== queryId) return;
    data = result;
    $('#empty').hidden = !!data.count;
    $('#results').hidden = !data.count;
    $('#summary').textContent = data.count ? data.count.toLocaleString()+' 条 · 最新 '+data.last[0].replace('T',' ') : '0 条记录';
    if (data.count) draw();
  } catch(e) {
    if (id === queryId) {error(e.message); $('#summary').textContent='';}
  }
}
$('.filters').onsubmit = e => {e.preventDefault(); analyze();};
$('.filters').onreset = () => setTimeout(analyze,0);
all('[data-source]').forEach(button=>button.onclick=()=>{
  source=button.dataset.source;
  all('[data-source]').forEach(b=>b.classList.toggle('selected',b===button));
  analyze();
});
function navigate() {
  error();
  page = ['#pub','#sub','#analysis'].includes(location.hash)?location.hash:'#analysis';
  all('section').forEach(s=>s.hidden='#'+s.id!==page);
  all('nav a').forEach(a=>a.classList.toggle('selected',a.hash===page));
  if (page==='#analysis') analyze();
  window.scrollTo(0,0);
}
window.onhashchange=navigate;
window.onresize=()=>chart?.resize();
navigate();
poll();
