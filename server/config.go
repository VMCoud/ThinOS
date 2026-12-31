package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"net/netip"
	"regexp"
	"slices"
	"strings"
	"unicode"
	"unicode/utf8"
)

type DevicePolicy map[string]bool

func (p *DevicePolicy) UnmarshalJSON(data []byte) error {
	keys := []string{"wifi", "network", "audio", "microphone", "display", "bluetooth",
		"input", "shutdown", "reboot", "suspend", "hibernate", "idle"}
	values, err := decodeSwitches(data, keys)
	if err == nil {
		*p = values
	}
	return err
}

func decodeSwitches(data []byte, keys []string, defaultOn ...string) (map[string]bool, error) {
	fields := make(map[string]any, len(keys))
	values := make([]bool, len(keys))
	for i, key := range keys {
		values[i] = slices.Contains(defaultOn, key)
		fields[key] = &values[i]
	}
	if err := object(data, fields, defaultOn...); err != nil {
		return nil, err
	}
	policy := make(map[string]bool, len(keys))
	for i, key := range keys {
		policy[key] = values[i]
	}
	return policy, nil
}

type SecurityPolicy map[string]bool

func (p *SecurityPolicy) UnmarshalJSON(data []byte) error {
	values, err := decodeSwitches(data, []string{"storage", "usb", "clipboard", "files", "microphone", "camera", "printer", "hardware", "monitor", "peripherals", "preview", "printing", "scrcpy"}, "scrcpy")
	if err == nil {
		*p = values
	}
	return err
}

type Redirect struct {
	Serial     []string `json:"serial,omitempty"`
	Sink       string   `json:"sink,omitempty"`
	Source     string   `json:"source,omitempty"`
	Queue      string   `json:"queue,omitempty"`
	CameraID   string   `json:"cameraId,omitempty"`
	Drive      bool     `json:"drive"`
	Microphone bool     `json:"microphone"`
	Printer    bool     `json:"printer"`
	Camera     bool     `json:"camera"`
	USB        string   `json:"usb"`
}

var deviceName = regexp.MustCompile("^[A-Za-z0-9_][A-Za-z0-9_.-]{0,254}$")
var cameraID = regexp.MustCompile("^[0-9a-f]{4}:[0-9a-f]{4}@[0-9]+-[0-9]+(\\.[0-9]+)*$")
var serialMapping = regexp.MustCompile("^(COM[1-9][0-9]?)=([0-9a-f]{4}-[0-9a-f]{4}-[A-Za-z0-9_-]{1,180}-[0-9]{1,3})$")
var usbID = regexp.MustCompile("^[0-9a-fA-F]{4}:[0-9a-fA-F]{4}$")

func (r *Redirect) UnmarshalJSON(data []byte) error {
	*r = Redirect{}
	if err := object(data, map[string]any{
		"drive": &r.Drive, "microphone": &r.Microphone, "printer": &r.Printer,
		"camera": &r.Camera, "usb": &r.USB,
		"sink": &r.Sink, "source": &r.Source, "queue": &r.Queue, "cameraId": &r.CameraID,
		"serial": &r.Serial,
	}, "sink", "source", "queue", "cameraId", "serial"); err != nil {
		return err
	}
	for _, name := range []string{r.Sink, r.Source, r.Queue} {
		if name != "" && !deviceName.MatchString(name) {
			return errors.New("外设名称无效")
		}
	}
	if strings.HasSuffix(r.Source, ".monitor") || (r.CameraID != "" && (len(r.CameraID) > 255 || !cameraID.MatchString(r.CameraID))) {
		return errors.New("输入设备无效")
	}
	ports, devices := map[string]bool{}, map[string]bool{}
	for _, mapping := range r.Serial {
		parts := serialMapping.FindStringSubmatch(mapping)
		if parts == nil || ports[parts[1]] || devices[parts[2]] {
			return errors.New("串口映射无效或重复")
		}
		if strings.EqualFold(r.USB, strings.Replace(parts[2][:9], "-", ":", 1)) {
			return errors.New("USB 透传与串口映射冲突")
		}
		ports[parts[1]], devices[parts[2]] = true, true
	}
	if r.USB != "" && !usbID.MatchString(r.USB) {
		return errors.New("USB 设备标识无效")
	}
	return nil
}

type Config struct {
	SecurityPolicy SecurityPolicy `json:"securityPolicy,omitempty"`
	DevicePolicy   DevicePolicy   `json:"devicePolicy,omitempty"`
	Revision       int64          `json:"revision"`
	DefaultID      string         `json:"defaultId"`
	AutoConnect    bool           `json:"autoConnect"`
	Delay          int            `json:"delay"`
	Profiles       []Profile      `json:"profiles"`
}

