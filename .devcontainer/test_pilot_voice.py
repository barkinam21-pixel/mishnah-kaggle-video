"""Test the actual voice handlers in a JS fixture. No microphone or network."""
import subprocess
import pilot_chat as app
script=app.HTML.split('<script>')[1].split('</script>')[0]
voice=script[script.index('let voiceTimer'):script.index('function choose')]
playback=script[script.index('if(voiceJob){'):script.index('let first=!previous')]
js="""
const assert=require('node:assert/strict')
let rec,callback,delay,chat='a',csrf='test',out=[],spoken=[]
const controls={}
let rows=[['a','q','right','done']]
function $(name){return controls[name]??={classList:{add(){},remove(){}},replaceChildren(){},addEventListener(){}}}
const box=$('textarea'),window={speechSynthesis:{}},document={hidden:false},statusBox={}
const stop=()=>{},glyph=()=>{},send=(...args)=>out.push(args),speak=t=>spoken.push(t)
function setTimeout(f,ms){callback=f;delay=ms;return 1}
function clearTimeout(){callback=null}
class R {start(){} abort(){} stop(){this.onend()}}
function result(t){
  box.value=''
  $('#mic').onclick()
  rec.onresult({results:[{isFinal:true,0:{transcript:t}}],resultIndex:0})
  rec.onend()
}
"""+voice+"""
result('draft')
assert.equal(callback,null)
hands.checked=true
result('cancel me')
assert.equal(delay,4000)
undoVoice.onclick()
assert.equal(callback,null)
result('/undo')
assert.equal(callback,null)
result('changed')
box.value='edited'
callback()
assert.equal(out.length,0)
result('הרמס הקרא תשובה אחרונה')
assert.deepEqual(spoken,['right'])
assert.equal(box.value,'')
spoken=[]
result('question')
callback()
assert.deepEqual(out,[['question',true,true]])
let ids=['1','2'];rows=[['a','q','wrong','done'],['a','q','right','done']]
voiceJob='2'
function refreshFixture(){
"""+playback+"""
}
refreshFixture();refreshFixture()
assert.deepEqual(spoken,['right'])
console.log('dictation, opt-in delay, cancellation, edit guard, single matched playback passed')
"""
subprocess.run(['node'],input=js,text=True,check=True)
