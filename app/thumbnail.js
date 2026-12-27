// Layout coordinates use a 960 x 540 artboard. Export at twice that size.
const canvas=$('art'), ctx=canvas.getContext('2d')
let artwork=null, requestId=0, loadingCover=false
function titleLines(title,width,height,typeface){
 const words=title.trim().split(/\s+/)
 for(let size=90;size>=20;size-=2){
  ctx.font='bold '+size+'px "'+typeface+'", serif'
  const lines=[]
  let current=''
  for(const word of words){
   const next=current?current+' '+word:word
   if(current&&ctx.measureText(next).width>width){lines.push(current);current=word}
   else current=next
  }
  lines.push(current)
  if(lines.length*size*1.09<=height && (size===20||lines.every(l=>ctx.measureText(l).width<=width))){
   // Balance short last lines and avoid leaving a preposition at the line break.
   const measure=s=>ctx.measureText(s).width
   for(let i=lines.length-1;i>0;i--){
    const prev=lines[i-1].split(' ')
    while(prev.length>1){
     const left=prev.slice(0,-1).join(' '), right=prev.at(-1)+' '+lines[i]
     if(measure(right)>width)break
     if(!/^(of|the|and|a|in|to|for)$/i.test(prev.at(-1)) &&
        Math.abs(measure(left)-measure(right))>=Math.abs(measure(lines[i-1])-measure(lines[i])))break
     lines[i-1]=left;lines[i]=right;prev.pop()
    }
   }
   return {lines,size}
  }
 }
 return {lines:[title],size:26}
}
const presets={
 Classic:{paper:'#071627',ink:'#fff9eb',accent:'#f4c574',typeface:'Georgia'},
 Press:{paper:'#f7eed5',ink:'#201e1b',accent:'#a32d21',typeface:'Cambria'},
 Vinyl:{paper:'#251b44',ink:'#ffffff',accent:'#c7ee6b',typeface:'Impact'},
 Cinema:{paper:'#0b1421',ink:'#fff9ed',accent:'#ffb878',typeface:'Segoe UI'}
}
let design={layout:'Classic',styles:structuredClone(presets),brand:'Audiobook',logo:''}
let selectedPreset='Classic', savedPresets=[], changingPreset=false
function updatePicker({active,items}){
 selectedPreset=active
 savedPresets=items
 const picker=$('quickPreset')
 picker.replaceChildren()
 function group(label,entries){
  const section=document.createElement('optgroup')
  section.label=label
  for(const {id,name} of entries)section.append(new Option(name,id))
  picker.append(section)
 }
 if(items.length)group('Saved',items)
 group('Built-in',Object.keys(presets).map(name=>({id:name,name})))
 picker.value=active
 picker.title=picker.selectedOptions[0].text
}
async function loadPreset(action={}){
 changingPreset=true;controls()
 try{
  const state=await api('thumbnail-style',action)
  await restoreDesign(state.design||{layout:state.active,styles:structuredClone(presets),brand:'Audiobook',logo:''})
  updatePicker(state)
 }catch(err){
  $('quickPreset').value=selectedPreset
  $('error').textContent=err.message
  return false
 }finally{changingPreset=false;controls()}
 return true
}
$('quickPreset').onchange=()=>loadPreset({select:$('quickPreset').value})
function currentPreset(){return savedPresets.find(item=>item.id===selectedPreset)}
function saveLabel(){
 const name=$('presetName').value.trim()
 $('applyStyle').textContent=currentPreset()?.name===name?'Update template':'Save as new'
 $('deletePreset').hidden=!currentPreset()||currentPreset().name!==name
}
$('presetName').oninput=saveLabel
let draft=null, logo=null, draftLogo=null
let backdrop=null, draftBack=null, activeLayer='title', boxes=[], drag=null
const layerNames={cover:'Cover',title:'Title',author:'Author',logo:'Logo',brand:'Brand text'}
const clamp=(value,min,max)=>Math.min(max,Math.max(min,value))
function fitImage(image,cx,cy,w,h){
 const scale=Math.min(w/image.width,h/image.height)
 const width=image.width*scale,height=image.height*scale
 ctx.drawImage(image,cx-width/2,cy-height/2,width,height)
}
function drawThumbnail(){
 const selected=draft||design
 const {layout,brand}=selected
 const {paper,ink,accent,typeface}=selected.styles[layout]
 const mark=draft?draftLogo:logo
 const photo=draft?draftBack:backdrop
 const style=selected.styles[layout]
 const layers=[]
 function layer(id,cx,cy,w,h,paint){
  if(!w||!h)return
  const position=style.positions?.[id]||{}
  const scale=clamp(position.scale??1,.1,Math.min(8,960/w,540/h))
  const width=w*scale,height=h*scale
  const x=clamp(position.x??cx,width/2,960-width/2)
  const y=clamp(position.y??cy,height/2,540-height/2)
  layers.push({id,x,y,w,h,scale,width,height,draw(){
   ctx.save()
   ctx.translate(x,y);ctx.scale(scale,scale);ctx.translate(-cx,-cy)
   paint()
   ctx.restore()
  }})
 }
 const name=$('bookName').value.trim()||'Book title', author=$('author').value.trim()
 ctx.save()
 ctx.setTransform(2,0,0,2,0,0)
 ctx.fillStyle=paper;ctx.fillRect(0,0,960,540)
 if(photo){
  const scale=Math.max(960/photo.width,540/photo.height)
  const w=photo.width*scale,h=photo.height*scale
  ctx.drawImage(photo,(960-w)/2,(540-h)/2,w,h)
  ctx.fillStyle='rgba(0,0,0,'+((selected.dim??20)/100)+')'
  ctx.fillRect(0,0,960,540)
 }
 function rule(x,y,w,h=2){
  ctx.fillStyle=accent;ctx.fillRect(x,y,w,h)
 }
 function cover(cx,cy,w,h,framed=false){
  const ratio=artwork?artwork.width/artwork.height:.7
  const width=Math.min(w,h*ratio),height=width/ratio
  const pad=framed?18:0
  layer('cover',cx,cy,width+pad,height+pad,()=>{
  ctx.translate(cx,cy)
  ctx.shadowColor='#0007';ctx.shadowBlur=34;ctx.shadowOffsetY=15
  ctx.fillStyle=ink;ctx.fillRect(-width/2,-height/2,width,height)
  ctx.shadowColor='transparent'
  if(artwork)fitImage(artwork,0,0,w,h)
  else{
   ctx.fillStyle=paper;ctx.textAlign='center';ctx.textBaseline='middle'
   ctx.font='bold '+height*.42+'px "'+typeface+'"'
   ctx.fillText(Array.from(name)[0],0,0,width*.8)
  }
  if(framed){
   ctx.strokeStyle=accent;ctx.lineWidth=1.5
   ctx.strokeRect(-width/2-8,-height/2-8,width+16,height+16)
  }
  })
 }
 function branding(x,y,w,center=false){
  ctx.save()
  ctx.font='bold 22px "Segoe UI"'
  ctx.textBaseline='middle'
  ctx.letterSpacing='2px'
  const text=brand.trim().toUpperCase()
  const space=mark?76:64
  const width=Math.min(w-space,ctx.measureText(text).width)
  if(center)x-=(space+width)/2
  ctx.restore()
  layer('logo',x+30,y,60,48,()=>{
   if(mark)fitImage(mark,x+30,y,60,48)
   else [10,20,33,16,45,28,13,24,9].forEach((h,i)=>rule(x+i*6,y-h/2,3,h))
  })
  if(text)layer('brand',x+space+width/2,y,width,30,()=>{
   ctx.font='bold 22px "Segoe UI"';ctx.textBaseline='middle';ctx.letterSpacing='2px'
   ctx.fillStyle=accent;ctx.fillText(text,x+space,y,w-space)
  })
 }
 function lettering(x,y,width,height,center=false){
  ctx.save()
  ctx.textAlign=center?'center':'left';ctx.textBaseline='middle'
  const {lines,size}=titleLines(name,width,height,typeface)
  const font=ctx.font
  const w=Math.min(width,Math.max(...lines.map(line=>ctx.measureText(line).width)))
  ctx.restore()
  layer('title',center?x:x+w/2,y,w,lines.length*size*1.09,()=>{
   ctx.font=font;ctx.textAlign=center?'center':'left';ctx.textBaseline='middle';ctx.fillStyle=ink
   lines.forEach((line,i)=>ctx.fillText(line,x,y+(i-(lines.length-1)/2)*size*1.09,width))
  })
 }
 function byline(x,y,width,center=false){
  if(!author)return
  ctx.save()
  ctx.font='italic 34px "'+typeface+'", serif'
  const w=Math.min(width,ctx.measureText(author).width)
  ctx.restore()
  layer('author',center?x:x+w/2,y,w+6,46,()=>{
   ctx.fillStyle=accent;ctx.textBaseline='middle';ctx.textAlign=center?'center':'left'
   ctx.font='italic 34px "'+typeface+'", serif'
   ctx.fillText(author,x,y,width)
  })
 }
 // A custom photo replaces the template's decorative background.
 ctx.save()
 if(photo)ctx.globalAlpha=0
 if(layout==='Classic'){
  const sky=ctx.createRadialGradient(215,220,12,215,220,710)
  sky.addColorStop(0,'#3d9d9877');sky.addColorStop(1,'#3d9d9800')
  ctx.fillStyle=sky;ctx.fillRect(0,0,960,540)
  ctx.strokeStyle=accent+'36';ctx.lineWidth=.8
  for(let r=155;r<470;r+=8){
   ctx.beginPath();ctx.ellipse(203,270,r*.84,r,0,0,Math.PI*2);ctx.stroke()
  }
  cover(216,270,352,436,true)
  branding(430,74,470)
  lettering(430,author?258:300,480,author?284:348)
  byline(430,462,475)
 }else if(layout==='Press'){
  rule(0,0,16,540);rule(54,103,850);rule(54,106,850,1)
  branding(54,61,840)
  cover(738,315,324,352)
  lettering(54,author?275:315,480,author?275:340)
  byline(54,469,480)
 }else if(layout==='Vinyl'){
  ctx.fillStyle='#090914';ctx.beginPath();ctx.arc(310,269,202,0,Math.PI*2);ctx.fill()
  ctx.strokeStyle=accent+'55'
  for(let r=82;r<201;r+=7){
   ctx.beginPath();ctx.arc(310,269,r,0,Math.PI*2);ctx.stroke()
  }
  ctx.fillStyle=accent;ctx.beginPath();ctx.arc(310,269,73,0,Math.PI*2);ctx.fill()
  cover(200,269,328,412)
  branding(532,69,396)
  lettering(532,author?266:297,390,author?306:358)
  byline(532,467,380)
  rule(0,525,960,15)
 }else{
  if(artwork&&!photo){
   ctx.save();ctx.globalAlpha=.26;ctx.filter='blur(26px)'
   const scale=Math.max(1060/artwork.width,640/artwork.height)
   ctx.drawImage(artwork,480-artwork.width*scale/2,270-artwork.height*scale/2,artwork.width*scale,artwork.height*scale)
   ctx.restore()
  }
  branding(480,42,820,true)
  cover(480,159,196,154,true)
  rule(95,160,250);rule(615,160,250)
  lettering(480,author?344:384,862,author?176:238,true)
  byline(480,479,790,true)
 }
 ctx.restore()
 const order=style.order||Object.keys(layerNames)
 layers.sort((a,b)=>order.indexOf(a.id)-order.indexOf(b.id))
 for(const item of layers)item.draw()
 boxes=layers
 ctx.restore()
 $('stylePreview').getContext('2d').drawImage(canvas,0,0,960,540)
 if(draft)syncSelection()
 $('saveArt').disabled=!$('bookName').value.trim()||loadingCover
}
const board=$('artboard')
const currentBox=()=>boxes.find(b=>b.id===activeLayer)
function syncSelection(){
 if(!currentBox())activeLayer='title'
 const b=currentBox()
 const menu=$('layer')
 const ids=boxes.map(item=>item.id).join(',')
 if(ids!==menu.dataset.ids){
  menu.dataset.ids=ids
  menu.replaceChildren(...boxes.map(item=>new Option(layerNames[item.id],item.id)))
 }
 menu.value=b.id
 $('selection').hidden=false
 Object.assign($('selection').style,{
  left:(b.x-b.width/2)/9.6+'%',top:(b.y-b.height/2)/5.4+'%',
  width:b.width/9.6+'%',height:b.height/5.4+'%'
 })
 $('posX').value=Math.round(b.x)
 $('posY').value=Math.round(b.y)
 $('layerSize').value=Math.round(b.scale*100)
 $('lower').disabled=b===boxes[0]
 $('raise').disabled=b===boxes.at(-1)
}
function place(b,x,y,scale){
 const style=draft.styles[draft.layout]
 const positions=style.positions??={}
 scale=clamp(scale,.1,Math.min(8,960/b.w,540/b.h))
 const hw=b.w*scale/2, hh=b.h*scale/2
 positions[b.id]={x:clamp(x,hw,960-hw),y:clamp(y,hh,540-hh),scale}
 drawThumbnail()
}
$('layer').onchange=()=>{activeLayer=$('layer').value;syncSelection()}
for(const key of ['posX','posY','layerSize']){
 $(key).onchange=()=>{
  const b=currentBox(), value=$(key).valueAsNumber
  if(!Number.isFinite(value))return syncSelection()
  place(b,key==='posX'?value:b.x,key==='posY'?value:b.y,key==='layerSize'?value/100:b.scale)
 }
}
$('resetLayer').onclick=()=>{
 delete draft.styles[draft.layout].positions?.[activeLayer]
 drawThumbnail()
}
function reorder(delta){
 const order=boxes.map(b=>b.id)
 const index=order.indexOf(activeLayer)
 order.splice(index,1);order.splice(index+delta,0,activeLayer)
 draft.styles[draft.layout].order=order
 drawThumbnail()
}
$('lower').onclick=()=>reorder(-1)
$('raise').onclick=()=>reorder(1)
function point(e){
 const r=board.getBoundingClientRect()
 return {x:(e.clientX-r.left)*960/r.width,y:(e.clientY-r.top)*540/r.height}
}
function hit(p){
 return boxes.findLast(b=>Math.abs(p.x-b.x)<=b.width/2&&Math.abs(p.y-b.y)<=b.height/2)
}
board.onpointerdown=e=>{
 if(e.button!==0||drag)return
 const p=point(e),corner=e.target.dataset.corner
 const b=corner?currentBox():hit(p)
 if(!b)return
 e.preventDefault()
 board.focus({preventScroll:true})
 activeLayer=b.id;syncSelection()
 drag={p,b,corner,id:e.pointerId}
 board.setPointerCapture(e.pointerId)
}
board.onpointermove=e=>{
 const p=point(e)
 if(!drag){board.style.cursor=hit(p)?'move':'default';return}
 if(e.pointerId!==drag.id)return
 const {b,corner}=drag,dx=p.x-drag.p.x,dy=p.y-drag.p.y
 if(!corner)return place(b,b.x+dx,b.y+dy,b.scale)
 // Project onto the diagonal and keep the opposite corner fixed.
 const sx=corner.endsWith('e')?1:-1, sy=corner.startsWith('s')?1:-1
 const ax=b.x-sx*b.width/2,ay=b.y-sy*b.height/2
 const max=Math.min(8,(sx>0?960-ax:ax)/b.w,(sy>0?540-ay:ay)/b.h)
 const scale=clamp(b.scale+(sx*dx*b.w+sy*dy*b.h)/(b.w*b.w+b.h*b.h),.1,max)
 place(b,ax+sx*scale*b.w/2,ay+sy*scale*b.h/2,scale)
}
board.onlostpointercapture=board.onpointercancel=board.onpointerup=e=>{
 if(drag?.id===e.pointerId)drag=null
}
board.onkeydown=e=>{
 const b=currentBox(),step=e.shiftKey?10:1
 const changes={ArrowLeft:[-1,0,0],ArrowRight:[1,0,0],ArrowUp:[0,-1,0],ArrowDown:[0,1,0],
  '+':[0,0,.01],'=':[0,0,.01],'-':[0,0,-.01]}
 if(!Object.hasOwn(changes,e.key)||e.ctrlKey||e.metaKey)return
 e.preventDefault()
 const [dx,dy,ds]=changes[e.key]
 place(b,b.x+dx*step,b.y+dy*step,b.scale+ds*step)
}
$('pickBack').onclick=()=>$('backFile').click()
$('clearBack').onclick=()=>{draftBack=null;draft.photo='';showStyle()}
$('dim').oninput=()=>{draft.dim=Number($('dim').value);drawThumbnail()}
$('backFile').onchange=async()=>{
 const file=$('backFile').files[0], active=draft
 $('backFile').value=''
 if(!file)return
 const url=URL.createObjectURL(file)
 $('applyStyle').disabled=$('pickBack').disabled=$('pickLogo').disabled=true
 try{
  const image=new Image()
  image.src=url;await image.decode()
  if(active!==draft)return
  const scaled=document.createElement('canvas')
  scaled.width=1920;scaled.height=1080
  const factor=Math.max(1920/image.width,1080/image.height)
  const w=image.width*factor,h=image.height*factor
  scaled.getContext('2d').drawImage(image,(1920-w)/2,(1080-h)/2,w,h)
  let encoded
  for(const quality of [.93,.83,.7]){
   encoded=scaled.toDataURL('image/jpeg',quality)
   if(encoded.length<3500000)break
  }
  const photo=await decodeImage(encoded,'jpeg')
  if(active!==draft)return
  draft.photo=encoded;draftBack=photo
  $('styleMessage').textContent=''
  showStyle()
 }catch(err){$('styleMessage').textContent='Choose a PNG, JPEG or WebP image.'}
 finally{
  URL.revokeObjectURL(url)
  $('applyStyle').disabled=$('pickBack').disabled=$('pickLogo').disabled=false
 }
}
async function decodeImage(url,format){
 if(!url)return null
 if(!url.startsWith('data:image/'+format+';base64,'))throw Error('Invalid image')
 const image=new Image()
 image.src=url
 await image.decode()
 return image
}
async function restoreDesign(saved){
 if(!Object.hasOwn(presets,saved.layout))return
 const [loaded,photo]=await Promise.all([decodeImage(saved.logo,'png'),decodeImage(saved.photo,'jpeg')])
 design=saved;logo=loaded;backdrop=photo
 drawThumbnail()
}
function showStyle(){
 const style=draft.styles[draft.layout]
 $('layout').value=draft.layout
 for(const key of Object.keys(presets.Classic))$(key).value=style[key]
 $('clearBack').hidden=$('dimRow').hidden=!draftBack
 $('dim').value=draft.dim??20
 $('pickBack').textContent=draftBack?'Replace':'Choose image'
 $('brandName').value=draft.brand
 $('clearLogo').hidden=!draftLogo
 $('pickLogo').textContent=draftLogo?'Logo…':'Add logo'
 drawThumbnail()
}
$('editStyle').onclick=()=>{
 draft=structuredClone(design);draftLogo=logo;draftBack=backdrop
 $('presetName').value=currentPreset()?.name||''
 saveLabel()
 $('styleMessage').textContent=''
 showStyle();$('styleBox').showModal()
}
$('layout').onchange=()=>{draft.layout=$('layout').value;showStyle()}
$('resetStyle').onclick=()=>{
 draft.styles[draft.layout]={...presets[draft.layout]}
 showStyle()
}
for(const id of Object.keys(presets.Classic)){
 $(id).oninput=()=>{draft.styles[draft.layout][id]=$(id).value;drawThumbnail()}
}
$('brandName').oninput=()=>{draft.brand=$('brandName').value;drawThumbnail()}
$('pickLogo').onclick=()=>$('logoFile').click()
$('clearLogo').onclick=()=>{draftLogo=null;draft.logo='';showStyle()}
$('logoFile').onchange=async()=>{
 const file=$('logoFile').files[0], active=draft
 $('logoFile').value=''
 if(!file)return
 const url=URL.createObjectURL(file)
 $('applyStyle').disabled=$('pickBack').disabled=$('pickLogo').disabled=true
 try{
  const image=new Image();image.src=url;await image.decode()
  const small=document.createElement('canvas')
  const scale=Math.min(1,280/Math.max(image.width,image.height))
  small.width=Math.max(1,Math.round(image.width*scale))
  small.height=Math.max(1,Math.round(image.height*scale))
  small.getContext('2d').drawImage(image,0,0,small.width,small.height)
  if(draft!==active)return
  draftLogo=small;draft.logo=small.toDataURL('image/png')
  $('styleMessage').textContent=''
  showStyle()
 }catch(err){$('styleMessage').textContent='Choose a PNG, JPEG or WebP logo.'}
 finally{URL.revokeObjectURL(url);$('applyStyle').disabled=$('pickBack').disabled=$('pickLogo').disabled=false}
}
$('applyStyle').onclick=async()=>{
 const box=$('styleBox')
 const name=$('presetName').value.trim()
 if(!name){$('presetName').value='';$('presetName').reportValidity();return}
 box.inert=true
 try{
  updatePicker(await api('thumbnail-style',{design:draft,name,replace:selectedPreset}))
  design=draft;logo=draftLogo;backdrop=draftBack
  box.close()
 }catch(err){$('styleMessage').textContent=err.message}
 finally{box.inert=false}
}
$('deletePreset').onclick=async()=>{
 if(!currentPreset()||!confirm('Delete “'+currentPreset().name+'” from saved templates?'))return
 const box=$('styleBox')
 box.inert=true
 try{
  if(await loadPreset({delete:selectedPreset}))box.close()
  else $('styleMessage').textContent='Could not delete template.'
 }finally{box.inert=false}
}
$('styleBox').oncancel=e=>{if($('styleBox').inert)e.preventDefault()}
$('cancelStyle').onclick=()=>$('styleBox').close()
$('styleBox').onclose=()=>{drag=null;draft=null;draftLogo=null;draftBack=null;drawThumbnail()}
function artStatus(msg){
 $('artStatus').textContent=msg
 drawThumbnail()
 controls()
}
async function loadArt(source,local=false){
 const version=++requestId
 loadingCover=true
 artStatus('Loading cover…')
 try{
  const image=new Image()
  image.src=local?source:(await api('cover',{identifier:source})).image
  await image.decode()
  if(version!==requestId)return
  artwork=image
  $('artStatus').textContent=''
 }catch(err){
  if(version===requestId)$('artStatus').textContent='Cover unavailable. Choose an image.'
 }finally{
  if(local)URL.revokeObjectURL(source)
  if(version===requestId){loadingCover=false;drawThumbnail();controls()}
 }
}
function resetArt(b){
 requestId++;artwork=null;loadingCover=false
 $('bookName').value=b?String(b.title).slice(0,160):''
 $('author').value=b?String(b.creator||'').slice(0,100):''
 if(b)loadArt(b.identifier)
 else artStatus('')
}
function jpeg(){
 for(const quality of [.94,.85,.72,.56]){
  const url=canvas.toDataURL('image/jpeg',quality)
  if(url.length<2666600)return url
 }
 throw Error('Thumbnail is too large. Choose a different cover.')
}
$('bookName').oninput=$('author').oninput=drawThumbnail
$('coverPick').onclick=()=>$('coverFile').click()
$('coverFile').onchange=()=>{
 const file=$('coverFile').files[0]
 $('coverFile').value=''
 if(file)loadArt(URL.createObjectURL(file),true)
}
$('saveArt').onclick=()=>{
 const link=document.createElement('a')
 link.download=$('bookName').value.slice(0,80)+' - thumbnail.jpg'
 link.href=jpeg();link.click()
}
$('useArt').onchange=controls
drawThumbnail()
