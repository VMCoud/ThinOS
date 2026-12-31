import test from 'node:test'
import assert from 'node:assert/strict'
import { moveProfile, newProfile, parseProfile, removeProfile, withDefault } from '../src/config.js'

const first = { ...newProfile(), name: '办公', host: 'pc.example.test', username: 'user@example.test' }
const second = { ...first, id: newProfile().id, name: '研发' }
const config = { revision: 1, profiles: [first, second], defaultId: '', autoConnect: false, delay: 5 }

test('输入去空格、转换端口，只提交协议字段', () => {
  const { profile, errors } = parseProfile({ ...first, name: ' 办公 ', port: ' 3389 ', extra: true })
  assert.deepEqual(errors, {})
  assert.deepEqual(profile, first)
  assert.match(profile.id, /^[a-z0-9-]{8,40}$/)
})

test('限制主机、端口、账户、域及名称长度', () => {
  for (const [field, values] of Object.entries({
    host: ['::1', '256.0.0.1', '-pc', 'a..test'],
    port: [0, 65536, '1.1', '1e3'],
    username: ['', '-test', 'a b', 'a/b', 'a\\b', 'a,b', 'a:b'],
    domain: ['a b', 'a'.repeat(65)],
    name: [' ', '名'.repeat(33)],
  })) {
    for (const value of values) assert.ok(parseProfile({ ...first, [field]: value }).errors[field])
  }
})

test('默认桌面与自动连接独立；删除默认桌面时才清除两者', () => {
  const selected = withDefault(config, first.id)
  assert.equal(selected.autoConnect, false)
  const enabled = { ...selected, autoConnect: true }
  assert.deepEqual(removeProfile(enabled, second.id), { ...enabled, profiles: [first] })
  assert.deepEqual(removeProfile(enabled, first.id), { ...config, profiles: [second] })
})

test('排序不修改原配置，越界无操作', () => {
  assert.deepEqual(moveProfile(config, 0, 1).profiles, [second, first])
  assert.deepEqual(config.profiles, [first, second])
  assert.equal(moveProfile(config, 0, -1), config)
})

test('Moonlight 独立字段和串流参数', () => {
  const profile = {"id":"moon0001","name":"工作站","host":"studio.test","moonlight":{"app":"Desktop","width":1920,"height":1080,"fps":60,"bitrate":20000,"codec":"auto","decoder":"auto","hdr":false,"yuv444":false,"vsync":true,"pacing":true,"stats":false,"reconnect":true,"absoluteMouse":true,"multiController":true,"audio":true}}
  assert.deepEqual(parseProfile(profile), { profile, errors: {} })
  for (const [key, value] of Object.entries({
    app: '--help', fps: 0, bitrate: 150001, width: 801, codec: 'raw', decoder: 'invalid',
  })) {
    const moonlight = { ...profile.moonlight, [key]: value }
    assert.ok(parseProfile({ ...profile, moonlight }).errors[key])
  }
})

test('保留指定设备并拒绝无效输入', () => {
  const redirect = { drive: false, microphone: true, camera: true, printer: true, usb: '',
    cameraId: 'abcd:1234@1-2.3', sink: 'hdmi', source: 'mic', queue: 'Laser' }
  assert.deepEqual(parseProfile({ ...first, redirect }).profile.redirect, redirect)
  for (const source of ['x.monitor', 'x,dev:y', '-x']) {
    assert.ok(parseProfile({ ...first, redirect: { ...redirect, source } }).errors.source)
  }
})

test('串口映射保留多设备，拒绝端口冲突、重复设备和路径', () => {
  const serial = ['COM1=1a86-5523-usb_0-0', 'COM99=0403-6001-usb_1-0']
  const redirect = { usb: '', serial }
  assert.deepEqual(parseProfile({ ...first, redirect }).profile.redirect.serial, serial)
  for (const value of ['COM1=0403-6001-usb_1-0', 'COM2=1a86-5523-usb_0-0', 'COM2=/dev/ttyS0']) {
    assert.ok(parseProfile({ ...first, redirect: { usb: '', serial: [serial[0], value] } }).errors.serial)
  }
})
