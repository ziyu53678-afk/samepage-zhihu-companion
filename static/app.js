const $ = s => document.querySelector(s);
const messages = $('#messages'), input = $('#input');
let selectedText = '', activeArticle = null, pendingNoteData = null;
let activeSessionId = `session-${crypto.randomUUID?.() || Math.random().toString(36).slice(2)}`;

function toast(text) {
  const el = $('#toast'); el.textContent = text; el.classList.add('show');
  setTimeout(() => el.classList.remove('show'), 2300);
}
function safeSourceUrl(raw) {
  try {const u=new URL(raw);return u.protocol==='https:'&&['www.zhihu.com','zhuanlan.zhihu.com'].includes(u.hostname)?u.href:'';} catch{return '';}
}
function renderNotes(notes=[]) {
  const mount=$('#notes-list');mount.replaceChildren();
  $('#notes-count').textContent=String(notes.length);$('#notes-heading-count').textContent=String(notes.length);
  if(!notes.length){const empty=document.createElement('div');empty.className='notes-empty';empty.innerHTML='<span class="notes-empty-mark">✎</span><b>还没有随记</b><p>阅读时和书友聊出的想法，保存后会收在这里。</p>';mount.append(empty);return;}
  for(const note of notes){
    const card=document.createElement('article');card.className='note-card';
    const body=document.createElement('p');body.className='note-text';body.textContent=note.original_text||note.note_text||'';
    const meta=document.createElement('div');meta.className='note-meta';
    const title=document.createElement('span');title.className='note-source-title';title.textContent=note.content_title||'阅读随记';meta.append(title);
    const stamp=document.createElement('time');stamp.textContent=note.created_at||'';meta.append(stamp);
    card.append(body,meta);
    const source=safeSourceUrl(note.content_url);
    if(source){const link=document.createElement('a');link.className='note-source-link';link.href=source;link.target='_blank';link.rel='noopener noreferrer';link.textContent='查看来源文章 ↗';card.append(link);}
    mount.append(card);
  }
}
async function refreshNotes() {
  try{const state=await(await fetch('/api/state')).json();renderNotes(state.notes||[]);}
  catch{const list=$('#notes-list');if(list)list.innerHTML='<p class="notes-empty">随记暂时读取失败，请稍后重试。</p>';}
}
function safeZhihuUrl(raw) {
  try {
    const u = new URL(raw);
    return u.protocol === 'https:' && ['www.zhihu.com', 'zhuanlan.zhihu.com'].includes(u.hostname) ? u.href : '';
  } catch { return ''; }
}
function currentContext() {
  return activeArticle ? {
    title: activeArticle.title, author: activeArticle.author, excerpt: activeArticle.excerpt,
    content_id: activeArticle.content_id, url: activeArticle.url, selected_text: selectedText,
    session_id: activeSessionId, is_demo:!!activeArticle.is_demo
  } : {};
}
function openArticle(item) {
  activeArticle = item; selectedText = '';
  activeSessionId = `article-${item.content_id || 'web'}-${crypto.randomUUID?.() || Math.random().toString(36).slice(2)}`;
  $('#article-title').textContent = item.title || '知乎内容';
  $('#article-meta').textContent = [item.author, item.is_demo?'演示原创 · 非知乎文章':'知乎社区内容'].filter(Boolean).join(' · ');
  $('#book-label').innerHTML = '<span class="live-dot"></span>正在共读 <b></b>';
  $('#book-label').querySelector('b').textContent = item.title || '知乎内容';
  $('#companion-context').textContent = item.is_demo?'正在围绕演示文章交流':'正在围绕这篇知乎内容交流';
  $('#ask-selection').disabled = false;
  $('#reading-status').textContent = item.is_demo?`原创示例 · ${item.excerpt.length} 字`:(item.excerpt ? `${item.excerpt.length} 字 · 搜索摘录` : '原文可在知乎打开');
  const body = $('#article-body'); body.replaceChildren();
  const text = item.excerpt || '知乎搜索暂未返回可展示的正文片段。你可以打开知乎原文阅读，再回到这里和书友交流。';
  for (const chunk of text.split(/\n{1,}/).filter(Boolean)) {
    const p = document.createElement('p'); p.textContent = chunk; body.append(p);
  }
  const source = document.createElement('div'); source.className = 'article-source';
  source.textContent = item.is_demo?'原创演示文本 · 非知乎内容':'文章内容由知乎开放平台搜索结果提供';
  body.append(source);
  const url = safeZhihuUrl(item.url);
  if (url) {
    const link = document.createElement('a'); link.className = 'source-link'; link.href = url;
    link.target = '_blank'; link.rel = 'noopener noreferrer'; link.textContent = '在知乎阅读原文 ↗'; body.append(link);
  }
  $('#messages').innerHTML = '<div class="day-divider"><span>陪伴阅读</span></div>';
  addMessage('assistant', `我们现在一起看的是《${item.title}》。你可以选中一段文字，或直接说说读到这里的感受。`);
  $('#zhihu-modal').close();
}
function renderZhihuCards(results, mount) {
  mount.replaceChildren();
  if (!results?.length) {
    const p = document.createElement('p'); p.className = 'search-empty'; p.textContent = '没有找到相关知乎内容。'; mount.append(p); return;
  }
  for (const item of results) {
    const card = document.createElement('article'); card.className = 'zhihu-card';
    const title = document.createElement('a'); title.className = 'zhihu-title';
    title.textContent = item.title || '知乎内容';
    const url = safeZhihuUrl(item.url);
    if (url) { title.href = url; title.target = '_blank'; title.rel = 'noopener noreferrer'; }
    else title.href = '#';
    const meta = document.createElement('div'); meta.className = 'zhihu-meta';
    meta.textContent = item.author ? `作者：${item.author}` : '知乎社区';
    card.append(title, meta);
    if (item.excerpt) {
      const excerpt = document.createElement('p'); excerpt.className = 'zhihu-excerpt';
      excerpt.textContent = item.excerpt.slice(0, 500); card.append(excerpt);
    }
    const actions = document.createElement('div'); actions.className = 'result-actions';
    const open = document.createElement('button'); open.className = 'read-in-app';
    open.textContent = '放入阅读区'; open.onclick = () => openArticle(item); actions.append(open);
    if (url) {
      const read = document.createElement('a'); read.className = 'zhihu-read';
      read.href = url; read.target = '_blank'; read.rel = 'noopener noreferrer';
      read.textContent = '知乎原文 ↗'; actions.append(read);
    }
    card.append(actions); mount.append(card);
  }
}
function renderZhihuError(data, mount) {
  mount.replaceChildren(); const p = document.createElement('p'); p.className = 'search-error';
  p.textContent = data.message || '知乎搜索暂时不可用。'; mount.append(p);
  if (data.code === 'AUTH_REQUIRED' || data.code === 'ACCESS_SECRET_REQUIRED') {
    const configure=document.createElement('button');configure.className='read-in-app';configure.textContent='配置知乎 Access Secret';configure.onclick=()=>{$('#model-modal').showModal();$('#zhihu-key').focus();};mount.append(configure);
    const a = document.createElement('a'); a.href = 'https://developer.zhihu.com/profile';
    a.target = '_blank'; a.rel = 'noopener noreferrer';
    a.textContent = '申请知乎开放平台 Access Secret ↗'; mount.append(a);
  }
}
function addMessage(role, text, id) {
  const el = document.createElement('article'); el.className = `message ${role}`; el.dataset.id = id || '';
  el.innerHTML = `${role === 'assistant' ? '<div class="avatar small">S</div>' : ''}<div class="bubble-wrap"><div class="bubble"></div><div class="message-actions">${role === 'assistant' ? '<button class="save-message">＋ 记下来</button>' : ''}<span>刚刚</span></div></div>`;
  el.querySelector('.bubble').textContent = text; messages.append(el); messages.scrollTop = messages.scrollHeight;
  el.querySelector('.save-message')?.addEventListener('click', () => saveMessage(text, id)); return el;
}
async function sendText(text) {
  if (!text.trim()) return;
  $('#pending-note').classList.add('hidden'); pendingNoteData=null;
  addMessage('user', text); input.value = ''; input.style.height = '';
  try {
    const context=currentContext();
    const headers={'Content-Type':'application/json'};
    const deepseekKey=sessionStorage.getItem('samepage_deepseek_key');const zhihuKey=sessionStorage.getItem('samepage_zhihu_secret');
    if(deepseekKey)headers['X-DeepSeek-API-Key']=deepseekKey;
    if(zhihuKey)headers['X-Zhihu-Access-Secret']=zhihuKey;
    const r = await fetch('/api/chat', {method:'POST', headers, body:JSON.stringify({text, context, session_id:context.session_id||activeSessionId})});
    const d = await r.json(); if (!r.ok) throw Error(d.error);
    const assistant = addMessage('assistant', d.assistant.content, d.assistant.id);
    if(d.pending_note){pendingNoteData=d.pending_note;$('#pending-note-copy').textContent=d.pending_note.text;$('#pending-note').classList.remove('hidden');}
    if (d.zhihu_results?.length) {
      const box = document.createElement('div'); box.className = 'zhihu-results inline';
      renderZhihuCards(d.zhihu_results.slice(0,3), box); assistant.querySelector('.bubble-wrap').insertBefore(box, assistant.querySelector('.message-actions'));
    }
    if (d.zhihu_error === 'AUTH_REQUIRED' || d.zhihu_error === 'ACCESS_SECRET_REQUIRED') {
      const box = document.createElement('div'); box.className = 'zhihu-results inline';
      renderZhihuError({code:d.zhihu_error, message:'配置你自己的知乎 Access Secret 后即可搜索真实文章。'}, box);
      assistant.querySelector('.bubble-wrap').insertBefore(box, assistant.querySelector('.message-actions'));
    }
    $('#debug-intent').textContent = Array.isArray(d.intent)?d.intent.join('、'):d.intent; $('#debug-strategy').textContent = Array.isArray(d.strategy)?d.strategy.join('、'):d.strategy;
    $('#debug-length').textContent=d.reply_length;$('#debug-followup').textContent=d.ask_follow_up?'是':'否';
    $('#debug-memory').textContent = d.retrieve_memory ? `命中 ${d.related_memories.length} 条` : '无相关记录';
    $('#debug-tools').textContent = `模型 ${d.model_provider} · 上下文 ${d.tools.get_context} · 随记 ${d.tools.save_note} · 知乎 ${d.tools.search_zhihu}`;
    if (d.save_note) {toast('已存入顶部「随记」，来源也一并保留');refreshNotes();}
  } catch { toast('发送失败，请稍后重试'); }
}
async function saveMessage(text, id, source={}) {
  try {
    const r = await fetch('/api/notes', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text,source_message_id:id||source.source_message_id,content_id:source.content_id||activeArticle?.content_id||'',content_url:source.content_url||activeArticle?.url||'',content_title:source.content_title||activeArticle?.title||'',record_mode:source.record_mode||'original'})});
    const d = await r.json(); toast(d.ok ? '已存入顶部「随记」，来源也一并保留' : '保存失败');if(d.ok)refreshNotes();
  } catch { toast('保存失败'); }
}
function showSearch() { $('#zhihu-results').replaceChildren(); $('#zhihu-modal').showModal(); $('#zhihu-query').focus(); }
async function refreshModelStatus() {
  try {
    const s=await(await fetch('/api/model-config')).json();
    const deepseek=!!sessionStorage.getItem('samepage_deepseek_key')||s.configured;
    const zhihu=!!sessionStorage.getItem('samepage_zhihu_secret');
    $('#model-state').textContent=deepseek?(zhihu?`${s.model} · 知乎已连`:`${s.model}`):'点击配置';
    $('#model-open').classList.toggle('configured',deepseek);
  } catch { $('#model-state').textContent='状态未知'; }
}
$('#zhihu-open').onclick = showSearch;
$('#reader-search').onclick = showSearch;
$('#zhihu-close').onclick=()=>$('#zhihu-modal').close();
$('#notes-open').onclick=async()=>{await refreshNotes();$('#notes-modal').showModal();};
$('#notes-close').onclick=()=>$('#notes-modal').close();
$('#model-open').onclick=async()=>{$('#deepseek-key').value=sessionStorage.getItem('samepage_deepseek_key')||'';$('#zhihu-key').value=sessionStorage.getItem('samepage_zhihu_secret')||'';await refreshModelStatus();$('#model-modal').showModal();$('#deepseek-key').focus();};
$('#model-close').onclick=()=>$('#model-modal').close();
$('#model-form').addEventListener('submit',async e=>{
  if(e.submitter?.id!=='model-save')return;e.preventDefault();
  const deepseek=$('#deepseek-key').value.trim(),zhihu=$('#zhihu-key').value.trim();
  if(deepseek)sessionStorage.setItem('samepage_deepseek_key',deepseek);else sessionStorage.removeItem('samepage_deepseek_key');
  if(zhihu)sessionStorage.setItem('samepage_zhihu_secret',zhihu);else sessionStorage.removeItem('samepage_zhihu_secret');
  $('#model-modal').close();toast('凭据只保存在当前浏览器会话');await refreshModelStatus();
});
$('#model-clear').onclick=async()=>{
  sessionStorage.removeItem('samepage_deepseek_key');sessionStorage.removeItem('samepage_zhihu_secret');$('#deepseek-key').value='';$('#zhihu-key').value='';await refreshModelStatus();toast('当前浏览器会话凭据已清除');
};
refreshModelStatus();
refreshNotes();
$('#zhihu-form').addEventListener('submit', async e => {
  e.preventDefault(); const query = $('#zhihu-query').value.trim(), mount = $('#zhihu-results'), button = e.submitter;
  button.disabled = true; mount.textContent = '正在搜索知乎…';
  try {
    const headers={'Content-Type':'application/json'};const secret=sessionStorage.getItem('samepage_zhihu_secret');if(secret)headers['X-Zhihu-Access-Secret']=secret;
    const r = await fetch('/api/zhihu/search',{method:'POST',headers,body:JSON.stringify({query,count:5})});
    const d = await r.json(); if (!r.ok || !d.ok) { renderZhihuError(d,mount); return; } renderZhihuCards(d.results,mount);
  } catch { renderZhihuError({message:'连接失败，请确认本地服务正在运行。'},mount); }
  finally { button.disabled = false; }
});
$('#composer').addEventListener('submit', e => {e.preventDefault();sendText(input.value);});
input.addEventListener('keydown',e=>{if(e.key!=='Enter'||e.shiftKey||e.ctrlKey||e.metaKey||e.altKey)return;e.preventDefault();if(!e.isComposing&&e.keyCode!==229&&!e.repeat)$('#composer').requestSubmit();});
input.addEventListener('input',()=>{input.style.height='auto';input.style.height=Math.min(input.scrollHeight,90)+'px';});
$('#ask-selection').onclick=()=>sendText(selectedText?`我想聊聊这段：${selectedText}`:'我想聊聊这篇内容');
document.addEventListener('selectionchange',()=>{const s=window.getSelection()?.toString().trim();if(s&&$('#article-body').contains(window.getSelection().anchorNode))selectedText=s;});
$('#debug-toggle').onclick=()=>$('#debug').classList.toggle('hidden');
$('#prefs-open').onclick=async()=>{const d=await(await fetch('/api/state')).json(),p=d.preferences;$('#tone').value=p.tone;$('#length').value=p.reply_length;$('#frequency').value=p.follow_up_frequency;$('#reading-interests').value=p.reading_interests||'';$('#permission').checked=!!p.memory_permission;$('#note-assist-permission').checked=!!p.note_assist_permission;$('#prefs').showModal();};
$('#prefs-close').onclick=()=>$('#prefs').close();
$('#prefs-form').addEventListener('submit',async e=>{if(e.submitter?.id!=='prefs-save')return;e.preventDefault();await fetch('/api/preferences',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({tone:$('#tone').value,reply_length:$('#length').value,follow_up_frequency:$('#frequency').value,reading_interests:$('#reading-interests').value,memory_permission:$('#permission').checked,note_assist_permission:$('#note-assist-permission').checked})});$('#prefs').close();toast('偏好已更新');});
$('.attach').onclick=()=>{if(selectedText)input.value=`关于“${selectedText}”，我想聊聊：`;else if(activeArticle)input.value='我想聊聊这篇文章：';else toast('先搜索并打开一篇知乎文章');input.focus();};
$('#save-pending').onclick=async()=>{if(!pendingNoteData)return;await saveMessage(pendingNoteData.text,pendingNoteData.source_message_id,{...pendingNoteData,record_mode:'assisted-original'});pendingNoteData=null;$('#pending-note').classList.add('hidden');};
$('#dismiss-pending').onclick=()=>{pendingNoteData=null;$('#pending-note').classList.add('hidden');};

const DEMO_ARTICLE={
  title:'把一盏灯留给晚归的人',author:'SamePage 演示文章',
  content_id:'samepage-original-demo-01',content_type:'Demo',is_demo:true,
  excerpt:'小区门口有一家很小的便利店，老板总把门边那盏灯开到很晚。灯不亮，也不特别，只把台阶照出浅浅的一块，让夜里回来的人看清脚下。\n\n有天我问他，凌晨以后还有人来吗。他说，有时会有晚班回来的护士，有时是赶末班车的学生，也可能只是附近的人想买一瓶水。“总有人会路过，”他说，“亮着就行。”\n\n后来我经过那条街，发现那盏灯照不到整条路，只照到门前几步。但那几步已经够了：让人知道门在哪里，也让人不必摸黑找钥匙。\n\n我想，陪伴大概也不总是把所有问题都解决。有时候，只是在对方回来的路上，留一小块看得见的地方。'
};
openArticle(DEMO_ARTICLE);
