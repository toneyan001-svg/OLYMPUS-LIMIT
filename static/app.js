// SPDX-License-Identifier: MPL-2.0
'use strict';
const $=s=>document.querySelector(s), app=$('#app'), box=$('#dialog'), toast=$('#toast');
const icons={
 home:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
 globe:'M3 12a9 9 0 1018 0 9 9 0 10-18 0M3 12h18M12 3q-8 9 0 18 8-9 0-18',
 arrow:'M4 12h16m-6-6 6 6-6 6', device:'M3 4h18v13H3zM12 17v4M8 21h8',
 eye:'M2 12Q12 -3 22 12Q12 27 2 12M9 12a3 3 0 106 0 3 3 0 10-6 0',
 hidden:'M3 3l18 18M10 5q7-1 12 7l-3 4M5 8l-3 4q6 9 14 6',
 windows:'M3 5l8-1v7H3z M13 4l8-1v8h-8z M3 13h8v7l-8-1z M13 13h8v8l-8-1z',
 folder:'M3 6a2 2 0 012-2h5l2 3h7a2 2 0 012 2v9a2 2 0 01-2 2H5a2 2 0 01-2-2z',
 file:'M5 3h9l5 5v13H5z M14 3v6h5M9 13h6M9 17h4',
 review:'M9 5H5v16h14V5h-4M9 3h6v4H9zM8 14l3 3 5-6',
 trash:'M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7',
 audit:'M3 12a9 9 0 109-9 9 9 0 00-7 3M3 3v5h5M12 7v6l4 2',
 team:'M10 13a5 5 0 100-10 5 5 0 000 10M2 21a8 8 0 0116 0M16 4a4 4 0 010 8m2 2a7 7 0 014 7',
 settings:'M3 7h6m4 0h8M3 17h11m4 0h3M9 4h4v6H9zm5 10h4v6h-4z',
 lab:'M8 3h8M10 3v7l-6 9q-1 2 2 2h12q3 0 2-2l-6-9V3M8 14h8',
 add:'M12 4v16M4 12h16', close:'M5 5l14 14M19 5L5 19', refresh:'M21 11a9 9 0 10-2 7M21 4v7h-7',
 save:'M12 3v12M7 10l5 5 5-5M4 16v5h16v-5', logout:'M11 4H4v16h7m-1-8h11m-5-5 5 5-5 5',
 lock:'M5 10h14v11H5z M8 10V7a4 4 0 018 0v3'
};
const I=n=>'<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="'+icons[n]+'"/></svg>';
const E=v=>String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'","&#39;");
let lang='ru',catalog={},entry=[];
const locales={ru:'ru-RU',en:'en-US',hy:'hy-AM'};
const t=k=>lang==='ru'||!Object.hasOwn(catalog,k)?k:catalog[k][lang==='en'?0:1];
const languages=()=>'<div class="languages" role="group" aria-label="'+t("Язык")+'">'+I('globe')+
 Object.entries({ru:t("Русский"),en:'English',hy:'Հայերեն'}).map(([code,name])=>
 '<button type="button" lang="'+code+'" data-act="language" data-id="'+code+'" aria-pressed="'+(lang===code)+'">'+name+'</button>').join('')+'</div>';
