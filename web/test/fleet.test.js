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
