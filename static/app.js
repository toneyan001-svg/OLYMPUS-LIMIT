'use strict';
const $=s=>document.querySelector(s), app=$('#app'), box=$('#dialog'), toast=$('#toast');
const icons={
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
const names={new:'Добавление',replace:'Замена',delete:'В корзину',restore:'Восстановление',rename:'Переименование'};
const size=n=>n<1024?n+' Б':n<1048576?(n/1024).toFixed(1)+' КиБ':(n/1048576).toFixed(1)+' МиБ';
const when=n=>new Date(n*1000).toLocaleString('ru-RU',{dateStyle:'short',timeStyle:'medium'});
const B=(act,txt,css='',ic='',id='')=>'<button type="button" class="'+css+'" data-act="'+act+'" data-id="'+E(id)+'" aria-label="'+E(txt)+'">'+(ic?I(ic):'')+E(txt)+'</button>';
const brand='<div class="brand"><img alt="" src="/mark.svg"><div><b>LIMIT</b><span>OLYMPUS</span></div></div>';
const closeBtn='<button type="button" class="ghost small" data-act="close" aria-label="Закрыть">'+I('close')+'</button>';
const pw=(label='Пароль владельца',n='password',fresh=false)=>'<label>'+label+'<input name="'+n+'" type="password" autocomplete="'+(fresh?'new':'current')+'-password" minlength="12" maxlength="128" required></label>';
const login='<label>Логин<input name="user" value="owner" required maxlength="32" autocomplete="username" spellcheck="false"></label>';
const inputFiles=multi=>'<label>Выбери '+(multi?'документы':'документ')+'<input type="file" name="files" required '+(multi?'multiple':'')+'></label><p class="note tight">До 12 МиБ на файл'+(multi?', всего до 24 МиБ и 250 файлов. При конфликте имён импорт отменяется целиком.':'.')+'</p>';
const key=location.hash.slice(1);
if(location.hash)history.replaceState(null,'','/');
let token='',S=null,tab='folder',filter='',page=0,busy=false,toastTime,formTask,selected=new Set(),cachedAudit=[],historyList=[],lastActivity=Date.now();
function tell(txt,bad=false){clearTimeout(toastTime);toast.textContent=txt;toast.className=bad?'bad':'';toast.hidden=false;toastTime=setTimeout(()=>toast.hidden=true,5400)}
function showError(err){
 const dest=box.open?box.querySelector('.error'):app.querySelector('.error');
 if(dest){dest.textContent=err.message;dest.scrollIntoView({block:'nearest'})}
 else tell(err.message,true);
}
async function request(act,p={}){
 const res=await fetch('/api',{method:'POST',credentials:'omit',headers:{'Content-Type':'application/json','X-Limit':'1','X-Session':token},body:JSON.stringify({act,...p})});
 if(res.status===401){locked();throw Error('Войди снова. Сеанс завершён.')}
 if(res.ok && res.headers.get('content-type').includes('octet-stream'))return res.blob();
 const out=await res.json();
 if(!res.ok)throw Error(out.error||'Операция не подтверждена. Обнови список.');
 return out
}
function close(){box.close();box.innerHTML='';formTask=null}
function locked(){close();token='';S=null;cachedAudit=[];historyList=[];selected.clear();tab='folder';page=0;filter='';auth(true)}
function auth(ready,sealed=false,legacy=false){
 app.innerHTML='<div class="auth"><div class="authwrap"><div class="cover">'+brand+
 '<h1>Документы под защитой</h1><p>Ограничивай массовые изменения, сохраняй зашифрованные снимки и блокируй запись в файлы Windows.</p>'+
 '<p class="note">Локальное хранилище &nbsp; · &nbsp; Версия 0.3.0<br>Шифрование базы и её резервных копий · SQLCipher</p></div>'+
 '<form class="panel" id="auth"><h2>'+(legacy?'Перенос из 0.1':ready?'Вход в хранилище':'Создание хранилища')+'</h2>'+
 (legacy?'<p>Введи пароль owner. LIMIT проверит старую базу и создаст зашифрованную копию. Прежний limit.db останется открытым для чтения с диска. Старая версия и новая больше не синхронизируются.</p>'+pw():ready?(sealed?'<p>Архив заперт. Сначала войди как owner, чтобы открыть базу.</p>':'')+login+pw('Пароль'):'<p>Твой логин — <strong>owner</strong>. Придумай отдельный пароль от 12 символов и сохрани его в безопасном месте.</p>'+pw('Новый пароль','password',true)+pw('Повтори пароль','confirm',true))+
 '<div class="error" role="alert"></div><button type="submit" class="primary full">'+I('lock')+(legacy?'Перенести в новый архив':ready?'Войти':'Создать хранилище')+'</button><p class="note">'+(ready?'Сеанс закроется через 15 минут бездействия.':'Без пароля владельца открыть архив и его копии не получится. Сброс по почте недоступен.')+'</p></form></div></div>';
 $('#auth').onsubmit=e=>{e.preventDefault();run(async()=>{
  const f=new FormData(e.target),password=f.get('password');
  if(!ready && password!==f.get('confirm'))throw Error('Пароли не совпадают.');
  const r=await request(legacy?'migrate':ready?'login':'setup',{user:f.get('user'),password,key});
  token=r.token;lastActivity=Date.now();await refresh()
 },e.submitter)}
}
function modal(title,content,caption='',task=null,wide=false){
 formTask=task;box.className=wide?'wide':'';
 box.innerHTML='<form><header><h2 id="title">'+E(title)+'</h2>'+closeBtn+'</header>'+content+'<div class="error" role="alert"></div>'+(caption?'<footer class="group">'+B('close','Отмена','ghost')+'<button class="primary" type="submit">'+E(caption)+'</button></footer>':'')+'</form>';
 box.querySelector('form').onsubmit=e=>{e.preventDefault();if(formTask)run(()=>formTask(new FormData(e.target)),e.submitter)};
 if(!box.open)box.showModal();box.scrollTop=0;
 box.querySelector('input:not([type=checkbox])')?.focus({preventScroll:true})
}
box.oncancel=e=>{e.preventDefault();if(!busy)close()};
async function run(fn,btn){
 if(busy)return;
 busy=true;lastActivity=Date.now();
 const orig=btn?.innerHTML;
 if(btn){btn.disabled=true;btn.textContent='Подожди…'}
 try{await fn()}catch(err){showError(err)}finally{busy=false;if(btn){btn.innerHTML=orig;btn.disabled=false}}
}
function stat(label,n,max,unit=''){
 return '<div class="panel stat '+(n>=max?'critical':'')+'"><span>'+label+'</span><div class="value"><strong>'+n+'</strong> <small>из '+max+unit+'</small></div><progress aria-label="'+label+'" max="'+max+'" value="'+Math.min(n,max)+'"></progress></div>'
}
function summary(){
 const a=S.stats;
 return '<div class="metrics">'+stat('Общий лимит',a.used,a.files)+stat('Личный лимит',a.mine,a.peruser)+stat('Объём правок',a.bytes>0&&a.bytes<10486?0.01:Math.round(a.bytes/1048576*100)/100,a.mib,' МиБ')+'</div>'
}
async function refresh(){
 S=await request('state');selected.clear();
 if(S.owner)S.folders=await request('folders');
 if(tab==='audit')cachedAudit=(await request('audit')).list;
 render()
}
async function done(msg){close();await refresh();tell(msg)}
const nav={folder:'Документы',windows:'Папки Windows',review:'Проверка',trash:'Корзина',audit:'Журнал',team:'Сотрудники',lab:'Испытание',settings:'Настройки'};
function render(){
 const tabs=S.owner?Object.keys(nav):['folder','review','trash','settings'];
 app.innerHTML='<div class="frame"><aside>'+brand+'<nav class="navline" aria-label="Разделы">'+tabs.map(t=>
 '<button data-act="nav" data-id="'+t+'" class="'+(t===tab?'active':'')+'" '+(t===tab?'aria-current="page"':'')+'>'+I(t)+nav[t]+(t==='review'&&S.pending.length?'<span class="pill">'+S.pending.length+'</span>':'')+'</button>').join('')+
 '</nav><div class="profile"><div class="over">Сеанс</div><div class="name">'+E(S.user)+'</div><p class="note">'+(S.owner?'Владелец':'Сотрудник')+' · 0.3.0</p><div class="row">'+B('logout','Выйти','small ghost','logout')+'</div></div></aside>'+
 '<main><header class="split"><div><div class="over">Хранилище &nbsp; / &nbsp; Период '+S.stats.epoch+'</div><h1>'+nav[tab]+'</h1></div>'+
 '<div class="group">'+B('refresh','Обновить','ghost','refresh')+(tab==='folder'?B('new','Добавить','primary','add'):tab==='team'?B('adduser','Сотрудник','primary','add'):'')+'</div></header><div id="content"></div></main></div>';
 const c=$('#content');
 if(S.legacy&&S.owner) c.insertAdjacentHTML('beforebegin','<div class="warn">Найдена старая база limit.db без шифрования. Сверь перенесённые документы. Храни исходник отдельно на защищённом носителе.</div><br>');
 if(['folder','trash'].includes(tab)){
  c.innerHTML=(tab==='folder'?summary():'')+'<div class="panel list"><div class="toolbar split"><h2 id="count"></h2><input type="search" aria-label="Поиск по имени" placeholder="Поиск по имени" id="search" value="'+E(filter)+'"></div><div id="files"></div></div><div id="pages" class="split footer"></div>'+
  '<div class="footer split"><p class="note">'+(tab==='trash'?'Версии сохраняются. Восстановить может владелец.':'Здесь хранятся зашифрованные копии. Для защиты оригиналов открой «Папки Windows».')+'</p>'+((tab==='folder'&&S.owner)?B('seed','Импорт владельца','link'):'')+'</div>';
  $('#search').oninput=e=>{filter=e.target.value;page=0;fileRows()};fileRows()
 }else if(tab==='windows')folderPage();
 else if(tab==='review')review();
 else if(tab==='settings')settings();
 else if(tab==='team')c.innerHTML='<div class="panel list">'+S.people.map(u=>'<div class="item"><div class="fileicon">'+I('team')+'</div><div class="body"><h3>'+E(u.username)+'</h3><p class="note">'+(u.role==='owner'?'Владелец':u.active?'Сотрудник':'Отключён')+'</p></div>'+(u.role==='editor'&&u.active?B('disable','Отозвать доступ','danger small','',u.username):'')+'</div>').join('')+'</div><p class="note footer">Сотрудникам доступны все документы и прошлые версии. Для отдельного устройства потребуется защищённый туннель. Не передавай сотрудникам доступ к файлу базы.</p>';
 else if(tab==='audit')audit();
 else if(tab==='lab')c.innerHTML='<section class="panel"><div class="over">Отдельная база в памяти</div><h2 class="tight">1 000 документов · лимит 10</h2><p>LIMIT создаст 1 000 учебных файлов, попробует заменить каждый и восстановит изменённые версии. Затем сравнит все документы с оригиналами. Твоя база и настройки не участвуют.</p>'+B('drill','Запустить испытание','primary','lab')+'<div id="result" aria-live="polite"></div></section><p class="note footer">Здесь работает тот же механизм записи. Проверка не измеряет скорость реального диска и не воспроизводит вредоносное ПО.</p>'
}
function empty(text,sub,action=''){return '<div class="empty"><div class="fileicon">'+I(tab)+'</div><h2>'+text+'</h2><p>'+sub+'</p>'+action+'</div>'}
function fileRows(){
 const trash=tab==='trash',data=S.docs.filter(x=>!!x.deleted===trash&&x.name.toLowerCase().includes(filter.toLowerCase()));
 const n=data.length;page=Math.min(page,Math.max(0,Math.ceil(n/30)-1));
 $('#count').textContent=(trash?'В корзине':'В хранилище')+' · '+n;
 $('#files').innerHTML=data.slice(page*30,page*30+30).map(x=>'<div class="item"><div class="fileicon">'+I('file')+'</div><div class="body">'+B('detail',x.name,'name','',x.id)+'<p class="note">'+(x.guarded?'<span class="ok">С подтверждением · </span>':'')+E(x.actor)+' · '+when(x.ts)+' · '+(trash?'удалён':size(x.size))+'</p></div><div class="group">'+(!trash?B('download','Скачать','ghost small','save',x.id):'')+B('detail',trash?'История':'Версии','small','audit',x.id)+'</div></div>').join('')||
 (filter?empty('Совпадений нет','Попробуй другое имя документа.'):trash?empty('Корзина пуста','Здесь появятся удалённые документы.'):empty('Здесь пока нет документов','Начни с тестовой копии. Импорт владельца создаёт исходные версии без расходования лимитов.',S.owner?B('seed','Импортировать документы','primary','folder'):B('new','Добавить документ','primary','add')));
 $('#pages').innerHTML=(page?B('prev','← Назад','small'):'<span></span>')+(n>30?'<span class="note">'+(page+1)+' / '+Math.ceil(n/30)+'</span>':'')+((page+1)*30<n?B('next','Дальше →','small'):'')
}
function audit(){
 $('#content').innerHTML='<div class="panel list">'+cachedAudit.map(x=>'<div class="item"><div class="body"><h3>'+E(x.event)+'</h3><p>'+E(x.subject)+'</p><p class="note">'+E(x.details)+'</p></div><div class="note">'+E(x.actor)+'<br>'+when(x.ts)+'</div></div>').join('')+'</div>'+(cachedAudit.length%100===0?B('morelog','Показать старые события','bottom'):'')
}
function review(){
 const owner=S.owner, s=S.stats;
 $('#content').innerHTML='<div class="stack">'+(owner?'<section class="panel split"><div><h2>Изменено документов · '+s.used+'</h2><p class="note">Проверка открывает следующий период. История останется.</p></div>'+(s.used?'<div class="group">'+B('recover','Вернуть версии','','audit')+B('checkpoint','Проверить изменения','primary','review')+'</div>':'')+'</section>':'')+
 '<div class="panel list"><div class="toolbar split"><h2>Запросы · '+S.pending.length+'</h2>'+(owner&&S.pending.length?'<div class="group">'+B('reject','Отклонить','small danger')+B('approve','Одобрить выбранные','small primary')+'</div>':'')+'</div>'+
 (S.pending.map(x=>'<div class="item">'+(owner?'<input aria-label="Выбрать '+E(x.name)+'" type="checkbox" data-pick="'+x.ticket+'">':'')+'<div class="body"><h3>'+E(x.name)+'</h3><p>'+names[x.op]+(x.op==='rename'?' из «'+E(x.original)+'»':'')+' · '+E(x.actor)+' · '+size(x.size)+'</p><p class="note">'+when(x.ts)+(x.doc?' · v'+x.base:'')+(x.current && x.current!==x.base?' · Устарел, отклони запрос':'')+'</p><div class="trace">'+E(x.digest||'')+'</div></div><div class="group">'+(owner&&x.digest?B('sample','Копия','small','save',x.id):'')+(x.actor===S.user?B('cancel','Отозвать','small danger','',x.id):'')+'</div></div>').join('')||empty('Запросов нет','При отказе в записи можно отправить точное изменение на проверку.'))+'</div><p class="note">Одобрение применяется только к выбранным версиям. Не открывай непроверенные файлы на рабочем устройстве.</p></div>';
 document.querySelectorAll('[data-pick]').forEach(el=>el.onchange=()=>el.checked?selected.add(el.dataset.pick):selected.delete(el.dataset.pick))
}
function settings(){
 const a=S.stats;
 $('#content').innerHTML='<div class="grid"><div class="stack">'+(S.owner?'<section class="panel"><h2>Лимиты периода</h2><div class="details"><p>Всего документов &nbsp; <strong>'+a.files+'</strong></p><p>На человека &nbsp; <strong>'+a.peruser+'</strong></p><p>Изменения &nbsp; <strong>'+a.mib+' МиБ</strong></p><p>Операции &nbsp; <strong>'+a.operations+' / 1 000</strong></p></div><p class="note">Повторная правка учитывается по объёму и числу операций. Срока автоматического сброса нет.</p><div class="bottom">'+B('limits','Изменить лимиты')+'</div></section>':'')+
 '<section class="panel"><h2>Учётная запись</h2><p class="break">'+E(S.user)+' · '+(S.owner?'владелец':'сотрудник')+'</p>'+B('password','Изменить пароль','', 'lock')+(S.owner?'<div class="bottom">'+B('seal','Запереть архив','small','lock')+'</div>':'')+'</section></div><div class="stack">'+(S.owner?'<section class="panel"><h2>Резервная копия</h2><p>База занимает '+size(S.size)+' из 2 ГиБ. Зашифрованная копия защищена текущим паролем владельца. Она включает и снимки папок. Храни её отдельно на зашифрованном носителе.</p><div class="group">'+B('backup','Создать копию','primary','save')+B('check','Проверить базу')+'</div></section>':'')+'<section class="panel"><h2>Границы защиты</h2><p>Операции проходят через локальный сервер LIMIT. База и копии зашифрованы. Закрытие окна оставляет блокировки Windows включёнными. Полный выход через значок у часов остановит защиту до следующего запуска. На диске их оригиналы остаются в исходном виде. Скачанные документы и ZIP без шифрования.</p><p class="note">SQLCipher '+E(S.cipher)+' · AES-256</p><p class="note">OLYMPUS LIMIT · 0.3.0 · Пилотная версия</p></section></div></div>'
}
async function payload(file){
 if(!file || !file.name || file.size>12*1048576)throw Error('Выбери файл до 12 МиБ.');
 return new Promise((ok,fail)=>{const reader=new FileReader();reader.onload=()=>ok(reader.result.split(',')[1]);reader.onerror=()=>fail(Error('Ошибка чтения файла.'));reader.readAsDataURL(file)})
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
 const text=x.guarded?'Каждая правка требует подтверждения владельца.':'Правки доступны в пределах лимитов периода.';
 return '<div class="details split"><span class="note">'+text+'</span>'+(S.owner?B('guard',x.guarded?'Снять правило':'Защитить с первой правки','small','lock',x.id):'')+'</div>'
}
async function detail(x,more=false){
 const res=await request('history',{doc:x.id,...(more?{before:historyList.at(-1).id}:{})});
 historyList=(more?historyList:[]).concat(res.list);
 if(historyList[0]?.id!==x.head){close();await refresh();throw Error('Документ изменился. Открой его ещё раз.')}
 const controls=x.deleted?'<p class="warn">В корзине. Выбери прежнюю версию для восстановления.</p>':'<div class="group">'+B('replace','Заменить','primary','',x.id)+B('rename','Переименовать','','',x.id)+B('delete','В корзину','danger','trash',x.id)+'</div>';
 modal(x.name,controls+guardInfo(x)+'<h3 class="bottom">История версий</h3>'+historyList.map(v=>'<div class="item"><div class="body"><h3>v'+v.id+' · '+names[v.op]+(v.id===x.head?' · текущая':'')+'</h3><p class="note">'+E(v.name)+' · '+when(v.ts)+' · '+E(v.actor)+' · '+size(v.size)+'</p>'+(v.digest?digest(v):'')+'</div><div class="group">'+
 (v.digest?B('downloadOld','Скачать','ghost small','save',v.id)+(S.owner&&v.id!==x.head?B('restore','Вернуть','small','',v.id):''):'')+'</div></div>').join('')+
 (res.list.length===100?B('morehistory','Показать ещё','small','',x.id):''),'',null,true);
 if(more)box.scrollTop=box.scrollHeight
}
function writeDialog(op,x){
 const label={new:'Добавить документ',replace:'Заменить содержимое',rename:'Переименовать',delete:'Переместить в корзину'}[op];
 const content=op==='rename'?'<label>Новое имя<input name="name" required maxlength="140" value="'+E(x.name)+'"></label>':op==='delete'?'<p>Прошлые версии останутся доступны. Восстановить документ сможет владелец.</p>':inputFiles(false)+(x?'<p>Документ сохранит текущее имя.</p>':'');
 modal(label,(x?info(x):'')+content+'<label class="tick bottom"><input type="checkbox" name="ask" '+(x?.guarded?'checked disabled':'')+'>Сразу отправить на проверку владельцу</label>',x?.guarded?'Отправить на проверку':op==='delete'?'В корзину':'Продолжить',async f=>{
  const obj={op,doc:x?.id||0,base:x?.head||0,name:f.get('name')||'',request:!!x?.guarded||!!f.get('ask')};
  if(op==='new'||op==='replace'){
   const file=f.get('files');obj.data=await payload(file);
   if(op==='new')obj.name=file.name
  }
  const res=await request('submit',obj);
  if(res.blocked){
   modal('Запись остановлена','<p class="warn">'+E(res.blocked)+'</p><div class="details">'+E(x?.name||obj.name)+'</div><p>Изменение не применено. Владелец может проверить и одобрить эту конкретную операцию.</p>','Отправить на проверку',async()=>{
    await request('submit',{...obj,request:true});await done('Запрос отправлен. Документ пока не изменён.')
   });return
  }
  await done(res.pending?'Запрос отправлен':'Изменение записано · v'+res.head)
 })
 box.querySelector('[name=ask]').onchange=e=>{
  box.querySelector('[type=submit]').textContent=e.target.checked?'Отправить на проверку':(op==='delete'?'В корзину':'Продолжить')
 }
}
function confirmOwner(title,body,caption,act,args,message){
 modal(title,body+pw(),caption,async f=>{
  const data=await request(act,{...args,password:f.get('password')});
  if(act==='backup'){
   modal('Копия создана','<p>Проверено версий — '+data.count+'. Перенеси копию в отдельное защищённое место. Для открытия нужен пароль владельца на дату копии.</p><div class="details mono">'+E(data.path)+'</div>');return
  }
  await done(message)
 })
}
function folderPage(){
 const F=S.folders;
 const actions=F.desktop?'<div class="group">'+B('protect','Запретить запись','primary','lock')+B('snapshot','Создать снимок','','save')+'</div>':'<p class="warn">Для выбора папки запусти обычное окно LIMIT на компьютере с файлами.</p>';
 $('#content').innerHTML='<div class="stack"><section class="panel"><div class="over">Этот компьютер</div><h2 class="tight">Защита обычных папок Windows</h2><p>Запрет записи оставляет файлы доступными для чтения. Чтобы продолжить правки, сними блокировку. Снимок сохраняет копию в зашифрованную базу без постоянной блокировки.</p>'+actions+'<p class="note bottom">Новые файлы подхватываются при следующем обходе. Занятые файлы и ссылки могут остаться без защиты. При закрытии окна LIMIT продолжает работу у часов Windows. После полного выхода блокировки снимутся до следующего запуска.</p></section>'+
 (F.warning?'<div class="warn">'+E(F.warning)+'</div>':'')+
 (F.remember?'<div class="panel"><div class="row">'+I('lock')+'<h3>Фоновая защита</h3></div><p class="note tight">При запуске LIMIT заново проверяет выбранные папки. Включить или отключить автозапуск при входе можно в панели защиты у часов Windows.</p></div>':'')+
 '<section class="panel list"><div class="toolbar"><h2>Блокировки · '+F.active.filter(x=>!x.waiting).length+'</h2></div><div id="guardRows">'+guardRows(F)+'</div></section>'+
 '<section class="panel list"><div class="toolbar"><h2>Зашифрованные снимки · '+F.shots.length+'</h2></div>'+
 (F.shots.map(x=>'<div class="item"><div class="fileicon">'+I('folder')+'</div><div class="body"><h3>'+E(x.location)+'</h3><p class="note">№'+x.id+' · '+when(x.ts)+' · Файлов '+x.count+' · '+size(x.total)+'</p></div><div class="group">'+(F.desktop?B('compare','Сравнить','small','',x.id):'')+B('exportshot','Скачать ZIP','small','save',x.id)+'</div></div>').join('')||'<div class="item"><p>Снимков пока нет. Максимум 64 МиБ и 2 000 файлов на снимок.</p></div>')+'</section></div>';
}
function guardRows(f){
 return f.active.map(g=>'<div class="item"><div class="fileicon">'+I('lock')+'</div><div class="body"><h3>'+E(g.path)+'</h3><p class="'+(g.missed?'amber':'ok')+'">'+(g.waiting?'Папка без защиты':'Заблокировано файлов — '+g.files)+(g.missed?' · Есть пропуски':'')+'</p><p class="note">'+(g.waiting?'Повторная проверка включена':'Обход '+when(g.checked)+' · каталогов '+g.folders)+'</p>'+g.issues.map(x=>'<p class="note amber">'+E(x)+'</p>').join('')+'</div>'+B('release',g.waiting?'Удалить правило':'Снять запрет','small danger','',g.id)+'</div>').join('')||'<div class="item"><p>Сейчас ни одна папка не заблокирована.</p></div>'
}
function folderAction(act,id){
 const f=S.folders, shot=f.shots.find(x=>x.id===Number(id)),g=f.active.find(x=>x.id===id);
 if(act==='release')return confirmOwner('Снять запрет записи?','<p class="break">'+E(g.path)+'</p><p>Правило будет удалено, в том числе для будущих запусков. Сохранённые снимки останутся в архиве.</p>','Разблокировать','release',{id},'Запись разрешена');
 if(act==='exportshot')return modal('Выгрузить копию?','<p class="break">'+E(shot.location)+'</p><p class="warn">ZIP будет без шифрования. Сохрани его на доверенном носителе и распакуй в новую пустую папку. Оригиналы не затрагиваются.</p>'+pw(),'Скачать ZIP',async form=>{
  const data=await request('exportshot',{id:shot.id,password:form.get('password')});
  saveBlob('LIMIT-snapshot-'+shot.id+'.zip',data);close();tell('Копия передана браузеру.')
 });
 const title={snapshot:'Новый снимок папки',protect:'Запретить запись в папку',compare:'Сравнить со снимком'}[act];
 const body=act==='protect'?'<p class="warn">Будет запрещена запись в открытые LIMIT файлы, в том числе для тебя. Сохрани работу и закрой редакторы. Начни с отдельной тестовой папки.</p><p>LIMIT запомнит папку в профиле Windows и восстановит блокировку при следующем запуске, даже пока архив заперт. Содержимое оригиналов на диске не шифруется.</p>':act==='compare'?'<p class="break">Выбери исходную папку '+E(shot.location)+'. Сравнение ничего не изменяет.</p>':'<p>Сохраняются обычные файлы из выбранной папки и её подпапок. До 64 МиБ и 2 000 файлов. При ошибке весь снимок отменяется. Содержимое исходной папки не меняется.</p>';
 modal(title,body+'<p class="note tight">После ввода пароля выбери папку в окне Windows на компьютере с LIMIT. Если окно не видно, переключись на LIMIT через Alt+Tab.</p>'+pw(),'Выбрать папку',async form=>{
  const result=await request(act,{id:shot?.id,password:form.get('password')});
  if(act==='compare'){
   const line=(label,arr)=>'<h3 class="tight">'+label+' · '+arr.length+'</h3>'+arr.slice(0,80).map(t=>'<p class="note break">'+E(t)+'</p>').join('')+(arr.length>80?'<p>Показаны первые 80.</p>':'');
   return modal('Сравнение со снимком №'+shot.id,line('Изменены',result.changed)+line('Отсутствуют',result.missing)+line('Добавлены',result.added))
  }
  await done(act==='snapshot'?'Снимок сохранён. Файлов — '+result.count:result.missed?'Часть файлов осталась без защиты. Проверь список.':'Запись заблокирована. Файлов — '+result.files)
 })
}
setInterval(async()=>{
 if(!token||tab!=='windows'||box.open||busy||document.hidden||!S?.owner)return;
 const current=S;
 try{
  const status=await request('folders');
  if(current===S&&!busy&&tab==='windows'&&!box.open&&$('#guardRows')){
   S.folders=status;
   const el=document.activeElement;
   if(!el?.closest('#guardRows'))folderPage()
  }
 }catch(err){if(token)tell('Сервер недоступен. Проверь состояние защиты в окне LIMIT.',true)}
},6000);

async function action(act,id){
 if(['protect','snapshot','compare','release','exportshot'].includes(act))return folderAction(act,id);
 if(act==='seal')return modal('Запереть архив?','<p>Завершатся все сеансы. Для следующего входа понадобится пароль владельца. Блокировка файлов Windows останется включённой, пока работает программа.</p>','Запереть',async()=>{await request('seal');locked();auth(true,true)});
 const x=findDoc(id),s=S.stats;
 if(act==='nav'){tab=id;filter='';page=0;await refresh();window.scrollTo(0,0);return}
 if(act==='refresh'){await refresh();tell('Список обновлён');return}
 if(act==='prev'||act==='next'){page+=act==='prev'?-1:1;fileRows();$('#count').scrollIntoView({block:'center'});return}
 if(act==='logout'){try{await request('logout')}finally{locked()}return}
 if(act==='morelog'){cachedAudit.push(...(await request('audit',{before:cachedAudit.at(-1).id})).list);audit();return}
 if(act==='detail'||act==='morehistory')return detail(x,act==='morehistory');
 if(['new','delete','replace','rename'].includes(act))return writeDialog(act,x);
 if(act==='download')return download(x.name,x.head);
 if(act==='guard')return confirmOwner(x.guarded?'Снять правило?':'Подтверждать каждую правку?',info(x)+'<p>'+(x.guarded?'Снова будут действовать обычные лимиты.':'Замена, переименование и перенос в корзину потребуют одобрения владельца, даже если лимит свободен. Доступ на чтение сохранится.')+'</p>','Сохранить правило','guard',{doc:x.id,base:x.head,guarded:!x.guarded},'Правило обновлено');
 if(act==='downloadOld'||act==='restore'){
  const v=historyList.find(v=>v.id===Number(id)),now=findDoc(v.doc);
  if(act==='downloadOld')return download(v.name,v.id);
  return confirmOwner('Вернуть версию v'+v.id+'?',info(v)+'<p>Появится новая версия с этим именем и содержимым. Текущая v'+now.head+' останется в истории.</p>','Восстановить','restore',{doc:v.doc,base:now.head,source:v.id},'Версия восстановлена')
 }
 if(act==='seed')return modal('Импорт владельца','<p>Создаёт новые документы без расхода лимитов. Существующие документы перезаписать нельзя.</p>'+inputFiles(true)+pw(),'Импортировать',async f=>{
  const list=f.getAll('files');
  if(list.length>250||list.reduce((s,x)=>s+x.size,0)>24*1048576)throw Error('Уменьши число или размер файлов.');
  const files=[];for(const file of list)files.push({name:file.name,data:await payload(file)});
  await request('seed',{files,password:f.get('password')});filter='';page=0;await done('Добавлено документов — '+files.length)
 });
 if(act==='sample'||act==='cancel'){
  const q=S.pending.find(x=>x.id===Number(id));
  if(act==='sample')return download('review-'+q.name,null,q.ticket);
  await request('cancel',{ticket:q.ticket});await done('Запрос отозван');return
 }
 if(act==='approve'||act==='reject'){
  const approve=act==='approve',tickets=[...selected],batch=S.pending.filter(x=>selected.has(x.ticket));
  if(!tickets.length)throw Error('Сначала отметь нужные запросы.');
  const list='<div class="scroll">'+batch.map(r=>'<div class="details"><strong>'+E(r.name)+'</strong><p>'+E(r.actor)+' · '+names[r.op]+' · '+size(r.size)+(r.base?' · v'+r.base:'')+'</p>'+(r.digest?digest(r):'')+'</div>').join('')+'</div>';
  return modal((approve?'Одобрить':'Отклонить')+' запросы · '+tickets.length,list+(approve?'<p>Подтверждаешь именно эти изменения вне обычного лимита. При конфликте ни одно изменение не будет записано.</p>'+pw():'<p>Копии запросов будут удалены из очереди.</p>'),approve?'Подтвердить':'Отклонить',async f=>{
   await request(act,{tickets,...(approve?{password:f.get('password')}:{})});await done('Запросы обработаны')
  })
 }
 if(act==='checkpoint')return confirmOwner('Завершить период '+s.epoch+'?','<p>Проверь текущие версии. После подтверждения все пользователи снова смогут расходовать лимиты. Очередь запросов останется отдельной.</p><div class="scroll">'+S.docs.filter(x=>S.changed.includes(x.id)).map(x=>'<div class="details">'+E(x.name)+' · '+E(x.actor)+' · v'+x.head+' · '+names[x.op]+(x.digest?digest(x):'')+'</div>').join('')+'</div>','Принять изменения','checkpoint',{fingerprint:S.fingerprint},'Начат новый период');
 if(act==='recover'){
  const plan=await request('plan');
  const review=plan.plan.map(v=>'<div class="item">'+(v.reason?'':'<input type="checkbox" name="pick" value="'+v.doc+'" aria-label="Вернуть '+E(v.name)+'">')+'<div class="body"><strong>'+E(v.name)+'</strong><p>'+E(v.actor)+' · v'+v.base+'</p>'+(v.reason?'<p class="amber">'+E(v.reason)+'</p>':'<p class="ok">Вернуть '+E(v.original)+' · v'+v.source+'</p>')+'</div></div>').join('');
  return modal('Групповой возврат','<p>Выбери документы для возврата к состоянию перед первой обычной правкой периода. История и счётчики сохранятся. Сначала отзови доступ у скомпрометированного сотрудника.</p><div class="scroll">'+review+'</div>'+(plan.plan.some(x=>!x.reason)?pw():''),plan.plan.some(x=>!x.reason)?'Вернуть выбранные':'',async f=>{
   const docs=f.getAll('pick').map(Number);
   if(!docs.length)throw Error('Отметь документы для возврата.');
   const r=await request('recover',{stamp:plan.stamp,docs,password:f.get('password')});
   await done('Восстановлено документов — '+r.count)
  },true)
 }
 if(act==='limits'){
  const field=(n,l,m)=>'<label>'+l+'<input type="number" required min="1" max="'+m+'" name="'+n+'" value="'+s[n]+'"></label>';
  return modal('Лимиты периода','<p>Счётчики сохранятся. Личный лимит не может быть выше общего.</p>'+field('files','Всего документов',500)+field('peruser','Документов на человека',500)+field('mib','Общий объём изменений, МиБ',512)+pw(),'Сохранить',async f=>{
    await request('limits',{files:Number(f.get('files')),peruser:Number(f.get('peruser')),mib:Number(f.get('mib')),password:f.get('password')});await done('Лимиты обновлены')
  })
 }
 if(act==='adduser')return modal('Новый сотрудник','<p>Сотрудник увидит все документы и их историю. Передай пароль по защищённому каналу.</p><label>Логин сотрудника<input required name="username" autocomplete="off" maxlength="32" placeholder="Например, anna"></label>'+pw('Пароль сотрудника, от 12 символов','secret',true)+pw(),'Добавить',async f=>{
  await request('adduser',Object.fromEntries(f));await done('Профиль добавлен')
 });
 if(act==='disable')return confirmOwner('Отозвать доступ?','<p>Сотрудник '+E(id)+' будет отключён. Его ожидающие запросы будут отменены. История изменений сохранится. Этот логин будет недоступен для повторной регистрации.</p>','Отключить','disable',{username:id},'Доступ отозван');
 if(act==='password')return modal('Новый пароль',(S.owner?'<p>Архив будет заново зашифрован. Понадобится место для второй копии базы. Старые резервные копии останутся под старым паролем. Сеансы завершатся.</p>':'')+pw('Текущий пароль')+pw('Новый пароль','new',true)+pw('Повтори новый пароль','confirm',true),'Сменить и выйти',async f=>{
  if(f.get('new')!==f.get('confirm'))throw Error('Новые пароли не совпадают.');
  await request('password',Object.fromEntries(f));locked();tell('Пароль изменён. Войди снова.')
 });
 if(act==='backup')return confirmOwner('Создать копию базы?','<p>Копия будет записана на том же устройстве в папку backups. Для защиты от отказа диска перенеси её на отдельный носитель.</p>','Создать копию','backup',{},'Копия готова');
 if(act==='check'){
  const r=await request('check');return modal('Проверка завершена','<p class="ok">Структура базы и контрольные суммы в порядке. Проверено версий — '+r.count+'.</p><p>Это проверка согласованности данных. Для проверки восстановления открой отдельную копию базы.</p>')
 }
 if(act==='drill'){
  const start=performance.now();$('#result').innerHTML='<p class="bottom">Проверяем запись и восстановление…</p>';
  const r=await request('demo');$('#result').innerHTML='<div class="details"><h2 class="ok">Проверка пройдена</h2><p>Заменено — <strong>'+r.changed+'</strong> · Остановлено — <strong>'+r.blocked+'</strong></p><p>Совпали после восстановления — <strong>'+r.matched+' из 1 000</strong></p><p>Проверено версий — '+r.versions+' · '+((performance.now()-start)/1000).toFixed(2)+' с</p></div>'
 }
}
document.addEventListener('click',e=>{
 const b=e.target.closest('button[data-act]');if(!b||busy)return;
 if(b.dataset.act==='close'){close();return}
 run(()=>action(b.dataset.act,b.dataset.id),b)
});
setInterval(()=>{if(token && !busy && Date.now()-lastActivity>900000)run(async()=>{try{await request('logout')}finally{locked()}})},10000);
setInterval(async()=>{
 if(!token||busy)return;
 try{await request('presence')}catch(err){if(token){locked();tell('Нет связи с LIMIT. Открой панель защиты.',true)}}
},5500);
request('ready').then(r=>auth(r.ready,r.sealed,r.legacy)).catch(()=>app.innerHTML='<p class="loading">Сервер недоступен. Открой LIMIT через окно программы.</p>');