function language(code){
 if(!Object.hasOwn(locales,code))return;
 const focus=document.activeElement;
 const inputs=[...app.querySelectorAll('#auth input,#search')].map(el=>[el.name,el.value,el===focus,el.selectionStart,el.selectionEnd]);
 document.documentElement.lang=lang=code;
 toast.hidden=true;
 if(S)render();else auth(...entry);
 for(const [name,value,active,start,end] of inputs){
  const el=name?app.querySelector('#auth input[name="'+name+'"]'):$('#search');
  if(el){el.value=value;if(active){el.focus();el.setSelectionRange(start,end)}}
 }
}
function errorText(err){
 return err instanceof TypeError?t("Нет связи с LIMIT. Открой панель защиты."):t(err.message)
}
function issue(text){
 const i=text.lastIndexOf(' — ');
 return i<0?t(text):text.slice(0,i+3)+t(text.slice(i+3))
}
function subject(x){
 if(x.event==="Создан профиль")return x.subject==='owner'?t("Владелец"):t("Сотрудник");
 if(["Изменения приняты","Групповой возврат"].includes(x.event))return parseInt(x.subject,10)+' '+t("док.");
 if(x.event==="Изменены лимиты")return x.subject.replace(" общих"," "+t("общих")).replace(" личных"," "+t("личных")).replace(" МиБ"," "+t("МиБ"));
 return x.subject;
}
function details(x){
 if(x.event==="Включено чтение без записи")return parseInt(x.details,10)+' '+t("файлов");
 const text=t(x.details);
 if(!text?.startsWith('№'))return text;
 return text.replace(" · подтверждение ",t(" · подтверждение ")).replace(" · из v",t(" · из v"));
}
const art='<img class="art" src="/vault.svg" alt="">';
const names=()=>({new:t("Добавление"),replace:t("Замена"),delete:t("В корзину"),restore:t("Восстановление"),rename:t("Переименование")});
const size=n=>n<1024?n+' '+t("Б"):n<1048576?(n/1024).toFixed(1)+' '+t("КиБ"):(n/1048576).toFixed(1)+' '+t("МиБ");
function when(n){
 const d=new Date(n*1000);
 if(lang==='hy'){
  // Chromium on some Windows installations has no Armenian date data.
  const pad=x=>String(x).padStart(2,'0');
  return [pad(d.getDate()),pad(d.getMonth()+1),d.getFullYear()].join('.')+' · '+[d.getHours(),d.getMinutes(),d.getSeconds()].map(pad).join(':')
 }
 return d.toLocaleString(locales[lang],{dateStyle:'short',timeStyle:'medium'})
}
const B=(act,txt,css='',ic='',id='')=>'<button type="button" class="'+css+'" data-act="'+act+'" data-id="'+E(id)+'" aria-label="'+E(txt)+'">'+(ic?I(ic):'')+E(txt)+'</button>';
const brand='<div class="brand"><img alt="" src="/mark.svg"><div><b>LIMIT</b><span>OLYMPUS</span></div></div>';
const closeBtn=()=>'<button type="button" class="ghost small" data-act="close" aria-label="'+t("Закрыть")+'">'+I('close')+'</button>';
const pw=(label=t("Пароль владельца"),n='password',fresh=false)=>'<label for="pw-'+n+'">'+label+'</label><div class="secret"><input id="pw-'+n+'" name="'+n+'" type="password" autocomplete="'+(fresh?'new':'current')+'-password" minlength="12" maxlength="128" required><button type="button" class="ghost" aria-label="'+t("Показать пароль")+'" data-act="eye">'+I('eye')+'</button></div>';
const login=()=>'<label>'+t("Логин")+'<input name="user" value="owner" required maxlength="32" autocomplete="username" spellcheck="false"></label>';
const inputFiles=multi=>'<label>'+(multi?t("Выбери документы"):t("Выбери документ"))+'<input type="file" name="files" required '+(multi?'multiple':'')+'></label><p class="note tight">'+t("До 12 МиБ на файл")+(multi?t(", всего до 24 МиБ и 250 файлов. При конфликте имён импорт отменяется целиком."):'.')+'</p>';
const key=location.hash.slice(1);
if(location.hash)history.replaceState(null,'','/');
let token='',S=null,tab='folder',filter='',page=0,busy=false,toastTime,formTask,selected=new Set(),cachedAudit=[],historyList=[],lastActivity=Date.now();
function tell(txt,bad=false){clearTimeout(toastTime);toast.textContent=txt;toast.className=bad?'bad':'';toast.hidden=false;toastTime=setTimeout(()=>toast.hidden=true,5400)}
function showError(err){
 const dest=box.open?box.querySelector('.error'):app.querySelector('.error');
 if(dest){dest.textContent=errorText(err);dest.scrollIntoView({block:'nearest'})}
 else tell(errorText(err),true);
}
async function request(act,p={}){
 const res=await fetch('/api',{method:'POST',credentials:'omit',headers:{'Content-Type':'application/json','X-Limit':'1','X-Session':token},body:JSON.stringify({act,...p})});
 if(res.status===401){locked();throw Error(t("Войди снова. Сеанс завершён."))}
 if(res.ok && res.headers.get('content-type').includes('octet-stream'))return res.blob();
 const out=await res.json();
 if(!res.ok)throw Error(out.error||t("Операция не подтверждена. Обнови список."));
 return out
}
function close(){box.close();box.innerHTML='';formTask=null}
function locked(){close();token='';S=null;cachedAudit=[];historyList=[];selected.clear();tab='folder';page=0;filter='';auth(true)}
function auth(ready,sealed=false,legacy=false){
 entry=[ready,sealed,legacy];
 app.innerHTML='<div class="auth"><div class="authbar split">'+brand+languages()+'</div>'+
 '<div class="authwrap"><div class="cover">'+art+
 '<h1>'+t("Защита файлов")+'</h1><p>'+t("Запрети запись в выбранные папки Windows и сохраняй зашифрованные копии на своём компьютере.")+'</p></div>'+
 '<form class="panel" id="auth"><div class="over row">'+I('lock')+t("Локальное хранилище")+'</div><h2>'+(legacy?t("Перенос из 0.1"):ready?t("Вход в хранилище"):t("Создание хранилища"))+'</h2>'+
 (legacy?'<p>'+t("Введи пароль owner. LIMIT проверит старую базу и создаст зашифрованную копию. Прежний limit.db останется открытым для чтения с диска. Старая версия и новая больше не синхронизируются.")+'</p>'+pw():ready?(sealed?'<p>'+t("Архив заперт. Сначала войди как owner, чтобы открыть базу.")+'</p>':'')+login()+pw(t("Пароль")):'<p>'+t("Твой логин —")+' <strong>owner</strong>'+t(". Придумай пароль из 12 или более символов.")+'</p>'+pw(t("Новый пароль"),'password',true)+pw(t("Повтори пароль"),'confirm',true))+
 '<div class="error" role="alert"></div><button type="submit" class="primary full">'+(legacy?t("Перенести в новый архив"):ready?t("Войти"):t("Создать хранилище"))+I('arrow')+'</button><p class="note">'+(ready?t("Сеанс закроется через 15 минут бездействия."):t("Сохрани пароль. Без него открыть хранилище и резервные копии не получится."))+'</p></form></div>'+
 '<div class="authfoot split"><span class="row">'+I('device')+t("Данные на этом устройстве")+'</span><span>OLYMPUS LIMIT · 0.9.0</span></div></div>';
 $('#auth').onsubmit=e=>{e.preventDefault();run(async()=>{
  const f=new FormData(e.target),password=f.get('password');
  if(!ready && password!==f.get('confirm'))throw Error(t("Пароли не совпадают."));
  const r=await request(legacy?'migrate':ready?'login':'setup',{user:f.get('user'),password,key});
  token=r.token;tab='home';lastActivity=Date.now();await refresh()
 },e.submitter)}
}
function modal(title,content,caption='',task=null,wide=false){
 formTask=task;box.className=wide?'wide':'';
 box.innerHTML='<form><header><h2 id="title">'+E(title)+'</h2>'+closeBtn()+'</header>'+content+'<div class="error" role="alert"></div>'+(caption?'<footer class="group">'+B('close',t("Отмена"),'ghost')+'<button class="primary" type="submit">'+E(caption)+'</button></footer>':'')+'</form>';
 box.querySelector('form').onsubmit=e=>{e.preventDefault();if(formTask)run(()=>formTask(new FormData(e.target)),e.submitter)};
 if(!box.open)box.showModal();box.scrollTop=0;
 box.querySelector('input:not([type=checkbox])')?.focus({preventScroll:true})
}
box.oncancel=e=>{e.preventDefault();if(!busy)close()};
async function run(fn,btn){
 if(busy)return;
 busy=true;lastActivity=Date.now();
 const orig=btn?.innerHTML;
 if(btn){btn.disabled=true;btn.textContent=t("Подожди…")}
 try{await fn()}catch(err){showError(err)}finally{busy=false;if(btn){btn.innerHTML=orig;btn.disabled=false}}
}
function stat(label,n,max,unit=''){
 return '<div class="panel stat '+(n>=max?'critical':'')+'"><span>'+label+'</span><div class="value"><strong>'+n+'</strong> <small>'+t("из")+' '+max+unit+'</small></div><progress aria-label="'+label+'" max="'+max+'" value="'+Math.min(n,max)+'"></progress></div>'
}
function summary(){
 const a=S.stats;
 return '<div class="metrics">'+stat(t("Общий лимит"),a.used,a.files)+stat(t("Личный лимит"),a.mine,a.peruser)+stat(t("Объём правок"),a.bytes>0&&a.bytes<10486?0.01:Math.round(a.bytes/1048576*100)/100,a.mib,' '+t("МиБ"))+'</div>'
}
async function refresh(){
 S=await request('state');selected.clear();
 if(S.owner)S.folders=await request('folders');else if(tab==='home')tab='folder';
 if(tab==='audit')cachedAudit=(await request('audit')).list;
 render()
}
async function done(msg){close();await refresh();tell(msg)}
function overview(){
 const f=S.folders,active=f.active.filter(g=>!g.waiting);
 const files=active.reduce((n,g)=>n+g.files,0),missed=active.reduce((n,g)=>n+g.missed,0);
 const waiting=f.active.length-active.length;
 const problem=waiting||missed||f.warning;
 const title=problem?t("Проверь защиту папок"):files?t("Запись в файлы заблокирована"):active.length?t("В папках пока нет файлов"):t("Выбери папку для защиты");
 const body=problem?t("Некоторые файлы или папки могут быть доступны для записи. Открой список и проверь причины."):files?t("Защищённые файлы доступны для чтения. Для редактирования сними запрет записи."):active.length?t("LIMIT проверит новые файлы при следующем обходе."):t("Запрети изменение и удаление файлов в выбранной папке. Они останутся доступны для чтения.");
 const metric=(id,ic,label,value,accent)=>'<button data-act="nav" data-id="'+id+'" class="metric '+accent+'"><span class="fileicon">'+I(ic)+'</span><span><small>'+label+'</small><b>'+value+'</b></span>'+I('arrow')+'</button>';
 const quick=(act,id,ic,label)=>'<button class="quick" data-act="'+act+'" data-id="'+id+'">'+I(ic)+label+I('arrow')+'</button>';
 $('#content').innerHTML='<section class="hero panel '+(problem?'attention':'')+'">'+art+'<div class="intro">'+
 '<div class="over row">'+I('windows')+t("Папки Windows")+'</div><h2>'+title+'</h2><p>'+body+'</p>'+
 (problem?'<p class="amber">'+t("Пропущено объектов —")+' '+missed+' '+t("· Недоступно папок —")+' '+waiting+'</p>':'')+
 '<div class="group">'+(!f.active.length&&!problem&&f.desktop?B('protect',t("Защитить папку"),'primary','lock'):B('nav',t("Управление папками"),'primary','folder','windows'))+
 (f.desktop?B('snapshot',t("Создать снимок"),'secondary','save'):'')+'</div></div></section>'+
 '<div class="insights">'+metric('windows','lock',t("Файлы под защитой"),files,'green')+metric('windows','folder',t("Папки под защитой"),active.length,'blue')+
 metric('folder','file',t("Документы в архиве"),S.docs.filter(x=>!x.deleted).length,'purple')+metric('review','review',t("На проверке"),S.pending.length,'yellow')+'</div>'+
 '<div class="activity"><section class="panel list"><div class="toolbar split"><h2>'+t("Последние события")+'</h2>'+B('nav',t("Весь журнал"),'link small','','audit')+'</div>'+
 S.audit.slice(0,4).map(x=>'<div class="event"><span>'+I('audit')+'</span><div><h3>'+E(t(x.event))+'</h3><small>'+E(x.actor)+(x.subject?' · '+E(String(subject(x)).split(/[\\/]/).pop()):'')+'</small></div><time>'+when(x.ts)+'</time></div>').join('')+
 '</section><section class="panel shortcuts"><h2>'+t("Быстрые действия")+'</h2>'+quick('seed','','add',t("Импорт документов"))+quick('nav','review','review',t("Проверить запросы"))+quick('backup','','save',t("Резервная копия"))+quick('seal','','lock',t("Запереть архив"))+'</section></div>';
}
const nav=()=>({home:t("Обзор"),folder:t("Документы"),windows:t("Папки Windows"),review:t("Проверка"),trash:t("Корзина"),audit:t("Журнал"),team:t("Сотрудники"),lab:t("Испытание"),settings:t("Настройки")});
function render(){
 const labels=nav(), tabs=S.owner?Object.keys(labels):['folder','review','trash','settings'];
 app.innerHTML='<div class="frame"><aside>'+brand+'<nav class="navline" aria-label="'+t("Разделы")+'">'+tabs.map(id=>
 (id==='review'?'<div class="section">'+t("Контроль")+'</div>':id==='team'||(!S.owner&&id==='settings')?'<div class="section">'+t("Управление")+'</div>':'')+'<button data-act="nav" data-id="'+id+'" class="'+(id===tab?'active':'')+'" '+(id===tab?'aria-current="page"':'')+'>'+I(id)+labels[id]+(id==='review'&&S.pending.length?'<span class="pill">'+S.pending.length+'</span>':'')+'</button>').join('')+
 '</nav><div class="profile"><div class="over">'+t("Сеанс")+'</div><div class="name">'+E(S.user)+'</div><p class="note">'+(S.owner?t("Владелец"):t("Сотрудник"))+' · 0.9.0</p><div class="row">'+B('logout',t("Выйти"),'small ghost','logout')+'</div></div></aside>'+
 '<main><header class="split"><div><div class="pathline"><span></span>'+t("Локально · Период")+' '+S.stats.epoch+'</div><h1>'+(tab==='home'?t("Обзор защиты"):labels[tab])+'</h1></div>'+
 '<div class="group headtools">'+languages()+'<button class="refresh" aria-label="'+t("Обновить")+'" data-act="refresh" title="'+t("Обновить")+'">'+I('refresh')+'</button>'+(tab==='folder'?B('new',t("Добавить"),'primary','add'):tab==='team'?B('adduser',t("Сотрудник"),'primary','add'):'')+'</div></header><div id="content"></div></main></div>';
 const c=$('#content');
 const current=$('.navline .active');
 if(current&&matchMedia('(max-width:760px)').matches){
  const nav=current.parentElement;
  nav.scrollLeft=current.offsetLeft-(nav.clientWidth-current.offsetWidth)/2;
 }
 if(S.legacy&&S.owner) c.insertAdjacentHTML('beforebegin','<div class="warn">'+t("Найдена старая база limit.db без шифрования. Сверь перенесённые документы. Храни исходник отдельно на защищённом носителе.")+'</div><br>');
 if(tab==='home')overview();
 else if(['folder','trash'].includes(tab)){
  c.innerHTML=(tab==='folder'?summary():'')+'<div class="panel list"><div class="toolbar split"><h2 id="count"></h2><input type="search" aria-label="'+t("Поиск по имени")+'" placeholder="'+t("Поиск по имени")+'" id="search" value="'+E(filter)+'"></div><div id="files"></div></div><div id="pages" class="split footer"></div>'+
  '<div class="footer split"><p class="note">'+(tab==='trash'?t("Версии сохраняются. Восстановить может владелец."):t("Здесь хранятся зашифрованные копии. Для защиты оригиналов открой «Папки Windows»."))+'</p>'+((tab==='folder'&&S.owner)?B('seed',t("Импорт владельца"),'link'):'')+'</div>';
  $('#search').oninput=e=>{filter=e.target.value;page=0;fileRows()};fileRows()
 }else if(tab==='windows')folderPage();
 else if(tab==='review')review();
 else if(tab==='settings')settings();
 else if(tab==='team')c.innerHTML='<div class="panel list">'+S.people.map(u=>'<div class="item"><div class="fileicon">'+I('team')+'</div><div class="body"><h3>'+E(u.username)+'</h3><p class="note">'+(u.role==='owner'?t("Владелец"):u.active?t("Сотрудник"):t("Отключён"))+'</p></div>'+(u.role==='editor'&&u.active?B('disable',t("Отозвать доступ"),'danger small','',u.username):'')+'</div>').join('')+'</div><p class="note footer">'+t("Сотрудникам доступны все документы и прошлые версии. Для отдельного устройства потребуется защищённый туннель. Не передавай сотрудникам доступ к файлу базы.")+'</p>';
 else if(tab==='audit')audit();
 else if(tab==='lab')c.innerHTML='<section class="panel"><div class="over">'+t("Отдельная база в памяти")+'</div><h2 class="tight">'+t("1 000 документов · лимит 10")+'</h2><p>'+t("LIMIT создаст 1 000 учебных файлов, попробует заменить каждый и восстановит изменённые версии. Затем сравнит все документы с оригиналами. Твоя база и настройки не участвуют.")+'</p>'+B('drill',t("Запустить испытание"),'primary','lab')+'<div id="result" aria-live="polite"></div></section><p class="note footer">'+t("Здесь работает тот же механизм записи. Проверка не измеряет скорость реального диска и не воспроизводит вредоносное ПО.")+'</p>'
}
function empty(text,sub,action=''){return '<div class="empty"><div class="fileicon">'+I(tab)+'</div><h2>'+text+'</h2><p>'+sub+'</p>'+action+'</div>'}
function fileRows(){
 const trash=tab==='trash',data=S.docs.filter(x=>!!x.deleted===trash&&x.name.toLowerCase().includes(filter.toLowerCase()));
 const n=data.length;page=Math.min(page,Math.max(0,Math.ceil(n/30)-1));
 $('#count').textContent=(trash?t("В корзине"):t("В хранилище"))+' · '+n;
 $('#files').innerHTML=data.slice(page*30,page*30+30).map(x=>'<div class="item"><div class="fileicon">'+I('file')+'</div><div class="body">'+B('detail',x.name,'name','',x.id)+'<p class="note">'+(x.guarded?'<span class="ok">'+t("С подтверждением ·")+' </span>':'')+E(x.actor)+' · '+when(x.ts)+' · '+(trash?t("удалён"):size(x.size))+'</p></div><div class="group">'+(!trash?B('download',t("Скачать"),'ghost small','save',x.id):'')+B('detail',trash?t("История"):t("Версии"),'small','audit',x.id)+'</div></div>').join('')||
 (filter?empty(t("Совпадений нет"),t("Попробуй другое имя документа.")):trash?empty(t("Корзина пуста"),t("Здесь появятся удалённые документы.")):empty(t("Здесь пока нет документов"),t("Начни с тестовой копии. Импорт владельца создаёт исходные версии без расходования лимитов."),S.owner?B('seed',t("Импортировать документы"),'primary','folder'):B('new',t("Добавить документ"),'primary','add')));
 $('#pages').innerHTML=(page?B('prev',t("← Назад"),'small'):'<span></span>')+(n>30?'<span class="note">'+(page+1)+' / '+Math.ceil(n/30)+'</span>':'')+((page+1)*30<n?B('next',t("Дальше →"),'small'):'')
}
function audit(){
 $('#content').innerHTML='<div class="panel list">'+cachedAudit.map(x=>'<div class="item"><div class="body"><h3>'+E(t(x.event))+'</h3><p>'+E(subject(x))+'</p><p class="note">'+E(details(x))+'</p></div><div class="note">'+E(x.actor)+'<br>'+when(x.ts)+'</div></div>').join('')+'</div>'+(cachedAudit.length%100===0?B('morelog',t("Показать старые события"),'bottom'):'')
}
function review(){
 const owner=S.owner, s=S.stats;
 $('#content').innerHTML='<div class="stack">'+(owner?'<section class="panel split"><div><h2>'+t("Изменено документов ·")+' '+s.used+'</h2><p class="note">'+t("Проверка открывает следующий период. История останется.")+'</p></div>'+(s.used?'<div class="group">'+B('recover',t("Вернуть версии"),'','audit')+B('checkpoint',t("Проверить изменения"),'primary','review')+'</div>':'')+'</section>':'')+
 '<div class="panel list"><div class="toolbar split"><h2>'+t("Запросы ·")+' '+S.pending.length+'</h2>'+(owner&&S.pending.length?'<div class="group">'+B('reject',t("Отклонить"),'small danger')+B('approve',t("Одобрить выбранные"),'small primary')+'</div>':'')+'</div>'+
 (S.pending.map(x=>'<div class="item">'+(owner?'<input aria-label="'+t("Выбрать")+' '+E(x.name)+'" type="checkbox" data-pick="'+x.ticket+'" '+(selected.has(x.ticket)?'checked':'')+'>':'')+'<div class="body"><h3>'+E(x.name)+'</h3><p>'+names()[x.op]+(x.op==='rename'?' '+t("из «")+E(x.original)+'»':'')+' · '+E(x.actor)+' · '+size(x.size)+'</p><p class="note">'+when(x.ts)+(x.doc?' · v'+x.base:'')+(x.current && x.current!==x.base?' '+t("· Устарел, отклони запрос"):'')+'</p><div class="trace">'+E(x.digest||'')+'</div></div><div class="group">'+(owner&&x.digest?B('sample',t("Копия"),'small','save',x.id):'')+(x.actor===S.user?B('cancel',t("Отозвать"),'small danger','',x.id):'')+'</div></div>').join('')||empty(t("Запросов нет"),t("При отказе в записи можно отправить точное изменение на проверку.")))+'</div><p class="note">'+t("Одобрение применяется только к выбранным версиям. Не открывай непроверенные файлы на рабочем устройстве.")+'</p></div>';
 document.querySelectorAll('[data-pick]').forEach(el=>el.onchange=()=>el.checked?selected.add(el.dataset.pick):selected.delete(el.dataset.pick))
}
function settings(){
 const a=S.stats;
 $('#content').innerHTML='<div class="grid"><div class="stack">'+(S.owner?'<section class="panel"><h2>'+t("Лимиты периода")+'</h2><div class="details"><p>'+t("Всего документов")+' <strong>'+a.files+'</strong></p><p>'+t("На человека")+' <strong>'+a.peruser+'</strong></p><p>'+t("Изменения")+' <strong>'+a.mib+' '+t("МиБ")+'</strong></p><p>'+t("Операции")+' <strong>'+a.operations+' / 1 000</strong></p></div><p class="note">'+t("Повторная правка учитывается по объёму и числу операций. Срока автоматического сброса нет.")+'</p><div class="bottom">'+B('limits',t("Изменить лимиты"))+'</div></section>':'')+
 '<section class="panel"><h2>'+t("Учётная запись")+'</h2><p class="break">'+E(S.user)+' · '+(S.owner?t("владелец"):t("сотрудник"))+'</p>'+B('password',t("Изменить пароль"),'', 'lock')+(S.owner?'<div class="bottom">'+B('seal',t("Запереть архив"),'small','lock')+'</div>':'')+'</section></div><div class="stack">'+(S.owner?'<section class="panel"><h2>'+t("Резервная копия")+'</h2><p>'+t("База занимает")+' '+size(S.size)+' '+t("из 2 ГиБ. Зашифрованная копия защищена текущим паролем владельца. Она включает и снимки папок. Храни её отдельно на зашифрованном носителе.")+'</p><div class="group">'+B('backup',t("Создать копию"),'primary','save')+B('check',t("Проверить базу"))+'</div></section>':'')+'<section class="panel"><h2>'+t("Границы защиты")+'</h2><p>'+t("Операции проходят через локальный сервер LIMIT. База и копии зашифрованы. Закрытие окна оставляет блокировки Windows включёнными. Полный выход через значок у часов остановит защиту до следующего запуска. На диске их оригиналы остаются в исходном виде. Скачанные документы и ZIP без шифрования.")+'</p><p class="note">SQLCipher '+E(S.cipher)+' · AES-256</p><p class="note">'+t("OLYMPUS LIMIT · 0.9.0 · Пилотная версия")+'</p></section></div></div>'
}
async function payload(file){
 if(!file || !file.name || file.size>12*1048576)throw Error(t("Выбери файл до 12 МиБ."));
 return new Promise((ok,fail)=>{const reader=new FileReader();reader.onload=()=>ok(reader.result.split(',')[1]);reader.onerror=()=>fail(Error(t("Ошибка чтения файла.")));reader.readAsDataURL(file)})
}
async function download(name,version,ticket=''){
 const blob=await request(ticket?'pendingfile':'get',{version,ticket});
 saveBlob(name,blob)
}
function saveBlob(name,blob){
 const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=name;document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),30000)
}
const findDoc=id=>S.docs.find(x=>x.id===Number(id));
const digest=x=>'<p class="trace">SHA-256 · '+E(x.digest)+'</p>';
const info=x=>'<div class="details"><strong>'+E(x.name)+'</strong><p>v'+(x.head||x.id)+' · '+size(x.size)+' · '+E(x.actor)+' · '+when(x.ts)+'</p>'+(x.digest?digest(x):'')+'</div>';
function guardInfo(x){
 if(x.deleted)return '';
 const text=x.guarded?t("Каждая правка требует подтверждения владельца."):t("Правки доступны в пределах лимитов периода.");
 return '<div class="details split"><span class="note">'+text+'</span>'+(S.owner?B('guard',x.guarded?t("Снять правило"):t("Защитить с первой правки"),'small','lock',x.id):'')+'</div>'
}
async function detail(x,more=false){
 const res=await request('history',{doc:x.id,...(more?{before:historyList.at(-1).id}:{})});
 historyList=(more?historyList:[]).concat(res.list);
 if(historyList[0]?.id!==x.head){close();await refresh();throw Error(t("Документ изменился. Открой его ещё раз."))}
 const controls=x.deleted?'<p class="warn">'+t("В корзине. Выбери прежнюю версию для восстановления.")+'</p>':'<div class="group">'+B('replace',t("Заменить"),'primary','',x.id)+B('rename',t("Переименовать"),'','',x.id)+B('delete',t("В корзину"),'danger','trash',x.id)+'</div>';
 modal(x.name,controls+guardInfo(x)+'<h3 class="bottom">'+t("История версий")+'</h3>'+historyList.map(v=>'<div class="item"><div class="body"><h3>v'+v.id+' · '+names()[v.op]+(v.id===x.head?' '+t("· текущая"):'')+'</h3><p class="note">'+E(v.name)+' · '+when(v.ts)+' · '+E(v.actor)+' · '+size(v.size)+'</p>'+(v.digest?digest(v):'')+'</div><div class="group">'+
 (v.digest?B('downloadOld',t("Скачать"),'ghost small','save',v.id)+(S.owner&&v.id!==x.head?B('restore',t("Вернуть"),'small','',v.id):''):'')+'</div></div>').join('')+
 (res.list.length===100?B('morehistory',t("Показать ещё"),'small','',x.id):''),'',null,true);
 if(more)box.scrollTop=box.scrollHeight
}
function writeDialog(op,x){
 const label={new:t("Добавить документ"),replace:t("Заменить содержимое"),rename:t("Переименовать"),delete:t("Переместить в корзину")}[op];
 const content=op==='rename'?'<label>'+t("Новое имя")+'<input name="name" required maxlength="140" value="'+E(x.name)+'"></label>':op==='delete'?'<p>'+t("Прошлые версии останутся доступны. Восстановить документ сможет владелец.")+'</p>':inputFiles(false)+(x?'<p>'+t("Документ сохранит текущее имя.")+'</p>':'');
 modal(label,(x?info(x):'')+content+'<label class="tick bottom"><input type="checkbox" name="ask" '+(x?.guarded?'checked disabled':'')+'>'+t("Сразу отправить на проверку владельцу")+'</label>',x?.guarded?t("Отправить на проверку"):op==='delete'?t("В корзину"):t("Продолжить"),async f=>{
  const obj={op,doc:x?.id||0,base:x?.head||0,name:f.get('name')||'',request:!!x?.guarded||!!f.get('ask')};
  if(op==='new'||op==='replace'){
   const file=f.get('files');obj.data=await payload(file);
   if(op==='new')obj.name=file.name
  }
  const res=await request('submit',obj);
  if(res.blocked){
   modal(t("Запись остановлена"),'<p class="warn">'+E(t(res.blocked))+'</p><div class="details">'+E(x?.name||obj.name)+'</div><p>'+t("Изменение не применено. Владелец может проверить и одобрить эту конкретную операцию.")+'</p>',t("Отправить на проверку"),async()=>{
    await request('submit',{...obj,request:true});await done(t("Запрос отправлен. Документ пока не изменён."))
   });return
  }
  await done(res.pending?t("Запрос отправлен"):t("Изменение записано · v")+res.head)
 })
 box.querySelector('[name=ask]').onchange=e=>{
  box.querySelector('[type=submit]').textContent=e.target.checked?t("Отправить на проверку"):(op==='delete'?t("В корзину"):t("Продолжить"))
 }
}
function confirmOwner(title,body,caption,act,args,message){
 modal(title,body+pw(),caption,async f=>{
  const data=await request(act,{...args,password:f.get('password')});
  if(act==='backup'){
   modal(t("Копия создана"),'<p>'+t("Проверено версий —")+' '+data.count+t(". Перенеси копию в отдельное защищённое место. Для открытия нужен пароль владельца на дату копии.")+'</p><div class="details mono">'+E(data.path)+'</div>');return
  }
  await done(message)
 })
}
function folderPage(){
 const F=S.folders;
 const actions=F.desktop?'<div class="group">'+B('protect',t("Запретить запись"),'primary','lock')+B('snapshot',t("Создать снимок"),'','save')+'</div>':'<p class="warn">'+t("Для выбора папки запусти обычное окно LIMIT на компьютере с файлами.")+'</p>';
 $('#content').innerHTML='<div class="stack"><section class="panel folderintro"><div class="over row">'+I('device')+''+t("Этот компьютер")+'</div><h2 class="tight">'+t("Защита обычных папок Windows")+'</h2><p>'+t("Запрет записи оставляет файлы доступными для чтения. Чтобы продолжить правки, сними блокировку. Снимок сохраняет копию в зашифрованную базу без постоянной блокировки.")+'</p>'+actions+'</section>'+
 (F.warning?'<div class="warn">'+E(t(F.warning))+'</div>':'')+

 '<section class="panel list"><div class="toolbar"><h2>'+t("Блокировки ·")+' '+F.active.filter(x=>!x.waiting).length+'</h2></div><div id="guardRows">'+guardRows(F)+'</div></section>'+
 '<section class="panel list"><div class="toolbar"><h2>'+t("Зашифрованные снимки ·")+' '+F.shots.length+'</h2></div>'+
 (F.shots.map(x=>'<div class="item"><div class="fileicon">'+I('folder')+'</div><div class="body"><h3>'+E(x.location)+'</h3><p class="note">№'+x.id+' · '+when(x.ts)+' '+t("· Файлов")+' '+x.count+' · '+size(x.total)+'</p></div><div class="group">'+(F.desktop?B('compare',t("Сравнить"),'small','',x.id):'')+B('exportshot',t("Скачать ZIP"),'small','save',x.id)+'</div></div>').join('')||'<div class="item"><p>'+t("Снимков пока нет. Максимум 64 МиБ и 2 000 файлов на снимок.")+'</p></div>')+'</section>'+
 '<section class="background"><div class="row">'+I('lock')+'<h3>'+t("Фоновая защита")+'</h3></div>'+'<p class="note">'+t("Новые файлы подхватываются при следующем обходе. Занятые файлы и ссылки могут остаться без защиты. При закрытии окна LIMIT продолжает работу у часов Windows. После полного выхода блокировки снимутся до следующего запуска.")+'</p>'+(F.remember?'<p class="note">'+t("При запуске LIMIT заново проверяет выбранные папки. Включить или отключить автозапуск при входе можно в панели защиты у часов Windows.")+'</p>':'')+'</section></div>';
}
function guardRows(f){
 return f.active.map(g=>'<div class="item"><div class="fileicon">'+I('lock')+'</div><div class="body"><h3>'+E(g.path)+'</h3><p class="'+(g.missed||g.waiting?'amber':'ok')+'">'+(g.waiting?t("Папка без защиты"):t("Заблокировано файлов —")+' '+g.files)+(g.missed?' '+t("· Есть пропуски"):'')+'</p><p class="note">'+(g.waiting?t("Повторная проверка включена"):t("Обход")+' '+when(g.checked)+' '+t("· каталогов")+' '+g.folders)+'</p>'+g.issues.map(x=>'<p class="note amber">'+E(issue(x))+'</p>').join('')+'</div>'+B('release',g.waiting?t("Удалить правило"):t("Снять запрет"),'small danger','',g.id)+'</div>').join('')||'<div class="item"><p>'+t("Сейчас ни одна папка не заблокирована.")+'</p></div>'
}
function folderAction(act,id){
 const f=S.folders, shot=f.shots.find(x=>x.id===Number(id)),g=f.active.find(x=>x.id===id);
 if(act==='release')return confirmOwner(t("Снять запрет записи?"),'<p class="break">'+E(g.path)+'</p><p>'+t("Правило будет удалено, в том числе для будущих запусков. Сохранённые снимки останутся в архиве.")+'</p>',t("Разблокировать"),'release',{id},t("Запись разрешена"));
 if(act==='exportshot')return modal(t("Выгрузить копию?"),'<p class="break">'+E(shot.location)+'</p><p class="warn">'+t("ZIP будет без шифрования. Сохрани его на доверенном носителе и распакуй в новую пустую папку. Оригиналы не затрагиваются.")+'</p>'+pw(),t("Скачать ZIP"),async form=>{
  const data=await request('exportshot',{id:shot.id,password:form.get('password')});
  saveBlob('LIMIT-snapshot-'+shot.id+'.zip',data);close();tell(t("Копия передана браузеру."))
 });
 const title={snapshot:t("Новый снимок папки"),protect:t("Запретить запись в папку"),compare:t("Сравнить со снимком")}[act];
 const body=act==='protect'?'<p class="warn">'+t("Будет запрещена запись в открытые LIMIT файлы, в том числе для тебя. Сохрани работу и закрой редакторы. Начни с отдельной тестовой папки.")+'</p><p>'+t("LIMIT запомнит папку в профиле Windows и восстановит блокировку при следующем запуске, даже пока архив заперт. Содержимое оригиналов на диске не шифруется.")+'</p>':act==='compare'?'<p class="break">'+t("Выбери исходную папку")+' '+E(shot.location)+t(". Сравнение ничего не изменяет.")+'</p>':'<p>'+t("Сохраняются обычные файлы из выбранной папки и её подпапок. До 64 МиБ и 2 000 файлов. При ошибке весь снимок отменяется. Содержимое исходной папки не меняется.")+'</p>';
 modal(title,body+'<p class="note tight">'+t("После ввода пароля выбери папку в окне Windows на компьютере с LIMIT. Если окно не видно, переключись на LIMIT через Alt+Tab.")+'</p>'+pw(),t("Выбрать папку"),async form=>{
  const result=await request(act,{id:shot?.id,password:form.get('password')});
  if(act==='compare'){
   const line=(label,arr)=>'<h3 class="tight">'+label+' · '+arr.length+'</h3>'+arr.slice(0,80).map(t=>'<p class="note break">'+E(t)+'</p>').join('')+(arr.length>80?'<p>'+t("Показаны первые 80.")+'</p>':'');
   return modal(t("Сравнение со снимком №")+shot.id,line(t("Изменены"),result.changed)+line(t("Отсутствуют"),result.missing)+line(t("Добавлены"),result.added))
  }
  await done(act==='snapshot'?t("Снимок сохранён. Файлов —")+' '+result.count:result.missed?t("Часть файлов осталась без защиты. Проверь список."):t("Запись заблокирована. Файлов —")+' '+result.files)
 })
}
setInterval(async()=>{
 if(!token||!['home','windows'].includes(tab)||box.open||busy||document.hidden||!S?.owner)return;
 const current=S;
 try{
  const status=await request('folders');
  if(current===S&&!busy&&tab==='home'&&!box.open){
   const metrics=f=>JSON.stringify([f.warning,f.active.map(g=>[g.id,g.files,g.waiting,g.missed])]);
   const changed=metrics(status)!==metrics(S.folders);
   S.folders=status;
   if(changed)overview();
  }
  if(current===S&&!busy&&tab==='windows'&&!box.open&&$('#guardRows')){
   S.folders=status;
   const el=document.activeElement;
   if(!el?.closest('#guardRows'))folderPage()
  }
 }catch(err){if(token)tell(t("Сервер недоступен. Проверь состояние защиты в окне LIMIT."),true)}
},6000);

