const test=require('node:test');const assert=require('node:assert/strict');const ops=require('../app/static/score-operations.js');
const notes=()=>[{id:'a',start_tick:0,duration_tick:480,midi_pitch:60,lyric:'风'},{id:'b',start_tick:480,duration_tick:480,midi_pitch:64,lyric:'会'}];
test('split preserves timeline, pitches, following notes, existing lyrics and input',()=>{
 const original=notes(),result=ops.split(original,0,'new');
 assert.deepEqual(result.map(n=>[n.start_tick,n.duration_tick]),[[0,240],[240,240],[480,480]]);
 assert.deepEqual(result.map(n=>n.midi_pitch),[60,60,64]);assert.deepEqual(result.map(n=>n.lyric),['风','','会']);
 assert.equal(ops.end(result),ops.end(original));assert.deepEqual(original,notes());assert.equal(new Set(result.map(n=>n.id)).size,3);
});
test('odd grid lengths split without losing ticks; minimum duration and off-grid rejected',()=>{
 const n=notes();n[0].duration_tick=180;assert.deepEqual(ops.split(n,0,'new').slice(0,2).map(n=>n.duration_tick),[60,120]);
 n[0].duration_tick=60;assert.throws(()=>ops.split(n,0,'new'));n[0].duration_tick=481;assert.throws(()=>ops.split(n,0,'new'));
});
test('removal keeps remaining positions, with explicit end shortening for last row',()=>{
 const original=notes();assert.deepEqual(ops.remove(original,0),[original[1]]);assert.equal(ops.end(ops.remove(original,1)),480);assert.equal(original.length,2);assert.deepEqual(ops.remove([original[0]],0),[]);
});
test('append works for an empty score and extends existing timeline by one beat',()=>{
 assert.deepEqual(ops.append([],'x')[0],{id:'x',start_tick:0,duration_tick:480,midi_pitch:60,lyric:''});
 const result=ops.append(notes(),'x');assert.equal(result[2].start_tick,960);assert.equal(ops.end(result),1440);
});
test('duration edits reject overlap, invalid grid and invalid pitch without mutation',()=>{
 const original=notes();for(const d of [0,48,960,NaN])assert.throws(()=>ops.update(original,0,'duration_tick',d));
 for(const p of [-1,128,60.5,NaN])assert.throws(()=>ops.update(original,0,'midi_pitch',p));
 assert.equal(ops.update(original,0,'duration_tick',240)[0].duration_tick,240);assert.deepEqual(original,notes());
});
test('editing a rest into sung text removes its rest flag',()=>{
 const original=[{...notes()[0],lyric:'SP',vocal_rest:true}];const result=ops.update(original,0,'lyric','风');assert.equal(result[0].vocal_rest,undefined);assert.equal(original[0].vocal_rest,true);
 assert.equal(ops.split(original,0,'new')[1].vocal_rest,true);
});