type StreamOptions struct {
	App             string `json:"app"`
	Width           int    `json:"width"`
	Height          int    `json:"height"`
	FPS             int    `json:"fps"`
	Bitrate         int    `json:"bitrate"`
	Codec           string `json:"codec"`
	Decoder         string `json:"decoder"`
	HDR             bool   `json:"hdr"`
	YUV444          bool   `json:"yuv444"`
	VSync           bool   `json:"vsync"`
	Pacing          bool   `json:"pacing"`
	Stats           bool   `json:"stats"`
	Reconnect       bool   `json:"reconnect"`
	AbsoluteMouse   bool   `json:"absoluteMouse"`
	MultiController bool   `json:"multiController"`
	Audio           bool   `json:"audio"`
}

// Keep the original RDP wire format, including false and empty fields.
func (p Profile) MarshalJSON() ([]byte, error) {
	if p.Moonlight == nil {
		type rdp Profile
		return json.Marshal(rdp(p))
	}
	return json.Marshal(map[string]any{"id": p.ID, "name": p.Name, "host": p.Host, "moonlight": p.Moonlight})
}

func (m *StreamOptions) validate() error {
	if !validText(m.App, 128) || strings.HasPrefix(m.App, "-") {
		return errors.New("请填写有效的串流应用名称")
	}
	if m.Width < 640 || m.Width > 7680 || m.Height < 360 || m.Height > 4320 || m.Width%2 != 0 || m.Height%2 != 0 {
		return errors.New("串流宽高需为偶数，范围为 640×360 至 7680×4320")
	}
	if m.FPS < 15 || m.FPS > 240 || m.Bitrate < 500 || m.Bitrate > 150000 {
		return errors.New("帧率或串流码率超出范围")
	}
	if !slices.Contains([]string{"auto", "H.264", "HEVC", "AV1"}, m.Codec) ||
		!slices.Contains([]string{"auto", "hardware", "software"}, m.Decoder) {
		return errors.New("串流编码或解码方式无效")
	}
	if m.HDR && m.Codec == "H.264" {
		return errors.New("HDR 需要 HEVC、AV1 或自动编码")
	}
	return nil
}

func (p *Profile) decode(raw json.RawMessage) error {
	var keys map[string]json.RawMessage
	if err := json.Unmarshal(raw, &keys); err != nil {
		return errors.New("连接格式无效")
	}
	if _, ok := keys["moonlight"]; !ok {
		return object(raw, map[string]any{
			"id": &p.ID, "name": &p.Name, "host": &p.Host, "port": &p.Port,
			"username": &p.Username, "domain": &p.Domain, "audio": &p.Audio, "clipboard": &p.Clipboard, "redirect": &p.Redirect,
		}, "redirect")
	}
	var options json.RawMessage
	if err := object(raw, map[string]any{"id": &p.ID, "name": &p.Name, "host": &p.Host, "moonlight": &options}); err != nil {
		return err
	}
	m := new(StreamOptions)
	p.Moonlight = m
	return object(options, map[string]any{
		"app": &m.App, "width": &m.Width, "height": &m.Height, "fps": &m.FPS, "bitrate": &m.Bitrate,
		"codec": &m.Codec, "decoder": &m.Decoder, "hdr": &m.HDR, "yuv444": &m.YUV444, "vsync": &m.VSync,
		"pacing": &m.Pacing, "stats": &m.Stats, "reconnect": &m.Reconnect, "absoluteMouse": &m.AbsoluteMouse,
		"multiController": &m.MultiController, "audio": &m.Audio,
	})
}

type Profile struct {
	Redirect  *Redirect      `json:"redirect,omitempty"`
	Moonlight *StreamOptions `json:"moonlight,omitempty"`
	ID        string         `json:"id"`
	Name      string         `json:"name"`
	Host      string         `json:"host"`
	Port      int            `json:"port"`
	Username  string         `json:"username"`
	Domain    string         `json:"domain"`
	Audio     bool           `json:"audio"`
	Clipboard bool           `json:"clipboard"`
}

var (
	idPattern     = regexp.MustCompile("^[a-z0-9-]{8,40}$")
	domainPattern = regexp.MustCompile("^[a-zA-Z0-9_.-]{0,64}$")
	labelPattern  = regexp.MustCompile("^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$")
	ipLike        = regexp.MustCompile("^[0-9.]+$")
)

func validHost(s string) bool {
	if len(s) > 253 || s == "" {
		return false
	}
	if ipLike.MatchString(s) {
		a, err := netip.ParseAddr(s)
		return err == nil && a.Is4()
	}
	for _, label := range strings.Split(s, ".") {
		if !labelPattern.MatchString(label) {
			return false
		}
	}
	return true
}