async function action(act,id){
 if(['protect','snapshot','compare','release','exportshot'].includes(act))return folderAction(act,id);
 if(act==='seal')return modal(t("Запереть архив?"),'<p>'+t("Завершатся все сеансы. Для следующего входа понадобится пароль владельца. Блокировка файлов Windows останется включённой, пока работает программа.")+'</p>',t("Запереть"),async()=>{await request('seal');locked();auth(true,true)});
 const x=findDoc(id),s=S.stats;
 if(act==='nav'){tab=id;filter='';page=0;await refresh();window.scrollTo(0,0);return}
 if(act==='refresh'){await refresh();tell(t("Список обновлён"));return}
 if(act==='prev'||act==='next'){page+=act==='prev'?-1:1;fileRows();$('#count').scrollIntoView({block:'center'});return}
 if(act==='logout'){try{await request('logout')}finally{locked()}return}
 if(act==='morelog'){cachedAudit.push(...(await request('audit',{before:cachedAudit.at(-1).id})).list);audit();return}
 if(act==='detail'||act==='morehistory')return detail(x,act==='morehistory');
 if(['new','delete','replace','rename'].includes(act))return writeDialog(act,x);
 if(act==='download')return download(x.name,x.head);
 if(act==='guard')return confirmOwner(x.guarded?t("Снять правило?"):t("Подтверждать каждую правку?"),info(x)+'<p>'+(x.guarded?t("Снова будут действовать обычные лимиты."):t("Замена, переименование и перенос в корзину потребуют одобрения владельца, даже если лимит свободен. Доступ на чтение сохранится."))+'</p>',t("Сохранить правило"),'guard',{doc:x.id,base:x.head,guarded:!x.guarded},t("Правило обновлено"));
 if(act==='downloadOld'||act==='restore'){
  const v=historyList.find(v=>v.id===Number(id)),now=findDoc(v.doc);
  if(act==='downloadOld')return download(v.name,v.id);
  return confirmOwner(t("Вернуть версию v")+v.id+'?',info(v)+'<p>'+t("Появится новая версия с этим именем и содержимым. Текущая v")+now.head+' '+t("останется в истории.")+'</p>',t("Восстановить"),'restore',{doc:v.doc,base:now.head,source:v.id},t("Версия восстановлена"))
 }
 if(act==='seed')return modal(t("Импорт владельца"),'<p>'+t("Создаёт новые документы без расхода лимитов. Существующие документы перезаписать нельзя.")+'</p>'+inputFiles(true)+pw(),t("Импортировать"),async f=>{
  const list=f.getAll('files');
  if(list.length>250||list.reduce((s,x)=>s+x.size,0)>24*1048576)throw Error(t("Уменьши число или размер файлов."));
  const files=[];for(const file of list)files.push({name:file.name,data:await payload(file)});
  await request('seed',{files,password:f.get('password')});filter='';page=0;await done(t("Добавлено документов —")+' '+files.length)
 });
 if(act==='sample'||act==='cancel'){
  const q=S.pending.find(x=>x.id===Number(id));
  if(act==='sample')return download('review-'+q.name,null,q.ticket);
  await request('cancel',{ticket:q.ticket});await done(t("Запрос отозван"));return
 }
 if(act==='approve'||act==='reject'){
  const approve=act==='approve',tickets=[...selected],batch=S.pending.filter(x=>selected.has(x.ticket));
  if(!tickets.length)throw Error(t("Сначала отметь нужные запросы."));
  const list='<div class="scroll">'+batch.map(r=>'<div class="details"><strong>'+E(r.name)+'</strong><p>'+E(r.actor)+' · '+names()[r.op]+' · '+size(r.size)+(r.base?' · v'+r.base:'')+'</p>'+(r.digest?digest(r):'')+'</div>').join('')+'</div>';
  return modal((approve?t("Одобрить запросы"):t("Отклонить запросы"))+' · '+tickets.length,list+(approve?'<p>'+t("Подтверждаешь именно эти изменения вне обычного лимита. При конфликте ни одно изменение не будет записано.")+'</p>'+pw():'<p>'+t("Копии запросов будут удалены из очереди.")+'</p>'),approve?t("Подтвердить"):t("Отклонить"),async f=>{
   await request(act,{tickets,...(approve?{password:f.get('password')}:{})});await done(t("Запросы обработаны"))
  })
 }
 if(act==='checkpoint')return confirmOwner(t("Завершить период")+' '+s.epoch+'?','<p>'+t("Проверь текущие версии. После подтверждения все пользователи снова смогут расходовать лимиты. Очередь запросов останется отдельной.")+'</p><div class="scroll">'+S.docs.filter(x=>S.changed.includes(x.id)).map(x=>'<div class="details">'+E(x.name)+' · '+E(x.actor)+' · v'+x.head+' · '+names()[x.op]+(x.digest?digest(x):'')+'</div>').join('')+'</div>',t("Принять изменения"),'checkpoint',{fingerprint:S.fingerprint},t("Начат новый период"));
 if(act==='recover'){
  const plan=await request('plan');
  const review=plan.plan.map(v=>'<div class="item">'+(v.reason?'':'<input type="checkbox" name="pick" value="'+v.doc+'" aria-label="'+t("Вернуть")+' '+E(v.name)+'">')+'<div class="body"><strong>'+E(v.name)+'</strong><p>'+E(v.actor)+' · v'+v.base+'</p>'+(v.reason?'<p class="amber">'+E(t(v.reason))+'</p>':'<p class="ok">'+t("Вернуть")+' '+E(v.original)+' · v'+v.source+'</p>')+'</div></div>').join('');
  return modal(t("Групповой возврат"),'<p>'+t("Выбери документы для возврата к состоянию перед первой обычной правкой периода. История и счётчики сохранятся. Сначала отзови доступ у скомпрометированного сотрудника.")+'</p><div class="scroll">'+review+'</div>'+(plan.plan.some(x=>!x.reason)?pw():''),plan.plan.some(x=>!x.reason)?t("Вернуть выбранные"):'',async f=>{
   const docs=f.getAll('pick').map(Number);
   if(!docs.length)throw Error(t("Отметь документы для возврата."));
   const r=await request('recover',{stamp:plan.stamp,docs,password:f.get('password')});
   await done(t("Восстановлено документов —")+' '+r.count)
  },true)
 }
 if(act==='limits'){
  const field=(n,l,m)=>'<label>'+l+'<input type="number" required min="1" max="'+m+'" name="'+n+'" value="'+s[n]+'"></label>';
  return modal(t("Лимиты периода"),'<p>'+t("Счётчики сохранятся. Личный лимит не может быть выше общего.")+'</p>'+field('files',t("Всего документов"),500)+field('peruser',t("Документов на человека"),500)+field('mib',t("Общий объём изменений, МиБ"),512)+pw(),t("Сохранить"),async f=>{
    await request('limits',{files:Number(f.get('files')),peruser:Number(f.get('peruser')),mib:Number(f.get('mib')),password:f.get('password')});await done(t("Лимиты обновлены"))
  })
 }
 if(act==='adduser')return modal(t("Новый сотрудник"),'<p>'+t("Сотрудник увидит все документы и их историю. Передай пароль по защищённому каналу.")+'</p><label>'+t("Логин сотрудника")+'<input required name="username" autocomplete="off" maxlength="32" placeholder="'+t("Например, anna")+'"></label>'+pw(t("Пароль сотрудника, от 12 символов"),'secret',true)+pw(),t("Добавить"),async f=>{
  await request('adduser',Object.fromEntries(f));await done(t("Профиль добавлен"))
 });
 if(act==='disable')return confirmOwner(t("Отозвать доступ?"),'<p>'+t("Сотрудник")+' '+E(id)+' '+t("будет отключён. Его ожидающие запросы будут отменены. История изменений сохранится. Этот логин будет недоступен для повторной регистрации.")+'</p>',t("Отключить"),'disable',{username:id},t("Доступ отозван"));
 if(act==='password')return modal(t("Новый пароль"),(S.owner?'<p>'+t("Архив будет заново зашифрован. Понадобится место для второй копии базы. Старые резервные копии останутся под старым паролем. Сеансы завершатся.")+'</p>':'')+pw(t("Текущий пароль"))+pw(t("Новый пароль"),'new',true)+pw(t("Повтори новый пароль"),'confirm',true),t("Сменить и выйти"),async f=>{
  if(f.get('new')!==f.get('confirm'))throw Error(t("Новые пароли не совпадают."));
  await request('password',Object.fromEntries(f));locked();tell(t("Пароль изменён. Войди снова."))
 });
 if(act==='backup')return confirmOwner(t("Создать копию базы?"),'<p>'+t("Копия будет записана на том же устройстве в папку backups. Для защиты от отказа диска перенеси её на отдельный носитель.")+'</p>',t("Создать копию"),'backup',{},t("Копия готова"));
 if(act==='check'){
  const r=await request('check');return modal(t("Проверка завершена"),'<p class="ok">'+t("Структура базы и контрольные суммы в порядке. Проверено версий —")+' '+r.count+'.</p><p>'+t("Это проверка согласованности данных. Для проверки восстановления открой отдельную копию базы.")+'</p>')
 }
 if(act==='drill'){
  const start=performance.now();$('#result').innerHTML='<p class="bottom">'+t("Проверяем запись и восстановление…")+'</p>';
  const r=await request('demo');$('#result').innerHTML='<div class="details"><h2 class="ok">'+t("Проверка пройдена")+'</h2><p>'+t("Заменено —")+' <strong>'+r.changed+'</strong> '+t("· Остановлено —")+' <strong>'+r.blocked+'</strong></p><p>'+t("Совпали после восстановления —")+' <strong>'+r.matched+' '+t("из 1 000")+'</strong></p><p>'+t("Проверено версий —")+' '+r.versions+' · '+((performance.now()-start)/1000).toFixed(2)+' '+t("с")+'</p></div>'
 }
}
document.addEventListener('click',e=>{
 const b=e.target.closest('button[data-act]');if(!b||busy)return;
 if(b.dataset.act==='language'){
  const code=b.dataset.id;
  if(code!==lang)run(async()=>language((await request('language',{code})).language));
  return
 }
 if(b.dataset.act==='eye'){
  const el=b.previousElementSibling,show=el.type==='password';
  el.type=show?'text':'password';b.setAttribute('aria-label',show?t("Скрыть пароль"):t("Показать пароль"));b.innerHTML=I(show?'hidden':'eye');return
 }
 if(b.dataset.act==='close'){close();return}
 run(()=>action(b.dataset.act,b.dataset.id),b)
});
setInterval(()=>{if(token && !busy && Date.now()-lastActivity>900000)run(async()=>{try{await request('logout')}finally{locked()}})},10000);
setInterval(async()=>{
 if(busy||box.open||!entry.length)return;
 const before=lang,session=token;
 try{
  const r=await request(token?'presence':'ready');
  if(!busy&&!box.open&&before===lang&&session===token&&lang!==r.language)language(r.language)
 }catch(err){if(token){locked();tell(t("Нет связи с LIMIT. Открой панель защиты."),true)}}
},5500);
Promise.all([request('ready'),fetch('/strings.json',{credentials:'omit'}).then(r=>r.json())])
 .then(([r,strings])=>{catalog=strings;entry=[r.ready,r.sealed,r.legacy];language(r.language)}).catch(()=>app.innerHTML='<p class="loading">'+t("Сервер недоступен. Открой LIMIT через окно программы.")+'</p>');
