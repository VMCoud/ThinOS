import test from 'node:test'
import assert from 'node:assert/strict'
import { restoreCommand, visible } from '../src/fleet.js'

test('导入使用当前版本并拒绝重复或越权目标', () => {
  const devices = [{id:'a',state:'active',config:{revision:7}}]
  const row = {id:'a',config:{revision:1}}
  assert.equal(restoreCommand([row],devices).revisions.a,7)
  assert.throws(()=>restoreCommand([row,row],devices))
  assert.throws(()=>restoreCommand([row],[]))
})

test('按角色展示导航', () => {
  assert.equal(visible('自动化计划','group'),false)
  assert.equal(visible('用户与权限','ops'),false)
  assert.equal(visible('实时监控','reader'),true)
  assert.equal(visible('安全策略','reader'),false)
})