func validText(s string, n int) bool {
	return s != "" && strings.TrimSpace(s) == s && utf8.RuneCountInString(s) <= n &&
		strings.IndexFunc(s, func(r rune) bool {
			return unicode.IsControl(r) || unicode.In(r, unicode.Bidi_Control, unicode.Zl, unicode.Zp)
		}) < 0
}

func (p Profile) validate() error {
	switch {
	case !idPattern.MatchString(p.ID):
		return errors.New("连接 ID 格式有误")
	case !validText(p.Name, 32):
		return errors.New("请输入 1–32 个字符的连接名称，不含首尾空格")
	case !validHost(p.Host):
		return errors.New("请输入有效的 IPv4 地址或英文主机名")
	case p.Moonlight != nil:
		return p.Moonlight.validate()
	case p.Port < 1 || p.Port > 65535:
		return errors.New("端口必须在 1–65535 之间")
	case !validText(p.Username, 128) || strings.HasPrefix(p.Username, "-") ||
		strings.ContainsAny(p.Username, `/\,:`) || strings.IndexFunc(p.Username, unicode.IsSpace) >= 0:
		return errors.New("用户名格式有误，域名请单独填写")
	case !domainPattern.MatchString(p.Domain):
		return errors.New("域名仅允许字母、数字、点、下划线和短横线，最长 64 字符")
	}
	return nil
}

// Reject missing, null, extra, case-aliased and duplicate fields. Decode the
// wire object by exact key: encoding/json alone matches struct tags loosely.
func object(data []byte, fields map[string]any, optional ...string) error {
	d := json.NewDecoder(bytes.NewReader(data))
	t, err := d.Token()
	if err != nil || t != json.Delim('{') {
		return errors.New("需要 JSON 对象")
	}
	for d.More() {
		key, err := d.Token()
		if err != nil {
			return errors.New("配置格式无效")
		}
		name, ok := key.(string)
		dst, known := fields[name]
		if !ok || !known {
			return errors.New("存在未知或重复的配置项")
		}
		var raw json.RawMessage
		if d.Decode(&raw) != nil || bytes.Equal(raw, []byte("null")) || json.Unmarshal(raw, dst) != nil {
			return fmt.Errorf("配置项 %s 格式错误", name)
		}
		delete(fields, name)
	}
	for _, key := range optional {
		delete(fields, key)
	}
	if _, err = d.Token(); err != nil || len(fields) != 0 {
		return errors.New("配置缺少必填项")
	}
	return nil
}

// The Web client must be able to represent every stored revision exactly.
const maxRevision = 1<<53 - 1

func parseConfig(data []byte) (Config, error) {
	var c Config
	var profiles []json.RawMessage
	if !utf8.Valid(data) || !json.Valid(data) {
		return c, errors.New("配置不是有效的 UTF-8 JSON")
	}
	if err := object(data, map[string]any{
		"revision": &c.Revision, "defaultId": &c.DefaultID, "autoConnect": &c.AutoConnect,
		"delay": &c.Delay, "profiles": &profiles, "devicePolicy": &c.DevicePolicy,
		"securityPolicy": &c.SecurityPolicy,
	}, "devicePolicy", "securityPolicy"); err != nil {
		return c, err
	}
	c.DefaultID = strings.TrimSpace(c.DefaultID)
	if c.Revision < 1 || c.Revision > maxRevision {
		return c, errors.New("配置版本无效")
	}
	if !slices.Contains([]int{0, 3, 5, 10, 15, 30}, c.Delay) {
		return c, errors.New("倒计时选项无效")
	}
	if len(profiles) > 32 {
		return c, errors.New("最多可保存 32 个连接")
	}
	ids := make(map[string]bool, len(profiles))
	c.Profiles = make([]Profile, len(profiles))
	for i, r := range profiles {
		p := &c.Profiles[i]
		err := p.decode(r)
		if err == nil {
			p.ID = strings.TrimSpace(p.ID)
			p.Name = strings.TrimSpace(p.Name)
			p.Host = strings.TrimSpace(p.Host)
			p.Username = strings.TrimSpace(p.Username)
			p.Domain = strings.TrimSpace(p.Domain)
			err = p.validate()
		}
		if err != nil {
			return c, fmt.Errorf("第 %d 个连接：%w", i+1, err)
		}
		if ids[p.ID] {
			return c, errors.New("连接 ID 不能重复")
		}
		ids[p.ID] = true
	}
	if (c.DefaultID != "" || c.AutoConnect) && !ids[c.DefaultID] {
		return c, errors.New("请选择有效的默认连接")
	}
	return c, nil
}
