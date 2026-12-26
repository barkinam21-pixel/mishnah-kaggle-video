const {test}=require('node:test')
const assert=require('node:assert/strict')
const {decide, choiceEffects, instruction}=require('./decisions.js')
const simple=[[],[]]
test('routine actions obey preferences and context',()=>{
    assert.equal(decide(['Leave','Talk to Mira'],{},'',simple).index,1)
    assert.equal(decide(['Yes','No'],{},'Continue the quest?',simple).index,0)
    assert.equal(decide(['לצאת','לדבר עם השומר'],{},'',simple).index,1)
    assert.equal(decide(['Wait an hour','Back'],{avoid:['Wait an hour']},'',simple).index,null)
    assert.equal(decide(['Talk','Play'],{prefer:['Play']},'',simple).index,1)
    assert.equal(decide(['Talk','Play'],{avoid:['@talk']},'',simple).index,1)
})
test('serious and opaque decisions stop even with a saved generic preference',()=>{
    for (const prompt of ['Permanently join this faction?', 'Erase save?', 'Spend 100 gold?', 'למחוק את השמירה?'])
        assert.equal(decide(['Yes','No'],{prefer:['Yes']},prompt,simple).index,null)
    for(const code of [125,355,301,353,302,129,352,354,357])
        assert.equal(decide(['Continue','Back'],{prefer:['Continue']},'',[[{code,parameters:[]}],[]]).index,null)
    assert.equal(decide(['Yes','No'],{},'',simple).index,null)
    assert.equal(decide(['Talk','Talk'],{},'',simple).index,null)
})
test('follow the actual option branch including common events',()=>{
    const c=(code,indent,...parameters)=>({code,indent,parameters})
    const list=[c(102,0,['Talk','Wait']),c(402,0,0),c(117,1,1),c(402,0,1),c(101,1),c(404,0)]
    const actions=choiceEffects(list,0,[null,{list:[c(126,0,1,1,0,1)]}])
    assert.equal(decide(['Talk','Wait'],{},'',actions).index,1)
})
test('voice can change semantic gameplay preferences',()=>{
    assert.deepEqual(instruction('אני רוצה להימנע מקרבות','prefer'),{key:'avoid',value:'@battle'})
    assert.deepEqual(instruction('תעדיף לדבר עם דמויות','avoid'),{key:'prefer',value:'@talk'})
})
test('unknown jumps and looping control flow need a decision',()=>{
    for(const code of [119,112,113,413])
        assert.equal(decide(['Continue','Back'],{prefer:['Continue']},'',[[{code,parameters:[1]}],[]]).index,null)
})
test('battle exclusions outrank travel verbs and ambiguous counters',()=>{
    assert.equal(decide(['Start battle','Back'],{avoid:['@battle']},'',simple).index,null)
    assert.equal(decide(['Enter combat','Back'],{},'',simple).index,null)
    assert.equal(decide(['Talk -> 2','Talk'],{},'',simple).index,null)
})
test('repeating a hub dialogue explores untried safe topics then goes back',()=>{
    const labels=['Talk to Mira','Play','Back']
    const branches=[[],[],[{code:115,parameters:[]}]]
    const pick=(attempts,prefs={},items=branches)=>decide(labels,prefs,'',items,new Set(),new Set(),attempts).index
    assert.equal(pick([0]),1)
    assert.equal(pick([0,1]),2)
    assert.equal(pick([0,1,2]),null)
    assert.equal(pick([0,1],{avoid:['Back']}),null)
    assert.equal(pick([0,1],{},[[],[],[{code:355}]]),null)
    assert.equal(pick([0,1],{auto:false}),null)
})
test('ordinary map exits and conversation prompts are recognized while serious outcomes stay manual',()=>{
    for (const label of ['Go downstairs','Take the stairs','Next day','Speak with the guide','לפתוח את הדלת','לדבר עם הסוחר','לחכות שעה'])
        assert.equal(decide([label,'Back'],{},'',simple).index,0,label)
    for(const label of ['Wait until the deadline','Talk to join the faction','Pay to enter','לפתוח את הדלת בתשלום'])
        assert.equal(decide([label,'Back'],{},'',simple).index,null,label)
    assert.deepEqual(instruction('avoid fights','prefer'),{key:'avoid',value:'@battle'})
})
