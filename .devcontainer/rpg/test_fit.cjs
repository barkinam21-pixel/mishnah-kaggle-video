const {test}=require('node:test')
const assert=require('node:assert/strict')
const {fitGame}=require('./planner.js')
test('fit oversized MV and MZ boards, keep pointer scale after resize and never upscale',()=>{
 for(const [w,h] of [[1366,598],[800,450],[1920,1080],[2560,1440],[420,700]]){
  const g={width:1920,height:1080,_realScale:1,_updateRealScale(){this._realScale=1},_updateAllElements(){this._updateRealScale()}}
  fitGame(g,()=>[w,h])
  assert.ok(g._realScale>0 && 1920*g._realScale<=w && 1080*g._realScale<=h)
  assert.ok(g._realScale<=1)
  assert.ok(g._realScale>=Math.min(w/1920,h/1080,1)*.94)
  g._updateAllElements()
  assert.ok(1080*g._realScale<=h)
 }
})
