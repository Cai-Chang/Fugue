// Presentation helpers; generation requests and saved content keep their schema.
window.updateStudioDraft=()=>{
  const lyrics=document.getElementById('lyrics').value.replace(/\[[^\]\n]+\]/g,'').replace(/\s/g,'');
  document.getElementById('lyricCount').textContent=Array.from(lyrics).length.toLocaleString()+' 字';
};
document.getElementById('lyrics').addEventListener('input',window.updateStudioDraft);
document.querySelectorAll('[data-section-tag]').forEach(button=>button.addEventListener('click',()=>{
  const field=document.getElementById('lyrics'),start=field.selectionStart,end=field.selectionEnd;
  const before=field.value.slice(0,start),after=field.value.slice(end);
  const tag=(before&&!before.endsWith('\n\n')?(before.endsWith('\n')?'\n':'\n\n'):'')+'['+button.dataset.sectionTag+']\n';
  field.setRangeText(tag,start,end,'end');field.focus();field.dispatchEvent(new Event('input',{bubbles:true}));
  document.getElementById('saveState').textContent='有未保存修改';
}));
window.updateStudioDraft();
document.querySelectorAll('.studio-nav').forEach(link=>link.addEventListener('click',()=>{
  document.querySelectorAll('.studio-nav').forEach(item=>item.classList.toggle('active',item===link));
}));
