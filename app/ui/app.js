'use strict';
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
const labels={gems:'因子',summons:'召唤石',blessings:'祝福',items:'持有道具',mastery:'上限突破'};
const heads={gems:['名称 / 装备者','技能组合','等级'],summons:['召唤石 / 装备栏','技能 / 加护','技能等级'],blessings:['祝福晶石 / 武器','技能组合','主技能'],items:['名称','类型','持有量'],mastery:['角色','上限突破','等级']};
const empty=2289754288;
const el=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const ico=k=>`<svg aria-hidden="true"><use href="#${k}"/></svg>`;
const ident=(k,r)=>k+'-'+r.u, eq=(a,b)=>a.length===b.length && a.every((v,i)=>v===b[i]);
const range=(a,b)=>Array.from({length:b-a+1},(_,i)=>a+i);
const num=n=>n.toLocaleString('zh-CN');
let rules, effects, save, running=true, kind='gems', current, staged=new Map(), timer, busy=false;
const view=(k,r)=>staged.get(ident(k,r))?.v||r.v;
const skill=id=>rules.skills[id]||'无副技能';
const option=(id,t,v,disable=false)=>`<option value="${el(id)}" ${id==v?'selected':''} ${disable?'disabled':''}>${el(t)}</option>`;
const picker=control=>`<span class="picker">${control}${ico('down')}</span>`;
const field=(label,id,values,chosen,fmt=x=>x,omit=[])=>`<label class="field"><span>${el(label)}</span>${picker(`<select id="${id}" ${values.length<=1?'disabled':''}>${values.map(x=>option(x,fmt(x),chosen,omit.includes(x))).join('')}</select>`)}</label>`;
const art={gems:'sigil-art',summons:'summon-art',blessings:'sigil-art',items:'item-art',mastery:'mastery-art'};
const plate=(k,n=3)=>`<span class="stone r${n}">${ico(art[k])}</span>`;
const getVal=id=>Number($('#'+id).value);
const category=r=>({100:'货币与点数',1:'素材',2:'武器强化',3:'角色强化',4:'炼成券',7:'武器幻晶',13:'优待券',15:'换金道具'}[r.category]||'道具');
function name(k,r,v){
  if(k==='blessings')return rules.blessings[v[0]]?.name||r.name;
  return k==='gems'?rules.gems[v[0]].name:k==='summons'?rules.summons[r.key].name:r.name;
}
function bonus(b,s){
  const spec=rules.bonuses[b];
  return spec?`${spec.name} +${spec.values[s]}${spec.unit}`:'未知加护';
}
function masteryInfo(v){
  return v.length?range(0,3).map(i=>{
    const e=effects[v[i*2]];
    return e.name+' +'+e.valuesByStar[v[i*2+1]]+e.unit;
  }):['未设置'];
}
function info(k,r,v){
  if(k==='gems')return [skill(r.warning?r.main:rules.gems[v[0]].main),v[1]===empty?'':skill(v[1])].filter(Boolean);
  if(k==='summons')return [skill(v[0]),bonus(v[2],v[3])];
  if(k==='blessings')return [1,3,5].filter(i=>v[i]!==empty&&v[i+1]).map(i=>skill(v[i])+' Lv. '+v[i+1]);
  if(k==='mastery')return masteryInfo(v);
  return [category(r)+(r.missing?' · 未获得':'')];
}
function stat(k,r,v){
  return k==='items'?num(v[0]):'Lv. '+(['gems','blessings'].includes(k)?v[2]:k==='summons'?v[1]:r.lv);
}
function summary(k,r,v){
  return k==='items'?num(v[0])+' 个':k==='mastery'?masteryInfo(v).join('、'):
    [name(k,r,v),stat(k,r,v),...info(k,r,v),...(k==='summons'?[poolName(v[4]??r.key)]:[])].join(' · ');
}
function toast(t){
  clearTimeout(timer);$('#toast').textContent=t;$('#toast').className='show';
  timer=setTimeout(()=>$('#toast').className='',2400);
}
async function api(action,body={}){
  const res=await fetch(action,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const reply=await res.json();
  if(!res.ok)throw Error(reply.error||'本机服务不可用，请重新启动。');
  return reply;
}
function status(p){
  running=p.running;
  $('#runState').className=running?'running':'';
  $('#connect').hidden=!running&&!save?.live;
  $('#connect').textContent=save?.live?'返回存档':'连接游戏';
  $('#runState').textContent=save?.live?(running?'实时模式 · 离线单人':'连接已断开'):running?'游戏运行中 · 存档模式':'游戏已退出 · 可应用修改';
  if($('#apply'))$('#apply').disabled=busy||(save?.live?!running||staged.size!==1:running);
  if($('#restore'))$('#restore').disabled=running||busy||!save?.version;
}
function loading(t=''){
  $('#reload').classList.toggle('reading',busy&&!!t&&!t.includes('\n'));
  $('#loading').textContent=t;$('#loading').hidden=!t;
}
function sortRows(rows,k){
  const rank=r=>r.draft?-1:k==='mastery'?(r.v.length?0:1):k==='items'?0:
    r.warning?6:r.owner?(r.swap?0:1):r.swap?2:k==='gems'&&rules.gems[r.v[0]].random?3:4;
  rows.sort((a,b)=>rank(a)-rank(b)||(k==='summons'?rules.summons[b.key].rarity-rules.summons[a.key].rarity:0)||a.u-b.u);
}
async function loadSlot(slot,preserve=false,live=false){
  if(busy)return;
  const old=save;
  busy=true;loading(live?'正在核对游戏中的角色和库存…':'正在读取并校验本机存档…');
  try{
    const p=await api('ping');status(p);
    if(!p.slots.length)throw Error('未找到 SaveData1–3.dat，请先在游戏中保存一次。');
    const next=await api('load',{slot:slot||p.slots[0],live});
    let kept=new Map();
    if(preserve&&old&&old.slot===next.slot&&!!old.live===!!next.live){
      for(const [key,x] of staged){
        const a=old.rows[x.kind].find(y=>y.u===x.u),b=next.rows[x.kind].find(y=>y.u===x.u);
        if(a?.draft&&!next.live&&next.catalog?.[x.kind]?.includes(a.key)){
          next.rows[x.kind].unshift(a);kept.set(key,x);continue;
        }
        if(a&&b&&!b.warning&&a.iid===b.iid&&a.key===b.key&&a.name===b.name&&eq(a.v,b.v)
             &&(x.kind!=='gems'||x.v[0]===b.v[0]||(b.swap&&next.targets.includes(x.v[0]))))kept.set(key,x);
      }
    }
    const removed=staged.size-kept.size;
    save=next;staged=kept;status(p);
    $('#slot').innerHTML=p.slots.map(x=>option(x,'存档 '+x[8]+' · '+x,next.slot)).join('');
    $('#time').textContent=save.live?'实时读取 · '+new Date().toLocaleTimeString():save.time;
    $('#guard').className=save.version?'':'bad';
    $('#guard').innerHTML=ico('shield')+(save.version?'已启用游戏数据表校验 · v2.1.1':'游戏版本不符 · 禁止写入');
    for(const k in labels)sortRows(save.rows[k],k);
    selectTab(kind);loading();
    if(preserve&&removed)message('部分修改已移除',`${removed} 项原始记录发生变化。其余 ${kept.size} 项已保留，请重新核对。`);
    else if(preserve)toast('已重新读取，待应用修改已保留');
  }catch(err){
    if(live){busy=false;await loadSlot(slot,true,false);message('连接失败，已回到存档模式',err.message);}
    else loading(err.message+'\n请检查存档和版本后点击右上方刷新。');
  }
  finally{busy=false}
}
function selectTab(k){
  kind=k;current=null;
  $('#tabs').innerHTML=Object.keys(labels).map(x=>`<button data-tab="${x}" aria-pressed="${x===k}" class="tab ${x===k?'active':''}">${ico(x)}${labels[x]}<b>${save.rows[x].length}</b></button>`).join('');
  $$('[data-tab]').forEach(b=>b.onclick=()=>{
    selectTab(b.dataset.tab);
    $('#tabs .active').focus({preventScroll:true});
  });
  $('#workspace').dataset.kind=k;
  $('#create').hidden=!!save.live||!['gems','summons','blessings'].includes(k);
  $('#create').textContent='＋ 添加'+labels[k];
  $('#detail').scrollTop=0;
  $('#head').innerHTML=heads[k].map(x=>`<span>${x}</span>`).join('');
  $('#query').value='';
  $('#query').placeholder=({blessings:'搜索祝福、技能或编号',mastery:'搜索角色或突破效果',items:'搜索道具名称或类型',summons:'搜索召唤石、技能、加护或编号',gems:'搜索因子、技能、装备者或编号'})[k];
  let options={all:'全部',editable:'可编辑'};
  if(['gems','summons'].includes(k))Object.assign(options,{equipped:'已装备',free:'未装备',fixed:'只读'});
  if(k==='blessings')Object.assign(options,{equipped:'已镶嵌',free:'库存晶石',fixed:'只读'});
  if(k==='gems')Object.assign(options,{special:'特殊主技能',swap:'可换主词条',dual:'双技能',single:'单技能'});
  if(k==='items')Object.assign(options,{wallet:'货币与点数',missing:'未获得',held:'有库存',used:'已用完',material:'素材',ticket:'票券'});
  if(k==='mastery')Object.assign(options,{set:'已突破',unset:'未设置'});
  options.pending='待应用';
  $('#filter').innerHTML=Object.entries(options).map(([id,t])=>option(id,t,'all')).join('');
  render(true);
}
const normal=s=>s.normalize('NFKC').toLowerCase();
function matches(r){
  const v=view(kind,r),q=normal($('#query').value.trim()),f=$('#filter').value;
  const ok={all:true,editable:!r.warning,equipped:!!r.owner,free:!r.owner,fixed:!!r.warning,special:kind==='gems'&&!rules.gems[v[0]].ordinary,swap:r.swap&&!r.warning,
    dual:v[1]!==empty,single:v[1]===empty,held:v[0]>0,wallet:r.category===100,missing:r.missing,used:!r.missing&&r.category!==100&&v[0]===0,material:r.category===1,ticket:[4,13].includes(r.category),
    set:v.length,unset:!v.length,pending:staged.has(ident(kind,r))}[f];
  if(!ok||!q)return !!ok;
  const text=normal([kind==='gems'?traitCategories[rules.fusion.categories[rules.gems[v[0]].main]]:'',name(kind,r,v),r.owner,'#'+r.iid,...info(kind,r,v),name(kind,r,r.v),...info(kind,r,r.v)].join(' '));
  return q.split(/\s+/).every(token=>text.includes(token));
}
function rowHtml(r){
  const v=view(kind,r),changed=v!==r.v,lines=info(kind,r,v);
  const rare=kind==='blessings'?(rules.blessings[v[0]]?.rarity||3):kind==='gems'?rules.gems[v[0]].rarity:kind==='summons'?rules.summons[r.key].rarity:kind==='items'?2:4;
  const sub=r.draft?'新增 · 待应用':kind==='blessings'?(r.owner||'库存晶石 #'+r.iid):r.iid?`#${r.iid} · ${r.owner||'未装备'}`:kind==='items'?'上限 '+num(r.max):(v.length?'已突破':'可设置');
  const values=kind==='mastery'&&v.length?[lines[0]+' 等 4 项',lines.slice(1).map(x=>x.split(' +')[0]).join(' / ')]:lines;
  return `<button class="row columns ${current===r?'selected':''} ${changed?'pending':''}" data-u="${r.u}" aria-pressed="${current===r}" tabindex="${current===r?0:-1}">
   <div class="title">${plate(kind,rare)}<div><strong>${el(name(kind,r,v))}</strong><span class="sub ${r.owner?'owner':''}">${el(sub)}</span></div></div>
   <div class="values">${values.map((x,i)=>`<span class="${i?'sub':''}">${el(x)}</span>`).join('')}</div>
   <div class="num ${changed?'changed':''}">${r.warning?ico('lock')+' ':''}${stat(kind,r,v)}</div></button>`;
}
function render(reset=false,form=true){
  save.rows[kind]=save.rows[kind].filter(r=>!r.draft||staged.has(ident(kind,r)));
  const shown=save.rows[kind].filter(matches);
  const remaining=(save.capacity?.[kind]||0)-save.rows[kind].filter(r=>r.draft).length;
  $('#create').disabled=remaining<=0||!save.catalog?.[kind]?.length||!save.version;
  $('#create').title=remaining>0?'可新增 '+remaining+' 件':'没有可用空位';
  $('#tabs .active b').textContent=save.rows[kind].length;
  if(!shown.includes(current)){current=shown[0];form=true;}
  const pos=reset?0:$('#rows').scrollTop;
  $('#rows').innerHTML=shown.map(rowHtml).join('')||'<div class="blank">没有匹配的记录</div>';
  $('#rows').scrollTop=pos;
  $('#info').innerHTML=`<span>显示 ${shown.length} / ${save.rows[kind].length} 项</span><span>${shown.filter(r=>!r.warning).length} 项可编辑</span>`;
  $('#review').disabled=!staged.size||!save.version;
  $('#clear').disabled=!staged.size;
  $('#review').innerHTML=`预览修改 <b>${staged.size}</b> ${ico('arrow')}`;
  if(form)detail();
}
function change(v,form=true){
  const focus=$('#detail :focus')?.id;
  const k=ident(kind,current);
  if(save.live&&staged.size&&!staged.has(k)&&!eq(current.v,v)){
    detail();toast('实时模式每次修改一项，请先应用或撤销上一项');return;
  }
  if(!current.draft&&eq(current.v,v))staged.delete(k);
  else staged.set(k,{kind,u:current.u,v});
  render(false,form);
  if(!form)markChange();
  if(form&&focus)document.getElementById(focus)?.focus({preventScroll:true});
}
function markChange(){
  if(!current||!$('#undo'))return;
  const modified=staged.has(ident(kind,current));
  $('#undo').disabled=!modified;
  $('#mark').classList.toggle('modified',modified);
  $('#mark').textContent=modified?'已暂存 · 尚未写入':'修改后自动加入预览';
}
function effect(id,level,changed){
  const d=rules.descriptions[id];
  if(!d)return '';
  const value=d.levels[level]||d.text;
  return `<div class="effect ${changed?'delta':''}"><b>${el(skill(id))}</b><span title="${el(d.text)}">${el(value).replaceAll('\n',' ')}</span></div>`;
}
function wrapEffects(body){
  return body?`<div class="effects"><h3>${ico('spark')}单件技能效果</h3>${body}</div>`:'';
}
const sortBy=(keys,fmt)=>[...keys].sort((a,b)=>fmt(a).localeCompare(fmt(b),'zh-CN'));
const poolName=key=>rules.summons[key].fixed?'固定奖励':rules.pools[key];
function blessings(key){
  return Object.entries(rules.summons[key].bonus).map(([id,steps])=>{
    const {name,unit,values}=rules.bonuses[id];
    const options=new Map(steps.map(step=>[Number(values[step]),{key,id:Number(id),step}]));
    return {id:Number(id),name,unit,options};
  });
}
const traitCategories=['基础','攻击','防御','辅助','特殊'];
function traitField(label,id,values,chosen,main=false){
  const title=h=>main?rules.gems[h].name:skill(h);
  const groups=traitCategories.map(()=>[]);
  for(const h of sortBy(values,title)){
    const trait=main?rules.gems[h].main:h;
    groups[rules.fusion.categories[trait]??4].push(option(h,title(h),chosen));
  }
  const opts=groups.map((items,i)=>items.length?'<optgroup label="'+traitCategories[i]+'">'+items.join('')+'</optgroup>':'').join('');
  return '<label class="field"><span>'+label+'</span>'+picker('<select id="'+id+'" '+(values.length===1?'disabled':'')+'>'+opts+'</select>')+'</label>';
}
function detail(){
  const box=$('#detail'),r=current;
  if(!r){box.innerHTML='<div class="blank">'+(save.live&&kind==='blessings'?'祝福请使用存档模式':save.live&&kind==='mastery'?'上限突破请使用存档模式':'选择一条记录以查看详情')+'</div>';return;}
  const v=view(kind,r),[a,b,c,d]=v;
  let groups,active,rare=3,form='',line=r.iid?`编号 #${r.iid} · ${r.owner||'未装备'}`:'';
  if(kind==='gems'){
    const g=rules.gems[a];rare=g.rarity;
    const main=r.warning?r.main:g.main;
    const flexible=!r.warning&&r.swap;
    const targets=flexible?[a,...save.targets.filter(h=>rules.gems[h].main!==main)]:[a];
    const upgrade=flexible&&save.targets.find(h=>rules.gems[h].main===main);
    const subs=r.warning||g.locked?[b]:g.flexible||upgrade?[...rules.fusion.pool]:r.draft?[...new Set(r.templates.flatMap(h=>rules.gems[h].second))]:[...g.second];
    if(!subs.includes(b))subs.push(b);
    const limits=r.warning||g.locked||g.synthesis?.includes(b)?[c]:range(g.min,g.max);
    form='<div class="line">'+traitField('主技能 · 因子类型','shell',targets,a,true)
         +field('因子等级','lv',limits,c,x=>'Lv. '+x)+'</div>'
         +(flexible&&subs.includes(main)?'<div class="line">'+traitField('副技能','second',subs,b)+'<button id="sameTrait" '+(b===main?'disabled':'')+'>与主技能相同</button></div>':traitField('副技能','second',subs,b))
         +wrapEffects(effect(main,c,main!==r.main||c!==r.v[2])+effect(b,c,b!==r.v[1]||c!==r.v[2]));
    if(!r.warning){
      const note=flexible?(g.flexible?'主副技能可自由搭配，也可相同。':'选择通用主技能或更换到扩展副技能时，会切换到对应的Ⅴ＋因子。'):g.flexible?'特殊主技能固定，副技能可从普通技能池选择。':g.locked?'特殊组合固定。':'保留当前模板的技能与等级范围。';
      form+='<p class="note">'+note+((flexible||g.flexible)?' 扩展组合按自定义规则设为 Lv. 15，未逐项在游戏内验证。':'')+'</p>';
    }
  }else if(kind==='summons'){
    const s=rules.summons[v[4]??r.key];rare=s.rarity;
    const main=sortBy(Object.keys(s.main).map(Number),skill);
    const selected=v[4]??r.key,pools=[...new Set([r.key,...r.variants])];
    groups=blessings(selected);
    const buff=rules.bonuses[c], amount=Number(buff.values[d]);
    active=groups.find(g=>g.name===buff.name&&g.unit===buff.unit);
    const bf=id=>groups.find(g=>g.id===id).name;
    const bonuses=sortBy(groups.map(g=>g.id),bf);
    const values=[...active.options.keys()].sort((x,y)=>x-y);
    form=field('抽取池类型','pool',pools,selected,poolName)+`<div class="line">${field('追加技能','main',main,a,skill)}${field('技能等级','lv',s.main[a]||[b],b,x=>'Lv. '+x)}</div>
     <div class="line">${field('加护 · 装备效果','bonus',bonuses,active.id,bf)}${field('效果数值','value',values,amount,x=>'+'+x+buff.unit)}</div>
     ${wrapEffects(effect(a,b,a!==r.v[0]||b!==r.v[1]))}<p class="note">${pools.length>1?'切换抽取池会保留技能和等级，加护数值取新池中最接近的档位。':'仅显示当前抽取池允许的数值。'}召唤效果与装备位置保持原样。</p>`;
  }else if(kind==='blessings'){
    const t=rules.blessings[a];
    rare=t?.rarity||3;
    line=r.owner||('祝福晶石 · #'+r.iid);
    if(t){
      const targets=r.warning?[a]:sortBy(save.catalog.blessings,blessingTitle);
      form=field('祝福类型 · 各栏等级','blessType',targets,a,blessingTitle);
      const slots=[{skills:[t.main],levels:t.levels},...t.subs];
      slots.forEach((slot,i)=>{
        const h=v[1+2*i],level=v[2+2*i];
        form+='<div class="line">'+field(i?'副技能 '+i:'主技能','trait'+i,r.warning?[h]:sortBy(slot.skills,skill),h,skill)
          +field('技能等级','rank'+i,r.warning?[level]:slot.levels,level,x=>'Lv. '+x)+'</div>';
      });
      form+=wrapEffects(slots.map((_,i)=>effect(v[1+2*i],v[2+2*i],v[1+2*i]!==r.v[1+2*i]||v[2+2*i]!==r.v[2+2*i])).join(''));
      if(!r.warning)form+='<p class="note">主技能由祝福类型决定。每一栏只显示该类型可出现的技能和等级。</p>';
    }
  }else if(kind==='items'){
    rare=2;line=category(r)+' · 当前持有 '+num(r.v[0])+' 个';
    form=`<label class="field"><span>持有数量 · 0 到 ${num(r.max)}</span><input type="number" min="0" max="${r.max}" step="1" id="amount" value="${a}" required></label>
      <div class="inline"><button id="minus" ${a<=0?'disabled':''}>− 1</button><button id="plus" ${a>=r.max?'disabled':''}>＋ 1</button><div class="flex"></div><button id="max">设为上限 ${num(r.max)}</button></div>
      <p class="note">${r.category===100?'直接修改当前余额。':r.missing?'设为正数后新增该道具。':'清零后保留道具记录。'}</p>`;
  }else{
    rare=4;line='Lv. '+r.lv+' · '+(r.v.length?'已突破':'当前未设置');
    if(!v.length){
      form='<p class="note">此角色已达到上限突破等级。先选择一组初始词条，再逐项调整技能和数值。不会修改角色等级或消耗 MSP。</p><button id="init">设置四项突破</button>';
    }else{
      const first=rules.effects.slice(0,11).map(e=>e.id);
      const suffix=h=>{const e=effects[h];return e.name+(first.includes(h)?'':' · Ⅰ-'+Number(e.key.slice(-2)));};
      const ids=rules.effects.map(e=>e.id);
      form='<div class="bar"><h3>突破词条</h3><button id="best">全部设为 10 星</button></div>';
      for(let i=0;i<4;i++){
        const h=v[i*2],star=v[i*2+1],e=effects[h];
        const used=v.filter((x,j)=>j%2===0&&j!==i*2);
        form+=`<div class="line">${field('技能 '+(i+1),'eff'+i,ids,h,suffix,used)}
        ${field('星级与数值','star'+i,range(3,10),star,x=>x+'★  +'+e.valuesByStar[x]+e.unit)}</div>`;
      }
      form+='<p class="note">每条效果只能选择游戏设定的星级数值。带 Ⅰ 标记的同名变体仅来自第一档突破，四项不能使用相同的条目。</p>';
    }
  }
  const stars=['gems','summons','blessings'].includes(kind)?`<span class="stars" aria-label="${rare} 星">${ico('star').repeat(rare)}</span>`:'';
  if(r.draft)line='新增 · 应用后分配编号';
  const pos=box.scrollTop;
  box.innerHTML=`<div class="hero r${rare}">${plate(kind,rare)}<div class="identity"><div class="eyebrow">${labels[kind]}${stars}</div><h2>${el(name(kind,r,v))}</h2><span class="sub">${el(line)}</span></div></div>
    <div class="form">${r.warning?`<p class="warning">${el(r.warning)}</p>`:''}${form}</div>
    ${r.warning?'':'<div class="actions"><span class="hint" id="mark" role="status"></span><div class="flex"></div><button id="undo">'+ico('undoIcon')+'还原此项</button></div>'}`;
  box.querySelectorAll('.note').forEach(note=>note.innerHTML=ico('hintIcon')+'<span>'+note.innerHTML+'</span>');
  const ids={blessings:['blessType','trait0','rank0','trait1','rank1','trait2','rank2'],gems:['shell','second','lv'],summons:['main','lv','bonus','value','pool'],items:['amount'],
    mastery:range(0,3).flatMap(i=>['eff'+i,'star'+i])}[kind];
  const changed=v.map((x,i)=>x!==r.v[i]);
  if(kind==='summons'){
    const before=rules.bonuses[r.v[2]],after=rules.bonuses[c];
    changed[2]=before.name!==after.name||before.unit!==after.unit;
    changed[3]=changed[2]||before.values[r.v[3]]!==after.values[d];
  }
  ids.forEach((id,i)=>document.getElementById(id)?.classList.toggle('edited',changed[i]));
  box.scrollTop=pos;
  if(r.warning){$$('#detail select,#detail button,#detail input').forEach(x=>x.disabled=true);return;}
  markChange();
  if(r.draft){
    $('#undo').textContent='取消新增';
    $('#undo').onclick=()=>{staged.delete(ident(kind,r));render();};
  }else $('#undo').onclick=()=>change(r.v);
  if(kind==='gems'){
    if($('#sameTrait'))$('#sameTrait').onclick=()=>{
      $('#second').value=String(rules.gems[a].main);
      $('#second').onchange();
    };
    $('#shell').onchange=()=>{
      const h=getVal('shell'),g=rules.gems[h];
      const sub=g.second.includes(b)?b:g.main;
      change([h,sub,g.synthesis?.includes(sub)?15:Math.min(g.max,Math.max(c,g.min))]);
    };
    $('#lv').onchange=$('#second').onchange=()=>{
      const sub=getVal('second'),g=rules.gems[a];
      let key=a;
      if(sub!==b&&!g.second.includes(sub)){
        key=r.swap?save.targets.find(h=>rules.gems[h].main===g.main)
                  :r.templates?.find(h=>rules.gems[h].second.includes(sub));
      }
      const target=rules.gems[key];
      if(!target){toast('当前模式下未解锁对应因子，请使用存档模式');detail();return;}
      const lv=target.synthesis?.includes(sub)||target.max>g.max?15:getVal('lv');
      change([key,sub,lv]);
    };
  }else if(kind==='summons'){
    $$('#detail select').forEach(x=>x.onchange=()=>{
      const h=getVal('main'),lv=getVal('lv'),levels=rules.summons[r.key].main[h];
      const level=levels.reduce((p,y)=>Math.abs(p-lv)<=Math.abs(y-lv)?p:y);
      if(x.id==='pool'){
        const key=getVal('pool'), amount=getVal('value');
        const target=blessings(key).find(g=>g.name===active.name&&g.unit===active.unit);
        const nearest=[...target.options.keys()].reduce((p,n)=>Math.abs(p-amount)<=Math.abs(n-amount)?p:n);
        const {id,step}=target.options.get(nearest);
        return change([a,b,id,step,...(key===r.key&&!r.draft?[]:[key])]);
      }
      if(x.id==='main'||x.id==='lv')return change([h,level,...v.slice(2)]);
      const group=groups.find(g=>g.id===getVal('bonus'));
      const amounts=g=>[...g.options.keys()].sort((x,y)=>x-y);
      const old=amounts(active),next=amounts(group);
      const rank=old.indexOf(getVal('value'))/Math.max(1,old.length-1);
      const {key,id,step}=group.options.get(next[Math.round(rank*(next.length-1))]);
      change([h,level,id,step,...(key===r.key&&!r.draft?[]:[key])]);
    });
  }else if(kind==='blessings'){
    $('#blessType').onchange=()=>{
      const key=getVal('blessType'),t=rules.blessings[key],next=initialValues(kind,key);
      for(const [i,sub] of t.subs.entries()){
        const p=3+2*i;
        if(sub.skills.includes(v[p]))next[p]=v[p];
        if(sub.levels.includes(v[p+1]))next[p+1]=v[p+1];
      }
      change(next);
    };
    const update=()=>{
      const next=[a,b,getVal('rank0'),empty,0,empty,0];
      rules.blessings[a].subs.forEach((sub,i)=>{
        next[3+2*i]=getVal('trait'+(i+1));
        next[4+2*i]=getVal('rank'+(i+1));
      });
      change(next);
    };
    for(const input of box.querySelectorAll('select:not(#blessType)'))input.onchange=update;
  }else if(kind==='items'){
    const field=$('#amount');
    field.oninput=()=>{
      if(!field.validity.valid||!/^\d+$/.test(field.value)){
        field.setAttribute('aria-invalid','true');$('#mark').textContent='数量无效，尚未暂存';$('#review').disabled=true;return;
      }
      const x=Number(field.value);
      field.removeAttribute('aria-invalid');field.classList.toggle('edited',x!==r.v[0]);
      $('#minus').disabled=x===0;$('#plus').disabled=x===r.max;
      change([x],false);
    };
    field.onblur=()=>{if(!field.validity.valid||!/^\d+$/.test(field.value)){field.value=view(kind,r)[0];field.removeAttribute('aria-invalid');toast('已保留上次有效数量');render(false,false);markChange();}};
    $('#minus').onclick=()=>change([Math.max(0,getVal('amount')-1)]);
    $('#plus').onclick=()=>change([Math.min(r.max,getVal('amount')+1)]);
    $('#max').onclick=()=>change([r.max]);
  }else if(!v.length){
    $('#init').onclick=()=>change([0,2,7,8].flatMap(i=>[rules.effects[i].id,5]));
  }else{
    $('#best').onclick=()=>change(v.map((x,i)=>i%2?10:x));
    $$('#detail select').forEach(x=>x.onchange=()=>change(range(0,3).flatMap(i=>[getVal('eff'+i),getVal('star'+i)])));
  }
}
const modal=$('#modal');
function closeDialog(){if(!busy)modal.close();}
function dialog(title,body,buttons){
  $('#dialogBody').innerHTML=`<div class="bar"><h2>${el(title)}</h2><button id="dismiss" class="text" aria-label="关闭">${ico('close')}</button></div>${body}<div class="actions">${buttons}</div>`;
  if(!modal.open)modal.showModal();
  $('#dismiss').onclick=closeDialog;
  if($('#cancel'))$('#cancel').onclick=closeDialog;
}
function message(title,body,dir){
  dialog(title,'<p>'+el(body)+'</p>',(dir?'<button id="openDir">打开所在目录</button>':'')+'<button id="cancel" class="primary">知道了</button>');
  if(dir)$('#openDir').onclick=()=>api('open',{dir}).catch(e=>message('打开失败',e.message));
}
function confirmAction(title,desc,action,callback){
  dialog(title,'<p>'+el(desc)+'</p>',`<button id="cancel">取消</button><button id="yes" class="primary">${action}</button>`);
  $('#yes').onclick=()=>{modal.close();callback();};
}
function gemFamily(key){
  const base=rules.gems[key];
  return save.catalog.gems.filter(h=>{
    const g=rules.gems[h];
    if(base.locked)return h===key;
    return (g.ordinary||g.flexible===base.flexible)&&g.name===base.name&&g.main===base.main&&g.min===base.min&&g.max===base.max&&g.rarity===base.rarity&&g.requires===base.requires&&!!g.second.length===!!base.second.length;
  });
}
function gemOptions(g){
  return g.second;
}
function blessingTitle(h){
  const t=rules.blessings[h];
  const levels=[t.levels,...t.subs.map(x=>x.levels)].map(xs=>xs.length>2?Math.min(...xs)+'–'+Math.max(...xs):xs.join('或'));
  const type=t.subs.some(x=>x.skills.length>1)?'随机':'固定';
  return t.name+' · '+levels.join('/')+' · '+type+' '+t.code.slice(-4);
}
function initialValues(k,key){
  if(k==='gems'){
    const g=rules.gems[key];
    return [key,g.second[0]??empty,g.max];
  }
  if(k==='summons'){
    const t=rules.summons[key], main=sortBy(Object.keys(t.main).map(Number),skill)[0];
    const group=blessings(key)[0];
    const {id,step}=group.options.get(Math.max(...group.options.keys()));
    return [main,Math.max(...t.main[main]),id,step,key];
  }
  const t=rules.blessings[key],v=[key,t.main,Math.max(...t.levels),empty,0,empty,0];
  t.subs.forEach((sub,i)=>{
    v[3+i*2]=sortBy(sub.skills,skill).find(h=>![v[1],v[3]].includes(h))??sub.skills[0];
    v[4+i*2]=Math.max(...sub.levels);
  });
  return v;
}
function addDraft(key){
  const rows=save.rows[kind], v=initialValues(kind,key);
  const u=Math.min(0,...rows.map(r=>r.u))-1;
  const row={u,key,v,draft:true,warning:'',owner:'',name:rules[kind][key].name};
  if(kind==='gems'){
    row.main=rules.gems[key].main;
    row.templates=gemFamily(key);
    row.swap=rules.gems[key].ordinary;
    const best=row.templates.find(h=>save.targets.includes(h));
    if(best){row.key=best;v.splice(0,v.length,...initialValues(kind,best));}
  }
  if(kind==='summons')row.variants=(rules.variants[key]||[]).filter(h=>save.catalog.summons.includes(h));
  rows.unshift(row);
  staged.set(ident(kind,row),{kind,u,v:[...v]});
  modal.close();
  $('#query').value='';$('#filter').value='all';current=row;
  $('#detail').scrollTop=0;render(true);
  toast('已加入预览，可在右侧调整技能');
}
function openCatalog(){
  if(save.live||!save.catalog?.[kind]?.length)return;
  const seen=new Set();
  const choices=save.catalog[kind].map(key=>{
    const t=rules[kind][key];
    let title=t.name,meta='',keywords='';
    if(kind==='gems'){
      if(seen.has(key))return null;
      const family=gemFamily(key);
      family.forEach(h=>seen.add(h));
      const options=[...new Set(family.flatMap(h=>gemOptions(rules.gems[h])))];
      meta=skill(t.main)+' · Lv. '+t.max+' · '+(options.length>1?options.length+' 种副技能':options.length?skill(options[0]):'单技能');
      if(options.length===80)meta=skill(t.main)+' · '+(t.ordinary?'自由组合':'主技能固定')+' · 80 种副技能';
      if(t.locked)meta+=' · 固定';
      keywords=(options.length===80?'自由组合 ':options.map(skill).join(' '))+(t.locked?' 固定':'');
    }else if(kind==='summons'){
      meta=poolName(key)+' · '+Object.keys(t.main).length+' 种技能';
      keywords=Object.keys(t.main).map(skill).join(' ');
    }else{
      title=blessingTitle(key);
      meta=skill(t.main)+' · '+(t.subs.length+1)+' 条技能';
      keywords=t.subs.flatMap(x=>x.skills).map(skill).join(' ');
    }
    return {key,title,meta,rarity:t.rarity,text:normal([title,meta,keywords].join(' '))};
  }).filter(Boolean).sort((a,b)=>b.rarity-a.rarity||a.title.localeCompare(b.title,'zh-CN'));
  dialog('添加'+labels[kind],'<input type="search" id="catalogQuery" aria-label="搜索模板" placeholder="搜索名称、技能或类型"><div class="catalog" id="catalog"></div>','<span class="hint" id="choiceCount"></span><div class="flex"></div><button id="cancel">取消</button>');
  const query=$('#catalogQuery'),list=$('#catalog');
  query.oninput=()=>{
    const tokens=normal(query.value.trim()).split(/\s+/);
    const results=choices.filter(x=>tokens.every(t=>x.text.includes(t)));
    $('#choiceCount').textContent=results.length+' 项 · 选择后可调整词条';
    list.innerHTML=results.map(x=>`<button data-template="${x.key}"><b>${el(x.title)}</b><span>${x.rarity}★ · ${el(x.meta)}</span></button>`).join('')||'<p>没有匹配的可添加模板</p>';
    list.scrollTop=0;
  };
  list.onclick=e=>{
    const choice=e.target.closest('[data-template]');
    if(choice)addDraft(Number(choice.dataset.template));
  };
  query.oninput();query.focus();
}
$('#create').onclick=openCatalog;
function pruneDrafts(){
  for(const k in save.rows){
    save.rows[k]=save.rows[k].filter(r=>!r.draft||staged.has(ident(k,r)));
    const badge=document.querySelector('[data-tab="'+k+'"] b');
    if(badge)badge.textContent=save.rows[k].length;
  }
}
function review(){
  if(!staged.size){modal.close();return;}
  let body='<div class="reviewList">';
  for(const [key,x] of staged){
    const r=save.rows[x.kind].find(y=>y.u===x.u);
    body+=`<div><div class="bar"><b>${r.draft?'新增 · ':''}${labels[x.kind]} · ${el(name(x.kind,r,r.v))} ${r.iid?'#'+r.iid:''}</b><button class="text" data-drop="${key}" title="撤销此项">${ico('close')}</button></div>
      <p class="hint">${r.draft?'新建记录':('原值　'+el(summary(x.kind,r,r.v)))}</p><p class="after">改为　${el(summary(x.kind,r,x.v))}</p></div>`;
  }
  body+='</div><p class="warning" id="reviewTip"></p>';
  dialog('预览修改 · '+staged.size+' 项',body,'<button id="cancel">返回</button><button id="plan">保存文字清单</button><button id="export">导出副本</button><button class="primary" id="apply">应用修改</button>');
  $('#reviewTip').textContent='Cygames 服务协议第 11 条限制影响游戏的外部工具。符合数值规则仍有账号风险。仅做规划可保存文字清单。'+(running?'\n游戏运行中，不能应用。请退出游戏并等待云同步结束。':'\n程序不自动备份。如需保留当前进度，请先点击“立即备份”。');
  $('#plan').onclick=()=>{
    const lines=['Relink · 配装与道具计划',save.slot+'  '+save.time,''];
    for(const x of staged.values()){
      const r=save.rows[x.kind].find(y=>y.u===x.u);
      lines.push([labels[x.kind],name(x.kind,r,r.v),r.iid?'#'+r.iid:'',r.owner||''].join(' ').trim(),
        r.draft?'新建记录':'原值　'+summary(x.kind,r,r.v),'目标　'+summary(x.kind,r,x.v),'');
    }
    const a=document.createElement('a');
    a.href=URL.createObjectURL(new Blob(['\ufeff',lines.join('\r\n')],{type:'text/plain;charset=utf-8'}));
    a.download='Relink 配装清单.txt';a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),10000);
  };
  $('#apply').disabled=save.live?!running||staged.size!==1:running;
  if(save.live){
    $('#reviewTip').textContent='实验功能，仅限离线单人城镇菜单。每次只写入一条，请勿在战斗、联机、切换场景或保存中使用。实时写入不自动备份。';
    $('#export').hidden=true;
    $('#apply').textContent='实时应用';
  }
  $('#export').onclick=()=>processEdit('export');
  $('#apply').onclick=save.live?()=>confirmAction('实时写入游戏','请确认当前为离线单人，角色停在城镇，已核对原值。游戏可能自动保存修改。','确认离线并写入',()=>processEdit('live')):()=>confirmAction('应用到 '+save.slot,'将直接替换当前主存档，不会自动备份。请确认游戏已退出且云同步已结束。','确认应用',()=>processEdit('apply'));
  $$('[data-drop]').forEach(x=>x.onclick=()=>{staged.delete(x.dataset.drop);pruneDrafts();render();review();});
}
async function processEdit(op,name){
  if(busy)return;
  busy=true;
  dialog('正在校验', '<p>正在核对来源、检查修改范围并回读生成的文件，请稍候。</p>','');
  try{
    const r=await api(op,{token:save.token,edits:[...staged.values()],name,live:save.live,offline:op==='live'});
    busy=false;
    if(op==='live'){
      staged.clear();
      await loadSlot(save.slot,false,true);
      message('已写入并回读游戏内存','请重新打开游戏菜单核对数值，装备效果可能需要重新装备。确认后在游戏中保存。'+(save.live?'':'连接已断开，已返回存档模式。'));
    }else if(op==='export'){
      message('已导出副本','原存档保持不变，修改仍保留在预览中。\n\n'+r.path,'exports');
    }else{
      const slot=save.slot;
      staged.clear();
      await loadSlot(slot);
      message(op==='restore'?'已恢复 '+slot:'已应用到 '+slot,'已回读并校验写入内容。');
    }
  }catch(err){busy=false;message('操作未完成',err.message);}
}
async function manualBackup(){
  if(!save||busy)return;
  busy=true;
  dialog('正在备份','<p>正在复制磁盘上的存档并校验 SHA-256…</p>','');
  try{
    const r=await api('backup',{slot:save.slot});
    save.backups=r.backups;
    message('手动备份完成','已备份磁盘上的整个存档目录。游戏尚未保存的进度和待应用修改不包含在内。\n\n'+r.path,'backups');
  }catch(err){message('备份未完成',err.message);}
  finally{busy=false;}
}
$('#manualBackup').onclick=manualBackup;
function historyDialog(){
  if(!save)return;
  let rows=save.backups.map(name=>{
    const [t,d,h]=name.split('-');
    return option(name,(t==='initial'?'初始备份':t==='manual'?'手动备份':'历史自动备份')+' · '+d.slice(0,4)+'-'+d.slice(4,6)+'-'+d.slice(6)+' '+h.slice(0,2)+':'+h.slice(2,4)+':'+h.slice(4),'');
  });
  dialog('备份与恢复',`<p>点击“立即备份”可保存整个 SaveGames 目录并校验文件。程序不会自动备份。恢复时仅替换 ${el(save.slot)}，不会回滚其他存档槽或系统设置。</p>
    ${rows.length?`<label class="field"><span>选择备份</span>${picker('<select id="snapshot">'+rows.join('')+'</select>')}</label>`:'<p>尚无此存档槽的备份。</p>'}
    <p class="note">恢复前请关闭游戏并等待 Steam 云同步结束。恢复会清空尚未应用的修改。</p>`,
    '<button id="cancel">关闭</button><button id="backupNow">立即备份</button>'+(rows.length?'<button id="openDir">打开备份目录</button><button class="primary" id="restore">恢复此备份</button>':''));
  $('#backupNow').onclick=manualBackup;
  if(!rows.length)return;
  $('#openDir').onclick=()=>api('open',{dir:'backups'}).catch(e=>message('打开失败',e.message));
  $('#restore').disabled=running||!save.version;
  $('#restore').onclick=()=>{
    const name=$('#snapshot').value;
    confirmAction('确认恢复 '+save.slot,'不会自动备份当前存档。将从 '+name+' 恢复。备份之后的进度将被回滚。','确认恢复',()=>processEdit('restore',name));
  };
}
$('#filter').onchange=()=>render(true);
$('#query').oninput=()=>render(true);
$('#rows').onclick=e=>{
  const b=e.target.closest('[data-u]');if(!b)return;
  current=save.rows[kind].find(r=>r.u===Number(b.dataset.u));
  const old=$('#rows .selected');
  if(old){old.classList.remove('selected');old.setAttribute('aria-pressed','false');old.tabIndex=-1;}
  b.classList.add('selected');b.setAttribute('aria-pressed','true');b.tabIndex=0;
  $('#detail').scrollTop=0;detail();
};
$('#rows').onkeydown=e=>{
  const row=e.target.closest('.row');
  if(!row||e.ctrlKey||e.altKey||e.metaKey)return;
  const next={ArrowUp:row.previousElementSibling,ArrowDown:row.nextElementSibling,
    Home:row.parentElement.firstElementChild,End:row.parentElement.lastElementChild}[e.key];
  if(next){e.preventDefault();next.focus({preventScroll:true});next.scrollIntoView({block:'nearest'});next.click();}
};
$('#history').onclick=historyDialog;
$('#review').onclick=review;
$('#clear').onclick=()=>confirmAction('撤销全部修改','将撤销 '+staged.size+' 项待应用的修改。已导出的副本会保留。','撤销全部',()=>{staged.clear();pruneDrafts();render();});
$('#reload').onclick=()=>loadSlot(save?.slot,true,!!save?.live);
$('#connect').onclick=()=>{
  if(busy||!save)return;
  const live=!save.live;
  confirmAction(live?'连接游戏 · 实验功能':'返回存档模式',(live?'请载入所选存档，停在离线单人城镇。将读取现有道具、金币、MSP、因子和召唤石。角色突破与新增实例暂不支持。':'将重新读取磁盘存档。')+(staged.size?'切换将清空待应用修改。':''),'继续',()=>loadSlot(save.slot,false,live));
};
$('#slot').onchange=e=>{
  const name=e.target.value;
  if(staged.size){
    e.target.value=save.slot;
    confirmAction('切换存档','切换后将清空当前未应用的修改。','切换',()=>loadSlot(name));
  }else loadSlot(name);
};
modal.addEventListener('cancel',e=>{if(busy)e.preventDefault()});
window.addEventListener('beforeunload',e=>{if(staged.size||busy){e.preventDefault();e.returnValue='';}});
async function boot(){
  try{
    rules=await (await fetch('rules')).json();
    effects=Object.fromEntries(rules.effects.map(e=>[e.id,e]));
    await loadSlot();
    setInterval(async()=>{
      if(busy)return;
      try{
        const old=running;status(await api('ping'));
        if($('#reviewTip')&&old!==running&&modal.open)review();
      }catch{loading('本机服务已关闭，请重新启动 Granblue Fantasy Relink.exe。');}
    },4000);
  }catch(err){loading('无法载入规则。请重新启动工具。\n'+err.message);}
}
boot();

