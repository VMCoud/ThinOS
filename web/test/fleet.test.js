import test from 'node:test'
import assert from 'node:assert/strict'
import { targets, dispatch, status } from '../src/fleet.js'

test('只下发至已批准的终端，并分别携带版本号', () => {
  const devices = [{ id:'a', state:'active', config:{ revision:2 } }, { id:'b', state:'pending' },
    { id:'c', state:'active', config:{ revision:5 } }]
  const task = dispatch(targets(devices, ['a','b','c']), 'config')
  assert.deepEqual(task.ids, ['a','c'])
  assert.deepEqual(task.revisions, { a:2, c:5 })
})
test('心跳边界及桌面状态', () => {
  const device = { state:'active', seen:10, info:{} }
  assert.equal(status(device,30), '等待桌面')
  device.info.会话 = '空闲'
  assert.equal(status(device,30), '在线')
  assert.equal(status(device,31), '离线')
})

import { rollout, taskSummary } from '../src/fleet.js'
test('批次时间、离线筛选和数量限制', () => {
  const devices = [1,2,3,4,5].map(id => ({id, seen:id===1 ? 0 : 99, state:'active',info:{会话:'空闲'}}))
  const plan = rollout(devices, 100, 2, 30, true)
  assert.deepEqual(plan.devices.map(d=>d.id), [2,3,4,5])
  assert.equal(plan.delay,30)
  assert.throws(()=>rollout(devices,100,0,30,false))
  assert.throws(()=>rollout(Array(501).fill(devices[0]),100,1,10,false))
  assert.equal(taskSummary([{state:'done'},{state:'unknown'},{state:'running'}]).attention,1)
})
